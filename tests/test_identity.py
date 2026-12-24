"""Confirmed quotient identity is reversible and never identifies economic facts."""

import json
from datetime import datetime
from itertools import combinations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from paco.identity import identity_reference
from paco.ledger import LedgerError, Paco
from paco.models import Entity, IdentityAssertion
from paco.tensors import Axis, Tensor


def at(day):
    return datetime.fromisoformat(f"2026-01-{day:02d}T00:00:00+00:00")


def event(payload, day=1):
    return {
        "id": f"event:{payload['kind']}:{payload['id']}",
        "recorded_at": at(day),
        "transaction_id": f"tx:{day}",
        "payload": payload,
    }


def base():
    return [
        event(
            {
                "kind": "evidence",
                "id": "decision",
                "source_id": "human:1",
                "source_text": "Synthetic human identity decisions.",
                "observed_at": at(1),
            }
        )
    ] + [
        event({"kind": "entity", "id": key, "label": label})
        for key, label in (
            ("a", "ACME"),
            ("b", "ACME SL"),
            ("c", "Asociación Cárnica Matanza Enterprises"),
            ("x", "ACME Technologies"),
        )
    ]


def metadata(id, day):
    return {"assertion_id": id, "recorded_at": at(day), "evidence_refs": ["decision"]}


def test_alias_equivalence_retraction_history_and_persistence(tmp_path):
    path = tmp_path / "identity.duckdb"
    with Paco(path) as db:
        db.ingest_json(base())
        before = db.identities().class_of
        db.alias("a", "b", scope="customer:2026", **metadata("alias", 2))
        assert db.identities().class_of == before
        assert db.equate("a", "b", **metadata("ab", 3)) == 1
        assert db.equate("a", "b", **metadata("ab", 3)) == 0
        db.equate("b", "c", **metadata("bc", 4))
        merged = db.identities()
        assert merged.classes["a"] == ("a", "b", "c")
        assert merged.class_of["x"] == "x"
        assert merged.trace("c")["decision_ids"] == ("ab", "bc")
        assert merged.trace("c")["evidence_ids"] == ("decision",)
        checkpoint = db.history()[-1].id
        db.retract("ab", retraction_id="undo-ab", recorded_at=at(5), evidence_refs=["decision"])
        assert db.identities().classes == {"a": ("a",), "b": ("b", "c"), "x": ("x",)}
        assert db.identities(through_event_id=checkpoint).classes == merged.classes
        assert db.identities(as_of=at(2)).class_of == before
        assert len(db.snapshot(valid_at=at(5)).identity_assertions) == 3
    with Paco(path, read_only=True) as db:
        assert db.identities().class_of["c"] == "b"
        assert db.identities().retracted == (("identity", "ab"),)
        assert "alias" in db.identities().assertions


def test_cannot_link_checked_in_both_write_orders_and_across_components(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(base())
        db.distinguish("a", "c", **metadata("not-ac", 2))
        db.alias("a", "c", scope="historic:naming", **metadata("separate-alias", 2))
        db.equate("a", "b", **metadata("ab", 3))
        size = len(db.history())
        with pytest.raises(LedgerError, match="cannot_link"):
            db.equate("b", "c", **metadata("bc", 4))
        assert len(db.history()) == size
        assert db.identities().conflict("b", "c") == "cannot_link"
        db.retract(
            "not-ac", retraction_id="undo-not", recorded_at=at(4), evidence_refs=["decision"]
        )
        db.equate("b", "c", **metadata("bc", 5))
        with pytest.raises(LedgerError, match="cannot_link"):
            db.distinguish("a", "c", **metadata("new-not", 6))
        assert db.identities().classes["a"] == ("a", "b", "c")


def test_identifier_conflicts_are_hard_constraints_and_reversible(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(base())
        db.ingest_json(
            [
                event(
                    {
                        "kind": "identifier",
                        "id": f"id:{entity}",
                        "entity_id": entity,
                        "namespace": "example:unique-company-id",
                        "value": value,
                        "verified": True,
                        "evidence_refs": ["decision"],
                    },
                    2,
                )
                for entity, value in [("a", "AAA"), ("c", "CCC")]
            ]
        )
        db.equate("a", "b", **metadata("ab", 3))
        with pytest.raises(LedgerError, match="verified identifiers"):
            db.equate("b", "c", **metadata("bc", 4))
        assert db.identities().conflict("b", "c") == "verified_identifier_conflict"
        bad = event(
            {
                "kind": "identifier",
                "id": "bad",
                "entity_id": "b",
                "namespace": "example:unique-company-id",
                "value": "BBB",
                "verified": True,
                "evidence_refs": ["decision"],
            },
            4,
        )
        with pytest.raises(LedgerError, match="verified identifiers"):
            db.ingest_json([bad])
        db.retract(
            "id:c",
            target_kind="identifier",
            retraction_id="undo-id",
            recorded_at=at(4),
            evidence_refs=["decision"],
        )
        db.equate("b", "c", **metadata("bc", 5))
        assert db.identities().class_of["c"] == "a"


def test_redundant_equivalences_need_full_rebuild_on_retraction(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(base())
        for id, left, right in [("ab", "a", "b"), ("bc", "b", "c"), ("ac", "a", "c")]:
            db.equate(left, right, **metadata(id, 2))
        db.retract("ab", retraction_id="undo-ab", recorded_at=at(3), evidence_refs=["decision"])
        assert db.identities().classes["a"] == ("a", "b", "c")
        with pytest.raises(LedgerError, match="already retracted"):
            db.retract(
                "ab", retraction_id="undo-again", recorded_at=at(4), evidence_refs=["decision"]
            )


def test_identity_projection_preserves_fact_rows_and_deduplicates_paths(tmp_path):
    from paco.algebra_example import example_events

    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(list(example_events()))
        db.ingest_json([event({"kind": "entity", "id": "entity:acme-sl", "label": "ACME SL"}, 3)])
        before = db.snapshot(valid_at=at(3))
        db.equate(
            "entity:acme",
            "entity:acme-sl",
            assertion_id="merge",
            recorded_at=at(4),
            evidence_refs=["evidence:budget"],
        )
        state = db.identities()
        entities = tuple(sorted(state.class_of))
        indices = {key: i for i, key in enumerate(entities)}
        facts = tuple(sorted(before.facts))
        membership = Tensor(
            (Axis("fact", facts), Axis("entity", entities)),
            {
                (0, indices["entity:acme"]): 1,
                (0, indices["entity:acme-sl"]): 1,
                (1, indices["entity:acme"]): 1,
            },
        )
        projected = state.project_membership(membership)
        assert len(projected.entries) == 2
        assert len(projected.axes[0].labels) == 2
        assert all(value == 1 for value in projected.entries.values())
        after = db.snapshot(valid_at=at(4))
        assert after.facts == before.facts
        assert after.claims == before.claims
        assert after.evidence == before.evidence


@settings(max_examples=40, deadline=None)
@given(st.sets(st.sampled_from(list(combinations("abcdef", 2)))))
def test_union_find_partition_matches_independent_graph_reference(pairs):
    from paco.identity import resolve_identities

    records = {
        "entity": {key: Entity(id=key, label=key) for key in "abcdef"},
        "identity": {},
        "identifier": {},
        "retraction": {},
    }
    for i, (left, right) in enumerate(sorted(pairs)):
        records["identity"][str(i)] = IdentityAssertion(
            id=str(i), left=left, right=right, relation="same_as", evidence_refs=("source",)
        )
    optimized, reference = resolve_identities(records), identity_reference(records)
    assert optimized.classes == reference.classes
    assert optimized.class_of == reference.class_of
    projection = optimized.projection()
    assert len(projection.entries) == 6
    assert all(sum(1 for row, _ in projection.entries if row == i) == 1 for i in range(6))


def test_v1_migration_and_export_rebuild_preserve_original_events(tmp_path):
    import duckdb

    path = tmp_path / "old.duckdb"
    with Paco(path) as db:
        db.ingest_json(base())
        original = [e.model_dump_json() for e in db.history()]
    with duckdb.connect(str(path)) as con:
        for kind in ("identity", "identifier", "retraction"):
            con.execute(f"DROP TABLE records_{kind}")
        con.execute("UPDATE paco_schema SET version=1")
    with Paco(path, read_only=True) as db:
        assert [e.model_dump_json() for e in db.history()] == original
    with Paco(path) as db:
        assert [e.model_dump_json() for e in db.history()] == original
        db.equate("a", "b", **metadata("ab", 2))
        exported = json.dumps([e.model_dump(mode="json") for e in db.history()])
        expected = db.identities().classes
    with Paco(tmp_path / "rebuilt.duckdb") as db:
        db.ingest_json(exported)
        assert db.identities().classes == expected


def test_bad_identity_shapes_and_atomic_constraint_failure(tmp_path):
    with pytest.raises(ValidationError):
        IdentityAssertion(
            id="alias", left="a", right="b", relation="alias", evidence_refs=["source"]
        )
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(base())
        db.distinguish("a", "b", **metadata("not", 2))
        batch = [
            event({"kind": "entity", "id": "new", "label": "New"}, 3),
            event(
                {
                    "kind": "identity",
                    "id": "bad",
                    "left": "a",
                    "right": "b",
                    "relation": "same_as",
                    "evidence_refs": ["decision"],
                },
                3,
            ),
        ]
        with pytest.raises(LedgerError):
            db.ingest_json(batch)
        assert "new" not in db.identities().class_of


def test_identifiers_are_not_automatic_equivalences_and_unverified_conflicts_are_not_hard(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        db.ingest_json(base())
        common = {
            "kind": "identifier",
            "namespace": "registry",
            "verified": True,
            "evidence_refs": ["decision"],
            "value": "SAME",
        }
        db.ingest_json(
            [
                event({**common, "id": "id:a", "entity_id": "a"}, 2),
                event({**common, "id": "id:b", "entity_id": "b"}, 2),
                event(
                    {
                        **common,
                        "id": "id:unverified",
                        "entity_id": "c",
                        "value": "OTHER",
                        "verified": False,
                    },
                    2,
                ),
            ]
        )
        assert len(db.identities().classes) == 4
        db.equate("a", "c", **metadata("ac", 3))
        assert db.identities().class_of["c"] == "a"
        with pytest.raises(TypeError):
            db.identities().class_of["a"] = "tampered"
        assert db.identities(as_of=at(1)).identifiers == {}
