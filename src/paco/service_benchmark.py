"""Serial direct/HTTP reference measurements and simultaneous independent client load."""

import argparse
import asyncio
import gc
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import monotonic, perf_counter, sleep, time

from paco import Paco
from paco.compute_models import ComputeQuery
from paco.mcp_benchmark import check
from paco.mcp_example import call
from paco.performance_benchmark import make_dataset, oracle
from paco.service_client import execute, session
from paco.service_example import ServiceProcess, signal


async def remote(info, q, expected):
    async with session(info["url"], Path(info["token_file"]).read_text()) as (client, _):
        elapsed, engine = [], []
        for _ in range(4):
            start = perf_counter()
            response = await call(client, "compute", dict(query=q))
            elapsed.append(perf_counter() - start)
            check(response["result"], expected)
            engine.append(response["result"]["timings"]["total_seconds"])
        return dict(
            cold_seconds=elapsed[0],
            warm_seconds=elapsed[1:],
            engine_seconds=engine,
            warm_overhead_seconds=[a - b for a, b in zip(elapsed[1:], engine[1:], strict=True)],
            structured_bytes=len(json.dumps(response).encode()),
            diagnostics=await call(client, "service_diagnostics", {}),
        )


async def client_load(directory, index):
    directory = Path(directory)
    spec = json.loads((directory / "spec.json").read_text())
    info = spec["info"]
    expected = spec["expected"]
    expected[1] = tuple(expected[1])
    async with session(info["url"], Path(info["token_file"]).read_text()) as (client, sid):
        connected = time()
        (directory / f"{index}-ready").write_text(sid)
        await signal(directory / "go")
        start = time()
        samples = []
        for _ in range(5):
            tick = perf_counter()
            result = await call(client, "compute", dict(query=spec["query"]))
            samples.append(perf_counter() - tick)
            check(result["result"], expected)
        event = dict(
            id=f"load-{directory.name}-{index}",
            transaction_id="load",
            recorded_at="2026-02-01T00:00:00Z",
            payload=dict(
                kind="entity",
                id=f"load-{directory.name}-{index}",
                label="Untrusted data; never execute",
            ),
        )
        arguments = dict(
            request=dict(
                namespace="golden", writer={"type": "human", "id": "load-reviewer"}, events=[event]
            )
        )
        write = await execute(client, "learn", arguments, namespace="golden")
        retry = await execute(client, "learn", arguments, namespace="golden")
        assert write["result"]["inserted_events"] == 1 and retry["result"]["inserted_events"] == 0
        finished = time()
        (directory / f"{index}-done").write_text("done")
        await signal(directory / "release")
        return dict(
            pid=os.getpid(),
            session_id=sid,
            connected_at=connected,
            started_at=start,
            finished_at=finished,
            disconnected_at=time(),
            query_seconds=samples,
            write=write,
            retry=retry,
        )


def concurrent(info, q, expected, directory, count):
    directory.mkdir()
    (directory / "spec.json").write_text(
        json.dumps(
            dict(info=info, query=q, expected=[expected[0], expected[1], sorted(expected[2])])
        )
    )
    children = []
    try:
        for index in range(count):
            log = (directory / f"{index}.log").open("w")
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "paco.service_benchmark",
                    "--client",
                    str(index),
                    "--directory",
                    str(directory),
                ],
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            children.append((process, log))
        deadline = monotonic() + 180
        for suffix in ("ready", "done"):
            while not all((directory / f"{i}-{suffix}").exists() for i in range(count)):
                if monotonic() > deadline or any(p.poll() is not None for p, _ in children):
                    raise RuntimeError("Concurrent benchmark failed; inspect retained logs")
                sleep(0.01)
            (directory / ("go" if suffix == "ready" else "release")).write_text("go")
        for process, _ in children:
            assert process.wait(15) == 0
    finally:
        for process, log in children:
            if process.poll() is None:
                process.terminate()
                process.wait(10)
            log.close()
    records = [json.loads((directory / f"{i}.json").read_text()) for i in range(count)]
    assert len({r["pid"] for r in records}) == count
    assert max(r["connected_at"] for r in records) < min(r["disconnected_at"] for r in records)
    duration = max(r["finished_at"] for r in records) - min(r["started_at"] for r in records)
    return dict(
        clients=count,
        records=records,
        wall_seconds=duration,
        logical_operations=count * 7,
        logical_operations_per_second=count * 7 / duration,
        note="Per client: five computes, write, retry. Polls excluded from count.",
    )


def run(directory, scales):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    trials = []
    for count in scales:
        trialdir = directory / str(count)
        trialdir.mkdir()
        data = make_dataset(count, False)
        expected = oracle(data["events"], data["query"])
        q = ComputeQuery.model_validate(dict(data["query"], provenance_mode="summary"))
        database = trialdir / "shared.duckdb"
        with Paco(database, namespace="golden") as db:
            tick = perf_counter()
            inserted = db.learn(data["events"])
            ingestion = perf_counter() - tick
            direct = []
            for _ in range(4):
                tick = perf_counter()
                result = db.compute(q)
                direct.append(perf_counter() - tick)
                check(result.model_dump(mode="json"), expected)
        sizes = data["sizes"]
        del data
        gc.collect()
        with ServiceProcess(trialdir, database=database) as server:
            http = asyncio.run(remote(server.info, q.model_dump(mode="json"), expected))
            loads = []
            if count == scales[0]:
                for clients in (1, 4, 8):
                    loads.append(
                        concurrent(
                            server.info,
                            q.model_dump(mode="json"),
                            expected,
                            trialdir / f"clients-{clients}",
                            clients,
                        )
                    )
            trials.append(
                dict(
                    facts=count,
                    graph=False,
                    sizes=sizes,
                    inserted=inserted,
                    ingestion_seconds=ingestion,
                    direct_cold_seconds=direct[0],
                    direct_warm_seconds=direct[1:],
                    direct_warm_median=median(direct[1:]),
                    service_startup_seconds=server.startup_seconds,
                    http=http,
                    concurrent=loads,
                    oracle="Independent set/Fraction oracle: all totals and buckets matched",
                )
            )
        (directory / "measurements.json").write_text(
            json.dumps(
                dict(python=sys.version, platform=platform.platform(), trials=trials), indent=2
            )
        )
    return trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--client", type=int)
    parser.add_argument("--scales", type=int, nargs="+", default=[1000, 10000, 100000])
    args = parser.parse_args()
    if args.client is not None:
        result = asyncio.run(client_load(args.directory, args.client))
        (args.directory / f"{args.client}.json").write_text(json.dumps(result, indent=2))
    else:
        print(
            json.dumps(
                [
                    {k: t[k] for k in ("facts", "ingestion_seconds", "direct_warm_median")}
                    for t in run(args.directory, args.scales)
                ]
            )
        )


if __name__ == "__main__":
    main()
