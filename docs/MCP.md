# MCP — optional trusted-local stdio adapter

The adapter uses the official Python SDK **mcp 1.27.1**, pinned as optional extra
`paco-engine[mcp]`. This is the SDK's v1 interface, not the newer v2 API.
Reference: [official versioned SDK source](https://github.com/modelcontextprotocol/python-sdk/tree/v1.27.1).
The ledger/core imports no MCP. No LLM, API key, external service or external network request
is needed at runtime after installing dependencies.

## Install and start

```powershell
uv sync --locked --extra mcp
uv run --offline --locked --extra mcp python -m paco.mcp_server --database shared.duckdb
```

The server reads newline-delimited MCP JSON-RPC on stdin and writes protocol data
only to stdout. Diagnostics go to stderr. Normally an MCP client launches it:

```json
{
  "mcpServers": {
    "paco": {
      "command": "C:\\path\\to\\.venv\\Scripts\\python.exe",
      "args": ["-m", "paco.mcp_server", "--database", "C:\\path\\to\\shared.duckdb"]
    }
  }
}
```

Use an existing parent directory. Closing stdin ends the server and closes the
KnowledgeService/ledger. Explicitly launching a second server against an owned
file fails the cooperative writer lease. Do not configure different concurrent
stdio servers against the same file. There is no new HTTP or distributed service.
The older learn-only HTTP adapter remains separate and unchanged.

Windows asyncio needs an internal socket pair even with stdio. A sandbox that
denies it can hang during event-loop initialization; allow that local runtime
mechanism when testing. It is not a network transport or remote PACO listener.
The adapter imports NumPy/SciPy BLAS/sparse on the main thread before starting
the writer, avoiding the native Windows initialization deadlock observed in tests.

## Tools and structured contracts

Initialize an official ClientSession, call `list_tools()`, then `call_tool()`.
All six tools publish valid input/output JSON schemas and `structuredContent`.
Only learn has `readOnlyHint=false`; it is append-only/idempotent for exact retries.
All tools have `openWorldHint=false`. Schemas and annotations guide clients; they
are not authorization. See AGENT_API.md for field semantics.

| Tool | MCP arguments | Structured response |
|---|---|---|
| learn | `{request: {namespace, writer, events}}` | namespace, inserted_events |
| recall | `{query: RecallQuery}` | RecallResult with bounded page/checkpoint |
| resolve | `{query: ResolveQuery}` | ResolveResult |
| compute | `{query: ComputeQuery}` | `{result: ComputeResult, reference}` |
| verify | `{query: {query: ComputeQuery, comparator, threshold, unit}}` | VerifyResult |
| trace | `{request: {reference, fact_id?}}` | detailed existing trace object |

Both compute and verify's nested compute default to summary provenance **in MCP**.
The direct SDK keeps its existing full default. Explicit standard/full is supported
within caps. Missing required inputs, collisions and exceeded work limits return
MCP tool errors, not successful placeholder results.

Learn binds omitted event writer/namespace from the request before Event validation;
conflicting supplied attribution is rejected by the existing client. Each call is
atomic. Separate calls are separate commits, even if transaction_id matches.
Timed-out requests may commit later; retry identical immutable event IDs/keys.

Compute references contain the exact query, selected checkpoint and SHA-256 checksum.
They survive client/server restarts as long as ledger history remains available.
Trace validates checksum/checkpoint consistency and recomputes full detail from that
prefix using the same engine. The checksum is accidental-change detection, **not**
authentication or a signature. No stored text, result field or reference executes
as Python, shell, SQL or a prompt. There is no durable result cache/registry.

## Resource and concurrency boundary

- At most 4,000,000 bytes per input line, checked before JSON parsing. Oversized
  frames close the session explicitly; they are not partially learned.
- Learn accepts 1..1000 events per call. Existing ledger batch/reference validators
  still run; larger imports require explicit separate calls/commits.
- Structured response payload is capped at 8,000,000 serialized bytes. SDK text
  compatibility output may duplicate this payload on the wire. This is a logical
  output budget, not a hard process RSS quota. Use smaller recall pages, summary
  compute or fact-specific trace when possible. Full trace reconstruction itself
  still obeys proof caps; fact_id does not bypass reconstruction work.
- Recall pages 1..100 records, at most 500000 prefix events; entity resolution
  at most 10000 entities. Existing matcher and compute work budgets are retained.
- MCP queries cannot raise any compute limit above the existing defaults. Core
  users retain their original explicit configurable ComputeLimits contract.
- One existing KnowledgeService actor and connection serialize all requests.
  Queue size 128, service timeout 300 s. The stdio adapter processes synchronous
  tool work serially; it does not promise interactive cancellation of long queries
  or parallel execution. No per-agent database connection is created.

Trusted local clients can append knowledge and read every namespace. There is no
authentication, confidentiality boundary, enterprise authorization or defense
against an OS user bypassing the cooperative lease and editing files directly.
Untrusted source text remains data; callers must retain that distinction in their
own model prompts. Writer identity/authority metadata is not authenticated truth.

## Reproducible independent-client demo

```powershell
uv run --offline --locked --extra mcp python -m paco.mcp_example
```

The command creates a temporary database and four **independent client processes**.
Client A contributes budget facts; B contributes identity/geographic path knowledge.
Each uses an official MCP session and a separate stdio server lifetime, closes it,
then the next client starts. A new reader receives only the database path and
typed analytical contract, not previous conversations or Python objects. It
discovers all six tools, recalls/resolves knowledge, computes EUR320000, verifies
the explicit bound and reconstructs source trace. A fourth client restarts and
reproduces the result. Retried writes insert zero events. A final direct open
checks release of the writer lease. This is sequential persistent collaboration,
not simultaneous independent server writers or an agent harness.

For a retained demo database, add `--database work/shared-mcp.duckdb`. Exact retries
make rerunning that fixture safe. Separate integration tests submit concurrent MCP
requests to one owner and concurrent SDK writers, test cross-process exclusion,
malformed/oversized frames, namespace isolation, historical trace after conflicts,
source-text preservation and clean EOF. The test suite requires the MCP extra.

## Performance reproduction

```powershell
uv run --offline --locked --extra mcp python -m paco.mcp_benchmark --directory work/new-mcp-benchmark
```

Use a new empty directory. One subprocess at a time measures 1k/10k/100k simple
and five-hop fixtures, direct ingestion/query and real MCP query round-trips.
Direct owner closes before the MCP server opens the same persisted database.
Each path reports cold then three warm calls; independent integer/set oracle
checks every total and bucket bound. Server timings separate numerical engine
work from the observed protocol/serialization/client-validation overhead. Process startup/DB open and the first storage-cold query are separate; no complete-result caching or network-latency claim.
See VALIDATION.md and the retained raw report for actual executed results.

## Limitations

No Streamable HTTP/SSE transport, simultaneous separate stdio owners, prompts,
resource subscriptions, sampling, remote deployment, LLM/provider integration,
authentication or production scalability claim. A warning from SDK v1 Settings
with the installed pydantic-settings version may appear on stderr; successful
schema/protocol tests, not suppression of warnings, determine compatibility.

## Measured local comparison (2026-12-07)
Raw data: [MCP_MEASUREMENTS.json](MCP_MEASUREMENTS.json). Six serial fresh-process
cases, one per size/fixture; three warm calls in each, not three independent
process repetitions. Same Windows/Python 3.11.15 host as the prior report; no tests
ran concurrently. Dataset generation and independent checks excluded from timing.

| Facts | Fixture | Direct ingest s | Direct warm median ms | MCP warm median ms |
|---|---|---|---|---|
| 1000 | simple | 0.155 | 2.97 | 65.83 |
| 10000 | simple | 1.708 | 21.94 | 84.21 |
| 100000 | simple | 19.058 | 219.26 | 287.91 |
| 1000 | five-hop | 0.379 | 3.33 | 68.04 |
| 10000 | five-hop | 2.071 | 24.37 | 97.12 |
| 100000 | five-hop | 21.964 | 244.13 | 397.80 |

Observed round-trip minus server engine time is about 61–66 ms simple, 63–65 ms
1k graph, 71–74 ms 10k graph and 148–153 ms 100k graph. This includes queue/adaptor,
serialization, pipe transport and official client schema validation; those components
are not independently isolated. It is not pure wire latency. Direct large ingestion
seeds the benchmark database; these are not MCP bulk-ingestion throughput claims.
Existing independent oracle matched every total and per-bucket bound; full fact/path
membership parity remains covered by the unchanged regression/reference suite.

Compared with historical 05.1 medians, 100k direct warm times changed from 218/241 ms
to 219/244 ms; ingestion changed from 17.466/20.317 s to 19.058/21.964 s. None of the
six representative rows shows a >20% regression against its historical reported
warm/ingest values. This is a shared-host comparison with fewer process repetitions,
not a statistical performance guarantee. Numerical kernels are unchanged. Process startup is about 1.8 s; the first MCP query includes lazy index/snapshot
reconstruction and JIT (17.25/21.63 s at 100k), versus 11.97/13.90 s for the first
direct query immediately after ingestion. Those cold states differ and are not
a matched core-regression comparison. Raw per-call engine samples are retained. No 1M or 100k
full-proof execution is claimed; original resource caps are retained.
# Optional Phase 06 semantic extension

The default server still exposes exactly the original six tools and requires no
AI packages. Opt in explicitly to three additional tools with local weights:

```powershell
uv run --no-sync python -m paco.mcp_server --database work/semantic-mcp.duckdb --model-registry work/phase06/registry.json --generative-model qwen3-4b
```

`semantic_compile(source: Source)` returns `{proposal, review_digest}` and does not
write knowledge. `semantic_validate(proposal: Proposal, approval: Approval)` runs
read-only ledger validation. `semantic_commit(proposal, approval)` is explicitly
state-changing and requires the exact reviewed content digest/checkpoint. All use
the same KnowledgeService owner; there is no per-agent writer connection. Generative
calls are serialized. Input/output/model limits remain bounded. The local stdio
extension does not implement a remote or persistent multi-client service.
See SEMANTIC_COMPILER.md and LOCAL_MODELS.md. Model output never invokes tools.

## Phase 06.5 persistent Streamable HTTP
For simultaneous independent clients, use `paco service start --database shared.duckdb`.
The endpoint is `http://127.0.0.1:8766/mcp`, with a shared local bearer token; see
[SERVICE.md](SERVICE.md) for client code, lifecycle, caps and trust boundary. The
persistent service exposes the six unchanged typed tools plus request_submit/status/
cancel and service_diagnostics. Model operations use the queued job envelope in an
isolated reusable process. Existing stdio defaults and opt-in three semantic tools
remain unchanged. Independent stdio owners must still not overlap on one database;
independent HTTP sessions intentionally share the one persistent owner.
