"""Deterministic adapters around existing snapshots, identities and compute."""

from fractions import Fraction

from paco.agent_models import (
    RecalledRecord,
    RecallQuery,
    RecallResult,
    ResolveQuery,
    ResolveResult,
    VerifyQuery,
    VerifyResult,
)
from paco.compute import resolve_measure
from paco.governance import resolve_semantics
from paco.identity import resolve_identities
from paco.matching import Profile, match_candidates


def selected(db, query):
    if query.namespace != db.namespace:
        raise ValueError("Query differs from bound namespace")
    return db._snapshot(
        valid_at=query.valid_at,
        as_of=query.as_of,
        through_event_id=query.through_event_id,
        max_events=query.max_events,
    )


def recall(db, request):
    q = RecallQuery.model_validate(request)
    snapshot, state = selected(db, q)
    base = dict(
        namespace=q.namespace,
        checkpoint=snapshot.event_ids[-1] if snapshot.event_ids else None,
        valid_at=q.valid_at,
    )
    measures = None
    if q.measure:
        semantics = resolve_semantics(state.records)
        measure, alternatives = resolve_measure(snapshot, q.measure, semantics)
        if measure is None:
            return RecallResult(**base, status="unresolved", alternatives=alternatives)
        measures = {
            v.concept_id
            for v in snapshot.concept_versions.values()
            if semantics.class_of[v.id] == semantics.class_of[measure.id]
        }
    active = {c for f in snapshot.facts.values() for c in f.active_claim_ids}
    active.update(
        c.id for c in snapshot.claims.values() if c.fact_id is None and c.valid_at(q.valid_at)
    )
    active_relations = set(snapshot.active_relation_ids)
    matches = []
    for kind in sorted(set(q.kinds)):
        for rid, record in sorted(state.records[kind].items()):
            if q.ids and rid not in q.ids:
                continue
            if q.subject and getattr(record, "subject_ref", None) != q.subject:
                continue
            if q.predicate and getattr(record, "predicate_ref", None) != q.predicate:
                continue
            if q.active_only:
                if kind == "claim" and rid not in active:
                    continue
                if kind == "relation" and rid not in active_relations:
                    continue
                if kind == "fact" and not snapshot.facts[rid].active_claim_ids:
                    continue
            if measures is not None:
                measure_id = (
                    snapshot.contracts[record.contract_id].measure_id
                    if kind == "fact"
                    else record.predicate_ref
                )
                if measure_id not in measures:
                    continue
            matches.append((kind, rid, record))
    page = matches[q.offset : q.offset + q.limit]
    selected_ids = {(kind, rid) for kind, rid, _ in page}
    event_ids = {
        (e.payload.kind, e.payload.id): e.id
        for e in state.events.values()
        if (e.payload.kind, e.payload.id) in selected_ids
    }
    items = []
    for kind, rid, record in page:
        fact = snapshot.facts.get(rid) if kind == "fact" else None
        items.append(
            RecalledRecord(
                kind=kind,
                record_id=rid,
                event_id=event_ids[kind, rid],
                payload=record.model_dump(mode="json"),
                evidence_ids=fact.evidence_ids
                if fact
                else tuple(getattr(record, "evidence_refs", ())),
                unresolved=fact.unresolved if fact else (),
            )
        )
    return RecallResult(
        **base,
        items=tuple(items),
        next_offset=q.offset + q.limit if q.offset + q.limit < len(matches) else None,
    )


def resolve(db, request):
    q = ResolveQuery.model_validate(request)
    snapshot, state = selected(db, q)
    base = dict(
        namespace=q.namespace, checkpoint=snapshot.event_ids[-1] if snapshot.event_ids else None
    )
    if q.target == "measure":
        semantics = resolve_semantics(state.records)
        measure, alternatives = resolve_measure(snapshot, q.reference, semantics)
        if measure is None:
            return ResolveResult(**base, status="unresolved", alternatives=alternatives)
        members = tuple(
            sorted(
                v
                for v in semantics.class_of
                if semantics.class_of[v] == semantics.class_of[measure.id]
            )
        )
        decisions = [
            d
            for d in snapshot.semantic_decisions.values()
            if d.confirmed
            and d.relation == "equivalent_to"
            and d.left in members
            and d.right in members
            and not any(
                r.target_kind == "semantic" and r.target_id == d.id
                for r in snapshot.retractions.values()
            )
        ]
        return ResolveResult(
            **base,
            status="resolved",
            members=members,
            decision_ids=tuple(sorted(d.id for d in decisions)),
            evidence_ids=tuple(sorted({e for d in decisions for e in d.evidence_refs})),
        )
    if len(snapshot.entities) > q.max_entities:
        raise ValueError("Resolve entity cap exceeded")
    identity = resolve_identities(state.records)
    choices = sorted(
        e.id
        for e in snapshot.entities.values()
        if (e.id == q.reference.id if q.reference.id else e.label == q.reference.label)
    )
    classes = {identity.class_of[e] for e in choices}
    if len(classes) != 1:
        return ResolveResult(**base, status="unresolved", alternatives=tuple(choices))
    detail = identity.trace(choices[0])
    suggestions, truncated = (), False
    if q.include_candidates:
        ids = {}
        for i in identity.identifiers.values():
            ids.setdefault(i.entity_id, []).append((i.namespace, i.value))
        candidates = match_candidates(
            [
                Profile(e.id, e.label, identifiers=ids.get(e.id, ()))
                for e in snapshot.entities.values()
            ],
            state=identity,
        )
        relevant = [
            c
            for c in candidates.candidates
            if c.left in detail["members"] or c.right in detail["members"]
        ]
        suggestions = tuple(
            dict(
                left=c.left,
                right=c.right,
                score=c.score,
                signals={k: str(v) for k, v in c.signals.items()},
                blocked_reason=c.blocked_reason,
            )
            for c in relevant[:100]
        )
        truncated = candidates.truncated or len(relevant) > 100
    return ResolveResult(
        **base,
        status="resolved",
        members=detail["members"],
        decision_ids=detail["decision_ids"],
        evidence_ids=detail["evidence_ids"],
        candidates=suggestions,
        candidates_truncated=truncated,
    )


def verify(db, request):
    q = VerifyQuery.model_validate(request)
    if q.query.namespace != db.namespace:
        raise ValueError("Query differs from bound namespace")
    if q.comparator not in ("le", "lt", "ge", "gt", "eq"):
        return VerifyResult(
            status="unsupported", reason="Supported comparators: le, lt, ge, gt, eq"
        )
    result = db.compute(q.query)
    if (
        result.status != "ok"
        or not result.context.get("selected_fact_count")
        or result.total is None
    ):
        return VerifyResult(
            status="indeterminate", reason="No resolved nonempty modeled result", result=result
        )
    if result.unit != q.unit:
        return VerifyResult(
            status="unsupported", reason="Constraint unit differs from computed unit", result=result
        )
    lo, hi = result.total.lower, result.total.upper
    if lo is None or hi is None:
        return VerifyResult(status="indeterminate", reason="Unknown modeled bounds", result=result)
    lo, hi, t = Fraction(lo), Fraction(hi), Fraction(q.threshold)
    satisfied, violated = {
        "le": (hi <= t, lo > t),
        "lt": (hi < t, lo >= t),
        "ge": (lo >= t, hi < t),
        "gt": (lo > t, hi <= t),
        "eq": (lo == hi == t, hi < t or lo > t),
    }[q.comparator]
    status = "satisfied" if satisfied else "violated" if violated else "indeterminate"
    return VerifyResult(
        status=status, reason="Exact comparison over modeled interval", result=result
    )
