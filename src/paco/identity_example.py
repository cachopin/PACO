"""Synthetic ACME review, quotient projection and reversible identity decisions."""

from datetime import datetime
from importlib.resources import files

from paco.algebra_example import example_events
from paco.ledger import LedgerError, Paco
from paco.tensors import Axis, Tensor


def candidates_json(batch):
    return {
        "candidates": [
            {
                "left": c.left,
                "right": c.right,
                "score": c.score,
                "signals": {key: float(value) for key, value in c.signals.items()},
                "blocked_reason": c.blocked_reason,
            }
            for c in batch.candidates
        ],
        "score_semantics": "compatibility, not probability",
        "generated_pairs": len(batch.pairs),
        "feature_shape": batch.feature_values.shape,
        "observed_features": batch.observed_mask.nnz,
        "truncated": batch.truncated,
        "skipped_blocks": batch.skipped_blocks,
        "assumptions": batch.assumptions,
    }


def state_json(state):
    return {
        "classes": dict(state.classes),
        "class_of": dict(state.class_of),
        "retracted": state.retracted,
        "active_decision_ids": tuple(sorted(state.assertions)),
        "assumptions": state.assumptions,
    }


def run_identity_example():
    with Paco() as db:
        db.ingest_json(list(example_events()))
        db.ingest_json(files("paco").joinpath("fixtures/identity.json").read_bytes())
        before = db.snapshot(valid_at=datetime.fromisoformat("2026-01-05T00:00:00+00:00"))
        initial = db.identities()
        candidates = db.candidates(
            contexts={
                "entity:acme": ("sustainability", "Spain"),
                "entity:acme-sl": ("sustainability", "Spain"),
                "entity:acronym": ("sustainability", "Spain"),
                "entity:tech": ("semiconductors", "USA"),
            },
            top_k=10,
        )
        metadata = {"recorded_at": "2026-01-04T00:00:00Z", "evidence_refs": ["evidence:identity"]}
        db.alias(
            "entity:acme",
            "entity:acme-sl",
            scope="synthetic:customer-2026",
            assertion_id="decision:alias",
            **metadata,
        )
        alias_unchanged = db.identities().class_of == initial.class_of
        db.equate("entity:acme", "entity:acme-sl", assertion_id="decision:same", **metadata)
        confirmed = db.identities()
        entity_ids = tuple(sorted(confirmed.class_of))
        indices = {key: i for i, key in enumerate(entity_ids)}
        fact_ids = tuple(sorted(before.facts))
        membership = Tensor(
            (Axis("fact", fact_ids), Axis("entity", entity_ids)),
            {
                (0, indices["entity:acme"]): 1,
                (0, indices["entity:acme-sl"]): 1,
                (1, indices["entity:acme"]): 1,
            },
        )
        projected = confirmed.project_membership(membership)
        blocked = False
        try:
            db.equate("entity:acme-sl", "entity:tech", assertion_id="decision:invalid", **metadata)
        except LedgerError:
            blocked = True
        db.retract(
            "decision:same",
            retraction_id="decision:undo",
            recorded_at="2026-01-05T00:00:00Z",
            evidence_refs=["evidence:identity"],
        )
        after = db.snapshot(valid_at=before.valid_at)
        return {
            "candidates": candidates_json(candidates),
            "alias_kept_partition": alias_unchanged,
            "confirmed": state_json(confirmed),
            "trace": confirmed.trace("entity:acme-sl"),
            "verified_conflict_rejected": blocked,
            "retracted_partition_restored": db.identities().class_of == initial.class_of,
            "original_fact_count": len(before.facts),
            "projected_fact_rows": len(projected.axes[0].labels),
            "projected_memberships": len(projected.entries),
            "fact_claim_evidence_unchanged": (
                before.facts == after.facts
                and before.claims == after.claims
                and before.evidence == after.evidence
            ),
        }
