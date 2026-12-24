"""Real independent HTTP MCP clients sharing one owner and one local inference worker."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import monotonic, perf_counter, sleep, time

from paco.mcp_example import call
from paco.semantic_example import NAMESPACE, REVIEWER, TIME, foundation, query
from paco.semantic_models import Approval, Binding, Proposal, Source
from paco.service_cli import control
from paco.service_client import execute, session, submit, wait


class ServiceProcess:
    def __init__(self, directory, *, registry=None, database=None, extra=()):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database = Path(database or self.directory / "shared.duckdb").resolve()
        self.ready = self.directory / "ready.json"
        self.ready.unlink(missing_ok=True)
        self.log = (self.directory / "server.log").open("a", encoding="utf-8")
        command = [
            sys.executable,
            "-m",
            "paco",
            "service",
            "start",
            "--database",
            str(self.database),
            "--port",
            "0",
            "--ready-file",
            str(self.ready),
        ]
        if registry:
            command += ["--registry", str(Path(registry).resolve())]
        command += list(extra)
        start = perf_counter()
        self.process = subprocess.Popen(
            command,
            stdout=self.log,
            stderr=self.log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        deadline = monotonic() + 60
        while monotonic() < deadline:
            if self.process.poll() is not None:
                self.log.close()
                raise RuntimeError(
                    f"Service exited {self.process.returncode}; "
                    f"inspect server.log in {self.directory}"
                )
            if self.ready.exists():
                try:
                    self.info = json.loads(self.ready.read_text())
                    control(self.info["url"], self.info["token_file"], "/ready")
                    self.startup_seconds = perf_counter() - start
                    return
                except (OSError, ValueError):
                    pass
            sleep(0.05)
        self.process.terminate()
        self.process.wait(10)
        self.log.close()
        raise TimeoutError("Service readiness deadline exceeded")

    def close(self):
        if self.process.poll() is None:
            control(self.info["url"], self.info["token_file"], "/shutdown", "POST")
            self.process.wait(30)
        self.log.close()
        if self.process.returncode:
            raise RuntimeError(f"Service shutdown failed: {self.process.returncode}")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def events(records):
    return [
        dict(id=r["id"] + ":event", transaction_id="service-demo", recorded_at=TIME, payload=r)
        for r in records
    ]


def structured_records():
    return [
        dict(
            kind="fact",
            id="orion-base",
            contract_id="budget-contract",
            scope="golden-projects",
            grain_key={"organization": "orion", "project": "base"},
        ),
        dict(
            kind="claim",
            id="orion-200",
            fact_id="orion-base",
            subject_ref={"kind": "entity", "id": "orion"},
            predicate_ref="budget",
            value="200000",
            unit="EUR",
            modality="asserted",
            valid_from=TIME,
            evidence_refs=["review-evidence"],
        ),
    ]


async def learn(client, records, writer=REVIEWER):
    return await call(
        client,
        "learn",
        dict(request=dict(namespace=NAMESPACE, writer=writer, events=events(records))),
    )


async def signal(path, timeout=240):
    deadline = monotonic() + timeout
    while not path.exists():
        if monotonic() > deadline:
            raise TimeoutError(f"Demo barrier not reached: {path.name}")
        await asyncio.sleep(0.02)


async def agent(info, directory, role):
    directory = Path(directory)
    token = Path(info["token_file"]).read_text()
    async with session(info["url"], token) as (client, sid):
        started = time()
        (directory / f"{role}-ready").write_text(sid)
        await signal(directory / "go")
        output = dict(role=role, pid=os.getpid(), session_id=sid, connected_at=started)
        if role == "A":
            source = Source(
                id="agent-a-source",
                text="ACME has a budget of 100k euros.",
                language="en",
                namespace=NAMESPACE,
                writer={"type": "agent", "id": "A", "agent_id": "A", "run_id": "service-demo"},
                observed_at=TIME,
                recorded_at=TIME,
            )
            receipt = await submit(
                client,
                "semantic_compile",
                dict(source=source.model_dump(mode="json")),
                namespace=NAMESPACE,
            )
            while receipt["state"] == "queued":
                await asyncio.sleep(0.02)
                receipt = await call(
                    client, "request_status", dict(namespace=NAMESPACE, identifier=receipt["id"])
                )
            (directory / "inference-active").write_text(receipt["id"])
            finished = await wait(client, receipt)
            assert finished["state"] == "completed", finished
            proposal = Proposal.model_validate(finished["result"]["result"]["proposal"])
            assert len(proposal.extraction.atoms) == 1 and proposal.extraction.atoms[0].amount == 0
            assert proposal.extraction.atoms[0].modality == "asserted"
            approval = Approval(
                proposal_key=proposal.key,
                proposal_digest=proposal.review_digest,
                reviewer="explicit-scripted-fixture-review",
                approved=True,
                bindings=(
                    Binding(
                        atom=0,
                        subject_id="acme",
                        predicate_id="budget",
                        fact_id="acme-base",
                        contract_id="budget-contract",
                        scope="golden-projects",
                        grain_key={"organization": "acme", "project": "base"},
                        valid_from=TIME,
                        correction_note="Reviewer sets validity explicitly; source has no date.",
                    ),
                ),
                note="Explicit fixture review: ACME 100k EUR, independent base project.",
            )
            for role_done in ("B-done", "C-done", "D-query"):
                await signal(directory / role_done)
            args = dict(
                proposal=proposal.model_dump(mode="json"), approval=approval.model_dump(mode="json")
            )
            stale = await wait(
                client, await submit(client, "semantic_commit", args, namespace=NAMESPACE)
            )
            assert stale["state"] == "failed" and "checkpoint changed" in stale["error"], stale
            revalidated = await execute(client, "semantic_revalidate", args, namespace=NAMESPACE)
            proposal = Proposal.model_validate(revalidated["result"]["proposal"])
            approval = approval.model_copy(
                update=dict(proposal_key=proposal.key, proposal_digest=proposal.review_digest)
            )
            args = dict(
                proposal=proposal.model_dump(mode="json"), approval=approval.model_dump(mode="json")
            )
            validated = await execute(client, "semantic_validate", args, namespace=NAMESPACE)
            committed = await execute(client, "semantic_commit", args, namespace=NAMESPACE)
            retry = await execute(client, "semantic_commit", args, namespace=NAMESPACE)
            assert retry["result"]["inserted_events"] == 0
            output.update(
                inference=finished,
                stale_rejected=True,
                validation=validated["result"],
                commit=committed["result"],
                retry=retry["result"],
            )
        else:
            await signal(directory / "inference-active")
            if role == "B":
                start = perf_counter()
                receipt = await execute(
                    client,
                    "learn",
                    dict(
                        request=dict(
                            namespace=NAMESPACE,
                            writer=REVIEWER,
                            events=events(structured_records()),
                        )
                    ),
                    namespace=NAMESPACE,
                )
                retry = await learn(client, structured_records())
                assert retry["inserted_events"] == 0
                output.update(write_seconds=perf_counter() - start, receipt=receipt, retry=retry)
            elif role == "C":
                decision = dict(
                    kind="identity",
                    id="reviewed-acme-alias",
                    left="acme",
                    right="acme-alias",
                    relation="same_as",
                    evidence_refs=["review-evidence"],
                )
                output["write"] = await learn(client, [decision])
            elif role == "D":
                await signal(directory / "B-done")
                job_id = (directory / "inference-active").read_text()
                before = await call(
                    client, "request_status", dict(namespace=NAMESPACE, identifier=job_id)
                )
                query_samples = []
                for _ in range(4):
                    start = perf_counter()
                    computed = await call(client, "compute", dict(query=query()))
                    query_samples.append(perf_counter() - start)
                elapsed = median(query_samples[1:])
                after = await call(
                    client, "request_status", dict(namespace=NAMESPACE, identifier=job_id)
                )
                assert computed["result"]["total"] == {"lower": "200000", "upper": "200000"}
                proof = await call(
                    client, "trace", dict(request=dict(reference=computed["reference"]))
                )
                output.update(
                    query_seconds=elapsed,
                    query_samples_seconds=query_samples,
                    inference_before=before["state"],
                    inference_after=after["state"],
                    computed=computed,
                    proof=proof,
                )
                (directory / "D-query").write_text("done")
        (directory / f"{role}-done").write_text("done")
        await signal(directory / "release")
        output["disconnected_at"] = time()
        return output


async def seed(info):
    class Collector:
        def learn(self, records):
            self.records = records

    collector = Collector()
    foundation(collector)
    async with session(info["url"], Path(info["token_file"]).read_text()) as (client, _):
        # Warm the real nonempty sparse kernel in an isolated benchmark namespace.
        # Empty totals alone do not compile its native numeric path.
        from paco.performance_benchmark import make_dataset

        warm = make_dataset(10, False)
        for event in warm["events"]:
            await call(
                client,
                "learn",
                dict(request=dict(namespace="golden", writer=event["writer"], events=[event])),
            )
        await call(client, "compute", dict(query=dict(warm["query"], provenance_mode="summary")))
        await call(
            client,
            "learn",
            dict(request=dict(namespace=NAMESPACE, writer=REVIEWER, events=collector.records)),
        )
        await call(client, "compute", dict(query=query()))
        cold = await execute(
            client, "model_warmup", {"targets": ["generative", "decision", "embedding"]}
        )
        return cold


async def final_checks(info, directory):
    async with session(info["url"], Path(info["token_file"]).read_text()) as (client, _):
        result = await call(client, "compute", dict(query=query()))
        assert result["result"]["total"] == {"lower": "300000", "upper": "300000"}
        idle = []
        for _ in range(3):
            tick = perf_counter()
            await call(client, "compute", dict(query=query()))
            idle.append(perf_counter() - tick)
        original = json.loads((directory / "A.json").read_text())["inference"]["result"]
        warm_source = original["result"]["proposal"]["source"]
        warm_source["id"] = "warm-repeat-uncommitted"
        warm_compile = await execute(
            client, "semantic_compile", dict(source=warm_source), namespace=NAMESPACE
        )
        assert warm_compile["result"]["worker"]["pid"] == original["worker"]["pid"]
        decision = await execute(
            client,
            "model_decide",
            dict(premise="ACME has a budget.", hypothesis="ACME has a budget."),
        )
        embedding = await execute(
            client, "model_embed", dict(texts=["ACME budget", "presupuesto ACME"])
        )
        assert len(embedding["result"]["result"]["vectors"]) == 2
        old = json.loads((directory / "D.json").read_text())["computed"]
        historical = await call(client, "compute", dict(query=old["reference"]["query"]))
        assert historical["result"]["total"] == old["result"]["total"]
        await learn(
            client,
            [
                dict(
                    kind="claim",
                    id="acme-alternative",
                    fact_id="acme-base",
                    subject_ref={"kind": "entity", "id": "acme"},
                    predicate_ref="budget",
                    value="120000",
                    unit="EUR",
                    modality="asserted",
                    valid_from=TIME,
                    evidence_refs=["review-evidence"],
                )
            ],
        )
        conflict = await call(client, "compute", dict(query=query()))
        assert conflict["result"]["total"] == {"lower": "300000", "upper": "320000"}
        resolved = await call(
            client,
            "resolve",
            dict(query=dict(namespace=NAMESPACE, valid_at=TIME, reference={"id": "acme"})),
        )
        assert set(resolved["members"]) == {"acme", "acme-alias"}
        interrupted_source = dict(warm_source, id="interrupted-uncommitted-source")
        interrupted = await submit(
            client, "semantic_compile", dict(source=interrupted_source), namespace=NAMESPACE
        )
        while interrupted["state"] == "queued":
            await asyncio.sleep(0.02)
            interrupted = await call(
                client, "request_status", dict(namespace=NAMESPACE, identifier=interrupted["id"])
            )
        assert interrupted["state"] == "running"
        await asyncio.sleep(0.2)
        reset_start = perf_counter()
        control(info["url"], info["token_file"], "/worker/reset", "POST")
        interrupted = await wait(client, interrupted)
        reset_seconds = perf_counter() - reset_start
        assert interrupted["state"] == "failed", interrupted
        assert (await call(client, "compute", dict(query=query())))["result"]["total"] == conflict[
            "result"
        ]["total"]
        recovered = await execute(client, "model_warmup", {})
        return dict(
            idle_query_seconds=idle,
            warm_compile=warm_compile,
            advisory_decision=decision,
            embeddings=embedding,
            interrupted_real_inference=interrupted,
            worker_reset_ack_seconds=reset_seconds,
            total=conflict["result"]["total"],
            historical_total=historical["result"]["total"],
            identity=resolved,
            worker_recovery=recovered,
            diagnostics=await call(client, "service_diagnostics", {}),
        )


def run_example(registry, directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    with ServiceProcess(
        directory,
        registry=registry,
        extra=("--decision-model", "nli", "--embedding-model", "embedding"),
    ) as server:
        cold = asyncio.run(seed(server.info))
        children = []
        for role in "ABCD":
            log = (directory / f"{role}.log").open("w")
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "paco.service_example",
                    "--agent",
                    role,
                    "--directory",
                    str(directory),
                ],
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            children.append((role, process, log))
        try:
            deadline = monotonic() + 300
            while not all((directory / f"{role}-ready").exists() for role in "ABCD"):
                if monotonic() > deadline or any(p.poll() is not None for _, p, _ in children):
                    raise RuntimeError("Client startup failed; inspect agent logs")
                sleep(0.05)
            (directory / "go").write_text("go")
            while not all((directory / f"{role}-done").exists() for role in "ABCD"):
                if monotonic() > deadline or any(p.poll() is not None for _, p, _ in children):
                    raise RuntimeError("Client scenario failed; inspect agent logs")
                sleep(0.05)
            (directory / "release").write_text("release")
            for _, process, _ in children:
                assert process.wait(15) == 0
        finally:
            for _, process, log in children:
                if process.poll() is None:
                    process.terminate()
                    process.wait(10)
                log.close()
        agents = [json.loads((directory / f"{role}.json").read_text()) for role in "ABCD"]
        assert len({a["pid"] for a in agents}) == 4 and len({a["session_id"] for a in agents}) == 4
        assert max(a["connected_at"] for a in agents) < min(a["disconnected_at"] for a in agents)
        assert agents[3]["inference_before"] == agents[3]["inference_after"] == "running"
        checks = asyncio.run(final_checks(server.info, directory))
        result = dict(
            startup_seconds=server.startup_seconds, cold_model=cold, agents=agents, checks=checks
        )
    with ServiceProcess(directory, database=server.database) as restarted:

        async def verify_restart():
            async with session(
                restarted.info["url"], Path(restarted.info["token_file"]).read_text()
            ) as (client, _):
                value = await call(client, "compute", dict(query=query()))
                assert value["result"]["total"] == checks["total"]
                return dict(
                    total=value["result"]["total"],
                    diagnostics=await call(client, "service_diagnostics", {}),
                )

        result["restart_without_models"] = asyncio.run(verify_restart())
    (directory / "measurements.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--agent", choices=list("ABCD"))
    args = parser.parse_args()
    if args.agent:
        info = json.loads((args.directory / "ready.json").read_text())
        result = asyncio.run(agent(info, args.directory, args.agent))
        (args.directory / f"{args.agent}.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
    else:
        if not args.registry:
            parser.error("--registry is required for real local inference")
        print(json.dumps(run_example(args.registry, args.directory)["checks"]["total"]))


if __name__ == "__main__":
    main()
