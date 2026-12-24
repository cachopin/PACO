"""Semantic compute: independent golden expectations and sparse/reference properties."""

import copy
import json
import socket
from decimal import Decimal

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from paco.compute import ComputeError, evaluate_provenance
from paco.compute_example import fixture, query, run_compute_example
from paco.compute_models import ComputeQuery, ComputeResult
from paco.ledger import LedgerError, Paco
from paco.models import Event
from paco.shared import KnowledgeService


def load(db, *batches, data=None):
    data = fixture() if data is None else data
    for key in batches:
        events = copy.deepcopy(data["batches"][key])
        for event in events:
            event["namespace"] = "golden"
            event.setdefault("writer", data["writers"][key])
        db.learn(events)


def fresh(*batches, data=None):
    db = Paco(namespace="golden")
    try:
        load(db, *batches, data=data)
    except BaseException:
        db.close()
        raise
    return db


def numbers(result):
    return (
        result.status,
        result.total,
        [(r.coordinates, r.bounds, r.fact_ids) for r in result.rows],
        result.issues,
    )


def test_golden_offline_multihop_and_service(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("Network forbidden")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    example = run_compute_example()
    assert example["baseline"]["total"] == {"lower": "320000", "upper": "320000"}
    assert example["optional_opportunity"]["total"] == {"lower": "320000", "upper": "400000"}
    assert example["contradictory_alternatives"]["total"] == {"lower": "320000", "upper": "430000"}
    assert example["historical_reproduced"] and example["retried_insert_count"] == 0
    assert example["identity_retracted"]["rows"][0]["bounds"]["lower"] == "200000"
    hops = [p for p in example["physical_plan"] if p["operator"] == "boolean_relation_compose"]
    assert [p["hop"] for p in hops] == [1, 2, 3, 4, 5]
    assert all(p["backend"] == "scipy-csr-boolean" for p in hops)
    assert example["physical_plan"][-1]["backends"] == ["sparse-coo-int64"] * 2
    trace = example["trace"]
    assert (
        trace["context"]["records"]["evidence:e:a"]["payload"]["author_label"]
        == "Original author e:a"
    )
    assert trace["context"]["records"]["claim:claim:acme"]["writer"]["agent_id"] == "agent:A"
    assert "definition:region:definition:1" in trace["context"]["records"]


@pytest.mark.parametrize(
    "batches,dimensions,scenario",
    [
        (("A",), (), False),
        (("A", "B"), ("region:definition:1",), True),
        (("A", "B", "C"), ("industry:definition:1",), True),
        (
            ("A", "B", "C", "C2", "D", "undo"),
            ("region:definition:1", "industry:definition:2"),
            True,
        ),
    ],
)
def test_reference_parity(batches, dimensions, scenario):
    with fresh(*batches) as db:
        q = query(dimensions=dimensions, scenario=scenario)
        assert numbers(db.compute(q)) == numbers(db.compute(q, reference=True))


def test_alternative_and_joint_provenance():
    with fresh("A", "B") as db:
        result = db.compute(query(dimensions=("region:definition:1",)))
        root = result.facts["fact:acme"]["provenance_root"]
        assert evaluate_provenance(result, root, {"evidence:e:a": False})
        assert not evaluate_provenance(
            result, root, {"evidence:e:a": False, "evidence:e:alt": False}
        )
        assert not evaluate_provenance(result, root, {"evidence:e:contract": False})
        row = result.rows[0]
        assert evaluate_provenance(result, row.provenance_root, {"relation:rel:a:0": False})
        # Removing only one corporate-parent route preserves the other route.
        assert evaluate_provenance(result, row.provenance_root)
        with pytest.raises(ValueError, match="Boolean"):
            evaluate_provenance(result, root, {"evidence:e:a": 0.5})
        roundtrip = ComputeResult.model_validate_json(result.model_dump_json())
        assert db.trace(roundtrip, fact_id="fact:acme")["facts"]["fact:acme"]["state"] == "included"
        with pytest.raises(ValueError, match="Unknown fact"):
            db.trace(result, fact_id="missing")


def test_history_versions_retraction_and_temporal_relations():
    with fresh("A", "B", "C") as db:
        old = db.compute(query(dimensions=("industry:definition:1",)))
        load(db, "C2", "D", "undo")
        with pytest.raises(ComputeError, match="unapproved"):
            db.compute(query(dimensions=("industry:definition:1",)))
        reproduced = db.compute(
            query(dimensions=("industry:definition:1",), through_event_id=old.checkpoint)
        )
        assert numbers(old) == numbers(reproduced)
        at_time = db.compute(
            query(dimensions=("industry:definition:1",), as_of="2026-01-03T00:00:00Z")
        )
        assert numbers(old) == numbers(at_time)
        before = db.compute(
            query(through_event_id="event:approve:region:1", valid_at="2025-01-01T00:00:00Z")
        )
        assert before.total.lower == before.total.upper == "0"
        with pytest.raises(LedgerError, match="checkpoint"):
            db.compute(query(through_event_id="missing"))


@pytest.mark.parametrize(
    "change,match",
    [
        ({"grain": ["organization"]}, "grain"),
        ({"dimensions": ["unknown"]}, "unapproved"),
        ({"contract_id": "missing"}, "confirmed"),
        ({"economic_assumption": None}, "distinct_facts"),
        ({"limits": {"max_events": 1}}, "Event cap"),
        ({"limits": {"max_facts": 1}}, "Fact cap"),
        ({"limits": {"max_entities": 1}}, "Entity cap"),
        ({"limits": {"max_relations": 1}}, "Relation cap"),
        ({"limits": {"max_path_hops": 4}, "dimensions": ["region:definition:1"]}, "hop cap"),
        ({"limits": {"max_products": 1}, "dimensions": ["region:definition:1"]}, "product cap"),
        ({"limits": {"max_provenance_nodes": 2}}, "node cap"),
        ({"limits": {"max_provenance_edges": 1}}, "edge cap"),
        ({"filters": [{"field": "grain", "key": "missing", "values": ["x"]}]}, "unknown grain"),
    ],
)
def test_rejected_queries(change, match):
    with fresh("A", "B") as db:
        with pytest.raises(ValueError, match=match):
            db.compute(query(**change))


def test_filters_count_unknown_and_empty():
    with fresh("A", "B") as db:
        q = query(
            dimensions=("region:definition:1",),
            scenario=True,
            filters=[{"field": "dimension", "key": "region:definition:1", "values": ["Europe"]}],
        )
        r = db.compute(q)
        assert r.total.lower == r.total.upper == "320000"
        assert r.facts["fact:opportunity"]["state"] == "excluded"
        count = db.compute(query(operation="COUNT", scenario=True))
        assert count.unit == "count" and count.total.lower == "2" and count.total.upper == "3"
        empty = db.compute(query(filters=[{"field": "scope", "values": ["absent"]}]))
        assert empty.rows == () and empty.total.lower == "0"
        unknown = db.compute(query(measure={"label": "missing"}))
        assert unknown.status == "unresolved" and unknown.total is None


def test_missing_amount_and_incompatible_unit_and_scope():
    data = fixture()
    acme = next(e["payload"] for e in data["batches"]["A"] if e["payload"]["id"] == "claim:acme")
    acme["value"] = None
    with fresh("A", data=data) as db:
        result = db.compute(query())
        assert result.total.lower is None and result.total.upper is None
        assert "unknown_amount:fact:acme" in result.issues
        assert db.compute(query(operation="COUNT")).total.lower == "2"
    acme["unit"] = None
    with fresh("A", data=data) as db:
        with pytest.raises(ComputeError, match="unit"):
            db.compute(query())
    acme["unit"] = "USD"
    with pytest.raises(LedgerError, match="units"):
        fresh("A", data=data)
    data = fixture()
    fact = next(e["payload"] for e in data["batches"]["A"] if e["payload"]["id"] == "fact:acme")
    fact["scope"] = None
    with fresh("A", data=data) as db:
        with pytest.raises(ComputeError, match="scope"):
            db.compute(query())


def test_contradictions_are_alternatives_not_claim_counts():
    with fresh("A", "B", "C", "C2", "D") as db:
        r = db.compute(query())
        assert r.total.lower == "320000" and r.total.upper == "350000"
        assert db.compute(query(operation="COUNT")).total.lower == "2"
        with pytest.raises(ComputeError, match="Contradictory"):
            db.compute(query(conflict_policy="reject"))


def append_payload(db, payload, day=7):
    db.learn(
        {
            "id": "event:" + payload["id"],
            "recorded_at": f"2026-01-{day:02d}T00:00:00Z",
            "namespace": "golden",
            "writer": {"id": "reviewer", "type": "human"},
            "transaction_id": "review",
            "payload": payload,
        }
    )


def test_overlap_is_not_entity_or_fact_identity():
    with fresh("A", "B") as db:
        append_payload(
            db,
            {
                "kind": "economic_overlap",
                "id": "potential",
                "relation": "potential_overlap",
                "fact_ids": ["fact:acme", "fact:globex"],
                "evidence_refs": ["e:a"],
            },
        )
        assert "potential_economic_overlap:potential" in db.compute(query()).issues
        append_payload(
            db,
            {
                "kind": "economic_overlap",
                "id": "known",
                "relation": "known_overlap",
                "fact_ids": ["fact:acme", "fact:globex"],
                "evidence_refs": ["e:a"],
            },
        )
        with pytest.raises(ComputeError, match="Known economic overlap"):
            db.compute(query())


def test_ambiguous_names_and_confirmed_semantic_resolution():
    with fresh("A") as db:
        append_payload(
            db,
            {
                "kind": "concept",
                "id": "non-measure",
                "label": "budget",
                "concept_kind": "concept",
                "status": "confirmed",
            },
        )
        append_payload(
            db,
            {
                "kind": "concept_version",
                "id": "non-measure:1",
                "concept_id": "non-measure",
                "version": 1,
                "category": "concept",
                "definition": "Unrelated homonym",
                "scope": "different",
                "evidence_refs": ["e:a"],
            },
        )
        assert db.compute(query(measure={"label": "budget"})).total.lower == "320000"
        original = db.snapshot(valid_at="2026-02-01T00:00:00Z").concept_versions["budget:1"]
        append_payload(
            db,
            {
                "kind": "concept",
                "id": "other-budget",
                "label": "budget",
                "concept_kind": "measure",
                "status": "confirmed",
            },
        )
        alternative = original.model_dump(mode="json")
        alternative.update(id="other-budget:1", concept_id="other-budget")
        append_payload(db, alternative)
        unresolved = db.compute(query(measure={"label": "budget"}))
        assert unresolved.status == "unresolved" and len(unresolved.alternatives) == 2
        append_payload(
            db,
            {
                "kind": "semantic",
                "id": "equal-budget",
                "left": "budget:1",
                "right": "other-budget:1",
                "relation": "equivalent_to",
                "confirmed": True,
                "compatibility": "compatible",
                "rationale": "Explicit scope/unit/grain review",
                "evidence_refs": ["e:contract"],
            },
        )
        result = db.compute(query(measure={"id": "other-budget:1"}))
        assert (
            result.total.lower == "320000"
            and "equal-budget" in result.context["semantic_decision_ids"]
        )
        assert not evaluate_provenance(
            result, result.context["total_provenance_root"], {"semantic:equal-budget": False}
        )
        append_payload(
            db,
            {
                "kind": "retraction",
                "id": "undo-semantic",
                "target_kind": "semantic",
                "target_id": "equal-budget",
                "evidence_refs": ["e:contract"],
            },
        )
        with pytest.raises(ComputeError, match="Incompatible"):
            db.compute(query(measure={"id": "other-budget:1"}))


def test_namespace_persistence_exports_and_bound_clients(tmp_path):
    path = tmp_path / "compute.duckdb"
    with Paco(path, namespace="golden") as db:
        load(db, "A", "B")
        result = db.compute(query(dimensions=("region:definition:1",)))
        result.export_json(tmp_path / "result.json")
        result.export_parquet(tmp_path / "result.parquet")
        assert ComputeResult.model_validate_json((tmp_path / "result.json").read_bytes()) == result
        con = duckdb.connect(":memory:")
        try:
            assert con.execute(
                "SELECT lower_bound FROM read_parquet(?)", [str(tmp_path / "result.parquet")]
            ).fetchall() == [("320000",)]
        finally:
            con.close()
    with KnowledgeService(path) as service:
        client = service.client("golden", {"id": "reader", "type": "human"})
        assert numbers(client.compute(query(dimensions=("region:definition:1",)))) == numbers(
            result
        )
        assert client.trace(result)["checkpoint"] == result.checkpoint
        with pytest.raises(ValueError, match="namespace"):
            service.client("other", {"id": "reader", "type": "human"}).compute(query())
        other = service.call("compute", namespace="other", query=query(namespace="other"))
        assert other.status == "unresolved"


@settings(max_examples=12, deadline=None)
@given(
    st.integers(-1000000, 1000000), st.integers(-1000000, 1000000), st.integers(-1000000, 1000000)
)
def test_generated_signed_alternatives_match_independent_oracle(a, b, h):
    data = fixture()
    values = {"claim:acme": a, "claim:globex": b, "claim:opportunity": h}
    for event in data["batches"]["A"]:
        if event["payload"]["id"] in values:
            event["payload"]["value"] = str(values[event["payload"]["id"]])
    with fresh("A", "B", data=data) as db:
        q = query(dimensions=("region:definition:1",), scenario=True)
        result = db.compute(q)
        assert numbers(result) == numbers(db.compute(q, reference=True))
        assert Decimal(result.total.lower) == a + b + min(0, h)
        assert Decimal(result.total.upper) == a + b + max(0, h)
        europe = next(r for r in result.rows if "Europe" in r.coordinates.values())
        assert Decimal(europe.bounds.lower) == Decimal(europe.bounds.upper) == a + b


def test_query_strictness_and_path_approval_rollback():
    with pytest.raises(ValidationError):
        ComputeQuery.model_validate(query().model_dump() | {"hypothetical_policy": "optional"})
    data = fixture()
    definition = next(
        e["payload"] for e in data["batches"]["B"] if e["payload"]["kind"] == "definition"
    )
    definition["relation_path"][1]["domain"] = "wrong"
    with fresh("A") as db:
        before = db.history()
        with pytest.raises(ValidationError):
            load(db, "B", data=data)
        assert db.history() == before
    assert Event.model_json_schema()["$defs"]["RelationStep"]
    from paco.compute_reference import reference_memberships

    with pytest.raises(ValueError, match="work cap"):
        reference_memberships({"f": {"a"}}, [[("a", "b")]], {}, max_work=1)
    with pytest.raises(ValueError, match="membership cap"):
        reference_memberships({"f": {"a"}}, [[("a", "b"), ("a", "c")]], {}, max_memberships=1)


@settings(max_examples=8, deadline=None)
@given(st.lists(st.booleans(), min_size=6, max_size=6))
def test_generated_cyclic_five_hop_graphs_and_overlapping_groups(flags):
    data = fixture()
    b = data["batches"]["B"]
    # Explicit bounded reachability dimension over organization nodes, with cycles.
    data["batches"]["A"].append(
        {
            "id": "event:reachable",
            "recorded_at": "2026-01-01T00:00:00Z",
            "transaction_id": "foundation",
            "payload": {
                "kind": "concept",
                "id": "reachable",
                "label": "Reachable organization",
                "concept_kind": "dimension",
                "status": "confirmed",
            },
        }
    )
    path = [
        {
            "predicate_ref": "parent",
            "direction": "forward",
            "domain": "organization",
            "range": "organization",
        }
    ] * 5
    for event in b:
        p = event["payload"]
        if p["kind"] == "concept_version":
            p["concept_id"] = "reachable"
            p["definition"] = "Finite five-step organization reachability, overlapping membership"
        if p["kind"] == "definition":
            p["predicate_ref"] = "reachable"
            p["relation_path"] = path
    nodes = ["acme-sl", "parent:a", "parent:a2", "globex", "parent:g"]
    pairs = [(n, n) for n in nodes] + [("acme-sl", "parent:a"), ("parent:a", "acme-sl")]
    optional = [
        ("acme-sl", "parent:g"),
        ("parent:a", "parent:a2"),
        ("globex", "parent:a"),
        ("parent:g", "globex"),
        ("parent:a2", "parent:g"),
        ("parent:g", "acme-sl"),
    ]
    pairs += [pair for pair, keep in zip(optional, flags, strict=True) if keep]
    extra = []
    for i, (left, right) in enumerate(pairs):
        extra.append(
            {
                "id": f"event:cycle:{i}",
                "recorded_at": "2026-01-02T00:00:00Z",
                "transaction_id": "graph",
                "payload": {
                    "kind": "relation",
                    "id": f"cycle:{i}",
                    "subject_ref": {"kind": "entity", "id": left},
                    "object_ref": {"kind": "entity", "id": right},
                    "predicate_ref": "parent",
                    "modality": "asserted",
                    "valid_from": "2026-01-01T00:00:00Z",
                    "evidence_refs": ["e:b"],
                },
            }
        )
    insert = next(i for i, e in enumerate(b) if e["payload"]["kind"] == "concept_version")
    b[insert:insert] = extra
    for event in b:
        if event["payload"]["kind"] == "definition":
            event["payload"]["source_checkpoint_id"] = extra[-1]["id"]
    with fresh("A", "B", data=data) as db:
        q = query(dimensions=("region:definition:1",))
        result = db.compute(q)
        assert numbers(result) == numbers(db.compute(q, reference=True))
        assert result.total.lower == result.total.upper == "320000"
        assert result.non_additive
        assert sum(Decimal(r.bounds.lower) for r in result.rows) > Decimal(result.total.lower)
        assert all(len(r.fact_ids) == len(set(r.fact_ids)) for r in result.rows)
        with pytest.raises(ValueError, match="cap"):
            db.compute(query(dimensions=("region:definition:1",), limits={"max_work": 1}))


def test_measure_version_pinning_unknown_grain_and_relation_validity():
    with fresh("A") as db:
        version = (
            db.snapshot(valid_at="2026-02-01T00:00:00Z")
            .concept_versions["budget:1"]
            .model_dump(mode="json")
        )
        version.update(id="budget:2", version=2, previous_id="budget:1", scope="different-scope")
        append_payload(db, version)
        with pytest.raises(ComputeError, match="scope"):
            db.compute(query(measure={"id": "budget"}))
        assert db.compute(query(measure={"id": "budget:1"})).total.lower == "320000"
    data = fixture()
    for e in data["batches"]["A"]:
        if e["payload"]["id"] == "fact:acme":
            e["payload"]["grain_key"]["project"] = None
    with fresh("A", data=data) as db:
        with pytest.raises(ComputeError, match="grain"):
            db.compute(query())
    data = fixture()
    for e in data["batches"]["B"]:
        if e["payload"]["kind"] == "relation" and e["payload"]["predicate_ref"] == "parent":
            e["payload"]["valid_to"] = "2026-02-02T00:00:00Z"
    with fresh("A", "B", data=data) as db:
        r = db.compute(query(dimensions=("region:definition:1",), valid_at="2026-02-03T00:00:00Z"))
        assert all("__unknown__" in row.coordinates.values() for row in r.rows)
        assert r.total.lower == "320000"


def test_compute_cli_machine_readable_and_trace(tmp_path):
    from typer.testing import CliRunner

    from paco.cli import app

    path = tmp_path / "cli.duckdb"
    with Paco(path, namespace="golden") as db:
        load(db, "A", "B")
    source = tmp_path / "query.json"
    source.write_text(query(dimensions=("region:definition:1",)).model_dump_json())
    output = tmp_path / "output.json"
    runner = CliRunner()
    result = runner.invoke(
        app, ["compute", str(source), "--database", str(path), "--output", str(output)]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["total"]["lower"] == "320000"
    trace = runner.invoke(app, ["trace", str(output), "--fact-id", "fact:acme"])
    assert trace.exit_code == 0 and set(json.loads(trace.output)["facts"]) == {"fact:acme"}
    example = runner.invoke(app, ["compute-example"])
    assert example.exit_code == 0 and json.loads(example.output)["historical_reproduced"]


def test_inverse_paths_and_identity_type_constraints():
    data = fixture()
    for event in data["batches"]["B"]:
        p = event["payload"]
        if p["kind"] == "relation":
            p["subject_ref"], p["object_ref"] = p["object_ref"], p["subject_ref"]
        if p["kind"] == "definition":
            for step in p["relation_path"]:
                step["direction"] = "reverse"
    with fresh("A", "B", data=data) as db:
        r = db.compute(query(dimensions=("region:definition:1",)))
        assert (
            r.total.lower == "320000" and r.rows[0].coordinates["region:definition:1"] == "Europe"
        )
        assert numbers(r) == numbers(
            db.compute(query(dimensions=("region:definition:1",)), reference=True)
        )
    data = fixture()
    for event in data["batches"]["A"]:
        if event["payload"]["id"] == "parent:a":
            event["payload"]["type_candidate"] = "unknown-wrong-type"
    with fresh("A", data=data) as db:
        with pytest.raises(ValueError, match="domain/range"):
            load(db, "B", data=data)


def test_no_active_claim_and_missing_amount_are_not_zero():
    data = fixture()
    data["batches"]["A"] = [
        e
        for e in data["batches"]["A"]
        if e["payload"]["id"] not in ("claim:acme", "support:alternate")
    ]
    with fresh("A", data=data) as db:
        result = db.compute(query())
        assert result.total.lower is None and result.total.upper is None
        counted = db.compute(query(operation="COUNT"))
        assert counted.total.lower == "1" and counted.total.upper == "2"
        assert numbers(counted) == numbers(db.compute(query(operation="COUNT"), reference=True))


def test_identity_alias_is_unresolved_not_equivalent():
    with fresh("A", "B") as db:
        append_payload(
            db,
            {
                "kind": "identity",
                "id": "alias-only",
                "left": "globex",
                "right": "unrelated",
                "relation": "alias",
                "scope": "synthetic:naming",
                "evidence_refs": ["e:b"],
            },
        )
        result = db.compute(query(scenario=True, dimensions=("region:definition:1",)))
        assert "unresolved_identity:fact:opportunity" in result.issues
        unknown = next(r for r in result.rows if "__unknown__" in r.coordinates.values())
        assert unknown.fact_ids == ("fact:opportunity",)


def test_revision_selection_and_joint_revision_provenance():
    data = fixture()
    for e in data["batches"]["A"]:
        if e["payload"]["id"] == "claim:acme":
            e["payload"]["value"] = "100000"
    with fresh("A", data=data) as db:
        before = db.compute(query())
        append_payload(
            db,
            {
                "kind": "claim",
                "id": "corrected",
                "fact_id": "fact:acme",
                "subject_ref": {"kind": "entity", "id": "acme"},
                "predicate_ref": "budget",
                "value": "120000",
                "unit": "EUR",
                "modality": "asserted",
                "valid_from": "2026-01-01T00:00:00Z",
                "evidence_refs": ["e:a"],
            },
        )
        append_payload(
            db,
            {
                "kind": "revision",
                "id": "revision:corrected",
                "fact_id": "fact:acme",
                "supersedes": ["claim:acme"],
                "replacement_id": "corrected",
                "evidence_refs": ["e:alt"],
            },
        )
        result = db.compute(query())
        assert result.total.lower == "320000" and before.total.lower == "300000"
        root = result.facts["fact:acme"]["provenance_root"]
        assert not evaluate_provenance(result, root, {"evidence:e:alt": False})
        assert "revision:revision:corrected" in result.context["records"]
        assert db.compute(query(through_event_id=before.checkpoint)).total == before.total


def test_exact_large_decimal_export_and_numeric_resource_cap():
    data = fixture()
    claim = next(e["payload"] for e in data["batches"]["A"] if e["payload"]["id"] == "claim:acme")
    claim["value"] = "123456789012345678901234567890.12"
    with fresh("A", data=data) as db:
        result = db.compute(query())
        assert result.total.lower == result.total.upper == "123456789012345678901234767890.12"
        assert numbers(result) == numbers(db.compute(query(), reference=True))
    claim["value"] = "1e300"
    with fresh("A", data=data) as db:
        with pytest.raises(ComputeError, match="Numeric digit/exponent cap"):
            db.compute(query())
    claim["value"] = "1e1000000000"
    with pytest.raises(ValidationError):
        fresh("A", data=data)
