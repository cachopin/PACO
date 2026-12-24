# Service validation · historical measurements

## Actual architecture and simultaneous clients

`service_http` uses the pinned official stateful MCP transport and async wrappers
around existing six synchronous tools. `PersistentRuntime` owns one KnowledgeService
and bounded deterministic/inference work lanes. One spawned process lazily reuses
local providers; it receives data/checkpoints, not a database handle. Only the owner
validates or commits. The sole core addition is an efficient read-only checkpoint
accessor, not a numerical or storage rewrite. Job results are bounded and volatile;
authoritative events and portable checkpoint/query references remain persistent.

The installed final demo held four independent processes (PIDs 10104, 18768, 6676,
6864 in this run) and four different MCP sessions open simultaneously. A compiled
raw ACME text; B wrote Orion's structured amount and retried; C recorded explicit
reviewed identity; D computed/traced during generation. A's old checkpoint was
rejected, revalidated without writing and approved against a new digest. An
alternative ACME claim produced 300000..320000 rather than an additive 420000.
D's earlier 200000 result remained reconstructible at its original prefix.

The real active worker was reset during a third compilation: its request became
failed, uncommitted knowledge did not appear, deterministic computation remained
available, and explicit warmup recovered the provider. This administrative fault
injection is distinguished from the controlled worker's abrupt exit(17) regression.
Client disconnects left the shared service alive. A complete service restart without
models configured recovered the same committed interval. No prior conversation
was passed to the querying agent, only the connection and explicit query contract.

## Measured performance (not universal thresholds)

Windows, Ryzen 7 5800X / 32 GB RAM, CPU inference; four generative threads. Measurements
ran serially, never alongside regression suites. Instance-cold model loading includes
local verification/import cost; OS file cache was not flushed. Scale tests use the
same flat synthetic workload/summary mode as the comparable Phase 05.5 report, with
three warm repetitions per scale and an independent set/Fraction oracle.

| Facts | Ingest | Direct warm median | MCP HTTP warm median | HTTP minus engine median |
|---|---:|---:|---:|---:|
| 1,000 | 0.142 s | 2.98 ms | 69.24 ms | 65.86 ms |
| 10,000 | 1.516 s | 21.89 ms | 84.57 ms | 62.89 ms |
| 100,000 | 18.393 s | 217.29 ms | 279.66 ms | 64.66 ms |

All totals/buckets matched the independent reference. Core warm changes versus
Phase 05.5: +0.44%, -0.22%, -0.90%; no material core regression found. HTTP overhead
includes SDK/protocol, JSON, transport and scheduling; it is not falsely attributed
to one component. Flat scales were remeasured; historical graph-scale measurements
remain unchanged and multi-hop correctness remains in the full regression suite.

At 1k facts, 1/4/8 independent processes each ran five computes, one write and one
exact retry. Measured logical throughput: **13.70 / 29.18 / 29.29 operations/s**;
median query latency: **66.64 / 141.15 / 283.13 ms**. Poll requests are excluded from
that logical-operation count. Write queue waits reached 47 ms (four clients) and
265 ms (eight). One writer and transport costs limit throughput; no linear scaling
claim is made. Windows monotonic resolution can report very short queue waits as 0.

Final installed real-model run:

- Service startup/readiness: **1.500 s**. An earlier first-use isolated environment
  took 8.374 s; both raw runs are retained, not averaged into a misleading cold-start claim.
- Qwen load including hash/import: **5.425 s**, native load **2.173 s**. NLI **1.514 s**
  (native 0.818 s); embeddings **0.815 s** (native 0.646 s).
- First compilation after model warmup: **10.766 s**; repeated warm compilation:
  **5.094 s**, same worker PID/providers. Two completed compilations and one explicitly
  interrupted compilation; no fabricated result for interrupted work.
- Warm HTTP query median while generation remained running: **110.53 ms**; idle
  fixture median **67.89 ms**. The first active-inference query took **1.157 s** and
  is retained separately as first-use semantic numeric preparation. Idle and active
  fixtures differ in checkpoint/one versus two facts; these are overlap observations,
  not a controlled isolated CPU-cost ratio. CPU contention, polling and preparation
  affect elapsed time, but no application-level wait for inference completion occurred.
- Worker observed peak working set **6,259,859,456 bytes** (~5.83 GiB), with Qwen/NLI/
  embeddings and native scratch. Owner observed peak **257,998,848 bytes** (~246 MiB).
  At 100k facts the owner peak was **1,544,011,776 bytes** (~1.44 GiB). These are separate
  process observations, not a synchronized whole-machine peak or hard RSS guarantee.
- Real active worker reset/failure acknowledgement **454 ms**, with ledger still usable.
  Controlled lifecycle: queued-cancel acknowledgement **11.5 ms**, crash acknowledgement
  **79.6 ms**, replacement worker + controlled 3-second task **3.137 s**; configured
  six-second hard deadline failed at **6.016 s**. Controlled sleeps are not model speed.

## Limits, corrections and blockers

The service is trusted-local only: bearer token possession grants all namespaces and
administration. No enterprise auth, tenant isolation, browser clients, remote binding,
distributed persistence or orchestration. Windows directory ACLs protect token files;
Unix creation requests mode 0600. Session admission touches a private pinned SDK map;
SDK upgrades require real protocol tests. The SDK can log ClosedResourceError on SSE
closure despite successful client results and clean server exit; no data loss was
observed. The existing settings warning is upstream, not a skipped check.

Native work has no safe individual cancellation; queued jobs cancel, running commits
drain, and model timeout/reset kills the isolated worker. Retained jobs expire and
are lost on restart; durable event retries resolve uncertain commits. Models consume
significant measured RAM; no OS-enforced RSS cap or inference scheduling optimization
is claimed. Structured compute still serializes with other ledger work. Existing
finite semantic/compiler limitations and explicit review remain; models never approve
truth or equality. The persistent worker does not use a filesystem compilation cache;
the direct compiler's existing exact cache remains available. No non-Windows/GPU claim.

During development, fixture scope and explicit validity-review notes were corrected
without relaxing validators. A diagnostic return schema was corrected to provide MCP
structured content, and TimeoutError was kept distinct from its OSError superclass.
A targeted run exposed that latter error (7 passed / 1 failed); it was fixed and the
entire final suite passed, with no converted skips. Earlier incomplete demos are
retained in work/phase065, not represented as final acceptance results.
