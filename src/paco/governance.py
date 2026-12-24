"""Versioned meanings and analytical approvals, separate from mathematical structure."""

from dataclasses import dataclass
from types import MappingProxyType


def signature(version):
    return (
        version.category,
        version.scope,
        version.unit,
        version.grain,
        version.aggregation,
        version.value_kind,
    )


@dataclass(frozen=True)
class Semantics:
    classes: dict
    class_of: dict
    specialization: tuple
    related: tuple
    active_decision_ids: tuple
    evidence_ids: tuple

    def __post_init__(self):
        object.__setattr__(self, "classes", MappingProxyType(dict(self.classes)))
        object.__setattr__(self, "class_of", MappingProxyType(dict(self.class_of)))


def resolve_semantics(records):
    versions = records["concept_version"]
    removed = {r.target_id for r in records["retraction"].values() if r.target_kind == "semantic"}
    active = {k: v for k, v in records["semantic"].items() if k not in removed and v.confirmed}
    parent = {key: key for key in versions}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for decision in active.values():
        if decision.relation == "equivalent_to":
            if decision.compatibility != "compatible" or signature(
                versions[decision.left]
            ) != signature(versions[decision.right]):
                raise ValueError(
                    "Unsupported semantic equivalence: category/unit/grain/aggregation/scope differ"
                )
            a, b = find(decision.left), find(decision.right)
            parent[max(a, b)] = min(a, b)
    class_of = {key: find(key) for key in versions}
    groups = {}
    for key, root in class_of.items():
        groups.setdefault(root, []).append(key)
    edges, related = set(), set()
    for decision in active.values():
        a, b = class_of[decision.left], class_of[decision.right]
        if decision.relation == "incompatible_with" and a == b:
            raise ValueError("Semantic equivalence violates incompatible_with")
        if decision.relation in ("broader_than", "narrower_than"):
            broad, narrow = (a, b) if decision.relation == "broader_than" else (b, a)
            if broad == narrow:
                raise ValueError("Specialization is not quotient equivalence")
            edges.add((broad, narrow))
        elif decision.relation == "related_to":
            related.add(tuple(sorted((a, b))))
    # Sparse Kahn order: reject specialization cycles, never turn them into equality.
    adjacent = {root: set() for root in groups}
    incoming = dict.fromkeys(groups, 0)
    for a, b in edges:
        adjacent[a].add(b)
        incoming[b] += 1
    pending = [key for key, count in incoming.items() if count == 0]
    visited = 0
    while pending:
        current = pending.pop()
        visited += 1
        for child in adjacent[current]:
            incoming[child] -= 1
            if incoming[child] == 0:
                pending.append(child)
    if visited != len(groups):
        raise ValueError("Specialization cycle in confirmed semantic graph")
    return Semantics(
        {k: tuple(sorted(v)) for k, v in groups.items()},
        class_of,
        tuple(sorted(edges)),
        tuple(sorted(related)),
        tuple(sorted(active)),
        tuple(sorted({e for d in active.values() for e in d.evidence_refs})),
    )


@dataclass(frozen=True)
class Definitions:
    definitions: dict
    states: dict
    approved: dict
    decisions: dict

    def __post_init__(self):
        for field in ("definitions", "states", "approved", "decisions"):
            object.__setattr__(self, field, MappingProxyType(dict(getattr(self, field))))


def definition_states(records):
    definitions = records["definition"]
    states = dict.fromkeys(definitions, "candidate")
    for decision in records["definition_decision"].values():
        current = definitions[decision.definition_id]
        old = states[current.id]
        if old in ("rejected", "superseded"):
            raise ValueError("Terminal analytical definition state; append a new version")
        if decision.state == "accepted":
            if old != "candidate":
                raise ValueError("Only candidate definitions can be accepted")
            active = [
                d
                for d in definitions.values()
                if d.family_id == current.family_id and states[d.id] == "accepted"
            ]
            if active:
                previous = active[0]
                if decision.supersedes != previous.id or current.version <= previous.version:
                    raise ValueError(
                        "Acceptance must explicitly supersede the prior active family version"
                    )
                states[previous.id] = "superseded"
            elif decision.supersedes is not None:
                raise ValueError("No active definition matches supersedes")
        elif decision.state == "superseded":
            replacement = definitions[decision.superseded_by]
            if (
                replacement.family_id != current.family_id
                or replacement.version <= current.version
                or states[replacement.id] != "accepted"
            ):
                raise ValueError(
                    "Supersession requires an accepted newer version of the same family"
                )
        states[current.id] = decision.state
    approved = {d.family_id: d.id for d in definitions.values() if states[d.id] == "accepted"}
    return Definitions(definitions, states, approved, records["definition_decision"])


def validate_governance(record, records, known_events):
    def need(kind, key):
        if key not in records[kind]:
            raise ValueError(f"Missing {kind} reference: {key}")
        return records[kind][key]

    if record.kind == "concept_version":
        need("concept", record.concept_id)
        versions = [
            v for v in records["concept_version"].values() if v.concept_id == record.concept_id
        ]
        if any(v.version == record.version for v in versions):
            raise ValueError("Concept version collision")
        if record.version == 1:
            if record.previous_id is not None or versions:
                raise ValueError("First concept version cannot replace a definition")
        else:
            previous = need("concept_version", record.previous_id)
            if (
                previous.concept_id != record.concept_id
                or previous.version + 1 != record.version
                or previous.category != record.category
            ):
                raise ValueError(
                    "Concept versions require a contiguous same-category definition chain"
                )
    elif record.kind == "semantic":
        left = need("concept_version", record.left)
        right = need("concept_version", record.right)
        if record.relation in ("broader_than", "narrower_than") and left.category != right.category:
            raise ValueError("Specialization requires concept versions of the same category")
    elif record.kind == "definition":
        for fact in record.support_fact_ids:
            need("fact", fact)
        if record.source_checkpoint_id not in known_events:
            raise ValueError("Unknown source checkpoint for structural proposal")
        family = [v for v in records["definition"].values() if v.family_id == record.family_id]
        if any(v.version == record.version for v in family):
            raise ValueError("Analytical definition version collision")
        if record.version == 1:
            if record.previous_id is not None or family:
                raise ValueError("First analytical version cannot replace another definition")
        else:
            previous = need("definition", record.previous_id)
            if (
                previous.family_id != record.family_id
                or previous.version + 1 != record.version
                or previous.definition_kind != record.definition_kind
            ):
                raise ValueError("Analytical versions require a contiguous same-kind family chain")
        if record.definition_kind == "dimension":
            version = need("concept_version", record.concept_version_id)
            need("concept", record.predicate_ref)
            if version.category != "dimension" or version.concept_id != record.predicate_ref:
                raise ValueError("Dimension requires its own compatible semantic dimension version")
        # A persisted candidate must be anchored to an actual historical discovery.
        from paco.emergence import discover
        from paco.models import Event
        from paco.snapshot import replay

        prefix = []
        for key, body in known_events.items():
            prefix.append(Event.model_validate_json(body))
            if key == record.source_checkpoint_id:
                break
        historical = replay(tuple(prefix), valid_at=record.valid_at)
        if record.relation_path:
            from paco.paths import observed_path

            coverage, sources = observed_path(historical, record.relation_path)
            if set(record.support_fact_ids) != set(historical.facts):
                raise ValueError("Path proposal must preserve all historical fact coverage")
            if not any(coverage.values()):
                raise ValueError("Path proposal has no observed supported membership")
            if not set(sources) <= set(record.evidence_refs):
                raise ValueError("Path proposal must retain observed relation/identity evidence")
            return
        discovery = discover(historical)
        if not discovery.complete:
            raise ValueError("Cannot promote an incomplete structural discovery")
        if record.definition_kind == "dimension":
            candidate = next(
                (d for d in discovery.dimensions if d.predicate_id == record.predicate_ref), None
            )
            if candidate is None or set(record.support_fact_ids) != set(discovery.context.objects):
                raise ValueError("Dimension proposal must preserve the discovered fact coverage")
            sources = candidate.evidence_ids
        else:
            positions = {(p.key, p.role, p.type_hint) for p in record.shape.positions}
            candidate = next(
                (
                    s
                    for s in discovery.shapes
                    if {(p.key, p.role, p.type_hint) for p in s.shape.positions} == positions
                    and set(s.support_fact_ids) == set(record.support_fact_ids)
                ),
                None,
            )
            if candidate is None:
                raise ValueError("Shape proposal is not supported by its historical discovery")
            sources = candidate.evidence_ids
        if not set(sources) <= set(record.evidence_refs):
            raise ValueError("Persisted proposal must retain discovery evidence links")
    elif record.kind == "definition_decision":
        need("definition", record.definition_id)
        for key in (record.supersedes, record.superseded_by):
            if key is not None:
                need("definition", key)
    proposed = {**records, record.kind: {**records[record.kind], record.id: record}}
    if record.kind in ("semantic", "retraction"):
        resolve_semantics(proposed)
    if record.kind == "definition_decision":
        definition_states(proposed)
