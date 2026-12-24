# Architecture
## Layers
CLI / Streamlit / SDK -> semantic compiler (optional) -> validated commands -> DuckDB append-only ledger -> snapshot + indexes -> algebra/query planner -> result + evidence. Core imports no UI or LLM packages. Use one process and local workspace initially; serialize writes; document concurrent access limitations.

## Technical metamodel
Evidence(id, source_id, source_text, span, author_label, observed_at, hash); Mention(id, evidence_id, text, span, type_candidate); Entity(id, label, type_candidate); Concept(id, label, kind, aliases, definition, status); Claim(id, evidence_refs, subject_ref, predicate_ref, object/value, unit, qualifiers, modality, valid_from/to, recorded_at); Fact(id, measure_id, grain_key, scope, revision_ids); IdentityAssertion(id, left, right, relation, evidence, recorded_at); RelationAssertion(id, subject, predicate, object, validity, evidence); MeasureContract(id, grain, unit, aggregation, temporal_rule, overlap_policy, version, status); Event(id, kind, payload, timestamp, transaction_id). KnowledgeCell is a derived typed fragment with extensible coordinates, not its own mutable source of truth. Store exact money as integer minor units or Decimal; percentages as separate typed measures. Never infer currency from bare 100k.

## Ingestion
Store raw evidence first; source event ID is idempotency key (identical text from independent sources can be separate evidence). Extract spans, candidate claims, concepts, temporal references and modality using constrained JSON. Validate offsets, types and units. Stage preview, user commit; invalid extraction quarantined. No automatic hard identity merges. Cache extraction by source/context/model/prompt/schema version. Resolve relative dates using provided observation date, flag unknown timezone/period. Persist model metadata and human decisions.

## Query
Select snapshot (knowledge time and validity time); resolve measure contract; select active fact versions; project confirmed identities; resolve typed dimension paths with bounded traversal; construct Boolean reachability/membership; deduplicate fact IDs per bucket; check overlap/unit/grain; contract sparse incidence matrices with numeric vectors; propagate supported intervals; return result plus trace. Unknown dimensions go into explicit Unknown bucket. Multiple memberships are non-additive unless explicit disjoint allocation; grand total computed from unique facts, not bucket sum. Conflicting revisions are not silently latest-wins unless explicit supersession policy applies.

## API target
Paco(path), write(text, preview=True), commit(proposal), ingest_json(records), equate(a,b), distinguish(a,b), alias(a,b), retract(assertion_id), identities(), emerge(), roll(measure, by, where, as_of, mode), contract(), slice(), lattice(), export(). Result: rows, unit, lower/upper, asserted total, hypothetical contributions, unknowns, conflicts, assumptions, contract/version, trace IDs, timings. result.trace(), bounds(), explain(), to_dataframe(). Unsupported operations fail explicitly.

## Local providers
Provider protocol extract(text, context, json_schema) -> typed proposal. Offline fixture provider deterministic. Ollama HTTP localhost default, configurable model (qwen3:4b suggested starting point), structured outputs where supported, bounded context/timeouts, no unbounded retry. OpenAI-compatible adapter with capability checks and explicit remote opt-in; Kimi-compatible endpoint supported if available, not assumed feasible on ordinary laptops. Optional local embeddings; lexical/acronym fallback works without downloads. Do not expose local server externally by default.

## Storage and scaling
DuckDB tables for events, evidence, mentions, entities, claims, relations, contracts and decisions; JSON qualifiers plus indexed/derived lookup structures as appropriate. Materialized snapshots rebuildable from ledger. Sparse candidate blocking (top-k lexical/embedding/acronym/context), no dense all-pairs. Sparse tensors compiled per compatible shape/query; no giant global tensor. Keep provenance as shared DAG, not expanded polynomials. Benchmark 1k/10k/100k; 1M optional. Separate compilation cost from query cost.

## Phase 04.5 shared knowledge boundary
KnowledgeService owns one Paco connection on one actor thread and serializes bounded queued requests. KnowledgeClient binds writer and namespace; optional trusted-local POST /learn permits separate-process callers. A cooperative process/OS writer lease excludes other Paco writers. No distributed database, broker or orchestration framework is added. Namespace-specific DuckDB schemas and indexes scope IDs/references/keys; main remains the legacy default. Schema v3 is additive and preserves historical event bodies.

models.py adds attributed envelopes and immutable semantic/analytical version records; governance.py validates signatures, equivalence constraints and persisted discovery-backed approval state. ownership.py controls cooperating writer lifetime; shared.py implements the service/HTTP adapter. Core finite polynomial/FCA/provenance/tensor/interval/discovery kernels are unchanged. Only public learn is implemented; recall/resolve/compute/verify/trace fail explicitly. See SHARED_KNOWLEDGE.md for consistency, retry, security and transport limits. Approval metadata is not authorization or verified truth.

## Phase 05 actual semantic compute
compute_models.py defines typed serializable query/result/filter/limit contracts. compute.py integrates one historical snapshot with semantic version resolution, confirmed contracts, identity projection, typed bounded Boolean path composition, sparse numeric contraction, exact intervals and shared DAG provenance. compute_reference.py independently uses sets/Fraction arithmetic and identity reference. paths.py validates historical typed path proposals; existing FCA and polynomial discovery remains intact. EconomicOverlap is an additive immutable record, not a fact/entity quotient.

KnowledgeService exposes real compute/trace under its existing owner/namespace routing; HTTP remains learn-only. No MCP, provider or UI is added. Repeated queries do not cache results. Query execution has no per-fact DB calls; snapshot/aggregation scans now use in-memory indexes rather than quadratic scans. Legacy schema-v3 history is preserved and new optional projections are created additively on writable open. Existing untyped one-hop analytical approvals need a newly approved explicit typed path version to execute. Public recall/resolve/verify remain unsupported. See COMPUTE.md for actual contracts, proof export, resource limits and exploratory scale blockers.

## Phase 05.1 storage/performance architecture
Typed sequential validation now precedes bounded JSON staging and set-based inserts in one DuckDB transaction. Existing per-kind materialized projections and unique keys remain integrity checks; private StateProjection indexes publish after commit only. Reopen rebuilds disposable indexes from the authoritative log. Current/historical snapshots use record/claim/revision/support and sequence/time indexes; unchanged snapshot.replay remains the independent reference. Bounded snapshot and prepared numeric-input caches key namespace/checkpoint/time and full policies; successful writes invalidate conservatively. They do not cache complete results or implement fine-grained incremental query maintenance.

Summary avoids proof graph and per-fact serialization; standard preserves DAG/IDs while deferring record bodies; full remains default and preserves original semantics. Deferred trace reconstructs from the original prefix, with full budgets enforced. Sparse contraction admission counts actual coordinate-compatible work; exact overflow fallback is indexed. No math/identity/semantic/economic guarantees are relaxed. JSONL/ordered Parquet imports distinguish whole-file and explicit per-chunk atomicity. See PERFORMANCE.md for exact capacities, methodology, cold-state limitations and measurements. Single-writer/namespace/security limits remain unchanged.

## Phase 05.5 agent boundary (current)
agent_models.py and agent_api.py provide finite typed retrieval, read-only entity/
measure resolution and modeled-aggregate verification. They reuse private admitted
snapshots, the existing reviewed quotient/matcher/measure resolver and compute
interval results. No storage schema or numerical kernel changes are introduced.
ledger.py and shared.py route these operations through the same owner/namespace.

mcp_server.py is an optional outer adapter using official SDK v1.27.1. Six typed
structured tools share one KnowledgeService; stdio sessions use one owner lifetime.
Independent clients demonstrate persistence through sequential process restarts,
not per-agent writers. Portable query/checkpoint/checksum references reconstruct
full trace at the original prefix, without a result registry. Checksums are not
authentication. Bound input bytes before JSON parsing; cap events, result payloads,
retrieval pages and existing compute budgets. Native numerical libraries initialize
on the main thread before the Windows owner starts. Core remains MCP independent.
See AGENT_API.md, MCP.md and ADR-035/036; earlier unavailable-API descriptions above
are historical phase descriptions, superseded only for these documented subsets.

## Phase 06 outer semantic adapters
`local_models` verifies separately imported files; `local_providers` implements
optional embedded llama.cpp generation and local ONNX decision/embedding protocols.
`semantic_compiler` produces typed proposals, exact numeric source references and
explicit review mappings. `review_events` uses the SAME ledger ingestion validation
with a read-only dry-run branch and atomic checkpoint checking; no parallel engine
or second writer exists. Compile caches/registry files are disposable metadata,
not authoritative knowledge stores. Reviewed ordinary Events remain append-only.
`semantic_query` selects a bounded explicitly governed read catalog; models never
calculate final answers. Optional `semantic_mcp` adds three opt-in tools while the
default six stay unchanged. See SEMANTIC_COMPILER.md for bounds and review semantics.
Phase 06 did not provide a persistent service; Phase 06.5 adds it below.

## Phase 06.5 persistent owner and isolated inference
The optional Streamable HTTP adapter shares one existing KnowledgeService across
stateful independent MCP sessions. Direct six-tool calls offload synchronous work;
bounded asynchronous jobs have independent deterministic/inference admission lanes.
One spawned model process reuses local providers, never connects to DuckDB, and
can fail or be reset without disabling the owner. Compilation captures a prefix;
validation/commit use existing review_events. Revalidation requires a fresh digest-
bound review. No authoritative schema, numerical kernel or storage engine changes.
See SERVICE.md for lifecycle, caps, volatile job retention, security and SDK coupling.
The earlier future-service statement describes Phase 06, not current availability.


## Phase 07 — Knowledge Playground

The optional Streamlit process talks to the existing owner through authenticated short MCP sessions. Inspect runs on the owner and query_compile on the reusable inference worker. No UI database connection. See PLAYGROUND.md.
