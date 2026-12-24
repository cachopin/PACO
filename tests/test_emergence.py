"""Discovery proposes observed structure without rewriting or confirming business facts."""

from datetime import datetime
from importlib.resources import files

import pytest

from paco.algebra_example import example_events
from paco.emergence_example import run_emergence_example
from paco.ledger import Paco

VALID = datetime.fromisoformat("2026-01-05T00:00:00+00:00")


def test_late_dimension_preserves_source_data_and_historical_context(tmp_path):
    path = tmp_path / "ledger.duckdb"
    with Paco(path) as db:
        db.ingest_json(list(example_events()))
        before = db.emerge(valid_at=VALID)
        snapshot_before = db.snapshot(valid_at=VALID)
        checkpoint = db.history()[-1].id
        original_count = len(db.history())
        assert before.complete
        assert all(d.status == "candidate" for d in before.dimensions)
        assert "predicate:industry" not in {d.predicate_id for d in before.dimensions}
        assert len(db.history()) == original_count  # Discovery is read-only.
        db.ingest_json(files("paco").joinpath("fixtures/late_dimension.json").read_bytes())
        after = db.emerge(valid_at=VALID)
        industry = next(d for d in after.dimensions if d.predicate_id == "predicate:industry")
        assert industry.status == industry.source_concept_status == "candidate"
        assert set(industry.memberships) == set(snapshot_before.facts)
        assert industry.evidence_ids == ("evidence:industry",)
        assert industry.unknown_fact_ids == ()
        assert "relation:predicate:industry" in after.context.attributes
        assert db.emerge(valid_at=VALID, through_event_id=checkpoint).context == before.context
        assert db.snapshot(valid_at=VALID).facts == snapshot_before.facts
        assert db.snapshot(valid_at=VALID).claims == snapshot_before.claims
    with Paco(path, read_only=True) as db:
        assert db.emerge(valid_at=VALID).context == after.context
        assert db.lattice(valid_at=VALID).complete


def test_discovery_carries_evidence_status_unknowns_and_caps():
    with Paco() as db:
        db.ingest_json(list(example_events()))
        result = db.emerge(valid_at=VALID)
        assert result.complete and result.shapes
        assert all(s.status == "candidate" and s.support_fact_ids for s in result.shapes)
        assert all(evidence for evidence in result.observation_evidence.values())
        assert result.candidate_container().shapes
        tiny = db.emerge(valid_at=VALID, max_concepts=1)
        assert not tiny.complete
        assert "fca:concept_cap" in tiny.unresolved
        with pytest.raises(ValueError, match="Incomplete"):
            tiny.candidate_container()
        capped = db.emerge(valid_at=VALID, max_shape_positions=0)
        assert not capped.complete and "shape_position_cap" in capped.unresolved
        expired = db.emerge(valid_at="2027-01-01T00:00:00Z")
        assert any("no_active_claim" in issue for issue in expired.unresolved)
        assert "field:amount" not in expired.context.attributes


def test_example_actual_composition_and_no_silent_confirmation():
    result = run_emergence_example()
    assert result["polynomial_composition"]["total_shapes"] == 4
    assert result["polynomial_composition"]["arities"] == [2, 3, 3, 4]
    assert result["late_events_inserted"] == 4
    for key in (
        "original_events_unchanged",
        "facts_unchanged",
        "claims_unchanged",
        "original_evidence_unchanged",
        "historical_context_restored",
    ):
        assert result[key]
    assert result["new_dimension_status"] == "candidate"


def test_empty_ledger_discovery_has_one_empty_concept_and_no_proposals():
    with Paco() as db:
        result = db.emerge(valid_at=VALID)
        assert result.complete
        assert len(result.lattice.concepts) == 1
        assert result.shapes == result.dimensions == ()


def test_missing_late_dimension_remains_unknown_for_an_unrelated_fact():

    with Paco() as db:
        db.ingest_json(list(example_events()))
        payloads = [
            {
                "kind": "evidence",
                "id": "e:other",
                "source_id": "synthetic:other",
                "source_text": "Synthetic Other company budget EUR 20.",
                "observed_at": "2026-01-03T00:00:00Z",
            },
            {"kind": "entity", "id": "entity:other", "label": "Other"},
            {
                "kind": "fact",
                "id": "fact:other",
                "contract_id": "contract:budget",
                "grain_key": {"organization": "entity:other", "project": "other", "period": "2026"},
                "scope": "Separate synthetic project",
            },
            {
                "kind": "claim",
                "id": "claim:other",
                "subject_ref": {"kind": "entity", "id": "entity:other"},
                "predicate_ref": "measure:budget",
                "fact_id": "fact:other",
                "value": "20",
                "unit": "EUR",
                "modality": "asserted",
                "evidence_refs": ["e:other"],
                "valid_from": "2026-01-01T00:00:00Z",
            },
        ]
        db.ingest_json(
            [
                {
                    "id": "event:" + p["id"],
                    "recorded_at": "2026-01-03T00:00:00Z",
                    "transaction_id": "other-project",
                    "payload": p,
                }
                for p in payloads
            ]
        )
        db.ingest_json(files("paco").joinpath("fixtures/late_dimension.json").read_bytes())
        result = db.emerge(valid_at=VALID)
        industry = next(d for d in result.dimensions if d.predicate_id == "predicate:industry")
        assert industry.unknown_fact_ids == ("fact:other",)
        assert ("fact:other", "relation:predicate:industry") not in result.context.incidence
        assert db.snapshot(valid_at=VALID).claims["claim:other"].value == 20


@pytest.mark.parametrize("modality", ["asserted", "hypothetical"])
def test_discovery_does_not_promote_concept_status_or_hypothetical_relations(modality):
    import json

    with Paco() as db:
        db.ingest_json(list(example_events()))
        data = json.loads(files("paco").joinpath("fixtures/late_dimension.json").read_bytes())
        data[2]["payload"]["status"] = "confirmed"
        data[3]["payload"]["modality"] = modality
        db.ingest_json(data)
        result = db.emerge(valid_at=VALID)
        industry = [d for d in result.dimensions if d.predicate_id == "predicate:industry"]
        if modality == "asserted":
            assert industry[0].status == "candidate"
            assert industry[0].source_concept_status == "confirmed"
        else:
            assert not industry
            assert any("nonasserted_relation_not_used" in issue for issue in result.unresolved)
