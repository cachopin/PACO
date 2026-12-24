"""Official MCP over actual loopback sockets with a separately owned ledger process."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep

import httpx
import pytest

from paco.mcp_example import call
from paco.service_cli import control
from paco.service_client import execute, session, submit, wait
from paco.service_example import (
    NAMESPACE,
    REVIEWER,
    TIME,
    foundation,
    learn,
    query,
    structured_records,
)


@pytest.fixture
def service(tmp_path):
    ready = tmp_path / "ready.json"
    log = (tmp_path / "server.log").open("w")
    process = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("service_fixture.py")),
            str(tmp_path / "db.duckdb"),
            str(ready),
        ],
        stdout=log,
        stderr=log,
    )
    try:
        deadline = monotonic() + 40
        while monotonic() < deadline:
            assert process.poll() is None, (tmp_path / "server.log").read_text()
            if ready.exists():
                info = json.loads(ready.read_text())
                try:
                    control(info["url"], info["token_file"], "/ready")
                    break
                except OSError:
                    pass
            sleep(0.05)
        else:
            pytest.fail("Server readiness timeout")
        yield info
        control(info["url"], info["token_file"], "/shutdown", "POST")
        assert process.wait(20) == 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(10)
        log.close()


def test_real_transport_isolation_queue_failure_disconnect(service):
    async def scenario():
        token = Path(service["token_file"]).read_text()
        async with (
            session(service["url"], token) as (a, aid),
            session(service["url"], token) as (b, bid),
        ):
            assert aid != bid
            assert len((await a.list_tools()).tools) == 10

            class Collector:
                def learn(self, records):
                    self.records = records

            collector = Collector()
            foundation(collector)
            await call(
                a,
                "learn",
                dict(request=dict(namespace=NAMESPACE, writer=REVIEWER, events=collector.records)),
            )
            await learn(a, structured_records())
            q = dict(query=query())
            assert (await call(a, "compute", q))["result"]["total"]["lower"] == "200000"
            slow = await submit(a, "model_warmup", {})
            while slow["state"] == "queued":
                await asyncio.sleep(0.01)
                slow = await call(
                    a, "request_status", dict(namespace="default", identifier=slow["id"])
                )
            queued = [await submit(a, "model_warmup", {}) for _ in range(4)]
            assert all(x["state"] == "queued" for x in queued)
            assert (await submit(a, "model_warmup", {}))["state"] == "rejected"
            cancelled = await call(
                a, "request_cancel", dict(namespace="default", identifier=queued[0]["id"])
            )
            assert cancelled["state"] == "cancelled"
            for item in queued[1:]:
                await call(a, "request_cancel", dict(namespace="default", identifier=item["id"]))
            running = await call(
                a, "request_cancel", dict(namespace="default", identifier=slow["id"])
            )
            assert running["cancellation"] == "running_work_not_interrupted"
            assert (await call(b, "compute", q))["result"]["total"]["lower"] == "200000"
            assert (
                await call(a, "request_status", dict(namespace="default", identifier=slow["id"]))
            )["state"] == "running"
            with pytest.raises(TimeoutError):
                await wait(a, slow, timeout=0.001)
            assert (await wait(a, slow))["state"] == "completed"
            failed = await wait(a, await submit(a, "model_embed", dict(texts=["controlled crash"])))
            assert failed["state"] == "failed" and "worker" in failed["error"]
            assert (await call(b, "compute", q))["result"]["total"]["lower"] == "200000"
            recovered = await execute(a, "model_warmup", {})
            assert recovered["result"]["worker"]["pid"] != service["pid"]
            writes = await asyncio.gather(
                learn(a, structured_records()), learn(b, structured_records())
            )
            assert all(r["inserted_events"] == 0 for r in writes)
            # Cross-namespace access cannot be smuggled in the typed payload.
            malformed = await a.call_tool(
                "request_submit",
                dict(request=dict(namespace="other", operation="compute", arguments=q)),
            )
            assert malformed.isError
            assert (await call(b, "recall", dict(query=dict(namespace="other", valid_at=TIME))))[
                "items"
            ] == []
        # Both sessions disconnect; a fresh independent session sees durable shared data.
        async with session(service["url"], token) as (fresh, _):
            assert (await call(fresh, "compute", q))["result"]["total"]["lower"] == "200000"
        from paco.ledger import Paco

        with pytest.raises(Exception, match="writer|owner|lock|used"):
            Paco(service["database"])

    asyncio.run(scenario())


def test_local_safeguards_and_malformed_requests(service):
    token = Path(service["token_file"]).read_text()
    with httpx.Client(base_url=service["url"], trust_env=False) as http:
        assert http.get("/health").status_code == 401
        auth = {"Authorization": "Bearer " + token}
        assert http.get("/health", headers=auth).status_code == 200
        assert http.get("/health", headers={**auth, "Host": "attacker.example"}).status_code == 403
        assert (
            http.get("/health", headers={**auth, "Origin": "http://localhost"}).status_code == 403
        )
        assert http.post("/mcp", headers=auth, content=b"x" * 2_000_001).status_code == 413
        malformed = http.post(
            "/mcp",
            headers={
                **auth,
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            content=b"{",
        )
        assert malformed.status_code == 400
        assert http.get("/ready", headers=auth).status_code == 200


def test_native_deadline_and_recovery(service):
    async def scenario():
        async with session(service["url"], Path(service["token_file"]).read_text()) as (client, _):
            timed_out = await wait(
                client, await submit(client, "model_warmup", {"targets": ["embedding"]})
            )
            assert timed_out["state"] == "failed" and "deadline" in timed_out["error"]
            assert (await call(client, "recall", {"query": {"valid_at": TIME}}))["items"] == []
            assert (await execute(client, "model_warmup", {}))["state"] == "completed"
            diagnostic = await call(client, "service_diagnostics", {})
            assert diagnostic["worker"]["generation"] == 2

    asyncio.run(scenario())


def test_session_capacity_and_token_reuse(service):
    from contextlib import AsyncExitStack

    from paco.service_http import access_token

    assert access_token(service["token_file"]) == Path(service["token_file"]).read_text()

    async def scenario():
        token = Path(service["token_file"]).read_text()
        async with AsyncExitStack() as stack:
            sessions = [
                await stack.enter_async_context(session(service["url"], token)) for _ in range(16)
            ]
            assert len({sid for _, sid in sessions}) == 16
            with pytest.raises(ExceptionGroup):
                async with session(service["url"], token):
                    pytest.fail("Session limit was not enforced")
        async with session(service["url"], token) as (client, _):
            assert (await call(client, "service_diagnostics", {}))["ready"]

    asyncio.run(scenario())
