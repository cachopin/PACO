"""Storage/optimized snapshot/operator regressions, without timing assertions."""

import copy
import json

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from paco.compute import evaluate_provenance
from paco.compute_benchmark import events_for
from paco.compute_example import fixture, query
from paco.ledger import Paco
from paco.snapshot import replay
from paco.tensors import Axis, Tensor, contract_reference, contract_sparse


def stamped(events, namespace="golden"):
    data = fixture()
    result = copy.deepcopy(events)
    for event in result:
        event["namespace"] = namespace
        event.setdefault("writer", data["writers"]["A"])
    return result


def load(db, key):
    return db.learn(stamped(fixture()["batches"][key]))


def test_incremental_snapshot_parity_after_every_supported_fixture_event(tmp_path):
    # All model kinds, including mentions/identifier/revision/semantic/overlap,
    # come from existing fixtures and the explicit additional records below.
    raw = fixture()
    with Paco(tmp_path / "state.duckdb", namespace="golden") as db:
        for key in ("A", "B", "C", "C2", "D", "undo"):
            for event in stamped(raw["batches"][key]):
                db.learn(event)
                history = db.history()
                for valid_at in ("2025-01-01T00:00:00Z", "2026-02-01T00:00:00Z"):
                    assert db.snapshot(valid_at=valid_at) == replay(history, valid_at=valid_at)
        last = db.history()[-1].recorded_at
        additional = [
            {
                "kind": "mention",
                "id": "m",
                "evidence_id": "e:a",
                "text": "Synthetic",
                "span": [0, 9],
            },
            {
                "kind": "identifier",
                "id": "ident",
                "entity_id": "acme",
                "namespace": "synthetic:reg",
                "value": "A",
                "verified": True,
                "evidence_refs": ["e:a"],
            },
            {
                "kind": "concept_version",
                "id": "budget:2",
                "concept_id": "budget",
                "version": 2,
                "previous_id": "budget:1",
                "category": "measure",
                "definition": "Same scope",
                "scope": "synthetic:annual-budget",
                "unit": "EUR",
                "grain": ["organization", "project", "period"],
                "aggregation": "SUM",
                "value_kind": "scalar",
                "evidence_refs": ["e:contract"],
            },
            {
                "kind": "semantic",
                "id": "sem",
                "left": "budget:1",
                "right": "budget:2",
                "relation": "equivalent_to",
                "confirmed": True,
                "compatibility": "compatible",
                "rationale": "Explicit review",
                "evidence_refs": ["e:contract"],
            },
            {
                "kind": "revision",
                "id": "rev",
                "fact_id": "fact:acme",
                "supersedes": ["claim:acme"],
                "replacement_id": "claim:conflict",
                "evidence_refs": ["e:d"],
            },
            {
                "kind": "economic_overlap",
                "id": "overlap",
                "relation": "potential_overlap",
                "fact_ids": ["fact:acme", "fact:globex"],
                "evidence_refs": ["e:a"],
            },
            {
                "kind": "retraction",
                "id": "undo-sem",
                "target_kind": "semantic",
                "target_id": "sem",
                "evidence_refs": ["e:a"],
            },
        ]
        for payload in additional:
            db.learn(
                {
                    "id": "event:" + payload["id"],
                    "transaction_id": "extra",
                    "recorded_at": last,
                    "namespace": "golden",
                    "writer": {"id": "reviewer", "type": "human"},
                    "payload": payload,
                }
            )
            assert db.snapshot(valid_at="2026-02-01T00:00:00Z") == replay(
                db.history(), valid_at="2026-02-01T00:00:00Z"
            )
        anchor = db.history()[5].id
        earlier = db.snapshot(valid_at="2026-02-01T00:00:00Z", through_event_id=anchor)
    with Paco(tmp_path / "state.duckdb", namespace="golden") as db:
        assert db.snapshot(valid_at="2026-02-01T00:00:00Z", through_event_id=anchor) == earlier


def test_summary_standard_full_and_checkpoint_trace():
    with Paco(namespace="golden") as db:
        load(db, "A")
        load(db, "B")
        full = db.compute(query(dimensions=("region:definition:1",)))
        summary = db.compute(query(dimensions=("region:definition:1",), provenance_mode="summary"))
        standard = db.compute(
            query(dimensions=("region:definition:1",), provenance_mode="standard")
        )
        assert summary.total == standard.total == full.total
        assert [r.bounds for r in summary.rows] == [r.bounds for r in full.rows]
        assert (
            summary.provenance == ()
            and summary.facts == {}
            and summary.context["proofs_complete"] is False
        )
        assert all(r.provenance_root is None and r.fact_ids == () for r in summary.rows)
        assert standard.provenance == full.provenance and standard.context["records"] == {}
        with pytest.raises(ValueError, match="deferred"):
            evaluate_provenance(summary, 0)
        load(db, "C")
        load(db, "C2")
        load(db, "D")
        load(db, "undo")
        trace = db.trace(summary)
        assert trace["checkpoint"] == full.checkpoint
        assert trace["facts"] == full.facts
        assert db.trace(standard)["checkpoint"] == full.checkpoint


def test_reused_operator_executes_kernels_and_is_not_result_cache(monkeypatch):
    import paco.aggregation as aggregation

    calls = []
    original = aggregation.contract_sparse

    def counted(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(aggregation, "contract_sparse", counted)
    with Paco(namespace="golden") as db:
        load(db, "A")
        q = query(provenance_mode="summary")
        first = db.compute(q)
        first.context["approved_dimension_versions"].append("forged")
        second = db.compute(q)
        assert len(calls) == 4
        assert second.physical_plan[-1]["results_cached"] is False
        assert second.context["approved_dimension_versions"] == []
        assert second.total == first.total and db.cache_stats["snapshot_hits"] >= 1
        load(db, "B")
        assert len(db._operators) == 0
        third = db.compute(q)
        assert third.total == first.total and third.checkpoint != first.checkpoint
        assert third.physical_plan[-1]["operator"] != "reused_compiled_numeric_inputs"
        assert len(db._operators) <= 2


@pytest.mark.parametrize("key", ["B", "C", "C2", "D", "undo"])
def test_conservative_invalidation_for_knowledge_changes(key):
    with Paco(namespace="golden") as db:
        order = ["A", "B", "C", "C2", "D", "undo"]
        for previous in order[: order.index(key)]:
            load(db, previous)
        q = query(provenance_mode="summary", scenario=True)
        before = db.compute(q)
        db.compute(q)
        load(db, key)
        after = db.compute(q)
        oracle = db.compute(q, reference=True)
        assert after.total == oracle.total
        assert after.checkpoint != before.checkpoint
        assert after.physical_plan[-1]["operator"] != "reused_compiled_numeric_inputs"


def test_snapshot_isolation_temporal_key_and_failed_bulk_rollback():
    with Paco(namespace="golden") as db:
        load(db, "A")
        snapshot = db.snapshot(valid_at="2026-02-01T00:00:00Z")
        snapshot.facts.clear()
        snapshot.entities.clear()
        assert db.snapshot(valid_at="2026-02-01T00:00:00Z").facts
        q = query(provenance_mode="summary")
        old = db.compute(q)
        db.compute(q)
        events = stamped(fixture()["batches"]["B"])
        events[-1]["payload"]["evidence_refs"] = ["missing"]
        with pytest.raises(ValueError):
            db.learn(events)
        assert db.compute(q).checkpoint == old.checkpoint
        assert (
            db.compute(
                query(provenance_mode="summary", valid_at="2025-01-01T00:00:00Z")
            ).total.lower
            == "0"
        )
        assert db.compute(q).total == old.total


def test_bulk_sql_failure_does_not_publish_memory_state(tmp_path):
    path = tmp_path / "fail.duckdb"
    with Paco(path, namespace="golden") as db:
        load(db, "A")
        previous = db.history()
        # SQL storage fault after Python validation; all domain/index changes roll back.
        db._connection.execute("DROP TABLE records_relation")
        with pytest.raises(duckdb.Error):
            load(db, "B")
        assert db.history() == previous
        assert db.snapshot(valid_at="2026-02-01T00:00:00Z") == replay(
            previous, valid_at="2026-02-01T00:00:00Z"
        )
        db._initialized_namespaces.clear()
        db._initialize()
        load(db, "B")


def test_jsonl_atomic_chunked_and_parquet(tmp_path):
    base, events = events_for(5)
    values = stamped(base + events)
    source = tmp_path / "events.jsonl"
    source.write_text("\n".join(json.dumps(e) for e in values) + "\n", encoding="utf-8")
    with Paco(namespace="golden") as db:
        assert db.ingest_file(source) == len(values)
        assert db.ingest_file(source, chunk_size=4) == 0
    bad = values + [{"bad": True}]
    source.write_text("\n".join(json.dumps(e) for e in bad), encoding="utf-8")
    with Paco(namespace="golden") as db:
        with pytest.raises(ValueError):
            db.ingest_file(source)
        assert not db.history()
        with pytest.raises(ValueError, match="committed events"):
            db.ingest_file(source, chunk_size=4)
        assert db.history()
    parquet = tmp_path / "events.parquet"
    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE TABLE source(sequence BIGINT,event_json VARCHAR)")
        con.executemany(
            "INSERT INTO source VALUES (?,?)", [(i, json.dumps(e)) for i, e in enumerate(values)]
        )
        con.execute("COPY source TO ? (FORMAT PARQUET)", [str(parquet)])
    finally:
        con.close()
    with Paco(namespace="golden") as db:
        assert db.ingest_file(parquet, format="parquet") == len(values)


@settings(max_examples=12, deadline=None, derandomize=True)
@given(st.lists(st.integers(-10000, 10000), min_size=1, max_size=30))
def test_generated_bulk_chunk_and_snapshot_parity(amounts):
    base, events = events_for(len(amounts))
    for i, amount in enumerate(amounts):
        events[2 * i + 1]["payload"]["value"] = str(amount)
    with Paco(namespace="golden") as db:
        db.learn(stamped(base))
        for i in range(0, len(events), 4):
            db.learn(stamped(events[i : i + 4]))
            assert db.snapshot(valid_at="2026-02-01T00:00:00Z") == replay(
                db.history(), valid_at="2026-02-01T00:00:00Z"
            )
        q = query(scenario=True, provenance_mode="summary")
        assert db.compute(q).total == db.compute(q, reference=True).total


def test_actual_sparse_work_bound_and_exact_overflow_indexed_fallback():
    x = Axis("x", tuple(str(i) for i in range(2000)))
    y = Axis("y", ("only",))
    left = Tensor((x,), {(i,): 1 for i in range(2000)})
    right = Tensor((x, y), {(i, 0): 1 for i in range(2000)})
    result = contract_sparse(left, right, ["x"], max_products=2000)
    assert result.entries == {(0,): 2000}
    with pytest.raises(ValueError, match="Reference Cartesian"):
        contract_reference(left, right, ["x"], max_products=2000)
    with pytest.raises(ValueError, match="product cap"):
        contract_sparse(left, right, ["x"], max_products=1999)
    big = Tensor((x,), {(0,): 10**40, (1,): -(10**40)})
    assert contract_sparse(big, right, ["x"]) == contract_reference(big, right, ["x"])


def extra_event(payload, namespace="golden"):
    return {
        "id": "event:" + payload["id"],
        "recorded_at": "2026-01-07T00:00:00Z",
        "namespace": namespace,
        "transaction_id": "invalidation",
        "writer": {"id": "reviewer", "type": "human"},
        "payload": payload,
    }


def test_individual_evidence_support_fact_claim_and_identity_invalidation():
    with Paco(namespace="golden") as db:
        load(db, "A")
        q = query(scenario=True, provenance_mode="summary")
        payloads = [
            {
                "kind": "evidence",
                "id": "e:new",
                "source_id": "synthetic:extra",
                "source_text": "Synthetic extra evidence",
                "observed_at": "2026-01-07T00:00:00Z",
            },
            {
                "kind": "support",
                "id": "new-support",
                "claim_id": "claim:acme",
                "evidence_id": "e:new",
            },
            {
                "kind": "fact",
                "id": "extra-fact",
                "contract_id": "budget:contract",
                "scope": "synthetic:annual-budget",
                "grain_key": {"organization": "acme", "project": "additional", "period": "2026"},
            },
            {
                "kind": "claim",
                "id": "extra-claim",
                "fact_id": "extra-fact",
                "subject_ref": {"kind": "entity", "id": "acme"},
                "predicate_ref": "budget",
                "value": "99",
                "unit": "EUR",
                "modality": "asserted",
                "valid_from": "2026-01-01T00:00:00Z",
                "evidence_refs": ["e:new"],
            },
            {
                "kind": "identity",
                "id": "new-equality",
                "left": "globex",
                "right": "unrelated",
                "relation": "same_as",
                "evidence_refs": ["e:new"],
            },
            {
                "kind": "retraction",
                "id": "remove-new-equality",
                "target_kind": "identity",
                "target_id": "new-equality",
                "evidence_refs": ["e:new"],
            },
        ]
        for payload in payloads:
            before = db.compute(q)
            db.compute(q)
            db.learn(extra_event(payload))
            assert not db._operators and not db._snapshots
            result = db.compute(q)
            assert result.checkpoint != before.checkpoint
            assert result.total == db.compute(q, reference=True).total


def test_semantic_equivalence_cache_cannot_survive_retraction():
    with Paco(namespace="golden") as db:
        load(db, "A")
        version = (
            db.snapshot(valid_at="2026-02-01T00:00:00Z")
            .concept_versions["budget:1"]
            .model_dump(mode="json")
        )
        version.update(id="alternate:1", concept_id="alternate")
        records = [
            {
                "kind": "concept",
                "id": "alternate",
                "label": "Alternate budget",
                "concept_kind": "measure",
                "status": "confirmed",
            },
            version,
            {
                "kind": "semantic",
                "id": "allow-equivalence",
                "left": "alternate:1",
                "right": "budget:1",
                "relation": "equivalent_to",
                "confirmed": True,
                "compatibility": "compatible",
                "rationale": "Explicit compatible review",
                "evidence_refs": ["e:contract"],
            },
        ]
        db.learn([extra_event(p) for p in records])
        q = query(measure={"id": "alternate:1"}, provenance_mode="summary")
        old = db.compute(q)
        db.compute(q)
        db.learn(
            extra_event(
                {
                    "kind": "retraction",
                    "id": "withdraw-equivalence",
                    "target_kind": "semantic",
                    "target_id": "allow-equivalence",
                    "evidence_refs": ["e:contract"],
                }
            )
        )
        with pytest.raises(ValueError, match="Incompatible"):
            db.compute(q)
        assert (
            db.compute(q.model_copy(update={"through_event_id": old.checkpoint})).total == old.total
        )


def test_namespace_cache_bounds_and_query_policy_keys():
    with Paco() as db:
        for namespace in ("one", "two", "three"):
            with db.in_namespace(namespace):
                db.learn(stamped(fixture()["batches"]["A"], namespace))
                result = db.compute(query(namespace=namespace, provenance_mode="summary"))
                assert result.total.lower == "320000"
                assert len(db._states) <= 2 and len(db._snapshots) <= 2 and len(db._operators) <= 2
                count = db.compute(
                    query(namespace=namespace, provenance_mode="summary", operation="COUNT")
                )
                assert count.total.lower == "2" and count.unit == "count"
        assert not db.history()


def test_import_cli_and_deferred_trace_cli(tmp_path):
    from typer.testing import CliRunner

    from paco.cli import app

    values = stamped(fixture()["batches"]["A"])
    source = tmp_path / "input.jsonl"
    path = tmp_path / "cli.duckdb"
    source.write_text("\n".join(json.dumps(e) for e in values), encoding="utf-8")
    runner = CliRunner()
    imported = runner.invoke(
        app, ["import-events", str(source), "--database", str(path), "--namespace", "golden"]
    )
    assert imported.exit_code == 0, imported.output
    assert json.loads(imported.output)["atomicity"] == "whole_file"
    with Paco(path, namespace="golden") as db:
        summary = db.compute(query(provenance_mode="summary"))
        load(db, "B")
    output = tmp_path / "result.json"
    summary.export_json(output)
    missing = runner.invoke(app, ["trace", str(output)])
    assert missing.exit_code != 0 and "deferred" in missing.output
    traced = runner.invoke(app, ["trace", str(output), "--database", str(path)])
    assert traced.exit_code == 0, traced.output
    assert json.loads(traced.output)["checkpoint"] == summary.checkpoint
