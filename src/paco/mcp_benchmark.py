"""Serial direct-versus-real-MCP measurements with independent numerical oracle."""

import argparse
import asyncio
import gc
import json
import platform
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

from paco import Paco
from paco.compute_models import ComputeQuery
from paco.mcp_example import call, session
from paco.performance_benchmark import make_dataset, oracle


def check(result, expected):
    rows, total, _ = expected
    assert tuple(int(result["total"][k]) for k in ("lower", "upper")) == total
    actual = {}
    for row in result["rows"]:
        bucket = next(iter(row["coordinates"].values()), "__total__")
        actual[bucket] = [int(row["bounds"][k]) for k in ("lower", "upper")]
    assert actual == rows


async def remote(path, q, expected):
    start = perf_counter()
    async with session(path) as client:
        startup = perf_counter() - start
        elapsed, engine = [], []
        for _ in range(4):
            start = perf_counter()
            response = await call(client, "compute", {"query": q.model_dump(mode="json")})
            elapsed.append(perf_counter() - start)
            check(response["result"], expected)
            engine.append(response["result"]["timings"]["total_seconds"])
        size = len(json.dumps(response).encode())
    return dict(
        startup_seconds=startup,
        cold_seconds=elapsed[0],
        warm_seconds=elapsed[1:],
        engine_seconds=engine,
        structured_bytes=size,
        warm_overhead_seconds=[a - b for a, b in zip(elapsed[1:], engine[1:], strict=True)],
    )


def worker(path, count, graph):
    data = make_dataset(count, graph)
    expected = oracle(data["events"], data["query"])
    q = ComputeQuery.model_validate(dict(data["query"], provenance_mode="summary"))
    with Paco(path) as db:
        with db.in_namespace("golden"):
            start = perf_counter()
            inserted = db.learn(data["events"])
            ingestion = perf_counter() - start
            assert inserted == len(data["events"])
            times = []
            for _ in range(4):
                start = perf_counter()
                result = db.compute(q)
                times.append(perf_counter() - start)
                check(result.model_dump(mode="json"), expected)
    sizes = data["sizes"]
    del data
    gc.collect()
    mcp = asyncio.run(remote(path, q, expected))
    return dict(
        facts=count,
        graph=graph,
        sizes=sizes,
        ingestion_seconds=ingestion,
        direct_cold_seconds=times[0],
        direct_warm_seconds=times[1:],
        mcp=mcp,
        direct_warm_median=median(times[1:]),
        mcp_warm_median=median(mcp["warm_seconds"]),
        independent_oracle="all totals and bucket bounds passed",
        note="Direct ingestion seeds persisted DB; MCP opens only after direct owner closes. "
        "Cold query excludes dataset generation; MCP startup includes reopen/imports. "
        "Warm calls reuse prepared inputs and execute real sparse contractions.",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--facts", type=int)
    parser.add_argument("--graph", action="store_true")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.facts:
        path = args.directory / f"{args.facts}-{'graph' if args.graph else 'simple'}.duckdb"
        if path.exists():
            raise ValueError("Benchmark requires a fresh database")
        print(json.dumps(worker(path, args.facts, args.graph)))
        return
    report = dict(python=sys.version, platform=platform.platform(), trials=[])
    for graph in (False, True):
        for count in (1000, 10000, 100000):
            command = [
                sys.executable,
                "-m",
                "paco.mcp_benchmark",
                "--directory",
                str(args.directory),
                "--facts",
                str(count),
            ] + (["--graph"] if graph else [])
            process = subprocess.run(command, capture_output=True, text=True, timeout=600)
            if process.returncode:
                raise RuntimeError(process.stderr)
            report["trials"].append(json.loads(process.stdout))
            (args.directory / "results.json").write_text(
                json.dumps(report, indent=2), encoding="utf-8"
            )
            print(f"Validated {count} facts, graph={graph}", flush=True)


if __name__ == "__main__":
    main()
