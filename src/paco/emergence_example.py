"""Finite composition and evidence-linked late dimension without rewriting cells."""

from datetime import datetime
from importlib.resources import files

from paco.algebra_example import example_events
from paco.ledger import Paco
from paco.polynomials import Container, Position, Shape, compose_containers


def discovery_json(discovery):
    return {
        "objects": discovery.context.objects,
        "attributes": discovery.context.attributes,
        "complete": discovery.complete,
        "fca_complete": discovery.lattice.complete,
        "fca_reason": discovery.lattice.reason,
        "closure_calls": discovery.lattice.closure_calls,
        "concepts": [
            {"extent": sorted(c.extent), "intent": sorted(c.intent), "support": c.support}
            for c in discovery.lattice.concepts
        ],
        "shape_candidates": [
            {
                "key": s.shape.key,
                "positions": [p.key for p in s.shape.positions],
                "support_fact_ids": s.support_fact_ids,
                "evidence_ids": s.evidence_ids,
                "status": s.status,
            }
            for s in discovery.shapes
        ],
        "dimension_candidates": [
            {
                "predicate_id": d.predicate_id,
                "label": d.label,
                "status": d.status,
                "source_concept_status": d.source_concept_status,
                "memberships": dict(d.memberships),
                "unknown_fact_ids": d.unknown_fact_ids,
                "relation_ids": d.relation_ids,
                "evidence_ids": d.evidence_ids,
            }
            for d in discovery.dimensions
        ],
        "observation_evidence": [
            {"fact_id": f, "attribute": a, "evidence_ids": e}
            for (f, a), e in sorted(discovery.observation_evidence.items())
        ],
        "unresolved": discovery.unresolved,
        "assumptions": discovery.assumptions,
    }


def run_emergence_example():
    # Substitution chooses a shape independently at every named outer position.
    outer = Container(
        (
            Shape(
                "opportunity",
                (Position("organization", ("organization",)), Position("measure", ("measure",))),
            ),
        )
    )
    inner = Container(
        (
            Shape(
                "organization",
                (Position("name", ("name",), "text"), Position("country", ("country",), "text")),
            ),
            Shape("scalar", (Position("value", (), "decimal"),)),
        )
    )
    composition = compose_containers(outer, inner)
    with Paco() as db:
        db.ingest_json(list(example_events()))
        valid_at = datetime.fromisoformat("2026-01-05T00:00:00+00:00")
        original_events = tuple(e.model_dump_json() for e in db.history())
        before_snapshot = db.snapshot(valid_at=valid_at)
        before = db.emerge(valid_at=valid_at)
        no_write_count = len(db.history())
        inserted = db.ingest_json(
            files("paco").joinpath("fixtures/late_dimension.json").read_bytes()
        )
        after = db.emerge(valid_at=valid_at)
        after_snapshot = db.snapshot(valid_at=valid_at)
        preserved = original_events == tuple(
            e.model_dump_json() for e in db.history()[:no_write_count]
        )
        historical = db.emerge(valid_at=valid_at, as_of="2026-01-03T00:00:00Z")
        return {
            "polynomial_composition": {
                "complete": composition.complete,
                "total_shapes": composition.total_shapes,
                "arities": sorted(len(s.positions) for s in composition.shapes),
                "positions": [[p.key for p in s.positions] for s in composition.shapes],
            },
            "before": discovery_json(before),
            "after": discovery_json(after),
            "late_events_inserted": inserted,
            "original_events_unchanged": preserved,
            "facts_unchanged": before_snapshot.facts == after_snapshot.facts,
            "claims_unchanged": before_snapshot.claims == after_snapshot.claims,
            "original_evidence_unchanged": all(
                after_snapshot.evidence[k] == v for k, v in before_snapshot.evidence.items()
            ),
            "historical_context_restored": historical.context == before.context,
            "new_dimension_status": "candidate",
        }
