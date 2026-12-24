# Phase 05.1 â€” Performance & Storage Engine

PACO is the only product in scope. No PESETA/CENSO application, public-sector
dataset, MCP, provider, frontend or distributed infrastructure is introduced.
Starting validated checkpoint: 7673bff. Previous exploratory results are retained
unchanged in COMPUTE_MEASUREMENTS.json and earlier VALIDATION.md reports.

## Findings before architecture changes

The Phase 05 57.213/570.558 second ingestion results were exploratory, not controlled
benchmarks. New cProfile runs over 200 facts / 406 events found 1639 DuckDB execute
calls taking 12.679 of 12.744 seconds. Repeated optional-module import/stat probes
under those calls dominated; Python typed validation was not the main cost.
A cold query profile included about 2.638 seconds of Numba JIT compilation.
Profiling output and binary profiles are retained in docs/performance/.

After bulk staging, the equivalent ingestion profile has 15 SQL calls and 0.070
seconds total. A warmed 200-fact summary profile takes 0.003 seconds and still calls
the actual sparse contractions. These small profiled runs guide design; they are
not substituted for the controlled benchmark matrix below. Cold/full and warmed/
summary query costs are distinct, not an apples-to-apples speedup claim.

## Atomic bulk ingestion and projections

Paco.learn()/ingest_json() retain the typed immutable Event model, stable identities,
namespace checks, event/key/source collisions and sequential dependency ordering.
Input models are revalidated from JSON, including nested mutable fields. All existing
reference, temporal, identity, cannot-link and governance validators run before SQL.
Validation is not replaced with relaxed staging constraints to improve throughput.

A bounded parameterized JSON relation stages accepted events. Set-based INSERT SELECT
writes events, key/source indexes and each touched per-kind projection in one SQL
transaction. SQL constraints remain a second integrity check. No per-event SQL round
trips are issued. Events are ordered by explicit staging sequence; bodies preserve
exact decimal strings. Existing original event/evidence bodies are never rewritten.
Private in-memory indexes are advanced only after COMMIT. A validation or SQL failure
leaves neither partial domain events/indexes nor an advanced private state. Empty
namespace configuration may still exist after failure, as documented in Phase 04.5.

Whole-batch limits: 250000 events, 256 MB serialized staging payload, 500000 total
namespace events in the private projection. These are explicit POC work/count
budgets, not production admission control or a hard process RSS guarantee. No new
mandatory dependencies, external database, pandas/Arrow or broker are required.
Existing DuckDB schema-v3 record projections are reused; there is no history rewrite.

### JSONL and Parquet

```powershell
uv run --offline --locked paco import-events events.jsonl --database knowledge.duckdb --namespace research
uv run --offline --locked paco import-events events.parquet --format parquet --database knowledge.duckdb --namespace research
uv run --offline --locked paco import-events events.jsonl --chunk-size 1000 --database knowledge.duckdb --namespace research
```

Python: db.ingest_file(path, format="jsonl" or "parquet", chunk_size=None).
JSONL contains one complete attributed event per nonblank line, with a 2-million
character per-record read bound. Parquet requires integer, unique, nonnull sequence
and event_json string columns; sequence determines dependency order. A separate
in-memory reader streams ordered rows; it does not open a second writable ledger.
No free-text inference or domain-specific importer is added.

Default ingestion validates and commits the bounded entire file atomically.
Explicit chunk_size commits each chunk independently. A later invalid chunk leaves
previous chunks committed; the exception reports the number of committed events.
Idempotent exact replay applies to both modes. Large files need explicit chunks;
streaming does not pretend to provide unlimited whole-file atomicity.

## Incremental state and historical reconstruction

storage.StateProjection incrementally maintains validated event/record maps,
claim-by-fact, support-by-claim and revision-by-fact indexes, source/key maps and
knowledge-time/sequence indexes. Every supported event kind updates the projection.
DuckDB per-kind materialized record tables persist atomically with the authoritative
log. The private derived indexes are disposable and rebuilt from that log on reopen.
There is no persisted materialized temporal snapshot or incremental query truth-
maintenance engine. A snapshot cache miss still selects all relevant facts at the
requested valid time; appends do not selectively patch an old computed result.

Historical prefixes use event-ID positions and knowledge-time bisection. The original
snapshot.replay implementation is unchanged and remains the independent full-replay
reference. Tests compare complete snapshots after every fixture event kind, including
revisions, support, semantic decisions, approvals, overlap and retractions, and on
reopen and historical prefixes. Validity stays half-open; unknown validity is not
silently all-time. Public snapshots are defensive copies so caller mutation cannot
poison cached state. Raw file/private connection edits remain outside the integrity
contract; a fault-injection regression verifies SQL rollback behavior nevertheless.

## Sparse execution and exactness

The original contraction guard used nnz(left)*nnz(right), even when most coordinates
could not join. Production admission now counts contracted-coordinate frequencies
and sums only matching products before expansion. Scalar/outer products retain their
actual Cartesian cost. Caps are still enforced, not disabled. Boolean CSR products
remain OR-of-AND membership, never path counts. Intermediate membership/path limits
remain explicit. Overflow protection still uses the original exact Python-integer
bound before fixed-width arithmetic. The exact big-integer fallback now joins indexed
coordinates instead of scanning a Cartesian product. The independent small reference
retains its own Cartesian iteration cap.

Provenance.evaluate_all provides one topological arena evaluation rather than repeatedly
traversing shared roots for contribution availability. Explicit false supports and
Boolean evidence substitutions retain original semantics. Polynomial containers,
canonical isomorphisms, FCA/NextClosure, intervals, entity/semantic governance and
economic assumptions are preserved. No second mathematical engine is introduced.

## Snapshot/operator cache semantics

Caches live on the single Paco/KnowledgeService owner. At most two namespace state
projections are retained, with a combined 500000-event budget except the one admitted
namespace itself. Snapshot cache: at most two entries, combined event-plus-fact weight
400000. Numeric operator cache: at most two entries, combined 600000 nonzeros across
endpoint vectors and incidence. These are bounded logical weights, not byte quotas.

Snapshot keys include namespace, exact knowledge checkpoint, validity and explicit
knowledge-time request. Compute snapshot keys additionally include the query policy
fingerprint (semantic references, contract/approved versions, filters, grain,
modalities, scenario/conflict/limit/provenance policies). Compiled operator keys include
that same complete query and selected checkpoint/namespace/validity. No cross-namespace
reuse or semantic-version guessing occurs.

Every successful nonempty commit conservatively invalidates all cached snapshots and
operators, including unrelated writes. New facts, conflicts/revisions, evidence/support,
identity/retraction, relations, semantics and analytical approvals/supersession are
therefore covered uniformly. Exact no-op retries leave the checkpoint/caches unchanged.
Failed writes do not advance or invalidate committed state. This is conservative
checkpoint invalidation, not fine-grained dependency tracking.

Only summary queries cache prepared numeric vectors/incidence and nonnumeric plan
metadata. Numeric result rows and totals are not stored in that cache. Repeated
queries execute the real sparse kernels and derive the total anew. Tests instrument
kernel calls on cache hits and reject caller mutation poisoning. This is reusable
compiled input preparation, not incremental execution or a complete-result cache.

## Provenance modes and exact trace reconstruction

ComputeQuery.provenance_mode accepts summary, standard or full (default full for
backward compatibility).

| Mode | Computed now | Deferred/unavailable |
|---|---|---|
| summary | Exact numeric/interval result, sparse memberships, plans, issues, assumptions, selected count, query and checkpoint | Evidence DAG and per-fact/row-ID serialization deferred; roots are null, proofs_complete false |
| standard | Original Boolean DAG, fact/claim/path roots and IDs | Original record text/authorship bodies omitted from context.records; reconstruct through ledger |
| full | Original Boolean DAG and relevant record/evidence bodies, attribution and explanations | Subject to explicit original DAG/work/serialization limits |

Summary uses the same validated contracts, claim selection, identity quotient, typed
paths and numeric kernels. It does not interpret deferred proofs as verified truth.
Unknowns, alternative claims, signed optional amounts and non-additive memberships
retain the same numerical semantics in all modes. Summary retains two internal Boolean
constants but builds no per-fact evidence proof graph. Standard/full retain the
original AND/OR and substitution behavior.

Paco.trace(summary_or_standard_result) rebuilds full detail from the stored query at
its exact checkpoint, regardless of later writes. Full-mode resource limits still
apply: a large summary can be computable while its full trace exceeds the requested
budget. This fails explicitly, without a successful fake trace. Existing ledger
history must remain available. Standalone summary proof evaluation/trace is rejected;
a JSON file alone cannot manufacture deferred evidence.

```powershell
uv run --offline --locked paco trace result.json --database knowledge.duckdb --fact-id fact:example
```

Namespaces remain logical separation, not tenant security. Writers/confidence/authority
remain supplied assertions, not verified truth. Single-owner DuckDB/process lease and
all Phase 04.5 consistency limitations remain.

## Controlled benchmark protocol

The benchmark uses serial independent subprocesses and three measured repetitions per
admitted case, without concurrent regression suites. A separate original 7673bff source
archive supplies the before implementation without resetting the working repository.
Fixtures are generated once outside timed ingestion; numerical bounds and complete
fact/member pairs are independently calculated with Python integer alternatives and
set traversal. Checks run outside timed query latency; they are not PACO kernel output
compared with itself.

Simple fixtures have exact EUR amounts, unique project grain, 10% optional hypotheses
and 5% negative amounts. Sparse graph fixtures add 439 entities, 100 identity decisions,
417 directed relationships, duplicate five-hop paths, overlapping regions, unknown
membership, temporal edge changes, 2% claim revisions and 1% contradictory claims.
Approved path semantics are validated on 32 initial facts and then apply to later
facts without rewriting them. Event/fact/claim/revision/entity/relation counts are
reported separately, including foundation overhead.

Report separately: ingestion throughput, snapshot/planning/numeric/provenance phases,
first query after ingest (no query cache/JIT), warm repetitions, post-unrelated and
post-relevant writes, storage-cold/process-warm reopen, per-worker RSS/peak, process
wall time and closed database size. Raw input objects retained for reference checks
are included in RSS. Startup imports/JIT and storage cache warming are not conflated
with steady-state operator reuse. Baseline full and optimized summary are not the
same provenance workload; full-mode probes provide the comparable feasible subset.

Controlled before ingestion is limited to 1k facts (three expensive trials). Larger
before ingestion remains the explicitly exploratory Phase 05 data, not a fabricated
controlled result. Original 100k has no successful reference performance run. 1M
needs at least 2000006 events, exceeding the explicit namespace state budget; it is
not allocated or claimed measured. Targets are aspirations; failed targets and
remaining bottlenecks are reported with actual values after measurement.

Raw controlled results and the exact reproduction command are recorded below after
the serial matrix completes. No production scalability or competitive speed claim.

## Controlled measured results (2026-12-07)

[Selected medians](../benchmarks/historical.json). Raw profiles excluded. 21 successful trials,
three independent process repetitions per row. All numerical bounds and complete
fact/member pairs matched the independent Python oracle, including post-write cases.
The report records actual source paths and a measured-source SHA256. Final hardening
adds early batch/stream admission and explicit cache-hit plan annotations; no validator,
mathematical operation or measured fixture semantics was removed or relaxed.

Hardware: Windows 10 build 26300, AMD64 Family 25 Model 33 Stepping 2, 16 logical CPUs,
34269589504 bytes physical RAM, Python 3.11.15. No claim of a dedicated benchmark host.

All values below are medians of the three process repetitions. Warm is the third
warm call in each process; the other warm samples are also retained in raw JSON.
Before mode is full; after mode is summary with prepared operators. Ingestion uses
the same typed direct SDK contract and is independent of query provenance mode.

| Revision | Facts | Fixture | Events | Ingest s | Events/s | Facts/s | Cold query s | Warm query s | After unrelated s | After relevant s | Reopen s | DB MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| before | 1,000 | simple | 2,006 | 52.811 | 38 | 19 | 2.074 | 0.170 | 0.169 | 0.166 | 0.172 | 8.8 |
| after | 1,000 | simple | 2,006 | 0.158 | 12,708 | 6,335 | 1.938 | 0.003 | 0.044 | 0.083 | 0.069 | 8.8 |
| after | 1,000 | five-hop graph | 3,020 | 0.327 | 9,227 | 3,055 | 2.003 | 0.003 | 0.121 | 0.073 | 0.107 | 16.8 |
| after | 10,000 | simple | 20,006 | 1.650 | 12,126 | 6,061 | 2.759 | 0.022 | 0.766 | 0.599 | 1.215 | 25.8 |
| after | 10,000 | five-hop graph | 21,470 | 1.967 | 10,918 | 5,085 | 2.972 | 0.024 | 1.027 | 1.007 | 1.629 | 34.8 |
| after | 100,000 | simple | 200,006 | 17.466 | 11,451 | 5,725 | 11.323 | 0.218 | 7.368 | 8.516 | 15.245 | 140.3 |
| after | 100,000 | five-hop graph | 205,970 | 20.317 | 10,138 | 4,922 | 13.000 | 0.241 | 10.058 | 11.093 | 18.011 | 153.5 |

The 100k graph contains 439 entities, 100 identity assertions, 417 relationships,
103000 claims and 2000 temporal revisions, alongside 100000 distinct facts and
explicitly approved five-hop paths. Overlap and unknown membership are preserved;
the grand total never sums duplicate paths or row overlaps.

### Provenance comparison and memory

Comparable 1k simple full-provenance post-relevant-write queries measured 0.166 s
before and 0.097 s after (medians). The much faster after summary warm result is a
different provenance workload and includes compiled input reuse; it is not marketed
as a full-provenance query speedup. At 10k, full provenance measured 1.505 s simple
and 2.581 s graph; graph full used 142156 DAG nodes. Full 100k was not timed: it was
outside the admitted full-provenance probe budget. Summary 100k results do not imply
that a default full trace of that size fits the DAG limits.

Median query-phase per-worker peak RSS was about 3.20 GiB simple / 3.31 GiB graph
at 100k. This includes raw input dictionaries retained for reference validation,
parsed typed events, snapshot/index/operator structures, DuckDB and Python/JIT
allocations. It is not a minimal SDK memory requirement or an isolated allocation
delta. The raw report retains RSS/peak at each query and after ingestion.

### Targets and remaining bottlenecks

- 10k ingestion under 10 seconds: met for both measured fixtures (1.650/1.967 s).
- 100k ingestion under 60 seconds: met (17.466/20.317 s).
- Simple 100k warm query under 2 seconds: met in explicit summary/operator-reuse
  mode (0.218 s); not a full-provenance claim.
- Repeated query under 500 ms: met for both 100k summary fixtures (0.218/0.241 s).
- Cold queries and conservative post-write recompilation remain slow at 100k:
  roughly 11–13 s cold, 7–11 s after a write, and 15–18 s on storage-cold reopen.
  Memory is still substantial. These costs are not hidden by warm-query numbers.
- 1M was not run: at least 2000006 events exceed the explicit 500000-event namespace
  budget. No fabricated timing, throughput or memory estimate is reported for it.
- Original 10k ingestion remains exploratory; original 100k has no successful run.
  The only new controlled before ingestion row is the three-repetition 1k case.

Recommended follow-up: persistent typed/indexed projections for cold opens,
selective snapshot/operator invalidation with reference parity, memory/streaming
improvements and bounded proof reconstruction. Do not introduce a distributed system
or weaken limits merely to admit 1M. Phase 05.5 MCP/APIs remains the next product gate;
providers/frontend and real-world public-data validation are still later phases.

### Reproduction

Run in the repository after offline dependencies are available. Choose an unused
working directory; do not time another regression suite concurrently.

```powershell
git archive --format=zip --output=work/baseline-05.zip 7673bff
Expand-Archive -LiteralPath work/baseline-05.zip -DestinationPath work/baseline-05
```

```python
from pathlib import Path
from paco.performance_benchmark import run

run("work/new-controlled", Path("work/baseline-05/src").resolve(), repetitions=3)
```

Use the locked environment to execute that script. It runs one child at a time,
creates fresh databases, retains per-trial specifications/results and excludes
fixture/reference-check time from query latency. Startup/process wall, JIT-inclusive
first query and storage-cold/process-warm reopen are distinct measurements. The
full-replay/reference tests run separately, after the final code change.

## Phase 06.5 persistent transport measurements
SERVICE_MEASUREMENTS.json retains serial direct/HTTP measurements and 1/4/8-process
loads. The same flat synthetic reference workloads at 1k/10k/100k keep core warm
medians within 1% of the comparable Phase 05.5 report. Inference is isolated in a
process; CPU contention and first-use native compilation still affect wall time.
No algebra/storage optimization or large-scale scheduling is claimed in this phase.
