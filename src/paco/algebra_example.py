"""A bounded one-hop JSON-to-sum slice, deliberately narrower than phase 05."""

from datetime import datetime
from importlib.resources import files

from paco.aggregation import Contribution, Membership, aggregate_sparse
from paco.intervals import Interval
from paco.models import Event
from paco.provenance import Provenance
from paco.snapshot import replay


def example_events():
    import json

    return tuple(
        Event.model_validate(x)
        for x in json.loads(
            files("paco").joinpath("fixtures/ledger.json").read_text(encoding="utf-8")
        )
    )


def run_example(*, removed=(), include_hypothetical=True):
    """Rebuild revision selection and membership for every evidence intervention.

    This fixture explicitly interprets cited sources as joint support and Support
    links as alternatives. No identity assertions or implicit dimension paths.
    """
    events = example_events()
    arena = Provenance()
    tokens = {
        e.payload.id: arena.token(e.payload.id) for e in events if e.payload.kind == "evidence"
    }
    if set(removed) - tokens.keys():
        raise ValueError("Unknown evidence removal token")
    assignment = {token: False for token in removed}

    def joint(record):
        return arena.both(*(tokens[x] for x in record.evidence_refs))

    claims = {e.payload.id: e.payload for e in events if e.payload.kind == "claim"}
    supports = {key: [joint(claim)] for key, claim in claims.items()}
    for event in events:
        if event.payload.kind == "support":
            support = event.payload
            supports[support.claim_id].append(tokens[support.evidence_id])
    roots = {key: arena.either(*values) for key, values in supports.items()}
    enabled_claims = {key for key, root in roots.items() if arena.evaluate(root, assignment)}
    retained, revision_roots = [], {}
    for event in events:
        record = event.payload
        if record.kind == "claim" and record.id not in enabled_claims:
            continue
        if record.kind == "relation" and not arena.evaluate(joint(record), assignment):
            continue
        if record.kind == "revision":
            if record.replacement_id not in enabled_claims or not arena.evaluate(
                joint(record), assignment
            ):
                continue
            revision_roots.setdefault(record.replacement_id, []).append(joint(record))
        retained.append(event)
    snapshot = replay(tuple(retained), valid_at=datetime.fromisoformat("2026-01-03T00:00:00+00:00"))
    contributions, memberships, unresolved = [], [], []
    for fact_id, state in snapshot.facts.items():
        if state.unresolved:
            unresolved.extend(f"{fact_id}:{issue}" for issue in state.unresolved)
            continue
        claim = snapshot.claims[state.active_claim_ids[0]]
        contract = snapshot.contracts[state.fact.contract_id]
        if contract.aggregation != "SUM" or claim.subject_ref.kind != "entity":
            raise ValueError("Example supports only one-hop entity SUM plans")
        if not arena.evaluate(joint(contract), assignment):
            unresolved.append(f"{fact_id}:unsupported_contract")
            continue
        if claim.modality == "hypothetical":
            if not include_hypothetical:
                continue
            if claim.value < 0:
                raise ValueError("Optional nonnegative scenario policy requires value >= 0")
            amount = Interval(0, claim.value)
        elif claim.modality in ("asserted", "verified"):
            amount = Interval.point(claim.value)
        else:
            unresolved.append(f"{fact_id}:inferred_claim_not_accepted")
            continue
        decisions = revision_roots.get(claim.id, [])
        root = arena.both(
            roots[claim.id], joint(contract), arena.either(*decisions) if decisions else arena.true
        )
        contributions.append(Contribution(fact_id, contract.unit, amount, root))
        for relation_id in snapshot.active_relation_ids:
            relation = snapshot.relations[relation_id]
            if (
                relation.predicate_ref == "relation:located-in"
                and relation.subject_ref == claim.subject_ref
                and relation.object_ref.kind == "entity"
                and relation.modality in ("asserted", "verified")
            ):
                memberships.append(Membership(fact_id, relation.object_ref.id, joint(relation)))
    if not contributions:
        return {
            "rows": {},
            "total": None,
            "unresolved": sorted(unresolved),
            "removed_evidence": list(removed),
            "coverage": "No supported compatible contributions",
        }
    result = aggregate_sparse(arena, contributions, memberships, assignment=assignment)
    return {
        "unit": result.unit,
        "rows": {bucket: list(value.decimal_bounds()) for bucket, value in result.rows.items()},
        "total": list(result.total.decimal_bounds()),
        "unknown_facts": list(result.unknown_facts),
        "overlapping_facts": list(result.overlapping_facts),
        "backends": list(result.backends),
        "assumptions": [
            *result.assumptions,
            "Example-only explicit one-hop location predicate; no inferred ontology or identity.",
            "Citations are joint support; Support records are alternative support.",
            "Hypothetical nonnegative budgets are optional [0,value] only when explicitly enabled.",
            "Structural evidence interventions rebuild claim/revision selection and membership.",
        ],
        "unresolved": sorted(unresolved),
        "removed_evidence": list(removed),
        "trace": {
            f"{fact}/{bucket}": list(arena.trace(root))
            for (fact, bucket), root in result.support.items()
        },
        "dag_nodes": arena.node_count,
    }
