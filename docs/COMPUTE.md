# Phase 05 — Semantic Compute Engine

PACO — The computable memory layer for AI agents.
Any model. Any agent. Any harness.

This phase integrates the existing kernels into a deterministic finite analytical
compiler. No LLM, network, predefined business ontology, MCP server or UI is used.
The before-implementation audit, independent expected results and integration plan
are in [COMPUTE_PLAN.md](COMPUTE_PLAN.md). Actual checks and exploratory measurements
are in [VALIDATION.md](VALIDATION.md) and [COMPUTE_MEASUREMENTS.json](COMPUTE_MEASUREMENTS.json).

## Public API and runnable example

```powershell
uv run --offline --locked paco compute-example
```

This actual ledger/service example has independent agent writers, one EUR120000
asserted ACME fact, Globex EUR200000, a separate optional EUR80000 opportunity,
alternate entity names, confirmed/retracted equality, alternative source evidence,
corporate/geographic paths with five hops and duplicate routes, late industry
classification, approved definition versions, a conflicting EUR150000 alternative,
retries and historical reproduction. Source event writers and original authors
remain distinct. The independent predeclared expectations are 320000 baseline,
[320000,400000] optional scenario and [320000,430000] optional scenario with the
contradictory alternative. The two ACME claims are not added together.

```python
from paco import KnowledgeService, ComputeQuery

query = ComputeQuery(
    namespace="golden",
    measure={"id": "budget:1"},
    contract_id="budget:contract",
    dimensions=("region:definition:1",),
    grain=("organization", "project", "period"),
    valid_at="2026-02-01T00:00:00Z",
    economic_assumption="distinct_facts",
)
# The database must already contain the packaged golden events and approvals.
with KnowledgeService("golden.duckdb") as service:
    client = service.client("golden", {"id": "reader", "type": "human"})
    result = client.compute(query)
    explanation = client.trace(result, fact_id="fact:acme")
    result.export_json("result.json")
    result.export_parquet("rows.parquet")
```

Paco.compute(query) and KnowledgeClient.compute(query) return ComputeResult.
Both contracts are Pydantic models with JSON schema and strict extra-field
rejection. query may be a validated model or dictionary. The query pins a measure
semantic reference, a confirmed contract, an exact aggregation grain, approved
analytical definition version IDs, validity time and namespace. Optional as_of
and/or through_event_id select the knowledge prefix. Stable version IDs are
preferred; an exact concept root chooses its latest known version. Exact labels
and explicitly stored aliases are deterministic alternatives, not fuzzy matches.
Ambiguous/unknown names return status unresolved with explicit version alternatives
and no invented total. Confirmed equivalence may disambiguate compatible versions.
Unsupported contracts/paths/units raise ComputeError (ValueError), not fake success.

SUM requires a confirmed SUM contract. COUNT counts eligible distinct fact IDs,
not claim/evidence/path rows, using confirmed SUM or COUNT contracts. Unknown
amounts may still have known fact counts when a valid claim establishes the fact;
missing claim/validity yields count [0,1], not an invented definite count. Ingested
verified modality is reported knowledge, not engine verification.

Filters are conjunctions of QueryFilter records: field scope, grain, subject or
dimension; values are explicit allowed strings. grain/dimension require a key.
Subject comparison uses confirmed identity classes. Dimension filters refer to
selected approved versions, with existential membership semantics; filter Unknown
explicitly with __unknown__ (reserved; it cannot also be an analytical entity ID).
Subject/dimension entity-ID filters respect the identity quotient; grain/scope
filters compare explicit stored values. Missing dimensions are never invented.

Modalities default to asserted and verified; inferred values require explicit
opt-in. Including hypothetical requires hypothetical_policy optional. conflict_policy
alternatives is default; reject refuses unresolved conflicting claims. Query limits
bound historical events before snapshot materialization, facts/entities/relations, memberships, cross-dimensional products, hop count,
contraction products, numeric digits/exponents before rational conversion, proof
work and provenance nodes/edges. Caps fail explicitly;
no truncated successful sum is returned.

learn remains implemented. Broad recall/resolve and numeric verify remain explicitly
NotImplementedError: numeric constraint semantics are not sufficiently specified to
certify them. compute() or trace() without a structured argument remains unsupported
for legacy callers. trace(result) inspects a computation; it is not a truth certificate
or a query-ID registry. Optional HTTP transport remains learn-only; SDK/service
compute and trace use the existing single-owner namespace boundary. MCP is not added.

## Actual compilation and algebra

The compiler reads one selected historical event prefix and reconstructs one snapshot.
Semantic resolution uses that snapshot, avoiding mixing current definitions with
historical facts. Logical stages expose semantic reference, checkpoint, contract,
grain, entity quotient, approved paths and aggregation. Physical operators expose
actual coordinate-domain sizes, nonzeros, directions, predicate IDs and backends.

1. Resolve the measure version and its confirmed exact-signature equivalence class.
   Validate the explicit confirmed contract, numeric scalar value kind, exact unit,
   grain, scope, temporal rule and allowed aggregation. Currency conversion and
   implicit contract/version bridging are refused.
2. Select active claims at valid_at using the existing revision/snapshot rules.
   Keep fact, claim, evidence and entity identities separate. Filter eligible
   modalities and explicit constraints; preserve excluded/unresolved explanations.
3. Build the actual sparse fact-to-subject incidence and the existing one-hot Q
   entity-to-identity-class projection. Execute Boolean incidence @ Q using the
   existing SciPy CSR composition kernel. Relation coordinates are projected into
   the same quotient without changing fact IDs.
4. Compile each typed finite relation step into a reusable sparse Boolean operator
   on the quotient domain. Execute one CSR product per step with OR-of-AND Boolean
   semantics. Cycles are safe because traversal has explicit finite path length;
   no transitive closure or recursive unbounded search is inferred. Repeated paths
   yield a single fact/member incidence, not path-count weights.
5. Form bounded combinations for multiple dimensions. Unknown membership has an
   explicit coordinate. Multiple memberships retain each full fact contribution;
   mark rows non-additive and compute the grand total from unique eligible facts.
   No automatic proportional allocation or confidence weights exist.
6. Reuse aggregation.aggregate_sparse and tensors.contract_sparse to contract
   fact/bucket incidence with exact rational-scaled interval endpoint vectors.
   Existing overflow proofs choose real COO int64 execution or the exact Python
   fallback; unbounded amounts use the existing explicit unbounded reference path.
   Finite decimal endpoints are serialized exactly without the default 28-digit
   presentation rounding; numeric digit/exponent budgets prevent huge-rational
   expansion. Backend choices remain visible. Empty finite input has a zero total and no rows;
   unknown values in nonempty input remain unknown, not zero.

The independent evaluator shares validated snapshots/contracts but independently
uses connected-component identity reference, set-based path traversal, Fraction
claim alternatives and direct interval summation. It never uses sparse operators.
Generated signed scenarios and cyclic graphs compare bucket memberships, fact IDs,
intervals and totals. Fixed golden expectations are independent of both evaluators.

## Approved typed paths and retroactive dimensions

AnalyticalDefinition extends the existing immutable model with relation_path, a
tuple of RelationStep(predicate_ref, direction, domain, range). direction is forward
or reverse; domain/range are the declared traversal endpoint type IDs. Adjacent
steps must compose, endpoints must have compatible explicit Entity.type_candidate
metadata, predicates must be confirmed concept IDs and relations must be valid at
the query time. Only asserted/verified entity-to-entity relations execute; inferred
and hypothetical membership are not silently promoted to certain paths.

Path proposal validation caps historical facts at 10000, entities/relations at
100000 and traversal at 2000000 work units / 200000 memberships.
Path proposals cite an existing historical source checkpoint, all historical fact
coverage and source evidence. Validation observes an actual supported finite path
at that checkpoint using the same ledger and identity decisions. This is a new
explicit path proposal mechanism, not a rewrite or a claim that FCA proves semantic
correctness. Legacy exact-subject/FCA proposal validation remains intact. Legacy
one-hop definitions without an explicit typed path remain readable but require a
new reviewed version to execute; the engine does not guess endpoint semantics.

Only accepted definition versions can execute. Accepting a replacement supersedes
the prior version; an older knowledge checkpoint still resolves the earlier approval.
Concept confirmation does not approve dimensions or contracts. Dimension grain must
match the explicit measure/query grain in this finite subset. All memberships are
recomputed from historical data and current-at-prefix identity/path definitions;
source facts are never rewritten. Unknown and multiple memberships survive approval.

## Economic correctness and uncertainty

Entity equivalence does not merge facts. Multiple claims on one fact describe
alternatives: the numerical result encloses their minimum/maximum, never their sum.
Alternative claims with incompatible subjects reject unresolved identity; mixed
asserted/hypothetical alternatives on one fact require an unsupported richer scenario
model and are refused. A distinct optional hypothetical x contributes
[min(0,x),max(0,x)], including negative amounts. Interval sums conservatively enclose
modeled scenarios; correlations may widen bounds. These are not probabilities,
statistical confidence intervals or guarantees about unknown real-world events.

More than one selected economic fact requires economic_assumption distinct_facts.
This is an explicit caller assumption, never a conclusion from IDs or equality.
Matching complete scope/grain keys report potential overlap. EconomicOverlap records
can represent potential_overlap or known_overlap with source evidence. Potential
overlap remains visible alongside the assumption; known overlap rejects execution
and has no automatic solver or retraction workflow in this subset.
No general duplicate-economic-event/overlap solver exists.
Never add row totals across overlapping groups to claim an additive grand total.

Unknown numeric values produce unbounded interval endpoints (JSON null), with issues.
Missing relation paths produce Unknown, not real-world absence. Scoped aliases are
not confirmed identity and are reported unresolved where relevant. Fuzzy similarity,
agent confidence and reported verification metadata never become numerical weights.
Unknown scope/grain/unit or incompatible numeric value kind rejects execution.

## Provenance and explanations

The existing hash-consed Boolean DAG carries OR for alternative support and paths;
AND for jointly cited evidence, relation steps, identity proofs, contract, version
and approval dependencies. A claim's evidence_refs are explicitly interpreted as
joint support in this analytical subset; Support records supply alternatives.
Decision/record tokens identify assumptions separately from evidence availability.
Exact-version equivalence proofs are included when semantic bridging is needed.
Identity and semantic proof graphs use finite bounded walk DAGs, not exponential
simple-path enumeration. Nodes/edges/work are capped.

ComputeResult contains per-fact inclusion/exclusion reasons, selected claim IDs,
revision IDs, source evidence, memberships and roots; a shared serialized DAG;
logical/physical plans; selected checkpoint/validity; assumptions and unresolved
coverage. context.records contains relevant source records and writer attribution,
including original evidence authors, source-event IDs, contracts, relations,
semantic/identity decisions, versioned definitions and approval decisions. Decision
context is distinguished from a fictitious AND proof over every redundant decision.

trace(result, fact_id=...) exposes the stored computation without querying newer
knowledge. evaluate_provenance(result, root, assignment) evaluates Boolean availability
of evidence/decision tokens. It does not recompute numerical totals or certify truth.
Unknown membership is an absence-of-supported-path explanation; its provenance is
not a positive proof that the entity lacks a classification. Counterfactual identity,
revision or semantic interventions require actual historical rebuild/recomputation.
Untrusted exported result JSON is not authenticated by trace.

JSON exports retain the complete contract/result/trace. Parquet exports only rows,
with exact bound strings and JSON-encoded coordinates/fact IDs, using installed
DuckDB; retain the JSON companion for full provenance. No pandas/pyarrow dependency.

```powershell
uv run --offline --locked paco compute query.json --database golden.duckdb --output result.json --parquet rows.parquet
uv run --offline --locked paco trace result.json --fact-id fact:acme
```

## Exploratory scaling and limits

compute_benchmark.run records ingestion, snapshot, semantic planning, numeric sparse
execution, instrumented provenance construction, total SDK latency, repeated query
and query after appended knowledge, plus process RSS/peak memory where available.
The scale fixture uses one subject, unique project grain, up to four independent writers (one at 1k, four at 10k),
10% optional hypothetical and 5% negative amounts. It does not claim large graph,
identity/FCA or multi-hop scalability. First-call imports/JIT, shared-machine load,
non-isolated RSS and overlapping instrumented timings are reported explicitly.

Snapshot replay was indexed by fact/claim/revision/support, and the existing finite
aggregator's membership scan was indexed by fact to avoid quadratic Python scans.
No mathematical formula/kernel was replaced. Queries have no per-fact SQL calls
and no full-history replay inside fact execution loops. Repeated queries currently
reconstruct history and proof DAGs; there is no misleading result-cache benchmark.

The current per-event transactional ingestion and per-batch full-prefix validation
are a bottleneck. 100000-fact execution is not claimed: default sparse operand-product
and provenance budgets also limit this case. Report the unrun scale explicitly.
Recommend a focused local bulk-ingestion/indexed snapshot/operator-cache phase with
reference parity and invalidation tests, rather than distributed infrastructure.
Production throughput, tenant security, authenticated authority, general economic
overlap resolution, currency conversion, arbitrary recursion, allocation and full
truth verification remain outside this POC. Phases 06+ are not implemented here.

## Measured exploratory results (2026-12-06)

Windows 10 build 26300, AMD64 Family 25 Model 33 Stepping 2, 16 logical CPUs,
34269589504 bytes reported physical RAM, Python 3.11.15. One trial per size;
no dedicated-host or throughput guarantee. Initial ingestion measurements overlapped
local regression testing. Final query rechecks below ran after that validation
completed, in a fresh process against the same persisted datasets. No result cache.
The 1k first query includes cold imports/JIT; the 10k first query reuses that process.
Proof instrumentation overlaps selection/path stages and is not additive to them.
RSS includes interpreter/libraries and allocations retained from earlier queries.

| Facts | Ingest s | Snapshot s | Semantic plan s | Numeric sparse s | Proof construction s | First query s | Repeated s | After append s | Repeated RSS MiB |
|---|---|---|---|---|---|---|---|---|---|
| 1,000 | 57.213 | 0.032 | 0.000065 | 0.021 | 0.075 | 2.018 | 0.177 | 0.161 | 186.0 |
| 10,000 | 570.558 | 0.599 | 0.000075 | 0.403 | 0.576 | 1.888 | 2.024 | 2.215 | 342.3 |

Times for snapshot/planning/numeric/proof columns use the repeated query; query
columns are complete service wall times. There are no dimension paths in this
scale distribution (path timing is approximately zero); five-hop correctness is
validated independently on the golden/generated fixtures. The 10k repeat returns
[391724,440724] EUR, unchanged after unrelated appended knowledge. Full raw values,
first/repeat/append timings and process peaks are retained in COMPUTE_MEASUREMENTS.json.
100k facts were **not run**: 200006 events, slow per-event ingestion/full-prefix
validation and conservative operand-product/provenance budgets block a credible
POC gate. This is a documented architectural blocker, not a passed scalability test.

To reproduce the default exploratory sizes, choose a fresh directory:

```python
from paco.compute_benchmark import run

run("work/local-measurements.json", directory="work/fresh-benchmark")
```

## Phase 05.1 implementation extension
The historical Phase 05 performance sections above remain unchanged as baseline evidence. Phase 05.1 adds validated bulk staging, disposable incremental record indexes, bounded snapshot/compiled-input reuse and summary/standard/full provenance (full stays default). Query numeric semantics and all economic/semantic guards remain. compute(provenance_mode summary) returns explicit deferred roots/trace, not a proof of truth; Paco.trace reconstructs the original prefix. Actual sparse work bounds replace unrelated Cartesian nnz limits, while the independent Cartesian reference retains a work cap. See PERFORMANCE.md and the current VALIDATION.md report for APIs, capacities and controlled measurements.
