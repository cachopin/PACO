# Phase 01 ledger

Phase 04 adds read-only `emerge`/`lattice` views over existing snapshots. A late
coordinate is introduced through normal append-only evidence/concept/relation
events, without rewriting facts or adding a new schema version. Derived proposals
remain candidate, with lineage, unresolved coverage and enumeration limits. See
[EMERGENCE.md](EMERGENCE.md) and [VALIDATION.md](VALIDATION.md).

Current extension: phase 03 adds identity/identifier/retraction events, separate
historical identity views and schema v2's additive migration. Existing evidence,
claims and fact IDs are preserved. See [IDENTITY.md](IDENTITY.md) and
[VALIDATION.md](VALIDATION.md) for the executed checks.

PACO now stores explicitly structured events in a local DuckDB file. It does not
extract claims from free text, resolve identities, roll up values or call a model.
Source text is evidence data only. Business concepts, dimensions and grain names
come from the input; the engine does not prescribe an organization/budget schema.

## Run the synthetic example

From the implementation directory, after `uv sync --locked`:

```powershell
uv run --offline --locked paco ledger-example --database work/example.duckdb
uv run --offline --locked paco history --database work/example.duckdb
uv run --offline --locked paco snapshot --database work/example.duckdb --valid-at 2026-01-03T00:00:00Z --as-of 2026-01-01T00:00:00Z
uv run --offline --locked paco snapshot --database work/example.duckdb --valid-at 2026-01-03T00:00:00Z --as-of 2026-01-02T00:00:00Z
```

Create the `work` directory first if it does not exist. The example commits 19
synthetic events and reports the old EUR100000.00 claim and revised EUR120000.00
claim. Repeating it inserts zero events. It includes a separate hypothetical
EUR80000.00 project, an independent supporting message, a source mention and a
location relation. It does not calculate the later golden-scenario totals.

To commit your own structured JSON array:

```powershell
uv run --locked paco ingest events.json --database work/my-ledger.duckdb
```

This command explicitly commits data. It is not the future NLP preview flow.
The packaged input is [ledger.json](../src/paco/fixtures/ledger.json).

## Python API

```python
from datetime import datetime
from importlib.resources import files

from paco.ledger import Paco

with Paco("example.duckdb") as db:
    db.ingest_json(files("paco").joinpath("fixtures/ledger.json").read_bytes())
    result = db.snapshot(
        valid_at=datetime.fromisoformat("2026-01-03T00:00:00+00:00"),
        as_of=datetime.fromisoformat("2026-01-02T00:00:00+00:00"),
    )
    selected = result.facts["fact:budget"].active_claim_ids
    assert selected == ("claim:120k",)
    assert result.claims[selected[0]].value.as_tuple().exponent == -2
```

`ingest_json` accepts a JSON string/bytes array or a list of event dictionaries /
validated `Event` models. A JSONL stream and arbitrary NLP input are unsupported.
`history()` returns the original ordered events. It can be serialized with
`[e.model_dump(mode="json") for e in db.history()]` and ingested into a fresh
database to reconstruct the same state. `Paco(path, read_only=True)` opens an
existing ledger without schema writes. All handles must be closed explicitly or
used as context managers.

## Event and record identity

An event has `id`, `recorded_at`, `transaction_id` and a discriminated `payload`.
The payload has its own `kind` and immutable `id`. Kind-specific IDs are separate
namespaces: a mention and an entity can share the same spelling without becoming
the same object. Explicit `Ref(kind,id)` objects preserve that distinction.

| Payload kind | Meaning |
|---|---|
| evidence | Original source ID/text, observation time, optional author/span, SHA-256 |
| mention | Exact Unicode code-point offsets into an existing evidence text |
| entity | Stable named entity; no automatic equivalence or merging |
| concept | User-defined technical/business term, candidate or confirmed |
| contract | Immutable versioned measure contract: unit, grain, temporal/overlap policy |
| fact | Economic fact identity, contract reference, grain key and explicit scope |
| claim | Evidence-backed assertion with optional fact, object/value, modality and validity |
| relation | Typed, evidence-backed link with modality and validity |
| support | An additional independent evidence source supporting an existing claim |
| revision | Explicit old-claim IDs and replacement claim for the same fact |
| identity | Confirmed same_as/cannot_link or a scoped alias; no economic fact merge |
| identifier | Namespaced identity value, explicit verification flag and evidence |
| retraction | Withdrawal of a prior identity/identifier assertion without deletion |

IDs must be nonblank strings. Unknown fields and duplicate JSON object keys are
rejected. Hard
references must already exist in the database or earlier in the same input array.
Candidate type names and concept aliases are descriptive metadata, not confirmed
semantic links. Confirmed identity assertions and retraction are implemented in
phase 03; see IDENTITY.md.

The same event ID and canonical validated body is an idempotent retry, including
retries of old events after new observations. A changed body for that event ID
fails. A second event cannot rewrite an existing `(kind,id)` record, even with
identical content. Different evidence/source IDs remain separate even for equal
text. Matching labels never deduplicate entities or facts.

## Time and revision semantics

- `recorded_at` is imported knowledge time. New events must be nondecreasing in
  append order; old observations can be recorded now, using their original
  `observed_at`. Evidence cannot be observed later than its recorded event.
- All times require explicit ISO timestamps or datetime objects with timezones;
  numeric epoch inputs are rejected. `as_of` is an inclusive knowledge-time cutoff;
  `valid_at` is mandatory and independent of that cutoff. There is no implicit
  local timezone or relative-date parser.
- Validity is `[valid_from, valid_to)`. A missing end is open-ended. A missing
  start means unknown validity, is surfaced as unresolved and is excluded from
  active selection. A bounded end without a start is rejected.
- A revision suppresses its old claims only while its replacement is valid.
  Outside that interval an older still-valid claim can be selected again. This
  models interval-scoped correction, not permanent deletion. Chained corrections
  and branching corrections are retained. Revision cycles and cross-fact changes
  are rejected.
- Several selected claims for one fact are reported as `conflicting_claims`,
  even if their scalar values match: independent support should use `support`,
  not invent duplicate claim versions. No latest-wins policy is applied.
- Timestamp ties are allowed and ordered by persistent sequence. A timestamp
  cutoff includes all tied events, including ones appended later. For an exact
  reproducible prefix, retain `snapshot.event_ids[-1]` and pass
  `through_event_id=that_id` to `snapshot` or `history` in the Python API.

`transaction_id` preserves importer metadata; the atomic unit is one
`ingest_json` call. A call may contain several source transaction IDs. An
`as_of`/event checkpoint is a historical event prefix, not an assurance that it
coincides with an original ingestion transaction boundary.

## Exact values and evidence

Claim numeric values accept finite decimal strings, integers or Python Decimal;
floats and bools are rejected. JSON/SQL storage preserves decimal strings, so
large amounts do not become binary floats or fixed-width SQL decimals. Numeric
missingness stays `None`, distinct from zero. Currency is never inferred.

A fact claim must name its contract's measure. Known claim/contract units must
match exactly. Unknown units are retained and flagged. Grain coordinates must
match the contract; use explicit null coordinate values for unknowns. A missing
or null fact scope stays unknown and is flagged. Contract
measure/version pairs are unique; new contracts never mutate existing facts.
Only `valid_at` temporal policy and `non_additive` overlap policy are supported;
aggregation declarations are `SUM`, `COUNT`, `NONE`. None is executed in phase 01.

Asserted, hypothetical, inferred and verified are separate stored modalities.
Ingesting a `verified` label does not independently verify its truth. Constraints
can use a `NONE` contract, explicit unit and operator qualifier; they are not
implicitly treated as summable measures.

The snapshot retains all known claims, evidence and revision records, including
superseded claims. `FactState.evidence_ids` lists sources supporting selected
claims and their additional support links. Contract and revision evidence remains
on the corresponding records. This is evidence linkage, not phase 02 Boolean
provenance algebra. A claim's evidence list cites sources without asserting
probabilities, independence or an OR/AND expression.

## Storage and limits

The schema contains version metadata, an ordered `events` table with unique event
and `(kind,record_id)` keys, and per-kind `records_*` tables. Typed Pydantic
validation enforces the metamodel; exact records are stored as JSON. Evidence
projections store their hash separately. Event JSON is authoritative; snapshots
are reconstructed by the pure Python reference replay rather than mutable tables.

All writes use parameterized SQL inside one DuckDB transaction. Invalid batches
roll back event and record inserts together. Database extension auto-install,
auto-load and external access are disabled. The public API has no update/delete
or raw SQL method. This is an application integrity boundary, not tamper-proof
storage: someone editing the file directly can bypass it. Hashes detect content
disagreement; they do not prove source authenticity.

Use one writer in one process. An instance serializes calls with a lock, but
multiple instances/processes and concurrent independent writers are unsupported.
The phase 01 reference implementation replays history and scans claims per fact;
it is not optimized for large ledgers. Inputs/history are materialized in memory.
No throughput, memory, full bitemporal database, algebra, identity resolution or
rollup performance claims are made. Schema v2 transactionally adds phase 03
projections to a v1 ledger without rewriting old events. Read-only v1 access stays
supported; unknown versions are rejected. No UI, LLM or network service is involved.

## Phase 04.5 current extension
Schema v3 adds attributed learning, per-namespace event/source key indexes and projections for immutable concept versions, semantic decisions, analytical definitions and approval decisions. main retains default historical data; named namespaces route through hashed schemas. Raw historical v1/v2 JSON is preserved; legacy attribution stays unknown. One owner service serializes clients, with an OS lease excluding cooperating second writers. New learn requires writer identity and explicit structured inputs. Reused keys with different canonical payloads/envelopes conflict, and batch rollback includes indexes. Evidence authorship remains separate from writers; authority and verification metadata is not authenticated truth. The older phase-specific sections above remain historical context. See SHARED_KNOWLEDGE.md for actual APIs, lifecycle and guarantees.

## Phase 05 additive analytical integration
Event/schema-v3 history remains authoritative. Optional EconomicOverlap records represent potential_overlap/known_overlap among distinct fact IDs and cite immutable evidence; they do not merge any facts. AnalyticalDefinition optionally carries a bounded typed relation_path, separately reviewed against its historical checkpoint. Existing records/events are not rewritten. Existing optional per-kind projections are created on writable open without changing old JSON. Snapshot replay now indexes claim/revision/support selection by fact rather than repeatedly scanning all claims. Real compute/trace read a single historical prefix under the namespace boundary; see COMPUTE.md. Legacy one-hop definitions remain readable and require a new approved typed path version for analytical execution.
