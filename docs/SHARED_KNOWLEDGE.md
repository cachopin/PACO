# Phase 04.5 — Shared Knowledge Hardening

PACO — The computable memory layer for AI agents.
Any model. Any agent. Any harness.

This is the product direction, not a claim that the general compute engine or
MCP server exists. Phase 04.5 implements attributed structured learning and
explicit governance around the existing mathematical kernels. No model inference
is required. Phase 05 remains pending.

## Phase 04 implementation audit

The actual implementation and 104 existing tests were inspected and executed
before changes; all passed. Documentation alone was not used as evidence.

| Requirement | Before 04.5 | Implemented extension |
|---|---|---|
| Concept identity | Stable concept IDs and labels; reversible entity equality | Version-addressed concept/measure/dimension semantics and explicit reviewed relations |
| Concept versioning | No version family for concepts; contracts already versioned | Immutable contiguous ConceptVersion chains |
| Agent attribution | Evidence author labels, no event writer/run envelope | Writer type, agent/run, source event, authority, verification and reported confidence |
| Semantic compatibility | Structural role/type checks only | Explicit signature guard for confirmed equivalence; no inferred business meaning |
| Discovery and approvals | Read-only bounded candidates, no persisted promotion | Evidence-linked versioned definitions and append-only decisions |
| Shared writes | Atomic batch ingestion in one connection; no owner lease | Single-owner service, cooperative OS writer lease and namespace schemas |

Finite containers, transformations, canonical isomorphisms, FCA, NextClosure,
bounded discovery and evidence-linked candidate generation retain their original
implementations. Structural annotations are not semantic authorization.

## Actual interface

| Method | Phase 04.5 behavior |
|---|---|
| learn(input) | Validate and atomically append one structured event or a batch; return inserted event count |
| recall() | Explicit NotImplementedError |
| resolve() | Explicit NotImplementedError; existing identities()/semantics() helpers remain available |
| compute() | Explicit NotImplementedError; existing finite algebra example remains available |
| verify() | Explicit NotImplementedError; supplied verification metadata is only an attributed assertion |
| trace() | Explicit NotImplementedError; raw history/evidence links are inspectable helpers |

These six names reserve the agent-facing vocabulary. Only learn has an implemented
input/result contract; unsupported operations do not return successful placeholders.
Legacy ingest_json remains available for explicitly unattributed historical inputs.
New learn calls require a writer. Input may be an Event, event dictionary, list,
or JSON string/bytes. No free-text extraction or second LLM inference occurs.

Run the packaged deterministic example:

```powershell
uv run --offline --locked paco shared-knowledge-example
```

A minimal structured write through the common in-process service:

```python
from paco import KnowledgeService, Writer

with KnowledgeService("shared.duckdb") as service:
    agent = service.client(
        "research", Writer(id="writer:a", type="agent", agent_id="agent:a", run_id="run:1")
    )
    event = {
        "id": "event:acme",
        "recorded_at": "2026-01-01T00:00:00Z",
        "transaction_id": "tx:acme",
        "source_event_id": "source:acme",
        "idempotency_key": "import:acme",
        "payload": {"kind": "entity", "id": "acme", "label": "ACME"},
    }
    assert agent.learn(event) == 1
    assert agent.learn(event) == 0
```

Clients bind namespace and writer; conflicting supplied envelopes are rejected.
Full envelopes can also be supplied directly to Paco.learn or the CLI:

```powershell
uv run --offline --locked paco learn events.json --database shared.duckdb --namespace research
```

Use the existing typed Event and payload models as the executable input schema.
The packaged fixtures/shared_knowledge.json and shared_example.py show economic
facts, identities, contradictory claims, evidence and dimension promotion.

## Consistency and replay

One KnowledgeService actor thread owns one DuckDB connection. A bounded request
queue serializes independent clients; each learn batch commits one SQL transaction
or rolls back events, projections and deduplication indexes together. Dependencies
must precede their dependents within a batch. A transaction_id is descriptive:
separate learn calls are not merged into a transaction. No broker or distributed
storage is introduced.

A canonical-path process registry plus OS advisory byte lock prevents a second
cooperating Paco writer, including another process, from opening the same file.
Use one service for all writers; do not open one writable DuckDB connection per
agent. Raw DuckDB/file access can bypass application controls. External read-only
connections are not promised to coexist across processes with the writer: use
service snapshot/history helpers. Close the service or its context manager.

Namespaces route all records and reference checks to separate DuckDB schemas.
Default data remains in main; named namespaces use deterministic hashed schema
names registered in main.paco_namespaces. IDs and idempotency keys are scoped to a
namespace. A failed batch can leave an empty namespace/schema registration, but
cannot leave partial knowledge events. This is logical separation, not tenant
security, authentication or an authorization boundary.

Schema v3 adds event_keys and source_keys indexes plus new projection tables.
Writable v1/v2 databases migrate additively; historical JSON bodies are not
rewritten. Read-only v1/v2 histories remain readable. Legacy missing attribution
stays unknown rather than being fabricated.

Replay of an identical canonical event is a no-op. A reused event ID, namespace
idempotency key (event ID fallback), or writer/source-event identity with a
different payload/envelope raises an explicit conflict. Source identity is scoped
to writer type/ID/agent ID, excluding run ID: changing run metadata on the same
source event is a conflict, not a second fact. Retain the original event envelope
when retrying. New IDs and keys cannot automatically identify a duplicate business
fact; no semantic deduplication is claimed. Transactions do not sum conflicting
claims or turn repeated evidence into additional economic value.

A timed-out queued request may finish later. Retry the identical immutable event
and key to obtain idempotent behavior. recorded_at is supplied by the caller and
must be namespace-monotone for new events; it is not an authenticated server clock.
Evidence observation time and claim validity are separate. Historical snapshots
can use through_event_id for an exact immutable event prefix, or existing as_of
and valid_at selection. Revisions and retractions append events; evidence and
original claims are never overwritten.

## Attribution, authority and truth

Writer identifies who submitted an event. Evidence.author_label identifies the
reported original evidence author. Agent ID/run ID are execution attribution,
not evidence authorship. Authority(scope, authority_id, evidence_refs),
Verification(status, verifier_id, method, evidence_refs) and reported_confidence
are supplied assertions with reference validation, not authenticated privileges,
probabilities or truth checks. They do not promote claim modalities. Contradictory
claims remain explicit until an authorized business process makes a separate
recorded decision; this phase does not implement that authorization system.

## Semantic identity and approval lifecycle

ConceptVersion records preserve definitions and their category, scope, unit,
grain, aggregation and value kind. Measures require explicit unit/grain/aggregation;
dimensions require grain. Concept roots and version IDs remain distinct.
SemanticDecision links exact versions with equivalent_to, broader_than,
narrower_than, related_to or incompatible_with. Only explicitly confirmed
reviewed-compatible equivalent_to decisions form quotient classes. Signatures
must match exactly; incompatible constraints and hierarchy cycles are rejected.
Labels, fuzzy similarity, specialization and structural isomorphism do not imply
equality. Signature equality is necessary, not proof of semantic equivalence.
Semantic decisions may be retracted; prior decisions/snapshots remain available.
No unit conversion, grain alignment or contract approval follows automatically.

Read-only emerge remains read-only. To promote a candidate, append an
AnalyticalDefinition citing source_checkpoint_id, valid_at, supporting fact IDs
and evidence. Validation reconstructs bounded discovery at that checkpoint and
rejects fabricated or incomplete candidate shapes/dimensions. ShapeSpec retains
actual positions, roles and type hints. Dimension proposals reference a specific
dimension ConceptVersion and observed predicate. Unknown and multiple memberships
remain preserved; exact-subject one-hop discovery does not acquire implicit
identity-aware or multi-hop inference.

Definitions start candidate. DefinitionDecision records accept or reject a
candidate; an accepted definition may be rejected or superseded. Rejected and
superseded versions are terminal; further work requires a new contiguous family
version. Accepting a replacement with supersedes retires the previous accepted
version atomically in that same decision event. At most one version per family
is accepted. Explicit retirement requires an accepted newer replacement. Decisions
carry rationale and evidence; source facts and definitions remain immutable.
Confirming a concept or accepting semantic equality never accepts a dimension;
accepting a dimension never accepts an aggregation contract.

## Optional common boundary for separate processes

```powershell
uv run --offline --locked paco serve --database shared.duckdb --port 8765
```

This explicit blocking command starts a trusted-local loopback HTTP adapter.
Stop with Ctrl+C. Independent processes POST JSON to http://127.0.0.1:8765/learn:

```json
{"namespace":"research","writer":{"id":"writer:a","type":"agent","agent_id":"agent:a","run_id":"run:1"},"events":[]}
```

Replace events with actual structured events as above. Only POST /learn is
implemented. Unknown operations return 501; invalid/conflicting requests return
409, unavailable service 503. Requests require application/json, no Origin,
a bounded Content-Length (2 MB maximum) and a read timeout. No listener is started
by import or examples. This is not MCP or production HTTP infrastructure. There
is no authentication, remote hosting, durable request queue or tenant security.
The adapter was tested through actual handler byte streams; a real socket
round-trip was skipped because this validation sandbox denies loopback connections
(Windows error 10013). Deployment transport behavior remains unverified here.

## Offline fixture and remaining work

Agents A/B/C/D contribute to shared-acme: A supplies one EUR120,000 economic fact;
B supplies ACME's alternate entity name and identity evidence; C supplies two
industry memberships; D supplies a conflicting EUR150,000 claim about the same
fact. A retry inserts zero events. Identity confirmation is retracted without
changing the fact; a late dimension has persistent versions 1 (superseded) and 2
(accepted). The earlier snapshot reproduces exactly. Source authors and writers
remain distinct. Other namespaces may reuse the same IDs without seeing this data.

Tests also cover semantic incompatibility, hierarchy cycles, historical versions,
failed-batch rollback, process writer exclusion, malformed proposals, CLI,
legacy migration and explicit unsupported operations. See VALIDATION.md for actual
counts and installation checks. No performance or scientific novelty is claimed.

Phase 05 still needs the general SUM/COUNT compiler, contract-aware unit/grain and
overlap handling, supported multi-hop execution, computed trace/export and golden
scenario validation. Agent-facing recall/resolve/compute/verify/trace require real
contracts and implementations in their intended phases. Production identity,
authorization and service deployment require separate design and testing.

## Phase 05 extension (current behavior)
The phase-specific unsupported API table above describes 04.5. Phase 05 now implements structured compute(ComputeQuery) and trace(ComputeResult) through Paco and KnowledgeService/KnowledgeClient, including namespace validation, typed approved paths, temporal replay and serializable provenance. Broad recall/resolve/verify still explicitly fail. HTTP remains learn-only. The accepted 04.5 ledger/owner/idempotency guarantees are preserved. See COMPUTE.md for the current API, limitations and economic assumptions.
