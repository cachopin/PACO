"""Independent subprocess clients using real MCP stdio and persisted knowledge."""

import argparse
import asyncio
import json
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from paco.compute_example import fixture, query


@asynccontextmanager
async def session(path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=["-m", "paco.mcp_server", "--database", str(path)]
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(
            reader, writer, read_timeout_seconds=timedelta(seconds=300)
        ) as client:
            await client.initialize()
            yield client


async def call(client, name, arguments):
    result = await client.call_tool(name, arguments)
    if result.isError:
        raise ValueError(str(result.content))
    assert result.structuredContent is not None, name
    return result.structuredContent


async def worker(path, role):
    async with session(path) as client:
        tools = await client.list_tools()
        assert {t.name for t in tools.tools} == {
            "learn",
            "recall",
            "resolve",
            "compute",
            "verify",
            "trace",
        }
        if role in ("A", "B"):
            data = fixture()
            inserted = 0
            for event in data["batches"][role]:
                writer = event.get("writer", data["writers"][role])
                args = {"request": {"namespace": "golden", "writer": writer, "events": [event]}}
                result = await call(client, "learn", args)
                inserted += result["inserted_events"]
                assert (await call(client, "learn", args))["inserted_events"] == 0
            return {"role": role, "inserted": inserted, "retry_inserted": 0}
        # This fresh client receives only the database path and typed query contract.
        # No previous conversation, Python service object or computed result is passed.
        request = query(dimensions=("region:definition:1",)).model_dump(mode="json")
        request.pop("provenance_mode")
        computed = await call(client, "compute", {"query": request})
        assert computed["result"]["total"] == {"lower": "320000", "upper": "320000"}
        assert computed["result"]["query"]["provenance_mode"] == "summary"
        recalled = await call(
            client,
            "recall",
            {"query": {"namespace": "golden", "valid_at": request["valid_at"], "kinds": ["fact"]}},
        )
        resolved = await call(
            client,
            "resolve",
            {
                "query": {
                    "namespace": "golden",
                    "valid_at": request["valid_at"],
                    "target": "measure",
                    "reference": {"id": "budget:1"},
                }
            },
        )
        verified = await call(
            client,
            "verify",
            {
                "query": {
                    "query": computed["result"]["query"],
                    "comparator": "le",
                    "threshold": "320000",
                    "unit": "EUR",
                }
            },
        )
        traced = await call(
            client,
            "trace",
            {"request": {"reference": computed["reference"], "fact_id": "fact:acme"}},
        )
        assert verified["status"] == "satisfied"
        assert resolved["status"] == "resolved" and recalled["items"]
        assert traced["checkpoint"] == computed["result"]["checkpoint"]
        return {
            "role": role,
            "total": computed["result"]["total"],
            "checkpoint": computed["result"]["checkpoint"],
            "verify": verified["status"],
            "tools": sorted(t.name for t in tools.tools),
            "trace_original_checkpoint": True,
        }


def run_example(path):
    results = []
    for role in ("A", "B", "new-reader", "restarted-reader"):
        process = subprocess.run(
            [sys.executable, "-m", "paco.mcp_example", "--database", str(path), "--role", role],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if process.returncode:
            raise RuntimeError(f"MCP client {role} failed: {process.stderr}")
        results.append(json.loads(process.stdout))
    assert results[-1]["total"] == results[-2]["total"]
    # Opening after every client/server shutdown also verifies writer lease release.
    from paco import Paco

    with Paco(path) as db:
        with db.in_namespace("golden"):
            assert db.history()
    return {
        "transport": "MCP stdio",
        "clients": results,
        "independent_client_processes": 4,
        "writer_lease_released": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database")
    parser.add_argument("--role", choices=("A", "B", "new-reader", "restarted-reader"))
    args = parser.parse_args()
    if args.role:
        if not args.database:
            parser.error("--role requires --database")
        result = asyncio.run(worker(args.database, args.role))
    elif args.database:
        result = run_example(Path(args.database).resolve())
    else:
        with TemporaryDirectory(prefix="paco-mcp-") as directory:
            result = run_example(Path(directory) / "shared.duckdb")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
