"""Pure reference replay; no SQL, aggregation, identity merge or model provider."""

from datetime import datetime

from pydantic import TypeAdapter

from paco.models import Event, FactState, Snapshot, Timestamp

KINDS = (
    "evidence",
    "mention",
    "entity",
    "concept",
    "contract",
    "fact",
    "claim",
    "relation",
    "revision",
    "support",
    "identity",
    "identifier",
    "retraction",
    "concept_version",
    "semantic",
    "definition",
    "definition_decision",
    "economic_overlap",
)
TIME = TypeAdapter(Timestamp)


def replay(events: tuple[Event, ...], *, valid_at: datetime, as_of: datetime | None = None):
    """Rebuild a knowledge-time prefix and explicit valid-time selection.

    Missing valid_from means unknown, never all-time. Revisions only suppress the
    old claim during the replacement's validity. All known records remain visible.
    """
    valid_at = TIME.validate_python(valid_at)
    if as_of is not None:
        as_of = TIME.validate_python(as_of)
    visible = tuple(e for e in events if as_of is None or e.recorded_at <= as_of)
    namespaces = {e.namespace for e in visible}
    if len(namespaces) > 1:
        raise ValueError("Snapshot replay cannot mix knowledge namespaces")
    records = {kind: {} for kind in KINDS}
    for event in visible:
        record = event.payload
        records[record.kind][record.id] = record
    claims = records["claim"]
    revisions = records["revision"]
    superseded = {
        old
        for revision in revisions.values()
        if claims[revision.replacement_id].valid_at(valid_at)
        for old in revision.supersedes
    }
    # Index once: replay must not scan all claims/supports/revisions for every fact.
    candidates_by_fact, supports_by_claim, revisions_by_fact = {}, {}, {}
    for claim in claims.values():
        candidates_by_fact.setdefault(claim.fact_id, []).append(claim)
    for support in records["support"].values():
        supports_by_claim.setdefault(support.claim_id, []).append(support.evidence_id)
    for revision in revisions.values():
        revisions_by_fact.setdefault(revision.fact_id, []).append(revision.id)
    states = {}
    for fact_id, fact in records["fact"].items():
        candidates = candidates_by_fact.get(fact_id, ())
        active = sorted(
            claim.id
            for claim in candidates
            if claim.valid_at(valid_at) and claim.id not in superseded
        )
        issues = [f"unknown_validity:{c.id}" for c in candidates if c.valid_from is None]
        if len(active) > 1:
            issues.append("conflicting_claims")
        if not active:
            issues.append("no_active_claim")
        contract = records["contract"][fact.contract_id]
        if contract.status != "confirmed":
            issues.append("unconfirmed_contract")
        if contract.unit is None:
            issues.append("unknown_contract_unit")
        if any(value is None for value in fact.grain_key.values()):
            issues.append("unknown_grain")
        if fact.scope is None:
            issues.append("unknown_scope")
        for claim_id in active:
            claim = claims[claim_id]
            if claim.value is None:
                issues.append(f"unknown_numeric_value:{claim_id}")
            if claim.unit is None:
                issues.append(f"unknown_unit:{claim_id}")
        evidence = {e for claim_id in active for e in claims[claim_id].evidence_refs}
        evidence.update(
            evidence_id
            for claim_id in active
            for evidence_id in supports_by_claim.get(claim_id, ())
        )
        states[fact_id] = FactState(
            fact=fact,
            active_claim_ids=tuple(active),
            revision_ids=tuple(sorted(revisions_by_fact.get(fact_id, ()))),
            evidence_ids=tuple(sorted(evidence)),
            unresolved=tuple(sorted(issues)),
        )
    relations = records["relation"]
    unresolved = [
        f"unknown_validity:{c.id}"
        for c in (*claims.values(), *relations.values())
        if c.valid_from is None
    ]
    return Snapshot(
        as_of=as_of if as_of is not None else (visible[-1].recorded_at if visible else None),
        valid_at=valid_at,
        event_ids=tuple(e.id for e in visible),
        evidence=records["evidence"],
        mentions=records["mention"],
        entities=records["entity"],
        concepts=records["concept"],
        contracts=records["contract"],
        claims=claims,
        relations=relations,
        revisions=revisions,
        supports=records["support"],
        facts=states,
        active_relation_ids=tuple(sorted(r.id for r in relations.values() if r.valid_at(valid_at))),
        unresolved=tuple(sorted(unresolved)),
        identity_assertions=records["identity"],
        identifiers=records["identifier"],
        retractions=records["retraction"],
        namespace=next(iter(namespaces), "default"),
        concept_versions=records["concept_version"],
        semantic_decisions=records["semantic"],
        definitions=records["definition"],
        definition_decisions=records["definition_decision"],
        economic_overlaps=records["economic_overlap"],
    )
