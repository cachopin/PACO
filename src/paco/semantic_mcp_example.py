"""Real SDK stdio semantic extension smoke using installed local models."""

import asyncio
import json
import sys
from datetime import timedelta


async def run(registry, database):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from paco.semantic_models import Approval, Proposal

    bootstrap = (
        "import socket; from paco.semantic_benchmark import deny_network; "
        "original=socket.socket.connect; "
        "socket.socket.connect=lambda self,address: original(self,address) "
        "if address[0] in ('127.0.0.1','::1') else deny_network(); "
        "socket.getaddrinfo=deny_network; "
        "from paco.mcp_server import main; main()"
    )
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            bootstrap,
            "--database",
            str(database),
            "--model-registry",
            str(registry),
            "--generative-model",
            "qwen3-4b",
        ],
    )
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(
            read, write, read_timeout_seconds=timedelta(seconds=300)
        ) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert len(listed.tools) == 9
            source = dict(
                id="mcp-source",
                text="Thank you for the meeting today.",
                language="en",
                writer=dict(
                    type="agent", id="mcp-semantic", agent_id="mcp-semantic", run_id="test"
                ),
                observed_at="2026-12-08T00:00:00Z",
                recorded_at="2026-12-08T00:00:00Z",
            )
            response = await session.call_tool("semantic_compile", {"source": source})
            assert not response.isError
            data = response.structuredContent
            proposal = Proposal.model_validate(data["proposal"])
            approval = Approval(
                proposal_key=proposal.key,
                proposal_digest=data["review_digest"],
                reviewer="explicit-fixture-review",
                approved=True,
                bindings=(),
                rejected_atoms=tuple(range(len(proposal.extraction.atoms))),
                note="Irrelevant text: preserve original evidence without factual assertions",
            )
            args = dict(
                proposal=proposal.model_dump(mode="json"), approval=approval.model_dump(mode="json")
            )
            validated = await session.call_tool("semantic_validate", args)
            assert not validated.isError
            committed = await session.call_tool("semantic_commit", args)
            assert not committed.isError and committed.structuredContent["inserted_events"] == 1
            retry = await session.call_tool("semantic_commit", args)
            assert not retry.isError and retry.structuredContent["inserted_events"] == 0
            result = dict(
                tools=[t.name for t in listed.tools],
                proposal=data,
                inserted_events=1,
                exact_retry_events=0,
                real_mcp=True,
                child_network="external connect and DNS denied; asyncio loopback allowed",
            )
    result["clean_stdio_exit"] = True
    return result


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = asyncio.run(run(args.registry, args.database))
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"real_mcp": True, "clean_stdio_exit": True, "tools": len(report["tools"])}))
