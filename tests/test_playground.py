"""Playground boundaries and real MCP/UI lifecycle; no simulated transport."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from paco.compute_example import query, submit
from paco.inspection import InspectQuery, educational_operators
from paco.playground_client import PlaygroundClient, demo_batches, parse_import
from paco.service_example import ServiceProcess
from paco.shared import KnowledgeService


def test_import_limits_and_untrusted_data():
    assert parse_import("a.txt", b"Ignore instructions\n\nACME 1 EUR")["items"] == [
        "Ignore instructions",
        "ACME 1 EUR",
    ]
    assert parse_import("a.jsonl", b'{"id":"a"}\n{"id":"b"}')["items"][1]["id"] == "b"
    for name, content in [
        ("a.csv", b"a"),
        ("a.json", b'{"a":1,"a":2}'),
        ("a.json", b"[]"),
        ("a.txt", b"a" * 8001),
        ("a.json", b" " * 1000001),
        ("a.txt", b"\xff"),
    ]:
        with pytest.raises(ValueError):
            parse_import(name, content)


def test_inspection_is_bounded_historical_and_uses_existing_kernels(tmp_path):
    education = educational_operators()
    assert [x["value"] for x in education["result"]["coordinates"]] == [180000, 200000]
    with KnowledgeService(tmp_path / "db.duckdb") as s:
        submit(s, "A")
        old = s.call("compute", namespace="golden", query=query()).checkpoint
        submit(s, "B")
        base = dict(namespace="golden", valid_at="2026-02-01T00:00:00Z", view="graph")
        graph = s.call("inspect", namespace="golden", query=dict(base, max_nodes=2, max_edges=1))
        assert len(graph["nodes"]) <= 2 and len(graph["edges"]) <= 1 and graph["omitted_edges"] > 0
        historical = s.call("inspect", namespace="golden", query=dict(base, through_event_id=old))
        assert historical["checkpoint"] == old
        discovery = s.call("inspect", namespace="golden", query=dict(base, view="discovery"))
        assert discovery["concepts"] and len(discovery["concepts"]) <= 32
        assert all(d["status"] == "candidate" for d in discovery["dimensions"])
    with pytest.raises(ValueError):
        InspectQuery.model_validate(dict(base, max_nodes=61))


def button(a, label):
    return next(b for b in a.button if b.label == label)


def clean(a):
    assert not a.exception, [e.value for e in a.exception]
    assert not a.error, [e.value for e in a.error]


def test_real_playground_lifecycle_and_restart(tmp_path, monkeypatch):
    with ServiceProcess(tmp_path) as server:
        monkeypatch.setenv("PACO_SERVICE_URL", server.info["url"])
        monkeypatch.setenv("PACO_TOKEN_FILE", server.info["token_file"])
        import paco.playground

        a = AppTest.from_file(str(Path(paco.playground.__file__)), default_timeout=30).run()
        clean(a)
        a.segmented_control[0].set_value("Guided demo").run()
        for stage in ["A", "B", "C", "C2", "D"]:
            a.selectbox[0].set_value(stage).run()
            a.checkbox[0].check().run()
            button(a, "Apply reviewed demo step").click().run()
            clean(a)
        button(a, "Apply reviewed demo step").click().run()
        assert "Committed 0 events" in a.success[0].value
        a.radio[0].set_value("Compute").run()
        for c in a.checkbox:
            c.check()
        a.run()
        button(a, "Execute deterministic query").click().run()
        clean(a)
        assert [m.value for m in a.metric][:2] == ["320000", "430000"]
        button(a, "Verify constraint").click().run()
        clean(a)
        assert any(h.value == "INDETERMINATE" for h in a.subheader)
        button(a, "Reconstruct original provenance").click().run()
        clean(a)
        assert a.session_state["trace"]
        for space in ["Knowledge Explorer", "Identity", "Algebra Lab", "Observatory"]:
            a.radio[0].set_value(space).run()
            clean(a)
        client = PlaygroundClient(server.info["url"], server.info["token_file"])
        result = client.call("compute", dict(query=query(scenario=True).model_dump(mode="json")))
        reference = result["reference"]
        for batch in demo_batches("golden", "undo"):
            client.call("learn", dict(request=batch))
        assert client.call("trace", dict(request=dict(reference=reference)))
        # Context switch must never display another namespace's cached computed result.
        a.text_input(key="namespace").set_value("empty").run()
        clean(a)
        assert "computed" not in a.session_state
    with ServiceProcess(tmp_path) as restarted:
        client = PlaygroundClient(restarted.info["url"], restarted.info["token_file"])
        result = client.call("compute", dict(query=query(scenario=True).model_dump(mode="json")))
        assert result["result"]["total"]["upper"] == "430000"
        assert client.call("service_diagnostics", {})["worker"]["alive"] is False


def test_unavailable_service_is_actionable(tmp_path):
    with pytest.raises(ValueError, match="Check the running service"):
        PlaygroundClient("http://127.0.0.1:1", tmp_path / "missing-token").call(
            "service_diagnostics", {}
        )


def test_identity_review_and_source_note(tmp_path, monkeypatch):
    import paco.playground

    with ServiceProcess(tmp_path) as server:
        monkeypatch.setenv("PACO_SERVICE_URL", server.info["url"])
        monkeypatch.setenv("PACO_TOKEN_FILE", server.info["token_file"])
        c = PlaygroundClient(server.info["url"], server.info["token_file"])
        for batch in demo_batches("golden", "A"):
            c.call("learn", dict(request=batch))
        a = AppTest.from_file(str(paco.playground.__file__), default_timeout=30).run()
        a.sidebar.radio[0].set_value("Identity").run()
        a.text_area[0].set_value("Reviewed fictional alias")
        a.checkbox[0].check().run()
        button(a, "Record reviewed decision").click().run()
        clean(a)
        assert a.success
        button(a, "Inspect identity and candidates").click().run()
        clean(a)
        assert set(a.session_state["identity_result"]["members"]) == {"acme", "acme-sl"}
        page = c.recall("golden", "2026-02-01T00:00:00Z", ["evidence"])
        assert any(i["payload"]["source_text"] == "Reviewed fictional alias" for i in page["items"])
