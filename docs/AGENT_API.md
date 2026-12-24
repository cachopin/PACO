# Agent API — implemented Phase 05.5 subset

PACO provides six deterministic primitives. Core modules do not import MCP, a model
provider or UI. All source text is untrusted data. The implementation is a local
experimental engine, not a truth certification service. See COMPUTE.md for the
unchanged finite algebra, temporal and economic contracts, and MCP.md for transport.

## Ownership and typing

Use one `KnowledgeService(path)` with namespace/writer-bound clients, or a single
`Paco(path)` owner. Close it before another process opens the same file. Service
requests serialize through the existing bounded actor queue. Namespaces separate
records logically; writer metadata is attribution, not authentication.

All query/result types are Pydantic models with JSON schemas and unknown-field
rejection. Dictionaries are accepted and validated. `RecallQuery`, `RecallResult`,
`ResolveQuery`, `ResolveResult`, `VerifyQuery`, `VerifyResult`, `ComputeQuery` and
`ComputeResult` can be imported from `paco`. Calling a primitive without its
required structured argument remains explicitly unsupported.

| Primitive | Input | Result | Writes |
|---|---|---|---|
| learn | Event, structured event dict/list or JSON; explicit writer | inserted event count (int) | Atomic append |
| recall | RecallQuery | RecallResult | No |
| resolve | ResolveQuery | ResolveResult | No |
| compute | ComputeQuery | ComputeResult | No |
| verify | VerifyQuery | VerifyResult | No |
| trace | ComputeResult, optional fact_id | trace dict | No |

`learn` retains immutable Event/payload contracts, exact retry no-ops, collision
rejection, sequential reference validation and atomic rollback. `compute` and
`trace` retain their existing signatures and defaults. SDK compute defaults to
full provenance; the MCP adapter explicitly defaults to summary.

## Recall

Required: explicit timezone-aware `valid_at`. Optional: `namespace` (default
`default`), `as_of`, `through_event_id`, `max_events` (1..500000), `kinds` (default
fact), `ids` (at most 100 exact record IDs), `subject` (typed exact Ref), `predicate`
(exact predicate ID), `measure` (SemanticRef), `active_only` (default true),
`limit` (1..100, default 50), and `offset` (0..500000).

All 18 persisted record kinds are readable. Filters are conjunctive; subject and
predicate compare the corresponding stored fields, without inferred equality or
path traversal. Records lacking those fields do not match. Measure filtering is
supported only for facts and claims, using the existing confirmed measure resolver
and reviewed semantic equivalence. Ambiguous semantics returns `unresolved` with
alternatives rather than silently selecting a meaning. `active_only` selects
valid, nonsuperseded fact claims, valid relations and facts with active claims.
It does not hide historical identity/semantic/approval events: use resolve or
the existing governance helpers to interpret their lifecycle.

Results sort by kind then immutable record ID and carry the selected checkpoint,
record/event IDs, original payload, available evidence pointers and fact unresolved
cases. Evidence bodies can be fetched with `kinds=["evidence"]` and exact IDs.
An empty result is not proof of real-world absence. Retrieving an original record
does not assert that every historical assertion is currently active or true.

For subsequent pages, keep the same query/time/filters and set `through_event_id`
to the first response's checkpoint and `offset` to its `next_offset`. A nonzero
offset without a checkpoint is rejected. No continuation is returned for empty
knowledge. Pagination bounds output, not snapshot cost: the finite admitted
prefix can still be scanned and sorted. There is no full-text/embedding search.

```python
from paco import KnowledgeService, RecallQuery

with KnowledgeService("shared.duckdb") as service:
    reader = service.client("research", {"id": "reader", "type": "human"})
    page = reader.recall(RecallQuery(namespace="research", valid_at="2026-02-01T00:00:00Z"))
```

## Resolve

ResolveQuery uses the same explicit snapshot fields, plus `target` (`entity` or
`measure`), `reference` (exact ID or exact label), `include_candidates` (false),
and `max_entities` (1..10000). Entity lookup uses existing confirmed identity
classes; labels are exact and multiple nonequivalent matches remain unresolved.
Retractions rebuild classes at the chosen prefix. Evidence and active equality
decision IDs are returned. Source entities and economic facts are never rewritten.

Optional candidates reuse the existing sparse lexical/acronym/identifier matcher,
hard constraints and caps (20000 pairs, block size 128, top-k 5). At most 100
relevant candidates are serialized; truncation is explicit. Scores are heuristic
compatibility, not probabilities. They never create confirmed equivalence.
Measure resolution reuses the compute measure resolver: exact version or confirmed
concept root/latest-at-prefix version, exact label/alias, reviewed compatible
equivalence only. It is not a general natural-language resolver. Unsupported target
categories fail validation. Decisions are written explicitly through learn, not resolve.

## Verify

VerifyQuery contains a complete ComputeQuery, comparator, exact decimal `threshold`
and explicit `unit`. Comparators: `le`, `lt`, `ge`, `gt`, `eq`. Thresholds reject
floats/bools/nonfinite values and more than 256 digits or exponent magnitude 256.
The engine computes fresh under the query's existing policies and resource limits.

| State | Meaning |
|---|---|
| satisfied | Every value in the nonempty modeled interval meets the constraint |
| violated | Every value in that interval violates the constraint |
| indeterminate | Interval crosses the boundary, bounds are unknown, semantics unresolved or no facts selected |
| unsupported | Comparator unsupported or constraint unit differs from computed unit |

For `x <= 10`, [1,9] satisfies, [11,12] violates, [9,11] is indeterminate.
Equality requires a singleton exactly at the threshold; a disjoint interval
violates equality. Missing facts do not satisfy constraints via an empty sum.
Malformed queries and unsupported underlying compute semantics still raise explicit
errors; they are not converted into satisfied/violated. The returned ComputeResult
retains assumptions, issues and provenance/trace reconstruction information.
This verifies an explicit modeled aggregate, not arbitrary stored prose constraints,
real-world completeness, source authenticity, statistical confidence or truth.

## Compute and trace

Use the existing pinned confirmed contracts/measure versions, approved typed paths,
explicit economic independence and exact interval policies in COMPUTE.md.
No parallel mathematical engine was added. Summary defers proof construction;
ledger-backed trace reconstructs the exact original prefix subject to full proof
limits. A computable summary does not promise that its detailed proof fits the cap.
MCP uses a portable query/checkpoint reference rather than a mutable result registry.

## Explicitly outside this phase

No LLM/NLP extraction, embeddings, automatic merges, arbitrary constraint language,
general concept/dimension resolution, currency conversion, economic overlap solver,
authentication, tenant security, frontend, remote transport or distributed writers.
Core API no-argument errors and older helper APIs remain compatible. Optional MCP
installation is unnecessary for direct SDK operations.

## Optional Phase 06 raw-language facade
Structured `learn` remains unchanged and never invokes AI. Raw text goes through
`SemanticCompiler.compile`, `validate`, `commit` with typed Source/Proposal/Approval
contracts and explicit binding decisions. `review_context` reuses known candidates
without merging; `compile_query` selects an explicitly supplied typed read plan.
See SEMANTIC_COMPILER.md. Optional semantic MCP tools are separate from the six
existing primitives and only `semantic_commit` appends reviewed knowledge.

## Persistent client sessions (Phase 06.5)
All six contracts above are preserved over optional local Streamable HTTP. A single
owner serves independent clients; bounded jobs optionally expose explicit queued,
running, completed, failed, cancelled and rejected states. See SERVICE.md for the
operation-specific job envelopes, model proposals/review, current-prefix revalidation,
timeout semantics and volatile retention. Portable compute references remain pinned
to original historical evidence; an expired job does not mean a write rolled back.
