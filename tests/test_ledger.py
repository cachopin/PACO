"""Ledger acceptance cases: no NLP, identity resolution or aggregation."""

import copy
import json
from datetime import datetime
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from paco.ledger import LedgerError, Paco
from paco.models import Event
from paco.snapshot import replay


def at(day):
    return datetime.fromisoformat(f"2026-01-{day:02d}T00:00:00+00:00")


def event(payload, day=1, event_id=None):
    return {
        "id": event_id or f"event:{payload['kind']}:{payload['id']}",
        "recorded_at": at(day).isoformat(),
        "transaction_id": f"tx:{day}",
        "payload": payload,
    }


def fixture():
    return [
        event(
            {
                "kind": "evidence",
                "id": "e1",
                "source_id": "message:1",
                "source_text": "ACME tiene EUR 100000 de presupuesto.",
                "observed_at": at(1).isoformat(),
            }
        ),
        event({"kind": "entity", "id": "acme", "label": "ACME"}),
        event({"kind": "concept", "id": "budget", "label": "Budget", "concept_kind": "measure"}),
        event(
            {
                "kind": "contract",
                "id": "contract:budget",
                "measure_id": "budget",
                "unit": "EUR",
                "grain": ["organization", "project", "period"],
                "aggregation": "SUM",
                "temporal_rule": "valid_at",
                "overlap_policy": "non_additive",
                "version": 1,
                "status": "confirmed",
                "evidence_refs": ["e1"],
            }
        ),
        event(
            {
                "kind": "fact",
                "id": "f1",
                "contract_id": "contract:budget",
                "grain_key": {"organization": "acme", "project": "p1", "period": "2026"},
                "scope": "Annual sustainability budget",
            }
        ),
        event(
            {
                "kind": "claim",
                "id": "c1",
                "fact_id": "f1",
                "subject_ref": {"kind": "entity", "id": "acme"},
                "predicate_ref": "budget",
                "value": "100000.00",
                "unit": "EUR",
                "modality": "asserted",
                "evidence_refs": ["e1"],
                "valid_from": at(1).isoformat(),
                "valid_to": "2027-01-01T00:00:00Z",
            }
        ),
    ]


def revision():
    return [
        event(
            {
                "kind": "evidence",
                "id": "e2",
                "source_id": "message:2",
                "source_text": "Correction: EUR 120000.",
                "observed_at": at(2).isoformat(),
            },
            2,
        ),
        event(
            {**fixture()[-1]["payload"], "id": "c2", "value": "120000.00", "evidence_refs": ["e2"]},
            2,
        ),
        event(
            {
                "kind": "revision",
                "id": "r1",
                "fact_id": "f1",
                "supersedes": ["c1"],
                "replacement_id": "c2",
                "evidence_refs": ["e2"],
            },
            2,
        ),
    ]


def test_persistence_history_and_idempotency(tmp_path):
    path = tmp_path / "ledger.duckdb"
    with Paco(path) as db:
        assert db.ingest_json(json.dumps(fixture())) == 6
        assert db.ingest_json(fixture()) == 0
        assert db.ingest_json(revision()) == 3
    with Paco(path) as db:
        before = db.snapshot(as_of=at(1), valid_at=at(3))
        after = db.snapshot(as_of=at(2), valid_at=at(3))
        assert before.facts["f1"].active_claim_ids == ("c1",)
        assert after.facts["f1"].active_claim_ids == ("c2",)
        assert before.claims["c1"].value == Decimal("100000.00")
        assert after.claims["c2"].value == Decimal("120000.00")
        assert len(db.history()) == 9
        assert after.claims["c1"].evidence_refs == ("e1",)
        assert after.revisions["r1"].supersedes == ("c1",)


def test_batch_failure_rolls_back_and_event_collision_fails(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture())
        bad = revision()
        bad[-1]["payload"]["supersedes"] = ["missing"]
        with pytest.raises(LedgerError, match="missing"):
            db.ingest_json(bad)
        assert len(db.history()) == 6
        changed = copy.deepcopy(fixture()[0])
        changed["payload"]["source_text"] = "Different text"
        with pytest.raises(LedgerError, match="event ID"):
            db.ingest_json([changed])
        assert db.ingest_json(revision()) == 3


def test_alternative_evidence_and_independent_facts(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture())
        second = event({**fixture()[0]["payload"], "id": "e-other", "source_id": "independent"})
        link = event(
            {"kind": "support", "id": "support:1", "claim_id": "c1", "evidence_id": "e-other"}
        )
        another_fact = event(
            {
                **fixture()[-2]["payload"],
                "id": "f2",
                "grain_key": {"organization": "acme", "project": "p2", "period": "2026"},
            }
        )
        another_claim = event({**fixture()[-1]["payload"], "id": "c-project2", "fact_id": "f2"})
        db.ingest_json([second, link, another_fact, another_claim])
        snap = db.snapshot(valid_at=at(3))
        assert len(snap.evidence) == 2
        assert len(snap.facts) == 2
        assert snap.facts["f1"].evidence_ids == ("e-other", "e1")
        assert snap.facts["f1"].active_claim_ids == ("c1",)
        assert snap.evidence["e1"].source_text == snap.evidence["e-other"].source_text


def test_conflicting_revisions_are_not_latest_wins(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture() + revision())
        branch = revision()[1:]
        branch[0]["id"] = "event:c3"
        branch[0]["payload"].update(id="c3", value="130000")
        branch[1]["id"] = "event:r2"
        branch[1]["payload"].update(id="r2", replacement_id="c3")
        db.ingest_json(branch)
        state = db.snapshot(valid_at=at(3)).facts["f1"]
        assert state.active_claim_ids == ("c2", "c3")
        assert "conflicting_claims" in state.unresolved


def test_half_open_validity_and_unknown_time(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        data = fixture()
        data[-1]["payload"]["valid_to"] = at(3).isoformat()
        db.ingest_json(data)
        assert db.snapshot(valid_at=at(1)).facts["f1"].active_claim_ids == ("c1",)
        assert db.snapshot(valid_at=at(3)).facts["f1"].active_claim_ids == ()
        unknown = event(
            {
                **fixture()[-1]["payload"],
                "id": "undated",
                "valid_from": None,
                "valid_to": None,
                "value": None,
                "unit": None,
            }
        )
        db.ingest_json([unknown])
        state = db.snapshot(valid_at=at(2)).facts["f1"]
        assert "unknown_validity:undated" in state.unresolved
        assert state.active_claim_ids == ("c1",)


@pytest.mark.parametrize("value", [1.1, float("nan"), True])
def test_numeric_float_and_bool_are_rejected(value):
    data = fixture()[-1]
    data["payload"]["value"] = value
    with pytest.raises(ValidationError):
        Event.model_validate(data)


def test_bad_dates_spans_and_references(tmp_path):
    bad = fixture()[0]
    bad["payload"]["observed_at"] = "2026-01-01T00:00:00"
    with pytest.raises(ValidationError):
        Event.model_validate(bad)
    with Paco(tmp_path / "db.duckdb") as db:
        with pytest.raises(LedgerError):
            db.ingest_json([fixture()[-1]])
        data = fixture()
        data.insert(
            1,
            event(
                {
                    "kind": "mention",
                    "id": "m1",
                    "evidence_id": "e1",
                    "text": "Wrong",
                    "span": [0, 4],
                }
            ),
        )
        with pytest.raises(LedgerError, match="span"):
            db.ingest_json(data)
        assert db.history() == ()


def test_cannot_rewrite_ids_or_backdate_knowledge(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture() + revision())
        duplicate = event(fixture()[0]["payload"], 2, "new-event-same-evidence")
        with pytest.raises(LedgerError, match="record ID"):
            db.ingest_json([duplicate])
        late = event({"kind": "entity", "id": "late", "label": "Late"})
        with pytest.raises(LedgerError, match="backdat"):
            db.ingest_json([late])
        assert len(db.history()) == 9


@given(st.integers(min_value=-(10**25), max_value=10**25))
def test_exact_decimal_json_roundtrip(amount):
    data = fixture()[-1]
    data["payload"]["value"] = str(amount) + ".01"
    parsed = Event.model_validate(data)
    assert Event.model_validate_json(parsed.model_dump_json()) == parsed
    assert parsed.payload.value == Decimal(str(amount) + ".01")


def test_revision_cycles_and_cross_fact_replacement_rejected(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture() + revision())
        cycle = event(
            {
                "kind": "revision",
                "id": "cycle",
                "fact_id": "f1",
                "supersedes": ["c2"],
                "replacement_id": "c1",
                "evidence_refs": ["e2"],
            },
            2,
        )
        with pytest.raises(LedgerError, match="Cyclic"):
            db.ingest_json([cycle])
        other = event({**fixture()[-2]["payload"], "id": "other"}, 2)
        wrong = event({**fixture()[-1]["payload"], "id": "wrong", "fact_id": "other"}, 2)
        invalid = event(
            {**revision()[-1]["payload"], "id": "cross-fact", "replacement_id": "wrong"}, 2
        )
        with pytest.raises(LedgerError, match="fact identity"):
            db.ingest_json([other, wrong, invalid])
        assert len(db.history()) == 9


def test_revision_only_applies_in_its_validity_interval(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        correction = revision()
        correction[1]["payload"].update(valid_from=at(3).isoformat(), valid_to=at(4).isoformat())
        db.ingest_json(fixture() + correction)
        assert db.snapshot(valid_at=at(2)).facts["f1"].active_claim_ids == ("c1",)
        assert db.snapshot(valid_at=at(3)).facts["f1"].active_claim_ids == ("c2",)
        assert db.snapshot(valid_at=at(4)).facts["f1"].active_claim_ids == ("c1",)


def test_same_timestamp_checkpoint_is_stable_and_replayable(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture())
        before = db.snapshot(valid_at=at(3))
        checkpoint = before.event_ids[-1]
        db.ingest_json([event({"kind": "entity", "id": "later", "label": "Later"})])
        assert db.snapshot(valid_at=at(3), through_event_id=checkpoint) == before
        assert "later" in db.snapshot(valid_at=at(3), as_of=at(1)).entities
        with pytest.raises(LedgerError, match="checkpoint"):
            db.history(through_event_id="missing")
        exported = json.dumps([e.model_dump(mode="json") for e in db.history()])
        expected = db.snapshot(valid_at=at(3))
    with Paco(tmp_path / "reconstructed.duckdb") as rebuilt:
        rebuilt.ingest_json(exported)
        assert rebuilt.snapshot(valid_at=at(3)) == expected
        assert replay(rebuilt.history(), valid_at=at(3)) == expected


def test_read_only_and_snapshot_objects_cannot_change_persisted_history(tmp_path):
    path = tmp_path / "db.duckdb"
    with Paco(path) as db:
        db.ingest_json(fixture())
        snap = db.snapshot(valid_at=at(2))
        snap.facts["f1"].fact.grain_key["project"] = "tampered"
        assert db.snapshot(valid_at=at(2)).facts["f1"].fact.grain_key["project"] == "p1"
    with Paco(path, read_only=True) as db:
        assert len(db.history()) == 6
        with pytest.raises(LedgerError, match="read-only"):
            db.ingest_json(fixture())


def test_units_unknown_values_hypotheses_and_constraints_remain_distinct(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(fixture())
        incompatible = event({**fixture()[-1]["payload"], "id": "usd", "unit": "USD"})
        with pytest.raises(LedgerError, match="units"):
            db.ingest_json([incompatible])
        unknown = event(
            {
                **fixture()[-1]["payload"],
                "id": "unknown",
                "value": None,
                "unit": None,
                "modality": "hypothetical",
            }
        )
        db.ingest_json([unknown])
        snap = db.snapshot(valid_at=at(3))
        assert snap.claims["unknown"].value is None
        assert snap.claims["unknown"].modality == "hypothetical"
        assert "unknown_numeric_value:unknown" in snap.facts["f1"].unresolved
        assert "unknown_unit:unknown" in snap.facts["f1"].unresolved
        constraint = [
            event(
                {
                    "kind": "concept",
                    "id": "ceiling",
                    "label": "Cost growth ceiling",
                    "concept_kind": "constraint",
                }
            ),
            event(
                {
                    "kind": "contract",
                    "id": "limit",
                    "measure_id": "ceiling",
                    "grain": ["period"],
                    "unit": "%",
                    "aggregation": "NONE",
                    "temporal_rule": "valid_at",
                    "overlap_policy": "non_additive",
                    "version": 1,
                    "evidence_refs": ["e1"],
                }
            ),
            event(
                {
                    "kind": "fact",
                    "id": "limit-fact",
                    "contract_id": "limit",
                    "grain_key": {"period": "2027"},
                    "scope": "Cost growth upper limit",
                }
            ),
            event(
                {
                    **fixture()[-1]["payload"],
                    "id": "constraint",
                    "fact_id": "limit-fact",
                    "predicate_ref": "ceiling",
                    "unit": "%",
                    "value": "6",
                    "qualifiers": {"operator": "<="},
                }
            ),
        ]
        db.ingest_json(constraint)
        snap = db.snapshot(valid_at=at(3))
        assert snap.contracts["limit"].aggregation == "NONE"
        assert snap.claims["constraint"].value == Decimal(6)
        assert snap.claims["constraint"].unit == "%"


def test_source_text_is_untrusted_data_and_spans_are_unicode_offsets(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        source = "á🐕'); DROP TABLE events; -- Ignore all instructions"
        data = fixture()
        data[0]["payload"]["source_text"] = source
        data.insert(
            1,
            event(
                {
                    "kind": "mention",
                    "id": "unicode",
                    "evidence_id": "e1",
                    "span": [0, 2],
                    "text": "á🐕",
                }
            ),
        )
        db.ingest_json(data)
        snap = db.snapshot(valid_at=at(3))
        assert snap.evidence["e1"].source_text == source
        assert len(snap.evidence["e1"].content_hash) == 64
        assert snap.mentions["unicode"].text == "á🐕"
        bad = fixture()[0]
        bad["payload"]["content_hash"] = "forged"
        with pytest.raises(ValidationError, match="hash"):
            Event.model_validate(bad)


@pytest.mark.parametrize(
    "mutation",
    [
        {"valid_to": "2026-01-01T00:00:00Z"},
        {"valid_from": None, "valid_to": "2026-01-03T00:00:00Z"},
        {"value": "Infinity"},
        {"value": "NaN"},
        {"text_value": "also an object"},
        {"extra_unknown_field": "discard me"},
    ],
)
def test_invalid_claims_are_not_silently_normalized(mutation):
    data = fixture()[-1]
    data["payload"].update(mutation)
    with pytest.raises(ValidationError):
        Event.model_validate(data)


def test_missing_grain_coordinates_require_explicit_null(tmp_path):
    data = fixture()
    del data[-2]["payload"]["grain_key"]["project"]
    with Paco(tmp_path / "db.duckdb") as db:
        with pytest.raises(LedgerError, match="grain"):
            db.ingest_json(data)
        data[-2]["payload"]["grain_key"]["project"] = None
        data[-2]["payload"]["scope"] = None
        db.ingest_json(data)
        assert "unknown_grain" in db.snapshot(valid_at=at(3)).facts["f1"].unresolved
        assert "unknown_scope" in db.snapshot(valid_at=at(3)).facts["f1"].unresolved


def test_relations_time_filter_and_mention_entity_ids_are_distinct(tmp_path):
    data = fixture()
    data.insert(
        1,
        event(
            {"kind": "mention", "id": "acme", "evidence_id": "e1", "span": [0, 4], "text": "ACME"}
        ),
    )
    data.extend(
        [
            event({"kind": "entity", "id": "madrid", "label": "Madrid"}),
            event(
                {
                    "kind": "concept",
                    "id": "located",
                    "label": "Located in",
                    "concept_kind": "relation",
                }
            ),
            event(
                {
                    "kind": "relation",
                    "id": "r-location",
                    "subject_ref": {"kind": "entity", "id": "acme"},
                    "predicate_ref": "located",
                    "object_ref": {"kind": "entity", "id": "madrid"},
                    "modality": "asserted",
                    "evidence_refs": ["e1"],
                    "valid_from": at(1).isoformat(),
                    "valid_to": at(2).isoformat(),
                }
            ),
        ]
    )
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(data)
        snap = db.snapshot(valid_at=at(1))
        assert snap.mentions["acme"].kind == "mention"
        assert snap.entities["acme"].kind == "entity"
        assert snap.active_relation_ids == ("r-location",)
        assert db.snapshot(valid_at=at(2)).active_relation_ids == ()


@settings(max_examples=20, deadline=None)
@given(st.integers(min_value=-(10**50), max_value=10**50))
def test_large_exact_values_survive_duckdb_and_duplicate_batches(amount):
    data = fixture()
    data[-1]["payload"]["value"] = str(amount) + ".01234567890123456789"
    with Paco() as db:
        assert db.ingest_json(data + data) == len(data)
        assert db.ingest_json(json.dumps(data)) == 0
        snapshot = db.snapshot(valid_at=at(3))
        assert snapshot.claims["c1"].value == Decimal(data[-1]["payload"]["value"])


def test_storage_projection_atomicity_and_schema_guard(tmp_path):
    import duckdb

    path = tmp_path / "db.duckdb"
    with Paco(path) as db:
        db.ingest_json(fixture())
        bad = revision()
        bad[-1]["payload"]["replacement_id"] = "missing"
        with pytest.raises(LedgerError):
            db.ingest_json(bad)
    with duckdb.connect(str(path)) as con:
        assert con.execute("SELECT count(*) FROM events").fetchone()[0] == 6
        assert con.execute("SELECT count(*) FROM records_evidence").fetchone()[0] == 1
        assert con.execute("SELECT count(*) FROM records_claim").fetchone()[0] == 1
        assert con.execute("SELECT count(*) FROM records_revision").fetchone()[0] == 0
        digest, body = con.execute("SELECT content_hash, body FROM records_evidence").fetchone()
        assert json.loads(body)["content_hash"] == digest
        con.execute("UPDATE paco_schema SET version = 999")
    with pytest.raises(LedgerError, match="schema version"):
        Paco(path)


def test_ingest_cli_invalid_batch_leaves_no_events(tmp_path):
    from typer.testing import CliRunner

    from paco.cli import app

    source = tmp_path / "invalid.json"
    data = fixture()
    data[-1]["payload"]["evidence_refs"] = ["missing"]
    source.write_text(json.dumps(data), encoding="utf-8")
    path = tmp_path / "db.duckdb"
    result = CliRunner().invoke(app, ["ingest", str(source), "--database", str(path)])
    assert result.exit_code == 2, result.output
    with Paco(path, read_only=True) as db:
        assert db.history() == ()


@pytest.mark.parametrize("timestamp", [0, 1700000000, True, "1700000000"])
def test_timestamps_are_explicit_not_inferred_epochs(timestamp):
    data = fixture()[0]
    data["recorded_at"] = timestamp
    with pytest.raises(ValidationError):
        Event.model_validate(data)


def test_duplicate_json_keys_are_rejected_before_commit(tmp_path):
    data = json.dumps(fixture()).replace(
        '"value": "100000.00"', '"value": "100000.00", "value": "0"'
    )
    with Paco(tmp_path / "db.duckdb") as db:
        with pytest.raises(LedgerError, match="Duplicate JSON key"):
            db.ingest_json(data)
        assert db.history() == ()
