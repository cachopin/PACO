# Phase 03: identity review and quotient sets

PACO now proposes entity matches and records explicit, reversible identity
decisions. Similarity never creates equality. Confirming entity equality never
merges evidence, mentions, claims or economic facts.

## Run the offline ACME example

```powershell
uv run --offline --locked paco identity-example
```

The example combines the original ledger JSON with six additional synthetic
records from `src/paco/fixtures/identity.json`, entirely in memory. It shows:

- ACME versus ACME SL lexical/legal-form matching, an ACME acronym expansion and
  a separate ACME Technologies candidate.
- Context and identifier observations, with absent observations masked.
- A scoped alias leaving the partition unchanged.
- Explicit same_as confirmation producing a shared identity class.
- Actual sparse Boolean projection removing repeated membership paths while
  preserving both original fact rows.
- A verified identifier conflict rejecting a proposed union.
- Retraction restoring the earlier partition without changing facts or evidence.

The example is synthetic; it does not assert anything about real organizations.
It does not execute the future full rollup compiler or infer semantic mappings.

For an existing ledger, these commands are read-only:

```powershell
uv run --offline --locked paco identities --database work/example.duckdb
uv run --offline --locked paco candidates --database work/example.duckdb --top-k 5
```

CLI writes continue through explicit structured `paco ingest`; the Python SDK
also exposes equate, distinguish, alias and retract. There is no UI or model.

## Explicit decisions and historical reads

```python
from paco.ledger import Paco

with Paco("example.duckdb") as db:
    # These entity/evidence IDs must already exist in your ledger.
    db.equate(
        "entity:acme",
        "entity:acme-sl",
        assertion_id="review:acme-same",
        recorded_at="2026-01-04T00:00:00Z",
        evidence_refs=["evidence:identity"],
    )
    state = db.identities()
    print(state.trace("entity:acme-sl"))
    db.retract(
        "review:acme-same",
        retraction_id="review:undo-acme",
        recorded_at="2026-01-05T00:00:00Z",
        evidence_refs=["evidence:identity"],
    )
```

SDK methods append normal immutable events and return inserted-event counts.
Default event/transaction IDs are deterministic from the supplied assertion or
retraction ID; callers may override `event_id` and `transaction_id`. Repeating
the same canonical event is idempotent. All original ledger collision, reference,
time and atomic rollback rules still apply. JSON input follows the same checks;
calling ingest directly cannot bypass hard identity constraints.

| Record/action | Semantics |
|---|---|
| identity / same_as / equate | Explicit confirmed global equivalence of two entity IDs |
| identity / cannot_link / distinguish | Hard global prohibition against sharing an equivalence class |
| identity / alias | Directional naming assertion in a required explicit scope; no equivalence edge |
| identifier | Entity, namespace, value, explicit verified flag and evidence |
| retraction | Evidence-backed withdrawal of an earlier identity/identifier record |

Each decision needs existing evidence and entity references. Self-decisions are
rejected. Alias requires scope; global same_as/cannot_link reject scoped input to
avoid implying conditional equality is transitive globally. All these decisions
are knowledge-time assertions, without a separate business-validity interval.
Use `identities(as_of=...)` or `identities(through_event_id=...)` to rebuild a
historical prefix. Normal fact/claim validity selection remains separate.

Retraction never deletes or rewrites a record. Retraction targets either identity
or identifier records, with `target_kind="identifier"` when withdrawing a verified
identifier. A second different retraction of an already withdrawn assertion is
rejected; replaying the identical retraction event is a no-op. Retractions cannot
target retractions. To restore a decision, append a fresh assertion. Removing one
redundant equality edge may leave the class connected through other edges.

## Hard constraints and identifier governance

A same_as union is rejected if any cannot_link crosses its resulting component,
even when the proposed pair does not directly appear in the cannot_link record.
A new cannot_link within an already confirmed class is also rejected.

Verified identifier namespaces must be explicitly understood as single-valued
identity schemes: one equivalence class may not contain two different verified
values for the same namespace. The namespace must include jurisdiction/type when
those distinguish schemes. Value spelling is preserved; no implicit formatting,
case or jurisdiction normalization is performed. The verified flag is a supplied
human/system assertion, not a result of an online registry lookup.

Conflicting verified identifiers reject both union-first and identifier-first
write orders. Unverified identifiers can contribute compatibility observations
but do not impose hard cannot-link constraints. Equal verified identifiers do not
automatically merge entities. Retracting an identifier can remove that constraint
while preserving the source record. A scoped alias may coexist with a cannot_link
because a naming assertion is not identity.

## Reference algorithm, quotient and projection

`identity_reference()` independently computes connected components by graph
traversal. `resolve_identities()` rebuilds them using union-find. Both use only
active confirmed same_as edges, then check every hard constraint. Rebuilds are
full-ledger reference-scale operations in this POC, not incremental deletion
algorithms. Cached component constraint indexes make candidate checks avoid
scanning every assertion for every scored pair.

Each class is represented by its lexicographically smallest original entity ID.
That representative may change after a merge/split and is not a new persistent
business ID. Every original ID remains accessible. IdentityState maps are
read-only and each read is rebuilt from ledger events. Its trace lists the active
equality decision graph and source evidence for a component; it is not a minimal
proof path or an AND over all redundant decisions.

`state.projection()` creates a real sparse one-hot Q from the ordered entity axis
to the ordered identity_class axis. Each entity has exactly one class coordinate.
`state.project_membership(M)` computes Boolean `M @ Q` using the phase 02 CSR
kernel and preserves the fact axis. Duplicate paths into a class become one
membership; different fact IDs remain different rows. Input coordinate labels
must match the projection's entity domain exactly. No fact values or source IDs
are rewritten. This is a finite quotient-set projection, not a vector-space
quotient or a duplicate-economic-fact solver.

## Sparse candidate generation and scoring

`db.candidates(contexts=..., **options)` reads entities and active identifiers at
one historical prefix. Context is optional caller-supplied label tuples, not an
inferred location/industry ontology. `paco.matching` also accepts explicit Profile
objects for standalone proposal experiments.

Names are case-folded and accent/punctuation normalized for scoring only.
A small declared list of legal suffixes is ignored at the end of names; neither
labels nor stored evidence are rewritten. Lexical features use token Jaccard;
acronyms compare a short name with an expansion's initials; context uses token
Jaccard; identifier agreement observes only shared namespaces. These are limited
heuristics and may produce false positives or miss abbreviations.

An inverted index of name tokens/acronyms, context tokens and identifier values
generates candidate pairs. There is no dense entity-by-entity comparison. Pairs
are canonical and deterministic. Oversized blocks are skipped and reported;
generation stops at the explicit pair cap and marks truncation. Defaults are
128 entities/block, 20000 candidate pairs and top-k 5 per entity. The returned list
is the union of each entity's top-k, so its final degree can exceed k when another
entity selects it. Top-k pruning is a declared selection, while `truncated` marks
generation caps/skipped blocks. Neither mode guarantees complete recall.

For the retained generated pairs, SciPy CSR stores a candidate-by-feature matrix
and a separate Boolean observed mask. A missing feature is not a zero observation:

`score = sum(weight * observed_signal) / sum(weight for observed features)`.

Default weights are lexical 4, acronym 2, context 2, identifier 4. Weights must be
finite and nonnegative. Empty evidence or zero observed-weight sum yields None.
Positive weights are normalized before float sparse dot products to avoid large
weight-sum overflow; unrepresentable weight dynamic ranges are explicitly
rejected. `score_reference()` uses exact Fraction arithmetic for parity checks;
sparse score comparisons use a documented 1e-12 absolute test tolerance. Money
and interval kernels remain exact and are not routed through these float scores.

Scores are compatibility signals, never probabilities. A high score cannot
override cannot-link or verified identifier conflicts. Blocked candidates retain
their signal explanation and a blocked reason. Candidate generation is read-only
and cannot create transitive links. Optional embeddings, learned matching and
external registry/provider calls are not implemented or required.

## Storage migration and limits

Schema v2 adds identity, identifier and retraction projections. Opening a schema
v1 ledger for writing performs the additive migration transactionally: existing
event/evidence bodies and IDs are untouched. Read-only v1 opening still works and
does not migrate. Unknown schema versions remain rejected. Snapshots now include
raw identity assertions, identifiers and retractions, while derived partitions
are returned separately by identities().

All original one-process writer and application-integrity limits remain. Full
rebuilds, bounded proposal recall, heuristic names and caller-declared identifier
schemes are explicit limitations. No benchmark or production/security claim is
made. Evidence-disabled structural identity counterfactuals require rebuilding
the active decision graph; this phase exposes explicit append-only retraction,
not an automatic fact/identity truth-maintenance solver.

Regression/property tests cover union-find/reference parity, ACME/acronym cases,
unknown features, sparse/exact score parity, caps, nontransitive similarity,
cannot-link and identifier conflicts in both write orders, redundant edges,
retraction/history, one-hot projection, no fact collapse, migration and export
rebuild. See [VALIDATION.md](VALIDATION.md) for actual executed results.

## Phase 05 compute integration
The existing reversible entity quotient and one-hot projection are reused by the compiler. Actual Boolean incidence @ Q and quotient-indexed directed relation products preserve fact IDs and eliminate path multiplicity before monetary contraction. Identity proof DAGs and original decisions/sources appear in trace; retraction/history changes attribution without merging economic events. Alias-only knowledge remains unresolved. The existing identity implementation is unchanged. See COMPUTE.md for domain typing, resource bounds and economic assumptions.
