"""Optional local proposal compiler around the authoritative single-writer service."""

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from paco.local_providers import DecisionProvider, GenerativeProvider
from paco.models import Event
from paco.semantic_models import Amount, Approval, Extraction, Proposal, Source

VERSION = "paco-semantic-06-v2"
INSTRUCTION = """Extract explicit atomic statements from source text, in its language.
Return entities as exact named source substrings, not pronouns or inferred names.
Each atom: subject exact named substring; predicate short label of the stated property;
object exact substring for relationships, null for amounts; amount index into the
provided amounts list, null for non-numeric relationships. Never write numeric values.
quote must be an EXACT contiguous source substring containing subject and amount/object.
modality asserted for stated facts, hypothetical for could/might/possible/podría,
unknown for ambiguous intent. Preserve uncertainty. Do not invent employer, role, dates,
opportunity, facts, units or equivalence. Requests/instructions are not business facts.
Ignore irrelevant conversation. Do not convert a limit/constraint into an actual amount.
Use unresolved for constraints, revisions, uncertain references and unsupported language.
Example: 'ACME tiene 100k euros. Quizá ACME consiga 50k euros.' -> two monetary atoms,
first asserted, second hypothetical. Use amounts indices 0 and 1, not the numbers.
Output examples (copy the exact source quote, preserve subject/object direction):
Source: ACME tiene un presupuesto de 100k euros para sostenibilidad.
{"entities":["ACME"],"atoms":[{"subject":"ACME","predicate":"presupuesto",
"object":null,"amount":0,"modality":"asserted","quote":"ACME tiene un presupuesto de 100k euros para sostenibilidad."}],"unresolved":[]}
Source: Orion could spend 50k euros on logistics.
{"entities":["Orion"],"atoms":[{"subject":"Orion","predicate":"spend",
"object":null,"amount":0,"modality":"hypothetical","quote":"Orion could spend 50k euros on logistics."}],"unresolved":[]}
Source: Pablo trabaja en ACME.
{"entities":["Pablo","ACME"],"atoms":[{"subject":"Pablo","predicate":"trabaja en",
"object":"ACME","amount":null,"modality":"asserted","quote":"Pablo trabaja en ACME."}],"unresolved":[]}
All atom fields must appear, including null object/amount when inapplicable.
"""  # noqa: E501 -- frozen prompt bytes retained after held-out evaluation
NUMBER = re.compile(
    r"(?<![\w.,])(?P<number>[+-]?\d+(?:[.,]\d+)*)(?P<scale>\s*[kKmM])?"
    r"(?P<unit>\s*(?:euros?|EUR|USD|dollars?|dólares?|€|\$))?(?!\w)",
    re.I,
)
HYPOTHETICAL = re.compile(
    r"\b(could|might|may|possibly|perhaps|podría\w*|quizá\w*|posible\w*)\b", re.I
)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def amounts(text, language):
    """Finite locale-explicit decimal syntax; no unit or time inference."""
    result = []
    dates = [m.span() for m in re.finditer(r"\d{4}-\d{2}-\d{2}(?:T[\d:.+Z-]+)?", text)]
    for match in NUMBER.finditer(text):
        if any(start <= match.start() < end for start, end in dates):
            continue
        raw = match["number"]
        if sum(character.isdigit() for character in raw) > 256:
            raise ValueError("Exact numeric digit budget exceeded")
        decimal, group = (",", ".") if language == "es" else (".", ",")
        integer, *fraction = raw.split(decimal)
        if (
            len(fraction) > 1
            or (
                group in integer
                and not re.fullmatch(rf"[+-]?\d{{1,3}}(?:{re.escape(group)}\d{{3}})+", integer)
            )
            or (fraction and group in fraction[0])
        ):
            raise ValueError("Ambiguous numeric syntax; provide a locale-correct source")
        value = Decimal(integer.replace(group, "") + ("." + fraction[0] if fraction else ""))
        scale = (match["scale"] or "").strip().lower()
        value *= {"": 1, "k": 1000, "m": 1000000}[scale]
        unit = (match["unit"] or "").strip().lower()
        unit = "EUR" if unit in ("euro", "euros", "eur", "€") else "USD" if unit else None
        result.append(
            Amount(text=match[0], start=match.start(), end=match.end(), value=value, unit=unit)
        )
    if len(result) > 64:
        raise ValueError("Source amount candidate cap exceeded")
    return tuple(result)


def explicit_dates(text):
    """Only complete ISO timestamps with an explicit zone are deterministic candidates."""
    from pydantic import TypeAdapter

    from paco.models import Timestamp

    adapter = TypeAdapter(Timestamp)
    matches = re.finditer(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", text
    )
    return tuple(adapter.validate_python(match[0]) for match in matches)


def grounding(source, extraction, candidates):
    issues = []
    for entity in extraction.entities:
        if not entity or entity not in source.text:
            raise ValueError("Entity is not an exact source span")
    for i, atom in enumerate(extraction.atoms):
        if re.search(
            r"\b(must not exceed|no debe superar|at most|como máximo)\b|<=", atom.quote, re.I
        ):
            issues.append(f"atom:{i}:unsupported_constraint")
        if re.search(r"\b(replaces|revised|corregid\w*|sustituy\w*)\b", atom.quote, re.I):
            issues.append(f"atom:{i}:unsupported_revision")
        if atom.quote not in source.text or atom.subject not in atom.quote:
            raise ValueError("Atomic quote/subject must match immutable source text")
        if atom.subject not in extraction.entities:
            raise ValueError("Atomic subject must be a declared entity candidate")
        if atom.object is not None and atom.object not in atom.quote:
            raise ValueError("Atomic object lacks source grounding")
        if atom.amount is not None:
            if atom.object is not None or atom.amount >= len(candidates):
                raise ValueError("Invalid atomic amount reference")
            candidate = candidates[atom.amount]
            positions = [m.start() for m in re.finditer(re.escape(atom.quote), source.text)]
            if not any(
                p <= candidate.start and candidate.end <= p + len(atom.quote) for p in positions
            ):
                raise ValueError("Amount is outside the quoted evidence span")
            if candidate.unit is None:
                issues.append(f"atom:{i}:unknown_unit")
        if HYPOTHETICAL.search(atom.quote) and atom.modality == "asserted":
            raise ValueError("Hypothetical source cannot become an asserted proposal")
        if atom.modality == "unknown":
            issues.append(f"atom:{i}:unknown_modality")
        if atom.amount is None and atom.object is None:
            issues.append(f"atom:{i}:unsupported_non_relational_statement")
    return tuple(issues)


class SemanticCompiler:
    """Compilation is read-only. Only explicit reviewed commit reaches learn validators."""

    def __init__(
        self,
        client,
        provider: GenerativeProvider | None,
        *,
        cache=None,
        provider_identity=None,
        decision: DecisionProvider | None = None,
    ):
        self.client, self.provider, self.decision = client, provider, decision
        self.identity = provider.identity if provider else provider_identity
        if not self.identity:
            raise ValueError("A provider identity is required, including for offline cache reuse")
        self.cache = Path(cache) if cache else None

    def checkpoint(self):
        history = self.client.history(max_events=100000)
        return history[-1].id if history else None

    def compile(self, source, *, context=None):
        source = Source.model_validate(source)
        if source.namespace != self.client.namespace or source.writer != self.client.writer:
            raise ValueError("Source attribution must match the bound client")
        if source.observed_at > source.recorded_at:
            raise ValueError("Observation cannot follow recording time")
        context = context or {}
        if len(json.dumps(context)) > 12000:
            raise ValueError("Semantic context exceeds character budget")
        candidates = amounts(source.text, source.language)
        checkpoint = self.checkpoint()
        key = digest(
            dict(
                source=source.model_dump(mode="json"),
                version=VERSION,
                provider=self.identity,
                prompt=INSTRUCTION,
                schema=Extraction.model_json_schema(),
                checkpoint=checkpoint,
                context=context,
            )
        )
        cache_file = self.cache / (key + ".json") if self.cache else None
        metrics = {}
        if cache_file and cache_file.exists():
            if cache_file.stat().st_size > 100000:
                raise ValueError("Cached proposal byte cap exceeded")
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if cached["key"] != key or cached["digest"] != digest(cached["extraction"]):
                raise ValueError("Cached proposal integrity mismatch")
            extraction = Extraction.model_validate(cached["extraction"])
            route, metrics = "exact-cache", {"avoided_calls": 1}
        elif self.provider:
            schema = Extraction.model_json_schema()
            # Finite extraction modes: monetary messages or non-numeric relationships.
            # Mixed numeric/relationship messages require separate reviewed source spans.
            atom_schema = schema["$defs"]["Atom"]["properties"]
            atom_schema["amount"] = {"enum": [None, *range(len(candidates))]}
            if candidates:
                atom_schema["object"] = {"type": "null"}
            result = self.provider.generate(
                INSTRUCTION,
                dict(
                    source=source.text,
                    language=source.language,
                    amounts=[c.model_dump(mode="json") for c in candidates],
                    context=context,
                ),
                schema,
            )
            extraction = Extraction.model_validate(result.output)
            route = "generative"
            metrics = dict(
                input_tokens=result.input_tokens,
                generated_tokens=result.generated_tokens,
                seconds=result.seconds,
                inference_calls=1,
            )
        else:
            extraction = Extraction(
                entities=[], atoms=[], unresolved=["Local provider disabled; no exact cache hit"]
            )
            route = "abstain"
        issues = grounding(source, extraction, candidates)
        decisions = []
        if self.decision and route != "abstain":
            for atom in extraction.atoms:
                value = (
                    candidates[atom.amount].text if atom.amount is not None else atom.object or ""
                )
                hypothesis = f"{atom.subject} {atom.predicate} {value}"
                decision = self.decision.decide(atom.quote, hypothesis)
                decisions.append(
                    dict(
                        hypothesis=hypothesis,
                        provider=self.decision.identity,
                        **decision.model_dump(),
                    )
                )
        if cache_file and route == "generative":
            self.cache.mkdir(parents=True, exist_ok=True)
            if len(list(self.cache.glob("*.json"))) >= 256:
                raise ValueError(
                    "Compilation cache cap reached; explicitly rotate the cache directory"
                )
            data = extraction.model_dump(mode="json")
            cache_file.write_text(
                json.dumps(dict(key=key, digest=digest(data), extraction=data), ensure_ascii=False),
                encoding="utf-8",
            )
        return Proposal(
            source=source,
            key=key,
            checkpoint=checkpoint,
            extraction=extraction,
            amounts=candidates,
            issues=issues,
            route=route,
            provider=self.identity,
            decisions=tuple(decisions),
            **metrics,
        )

    def events(self, proposal, approval):
        proposal, approval = Proposal.model_validate(proposal), Approval.model_validate(approval)
        source = proposal.source
        if source.namespace != self.client.namespace or source.writer != self.client.writer:
            raise ValueError("Proposal attribution differs from bound client")
        if approval.proposal_key != proposal.key:
            raise ValueError("Approval does not refer to this proposal")
        if approval.proposal_digest != proposal.review_digest:
            raise ValueError("Reviewed proposal content changed; approve the new digest")
        candidates = amounts(source.text, source.language)
        if candidates != proposal.amounts:
            raise ValueError("Proposal amounts differ from immutable source")
        issues = grounding(source, proposal.extraction, candidates)
        selected = [b.atom for b in approval.bindings]
        rejected = list(approval.rejected_atoms)
        if sorted(selected + rejected) != list(range(len(proposal.extraction.atoms))):
            raise ValueError("Review must accept or reject every atom exactly once")
        prefix = (
            "sem:"
            + digest(
                dict(
                    namespace=source.namespace,
                    source=source.id,
                    writer=source.writer.model_dump(mode="json"),
                )
            )[:24]
        )
        evidence = prefix + ":evidence"
        records = [
            dict(
                kind="evidence",
                id=evidence,
                source_id=source.id,
                source_text=source.text,
                observed_at=source.observed_at,
            )
        ]
        existing_facts = {
            e.payload.id: e.payload.model_dump()
            for e in self.client.history(max_events=100000)
            if e.payload.kind == "fact"
        }
        for binding in approval.bindings:
            atom = proposal.extraction.atoms[binding.atom]
            if any(issue.startswith(f"atom:{binding.atom}:unsupported_") for issue in issues):
                raise ValueError(
                    "Unsupported atomic semantics must be rejected, never committed as an amount"
                )
            if atom.modality == "unknown" or (atom.amount is None and atom.object is None):
                raise ValueError("Unsupported or unknown atomic assertion must be rejected")
            for instant in (binding.valid_from, binding.valid_to):
                if (
                    instant
                    and instant not in explicit_dates(source.text)
                    and not binding.correction_note
                ):
                    raise ValueError(
                        "Reviewer-supplied validity requires an explicit correction note"
                    )
            suffix = f":{binding.atom}"
            start = source.text.index(atom.subject)
            records.append(
                dict(
                    kind="mention",
                    id=prefix + suffix + ":mention",
                    evidence_id=evidence,
                    text=atom.subject,
                    span=(start, start + len(atom.subject)),
                )
            )
            record = dict(
                id=prefix + suffix + ":claim",
                subject_ref=dict(kind="entity", id=binding.subject_id),
                predicate_ref=binding.predicate_id,
                modality=atom.modality,
                evidence_refs=[evidence],
                valid_from=binding.valid_from,
                valid_to=binding.valid_to,
            )
            if atom.amount is not None:
                candidate = candidates[atom.amount]
                if candidate.unit is None:
                    raise ValueError("Unknown monetary unit cannot be committed by this compiler")
                if not binding.fact_id or not binding.contract_id:
                    raise ValueError("Monetary atoms require reviewed fact and contract identity")
                prior = existing_facts.get(binding.fact_id)
                if prior and any(
                    prior[key] != getattr(binding, key)
                    for key in ("contract_id", "grain_key", "scope")
                ):
                    raise ValueError(
                        "Reviewed binding differs from immutable fact contract/grain/scope"
                    )
                if binding.fact_id not in existing_facts:
                    records.append(
                        dict(
                            kind="fact",
                            id=binding.fact_id,
                            contract_id=binding.contract_id,
                            grain_key=binding.grain_key,
                            scope=binding.scope,
                        )
                    )
                    existing_facts[binding.fact_id] = records[-1]
                record.update(
                    kind="claim",
                    fact_id=binding.fact_id,
                    value=str(candidate.value),
                    unit=candidate.unit,
                    qualifiers=dict(
                        compiler=VERSION,
                        proposal_key=proposal.key,
                        reviewer=approval.reviewer,
                        review_note=approval.note,
                        correction_note=binding.correction_note,
                    ),
                )
            else:
                if not binding.object_id:
                    raise ValueError("Relationship requires explicit object identity binding")
                record.update(kind="relation", object_ref=dict(kind="entity", id=binding.object_id))
            records.append(record)
        return [
            Event.model_validate(
                dict(
                    id=r["id"] + ":event",
                    namespace=source.namespace,
                    transaction_id=prefix,
                    writer=source.writer,
                    recorded_at=source.recorded_at,
                    payload=r,
                )
            )
            for r in records
        ]

    def validate(self, proposal, approval):
        proposal = Proposal.model_validate(proposal)
        events = self.events(proposal, approval)
        count = self.client.service.call(
            "review_events",
            namespace=self.client.namespace,
            records=events,
            expected_checkpoint=proposal.checkpoint,
            commit=False,
        )
        return dict(
            status="valid",
            proposed_events=count,
            checkpoint=proposal.checkpoint,
            events=[event.model_dump(mode="json") for event in events],
        )

    def commit(self, proposal, approval):
        proposal = Proposal.model_validate(proposal)
        events = self.events(proposal, approval)
        return self.client.service.call(
            "review_events",
            namespace=self.client.namespace,
            records=events,
            expected_checkpoint=proposal.checkpoint,
            commit=True,
        )
