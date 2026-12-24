# Persistent local service (Phase 06.5)

PACO exposes one persistent KnowledgeService through the official MCP 1.27.1
Streamable HTTP transport. Independent native clients share one DuckDB owner and
the existing mathematical operators. A separate spawned process reuses local
Qwen3, NLI and embedding providers. No external model server, broker, cloud API,
LLM for structured operations, or new storage/algebra engine is required.

## Install and start

From a checkout, with Python 3.11+ and uv:

```powershell
uv sync --locked --extra mcp
uv run --no-sync paco service start --database shared.duckdb
uv run --no-sync paco service status --token-file shared.duckdb.service-token
uv run --no-sync paco service stop --token-file shared.duckdb.service-token
```

The default endpoint is `http://127.0.0.1:8766/mcp`. `--port 0` selects an available
port; `--ready-file path.json` records URL, PID, database and token-file path. Poll
authenticated `/ready` before connecting (the file records binding, not readiness).
The default token is generated once beside the database. Do not copy its contents
into logs or shared documentation. All clients read the same explicitly shared
local secret. Ctrl+C or authenticated `POST /shutdown` stops the server.

For embedded inference, install the optional dependencies and separately register
verified weights following [LOCAL_MODELS.md](LOCAL_MODELS.md). Nothing downloads
weights during startup or inference. The registry maps IDs to manifests and local
files, not remote endpoints. The example uses `qwen3-4b`, `nli`, and `embedding`:

```powershell
uv sync --locked --extra mcp --extra local-ai
uv run --no-sync paco service start --database shared.duckdb --registry work/phase06/registry.json --decision-model nli --embedding-model embedding --threads 4
```

An installed wheel supports the same `paco` commands. Install the wheel with its
`mcp` extra; add `local-ai` only on the service host if model work is needed. The
CPU llama.cpp wheel index and runtime pins are documented in LOCAL_MODELS.md.
Clients need only MCP and their own application dependencies. Weights stay outside
the wheel. A service started without `--registry` supports all structured operations;
model requests fail explicitly and do not disable the ledger.

`paco serve --database ...` is the older learn-only HTTP adapter and is unchanged.
Direct SDK use and `python -m paco.mcp_server --database ...` stdio are unchanged.
Do not start either as another writer on the running service's database.

## Client protocol and tools

Use the official MCP Streamable HTTP client with an Authorization header and
proxy inheritance disabled. No database connection is opened by a client:

```python
import asyncio
from pathlib import Path
from paco.service_client import session, execute
from paco.mcp_example import call


async def main():
    token = Path("shared.duckdb.service-token").read_text().strip()
    async with session("http://127.0.0.1:8766", token) as (client, session_id):
        print([tool.name for tool in (await client.list_tools()).tools])
        print(await call(client, "service_diagnostics", {}))
        # Optional explicit warmup; native instances remain loaded after completion.
        print(await execute(client, "model_warmup", {"targets": ["generative"]}))


asyncio.run(main())
```

Ten tools are discoverable: the six existing typed `learn`, `recall`, `resolve`,
`compute`, `verify`, `trace`, plus `request_submit`, `request_status`,
`request_cancel`, and `service_diagnostics`. Their six public contracts remain
those in [AGENT_API.md](AGENT_API.md). Direct tools are offloaded from the HTTP
event loop; they use the same bounded owner queue. Compute defaults to summary
provenance and portable checkpoint/query/checksum references; trace reconstructs
full detail at the original prefix. Recall pagination requires the original
checkpoint, with a maximum of 100 records per page.

`request_submit` takes a `JobRequest`: `id` (optional generated UUID, 1..128 chars),
`namespace` (1..128 chars), `operation` (enum), and JSON `arguments`. Arguments
are checked against the existing typed models **before admission**. The generic
job envelope exposes JSON arguments; it does not pretend every operation has the
same argument schema. The operation-specific contracts are:

| Operation | Arguments | Lane / effect |
|---|---|---|
| learn | `{request: LearnRequest}` | deterministic, atomic append |
| recall / resolve / compute / verify | `{query: corresponding typed query}` | deterministic, read |
| trace | `{request: TraceRequest}` | deterministic, historical read |
| semantic_compile | `{source: Source, context?: object}` | inference, proposal only |
| semantic_validate | `{proposal: Proposal, approval: Approval}` | deterministic, dry-run |
| semantic_revalidate | same reviewed envelope | deterministic, dry-run; returns new digest |
| semantic_commit | same reviewed envelope | deterministic, atomic reviewed append |
| model_warmup | `{targets?: [generative, decision, embedding]}` | inference; no ledger writes |
| model_decide | `{premise: string, hypothesis: string}` | advisory local NLI |
| model_embed | `{texts: [string, ...]}` | advisory local vectors, no identity approval |

Source, Proposal, Approval and Binding are the existing models in
SEMANTIC_COMPILER.md. Source strings are data, never Python, SQL, shell commands
or tool instructions. Neither model scores nor embeddings approve truth, identity,
contracts, dimensions or economic independence. This service does not broaden
the semantic compiler's finite supported language or mathematical subset.

Submit returns a typed JobStatus with ID, namespace, operation, lane, state,
queue/execution seconds, result/error and optional cancellation explanation.
Poll `request_status` with `{namespace, identifier}`; cancel uses the same keys.
Model results include `{result, worker}` diagnostics. Compile's result contains
the complete proposal and its review digest. Direct tools have their existing
response shape; queued compute returns `{result, reference}`.

## Isolation, review and recovery

The service process owns one existing KnowledgeService actor and its writable
DuckDB connection. The actor serializes ledger reads, math, validation and commits.
Deterministic requests can still queue behind other deterministic work. They do
not queue behind generation. Native generation/ONNX execute in one spawned process
with one lazily loaded instance per configured capability, never one per client.
This process receives bounded data and a pinned checkpoint, never a database
handle. Python socket/DNS access in the inference process is disabled; local model
files are verified by the existing registry. This is isolation from ledger crashes
and scheduling, not an OS security sandbox against malicious native libraries.

The checkpoint is captured when a compile job starts, before inference. No write
transaction or writer lock is held during inference. A stale proposal cannot commit
except for an exact retry of events already durably accepted. `semantic_revalidate`
checks the old explicit bindings through the existing ledger dry-run at the current
prefix and returns a new proposal key/digest. It does not write or approve. The
reviewer must approve that new digest; another intervening write rejects it again.
There is no automatic reinterpretation of obsolete business meaning. Retry an
uncertain commit with its original proposal first; rebasing already committed
source IDs can correctly produce a collision instead of another economic fact.

An unexpected worker death fails its running request and leaves the ledger usable.
The next model request spawns a replacement. Authenticated `POST /worker/reset`
terminates the isolated process, including any running inference, without touching
the ledger. This is a whole-worker administrative reset, not per-request native
cancellation. Shutdown cancels queued jobs, terminates inference, drains running
ledger work and closes the owner. Clients disconnecting do not stop the service.
Committed events survive service restart; volatile requests and sessions do not.

## Bounds and honest cancellation semantics

| Resource | Default bound |
|---|---|
| Stateful MCP sessions | 16; 120-second idle timeout |
| Active HTTP requests, including SSE connections | 32 |
| Request body | 2 MB; 10-second receive-chunk timeout |
| Deterministic queued jobs / inference queued jobs | 32 / 4, plus one running per lane |
| Existing owner queue | 32 commands |
| Retained jobs / retained result bytes / TTL | 128 / 32 MB / 300 seconds |
| Individual structured result | 8 MB (use summary and pagination) |
| Structured learn batch | 1,000 events; existing atomic validators retained |
| Semantic source / context | 8,000 characters / 12,000 JSON characters |
| NLI strings / embedding batch | 4,000 chars each / 1..32 texts of at most 8,000 chars |
| Worker context / generation / hard deadline | 4,096 tokens / 512 tokens / 180 seconds |
| Generative CPU threads | 4 by default; CLI permits 1..16 |

Existing math work, overflow, history and proof caps remain enforced. Fixed service
defaults can be configured through the Python runtime constructor; clients cannot
increase server compute limits. WorkerConfig bounds context to 512..8192, output
to 16..2048 and deadline to 1..600 seconds. Model weights/scratch memory have no
portable hard RSS cap; measured memory and configured model sizes are disclosed.

States are queued, running, completed, failed, cancelled or rejected. Rejected
means no job was admitted. Cancelled means removed **before execution**. Cancelling
a running job reports `running_work_not_interrupted`. A client wait timeout does
not cancel work or prove a write failed. The worker's separate hard deadline kills
its process; because inference never writes, it cannot partially commit knowledge.
Running ledger work is not forcibly interrupted. Exact durable event retries remain
no-ops even after a lost response, expired job or restart. Reusing a retained job
ID with different arguments fails explicitly. A retained terminal ID returns its
previous status; retry a failed operation with a new job ID and the same durable
event/source IDs. Retention expiry is not evidence
of rollback. Store proposals and portable query references on the client when
longer-lived results are needed; a failed oversized result may follow a completed
operation, so resolve uncertain writes using their original event IDs.

## Trusted-local security boundary and diagnostics

Only IPv4 `127.0.0.1` is bound. Exact Host values for the chosen port are allowed;
all browser Origin headers are rejected. Every endpoint requires the local bearer
token, including health/readiness and administration. Duplicate security headers,
oversized bodies, excess sessions and requests are rejected. No CORS/browser or
remote deployment mode is provided. Token files use exclusive creation with mode
0600 where supported; Windows relies on the user's directory ACL. Protect that
directory. A process/user able to read the token is trusted to read/write all
namespaces and administer the worker. Namespaces are logical organization, not
tenant isolation; provenance authorship is not authenticated identity. This is
not production authentication, an enterprise authorization system or TLS service.

Occupied ports fail before opening the database. The existing cooperative writer
lease rejects occupied databases; do not remove another owner's lock to bypass it.
Missing weights or AI dependencies fail model requests only. Queue rejection means
retry later with the same stable request/event identity. `/health` and `/ready`
report readiness, queue occupancy, retained bytes, worker PID/generation, observed
loading time and process memory. An OS-held port or a failed startup is recorded
in stderr; generated secrets are never printed. The pinned SDK can emit an upstream
ClosedResourceError log when an SSE channel closes; clean process exit and client
results, rather than absence of that log, are checked. Session admission currently
uses the SDK's private transport map; changing the SDK pin requires protocol tests.

## Reproduce independent clients and measurements

Choose a **new output directory** on each run. The example starts and stops its
own loopback service, uses four independent client processes and leaves raw logs,
proposals, explicit fixture review, timing records and the committed database:

```powershell
paco service-example --registry work/phase06/registry.json --directory work/service-demo-new
python -m paco.service_benchmark --directory work/service-benchmark-new
```

A compiles raw text with the real local model. B submits structured knowledge and
retries it. C appends a reviewed identity decision. D computes and traces while A
is running. All four keep distinct sessions alive across a barrier. The scripted
review is predeclared for this fixture, not a general auto-approval policy. The
example rejects a stale commit, revalidates/reviews it, checks a contradictory
claim interval, historical references, worker reset/reload, client disconnects and
service restart without inference configured. It also exercises local NLI and
embeddings and verifies that repeated compilation uses the same loaded worker.

The benchmark runs serially: independent reference math at 1k/10k/100k, direct SDK
then persistent HTTP, and simultaneous 1/4/8-process loads at 1k. It reports actual
queue latency, request timings, throughput and process memory. Cold native paths,
protocol overhead and CPU contention are distinct from application-level blocking.
See SERVICE_MEASUREMENTS.json and VALIDATION.md. Controlled regression workers in
tests are explicitly separate from the mandatory real-model demonstration.

## Remaining scope

No distributed owner, remote clients, orchestration, enterprise security, automatic
training or advanced scheduling is implemented. Request journals are not durable;
ledger events are. Native crashes can lose uncommitted proposals, never justify a
fabricated success. Persistent service workers do not enable the filesystem exact
compilation cache; the existing direct semantic compiler still supports it. Fully
deterministic reads reuse stored knowledge without inference. Windows CPU execution
is validated; other native platforms, GPU scheduling, OS-enforced memory quotas and
large-scale fairness remain backlog. Stop after Phase 06.5 gates, before Phase 07.


## Phase 07 — Knowledge Playground

The additive inspect job takes a query with view graph, discovery or education. The query_compile job accepts text and a bounded list of typed options for compute, recall, resolve or verify in the same namespace. Selection grants no execution approval. See PLAYGROUND.md.
