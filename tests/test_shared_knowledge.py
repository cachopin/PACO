"""Offline shared knowledge: independent writers, immutable sources and explicit governance."""

import copy
import json
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from pydantic import ValidationError

from paco.ledger import LedgerError, Paco
from paco.models import Writer
from paco.ownership import WriterBusy
from paco.shared import KnowledgeService
from paco.shared_example import dimension_events, fixture, review_event, run_shared_example

HUMAN = {"id": "reviewer", "type": "human"}


def learn_event(payload, *, key=None, day=1, namespace="default"):
    identifier = "event:" + payload["id"]
    return {
        "id": identifier,
        "recorded_at": f"2026-01-{day:02d}T00:00:00Z",
        "transaction_id": "batch:review",
        "namespace": namespace,
        "writer": HUMAN,
        "idempotency_key": key or identifier,
        "payload": payload,
    }


def semantic_base(db, *, category="concept"):
    payloads = [
        {
            "kind": "evidence",
            "id": "e",
            "source_id": "synthetic:review",
            "source_text": "Synthetic explicit semantic review.",
            "author_label": "Domain reviewer",
            "observed_at": "2026-01-01T00:00:00Z",
        }
    ]
    for key in ("a", "b", "c"):
        payloads += [
            {
                "kind": "concept",
                "id": key,
                "label": "Same label",
                "concept_kind": category,
                "status": "confirmed",
            },
            {
                "kind": "concept_version",
                "id": key + ":1",
                "concept_id": key,
                "version": 1,
                "category": category,
                "definition": "Explicit meaning " + key,
                "scope": "scope:2026",
                **(
                    {
                        "unit": "EUR" if key != "c" else "USD",
                        "grain": ["project"],
                        "aggregation": "SUM",
                    }
                    if category == "measure"
                    else {}
                ),
                "evidence_refs": ["e"],
            },
        ]
    db.learn([learn_event(p) for p in payloads])


def semantic(identifier, left, right, relation="equivalent_to", confirmed=True):
    return learn_event(
        {
            "kind": "semantic",
            "id": identifier,
            "left": left,
            "right": right,
            "relation": relation,
            "confirmed": confirmed,
            "compatibility": "compatible",
            "rationale": "Explicit synthetic review, not label inference.",
            "evidence_refs": ["e"],
        }
    )


def test_four_independent_agents_fixture_is_offline_and_persistent(tmp_path, monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("The fixture must not use a network")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    path = tmp_path / "shared.duckdb"
    result = run_shared_example(path)
    assert result["fact_count"] == 1 and result["claim_count"] == 2
    assert result["retried_insert_count"] == 0
    assert "conflicting_claims" in result["contradictions"]
    assert result["identity_confirmed"] and result["identity_retracted"]
    assert result["historical_reproduced"]
    assert result["late_dimension_candidates"] == ["industry"]
    assert result["multiple_memberships"] == 2
    assert result["definition_states"] == {
        "industry:definition:1": "superseded",
        "industry:definition:2": "accepted",
    }
    assert result["default_namespace_event_count"] == 0
    assert result["authorship"][0]["original_author"] == "Finance Director"
    assert result["authorship"][0]["agent_id"] == "agent:A"
    assert result["authorship"][0]["run_id"] == "run:A:001"
    with Paco(path, namespace="shared-acme", read_only=True) as db:
        assert db.definitions().approved == {"industry:dimension": "industry:definition:2"}
        old = db.definitions(as_of="2026-01-03T00:00:00Z")
        assert old.approved == {"industry:dimension": "industry:definition:1"}
        snapshot = db.snapshot(valid_at="2026-01-05T00:00:00Z")
        assert snapshot.namespace == "shared-acme"
        assert snapshot.claims["budget:a"].modality == "asserted"
        assert len(snapshot.contracts) == 1  # Concept/dimension review creates no contracts.
        assert len(db.identities().classes) == 4  # ACME, ACME SL, food, manufacturing.


def test_explicit_idempotency_source_keys_and_atomic_rollback(tmp_path):
    with Paco(tmp_path / "db.duckdb") as db:
        first = learn_event({"kind": "entity", "id": "a", "label": "A"}, key="stable-key")
        first["source_event_id"] = "source:1"
        assert db.learn(first) == 1
        assert db.learn(json.dumps(first)) == 0
        collision = learn_event({"kind": "entity", "id": "b", "label": "B"}, key="stable-key")
        with pytest.raises(LedgerError, match="[Ii]dempotency key"):
            db.learn(
                [
                    learn_event({"kind": "entity", "id": "before-failure", "label": "Before"}),
                    collision,
                ]
            )
        assert len(db.history()) == 1
        changed = copy.deepcopy(first)
        changed["payload"]["label"] = "Changed"
        with pytest.raises(LedgerError, match="idempotency key"):
            db.learn(changed)
        source_collision = learn_event({"kind": "entity", "id": "c", "label": "C"})
        source_collision["source_event_id"] = "source:1"
        with pytest.raises(LedgerError, match="Source event"):
            db.learn(source_collision)
        assert (
            db.learn(learn_event({"kind": "entity", "id": "before-failure", "label": "Before"}))
            == 1
        )


def test_writer_is_not_evidence_author_or_verified_truth():
    data = fixture()
    with KnowledgeService(":memory:") as service:
        client = service.client("team", data["writers"]["A"])
        client.learn(data["batches"]["A"])
        event = client.history()[-1]
        assert event.reported_confidence == Decimal("0.99")
        assert event.verification.status == "reported"
        assert event.payload.modality == "asserted"
        assert event.authority.authority_id == "reported:budget-owner"
        assert (
            client.snapshot(valid_at="2026-01-05T00:00:00Z").evidence["e:a"].author_label
            == "Finance Director"
        )
        with pytest.raises(NotImplementedError):
            service.call("verify", namespace="team")
        forged = copy.deepcopy(data["batches"]["A"][0])
        forged["writer"] = {"id": "another", "type": "human"}
        with pytest.raises(ValueError, match="writer differs"):
            client.learn(forged)
    with pytest.raises(ValidationError):
        Writer(id="agent", type="agent", agent_id="a")  # No execution/run ID.


def test_namespace_routing_and_cross_namespace_references(tmp_path):
    path = tmp_path / "db.duckdb"
    with Paco(path) as db:
        db.learn(learn_event({"kind": "entity", "id": "same", "label": "Default"}))
        with db.in_namespace("other"):
            db.learn(
                learn_event({"kind": "entity", "id": "same", "label": "Other"}, namespace="other")
            )
            assert db.snapshot(valid_at="2026-01-05T00:00:00Z").entities["same"].label == "Other"
            bad = learn_event(
                {
                    "kind": "evidence",
                    "id": "wrong",
                    "source_id": "x",
                    "source_text": "x",
                    "observed_at": "2026-01-01T00:00:00Z",
                }
            )
            with pytest.raises(LedgerError, match="namespace"):
                db.learn(bad)
            ref = learn_event(
                {
                    "kind": "identity",
                    "id": "cross",
                    "left": "same",
                    "right": "not-local",
                    "relation": "same_as",
                    "evidence_refs": ["not-local-evidence"],
                },
                namespace="other",
            )
            with pytest.raises(LedgerError, match="Missing"):
                db.learn(ref)
            assert len(db.history()) == 1
        assert db.namespace == "default"
        assert db.snapshot(valid_at="2026-01-05T00:00:00Z").entities["same"].label == "Default"
    with Paco(path, namespace="other", read_only=True) as db:
        assert db.history()[0].namespace == "other"


def test_single_owner_and_independent_concurrent_clients(tmp_path):
    path = tmp_path / "owner.duckdb"
    with KnowledgeService(path) as service:
        with pytest.raises(WriterBusy):
            Paco(path)

        def contribute(i):
            client = service.client(
                "team",
                {"id": f"writer:{i}", "type": "agent", "agent_id": f"agent:{i}", "run_id": "run:1"},
            )
            event = learn_event(
                {"kind": "entity", "id": f"e:{i}", "label": f"Entity {i}"}, namespace="team"
            )
            event.pop("writer")
            return client.learn(event)

        with ThreadPoolExecutor(max_workers=4) as pool:
            assert list(pool.map(contribute, range(12))) == [1] * 12
        assert len(service.call("history", namespace="team")) == 12
        process = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import sys; from paco.ledger import Paco; from paco.ownership import WriterBusy;\n"
                "try: Paco(sys.argv[1])\nexcept WriterBusy: sys.exit(17)\n",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert process.returncode == 17, process.stderr
    assert not service._thread.is_alive()
    with Paco(path) as db:
        assert db.history() == ()


@pytest.mark.parametrize("operation", ["recall", "resolve", "compute", "verify", "trace"])
def test_reserved_agent_operations_are_explicitly_unsupported(operation):
    with Paco() as db:
        with pytest.raises(NotImplementedError):
            getattr(db, operation)()


def test_semantic_equivalence_is_reviewed_typed_and_reversible():
    with Paco() as db:
        semantic_base(db, category="measure")
        before_contracts = db.snapshot(valid_at="2026-01-05T00:00:00Z").contracts
        db.learn(semantic("suggested", "a:1", "b:1", confirmed=False))
        assert db.semantics().class_of["a:1"] != "b:1"
        db.learn(semantic("eq", "a:1", "b:1"))
        assert db.semantics().class_of["a:1"] == db.semantics().class_of["b:1"]
        checkpoint = db.history()[-1].id
        with pytest.raises(LedgerError, match="Unsupported semantic equivalence"):
            db.learn(semantic("usd", "b:1", "c:1"))
        with pytest.raises(LedgerError, match="incompatible_with"):
            db.learn(semantic("incompatible", "a:1", "b:1", "incompatible_with"))
        db.learn(
            learn_event(
                {
                    "kind": "retraction",
                    "id": "undo",
                    "target_kind": "semantic",
                    "target_id": "eq",
                    "evidence_refs": ["e"],
                }
            )
        )
        assert db.semantics().class_of["a:1"] != db.semantics().class_of["b:1"]
        assert (
            db.semantics(through_event_id=checkpoint).class_of["a:1"]
            == db.semantics(through_event_id=checkpoint).class_of["b:1"]
        )
        assert db.snapshot(valid_at="2026-01-05T00:00:00Z").contracts == before_contracts


def test_specialization_relatedness_and_labels_do_not_form_equivalence_classes():
    with Paco() as db:
        semantic_base(db)
        db.learn(semantic("broad", "a:1", "b:1", "broader_than"))
        db.learn(semantic("narrow", "c:1", "b:1", "narrower_than"))
        db.learn(semantic("related", "a:1", "c:1", "related_to"))
        assert len(db.semantics().classes) == 3
        with pytest.raises(LedgerError, match="Specialization"):
            db.learn(semantic("collapse", "a:1", "b:1"))
        with pytest.raises(LedgerError, match="cycle"):
            db.learn(semantic("cycle", "c:1", "a:1", "broader_than"))


def test_proposal_states_do_not_follow_concept_approval_and_failures_are_atomic(tmp_path):
    data = fixture()
    with KnowledgeService(tmp_path / "db.duckdb") as service:
        for key in ("A", "B", "C"):
            service.client("team", data["writers"][key]).learn(data["batches"][key])
        checkpoint = service.call("history", namespace="team")[-1].id
        reviewer = service.client("team", HUMAN)
        events = dimension_events(checkpoint)
        forged = copy.deepcopy(events[:2])
        forged[1]["payload"]["evidence_refs"] = ["e:a"]
        with pytest.raises(LedgerError, match="evidence links"):
            reviewer.learn(forged)
        assert (
            service.call(
                "snapshot", namespace="team", valid_at="2026-01-05T00:00:00Z"
            ).concept_versions
            == {}
        )
        reviewer.learn(events[:2])
        states = service.call("definitions", namespace="team")
        assert states.states == {"industry:definition:1": "candidate"}
        assert not states.approved
        reviewer.learn(events[2])
        old = service.call("definitions", namespace="team")
        assert old.states["industry:definition:1"] == "accepted"
        reviewer.learn(dimension_events(checkpoint, version=2))
        current = service.call("definitions", namespace="team")
        assert current.states["industry:definition:1"] == "superseded"
        assert current.states["industry:definition:2"] == "accepted"
        assert old.states["industry:definition:1"] == "accepted"  # Historical result is immutable.


def test_shape_proposal_uses_actual_discovery_and_has_rejected_terminal_state():
    data = fixture()
    with KnowledgeService(":memory:") as service:
        service.client("team", data["writers"]["A"]).learn(data["batches"]["A"])
        result = service.call("emerge", namespace="team", valid_at="2026-01-05T00:00:00Z")
        candidate = result.shapes[0]
        checkpoint = service.call("history", namespace="team")[-1].id
        proposal = {
            "kind": "definition",
            "id": "shape:1",
            "family_id": "observed-shape",
            "version": 1,
            "definition_kind": "shape",
            "support_fact_ids": list(candidate.support_fact_ids),
            "source_checkpoint_id": checkpoint,
            "valid_at": "2026-01-05T00:00:00Z",
            "evidence_refs": list(candidate.evidence_ids),
            "shape": {
                "key": "observed-shape",
                "positions": [
                    {"key": p.key, "role": p.role, "type_hint": p.type_hint}
                    for p in candidate.shape.positions
                ],
            },
        }
        reviewer = service.client("team", HUMAN)
        reviewer.learn(review_event("event:shape", 2, proposal))
        rejected = {
            "kind": "definition_decision",
            "id": "reject:shape",
            "definition_id": "shape:1",
            "state": "rejected",
            "rationale": "Synthetic rejection",
            "evidence_refs": ["e:a"],
        }
        reviewer.learn(review_event("event:reject", 2, rejected))
        assert service.call("definitions", namespace="team").states["shape:1"] == "rejected"
        with pytest.raises(LedgerError, match="Terminal"):
            reviewer.learn(
                review_event(
                    "event:accept", 2, {**rejected, "id": "accept:shape", "state": "accepted"}
                )
            )


@pytest.mark.parametrize(
    "change",
    [
        {"grain": ["organization"]},
        {"aggregation": "COUNT"},
        {"scope": "different-scope"},
        {"value_kind": "scalar"},
    ],
)
def test_equivalence_never_erases_analytical_signature_changes(change):
    with Paco() as db:
        semantic_base(db, category="measure")
        original = db.snapshot(valid_at="2026-01-05T00:00:00Z").concept_versions["b:1"]
        payload = original.model_dump(mode="json")
        payload.update(
            id="b:2", version=2, previous_id="b:1", definition="Revised explicit meaning", **change
        )
        db.learn(learn_event(payload))
        with pytest.raises(LedgerError, match="Unsupported semantic equivalence"):
            db.learn(semantic("bad-signature", "a:1", "b:2"))
        assert db.snapshot(valid_at="2026-01-05T00:00:00Z").concept_versions["b:1"] == original


def test_incompatible_semantics_blocks_indirect_union_and_bad_versions_fail():
    with Paco() as db:
        semantic_base(db)
        db.learn(semantic("ab", "a:1", "b:1"))
        db.learn(semantic("not-bc", "b:1", "c:1", "incompatible_with"))
        with pytest.raises(LedgerError, match="incompatible_with"):
            db.learn(semantic("ac", "a:1", "c:1"))
        version = (
            db.snapshot(valid_at="2026-01-05T00:00:00Z")
            .concept_versions["a:1"]
            .model_dump(mode="json")
        )
        version.update(id="a:3", version=3, previous_id="a:1")
        with pytest.raises(LedgerError, match="contiguous"):
            db.learn(learn_event(version))


def test_loopback_learn_transport_has_explicit_errors_and_shutdown():
    from threading import Thread
    from urllib.error import HTTPError, URLError
    from urllib.request import ProxyHandler, Request, build_opener

    from paco.shared import loopback_server

    with KnowledgeService(":memory:") as service:
        try:
            server = loopback_server(service, port=0)
        except PermissionError as exc:
            pytest.skip(f"Local socket binding unavailable: {exc}")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            opener = build_opener(ProxyHandler({}))
            data = {
                "namespace": "http-team",
                "writer": HUMAN,
                "events": {
                    "id": "event:http",
                    "recorded_at": "2026-01-01T00:00:00Z",
                    "transaction_id": "http",
                    "payload": {"kind": "entity", "id": "http", "label": "HTTP"},
                },
            }

            def post(path, body):
                try:
                    return opener.open(
                        Request(
                            url + path,
                            data=json.dumps(body).encode(),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        ),
                        timeout=5,
                    )
                except URLError as exc:
                    cause = exc.reason
                    if getattr(cause, "winerror", None) == 10013 or getattr(
                        cause, "errno", None
                    ) in (1, 13):
                        pytest.skip("Loopback sockets denied; protocol tested without sockets")
                    raise

            for expected in (1, 0):
                with post("/learn", data) as response:
                    assert json.load(response)["inserted_events"] == expected
            data["events"]["payload"]["label"] = "Collision"
            with pytest.raises(HTTPError) as collision:
                post("/learn", data)
            assert collision.value.code == 409
            collision.value.close()
            with pytest.raises(HTTPError) as missing:
                post("/compute", {})
            assert missing.value.code == 501
            missing.value.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        assert not thread.is_alive()


def test_legacy_schema_migration_preserves_original_json_and_replay_keys(tmp_path):
    import duckdb

    path = tmp_path / "legacy.duckdb"
    data = fixture()["batches"]["A"]
    raw = []
    for event in data:
        event = copy.deepcopy(event)
        for field in (
            "source_event_id",
            "idempotency_key",
            "authority",
            "verification",
            "reported_confidence",
        ):
            event.pop(field, None)
        raw.append(event)
    with Paco(path) as db:
        db.ingest_json(raw)
    with duckdb.connect(str(path)) as con:
        for sequence, body in con.execute(
            "SELECT sequence,body FROM events ORDER BY sequence"
        ).fetchall():
            value = json.loads(body)
            for field in (
                "namespace",
                "writer",
                "source_event_id",
                "idempotency_key",
                "authority",
                "verification",
                "reported_confidence",
            ):
                value.pop(field, None)
            con.execute("UPDATE events SET body=? WHERE sequence=?", [json.dumps(value), sequence])
        con.execute("DROP TABLE event_keys")
        con.execute("DROP TABLE source_keys")
        con.execute("DROP TABLE main.paco_namespaces")
        con.execute("UPDATE paco_schema SET version=2")
        original = con.execute("SELECT body FROM events ORDER BY sequence").fetchall()
    with Paco(path, read_only=True) as db:
        assert db.history()[0].writer is None
    with Paco(path) as db:
        assert db.ingest_json(raw) == 0
    with duckdb.connect(str(path)) as con:
        assert con.execute("SELECT body FROM events ORDER BY sequence").fetchall() == original
        assert con.execute("SELECT version FROM paco_schema").fetchone() == (3,)
        assert con.execute("SELECT count(*) FROM event_keys").fetchone()[0] == len(raw)


def test_http_protocol_dispatch_without_network_connections():
    from io import BytesIO

    from paco.shared import http_handler

    class RequestSocket:
        def __init__(self, request):
            self.request = BytesIO(request)
            self.response = BytesIO()

        def makefile(self, *args):
            return self.request

        def sendall(self, data):
            self.response.write(data)

        def settimeout(self, *args):
            pass

    with KnowledgeService(":memory:") as service:
        handler = http_handler(service)
        data = {
            "namespace": "protocol",
            "writer": HUMAN,
            "events": {
                "id": "event:protocol",
                "recorded_at": "2026-01-01T00:00:00Z",
                "transaction_id": "protocol",
                "payload": {"kind": "entity", "id": "protocol", "label": "Protocol"},
            },
        }

        def request(path, payload, *, origin=None):
            body = json.dumps(payload).encode()
            head = (
                f"POST {path} HTTP/1.0\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n"
            )
            if origin:
                head += f"Origin: {origin}\r\n"
            connection = RequestSocket((head + "\r\n").encode() + body)
            handler(connection, ("127.0.0.1", 1), object())
            headers, result = connection.response.getvalue().split(b"\r\n\r\n", 1)
            return int(headers.split()[1]), json.loads(result)

        assert request("/learn", data) == (200, {"namespace": "protocol", "inserted_events": 1})
        assert request("/learn", data)[1]["inserted_events"] == 0
        data["events"]["payload"]["label"] = "Conflict"
        assert request("/learn", data)[0] == 409
        assert request("/compute", {})[0] == 501
        assert request("/learn", data, origin="https://untrusted.invalid")[0] == 409
