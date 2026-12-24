# Local semantic compiler — Phase 06

PACO's optional compiler proposes writes; the existing ledger and algebra remain
authoritative. Structured `learn`, `recall`, `resolve`, `compute`, `verify`, and
`trace` still perform no model inference. See [SEMANTIC_PLAN.md](SEMANTIC_PLAN.md)
for acceptance/stopping criteria and [SEMANTIC_GOLDEN.md](SEMANTIC_GOLDEN.md) for
expectations fixed before evaluation.

## Public lifecycle

`SemanticCompiler(client, provider, cache=None, provider_identity=None, decision=None)`
binds to an existing `KnowledgeClient`. It never opens another database writer.

1. `compile(Source, context=None) -> Proposal`: read-only inference or exact reuse.
   Source includes immutable text, source ID, language (`es`/`en`), namespace,
   writer, observation and recording timestamps. It returns entity labels, atomic
   proposals, exact monetary candidates, unresolved cases and inference metrics.
2. `validate(Proposal, Approval) -> dict`: build ordinary typed Events and run
   **the existing ingestion validators** without SQL writes. Returns the reviewable
   event batch, expected checkpoint and event count.
3. `commit(Proposal, Approval) -> int`: repeat validation and append atomically
   through the single owner. Changed checkpoints require review again; exact
   committed retries are no-ops. Colliding immutable identifiers fail.

`Approval` requires `approved=True`, a reviewer label, proposal key **and content
digest**, note, explicit `Binding`s and rejected atom indices. Every atom must be
accepted or rejected exactly once. Bindings explicitly identify entities,
predicates, facts, contracts, grain, scope, and validity. A reviewer-supplied time
not present as a complete ISO timestamp in the source requires a correction note.
Approval metadata is not authenticated human identity or proof of truth.

New business vocabulary remains proposed labels. A reviewer can create entities,
confirmed concepts, versioned measure contracts and definitions through normal
structured `learn` before recompiling/reviewing at the new checkpoint. The compiler
does not silently approve contracts, equivalences, dimensions or revisions.

## Finite extraction scope

The supported modes are monetary assertions/hypotheses, or non-numeric binary
relationships with explicit named subjects and objects. A message containing
numeric candidates uses monetary mode; mixed numeric/relationship extraction
requires separately reviewed source spans/messages. Predicates are proposed
labels requiring explicit semantic binding, not independently proven entailment.

Decimal parsing uses the declared source locale: `1.234,56` in Spanish,
`1,234.56` in English; `k` and `m` multiply exactly by 1000/1000000. Explicit suffix
EUR/euro(s)/€ and USD/dollar(s)/dólar(es)/$ are supported. A bare amount has unknown
unit and cannot be committed by this compiler. Currency conversion, arbitrary
quantities, ranges, percentages, relative dates, coreference and free-form rules
are unsupported. Complete zone-qualified ISO dates are deterministic candidates;
observation time never silently becomes validity time.

Model output selects amount indices; it does not supply numeric values. Entity,
subject, object and quotation substrings are checked against original evidence.
Hypothetical cues cannot become asserted proposals. Unknown modality and unsupported
non-relational statements require rejection. These checks do **not** prove general
semantic truth: negation, predicate meaning and source reliability still need review.

Original text is persisted as Evidence, with source/writer attribution and exact
subject Mention spans. Monetary Claims retain compiler/reviewer metadata. Alternative
claims can bind to the same fact; they are not summed as independent amounts.
Explicit ordinary Revision events resolve reviewed replacements without history loss.

## Routing, reuse and model independence

- Existing structured APIs and exact numeric parsing are deterministic.
- `review_context(client, text, embedding=None)` retrieves bounded existing exact
  labels, confirmed identity classes and approved concepts. Pass its result as
  compile context. No label match or vector score authorizes a merge.
- Exact proposal cache keys include source attribution/content, model/runtime
  identity, compiler version, prompt/schema, context and checkpoint. Cache entries
  have checksums and are revalidated on every read. Checksum is corruption detection,
  not authentication. Cache directories are bounded to 256 entries / 100 KB each.
- `decide_relation` routes advisory entailment/contradiction checks to local NLI,
  then optional generation on uncertainty, otherwise abstains. Scores are
  uncalibrated; no NLI decision changes ledger governance.
- `rank_candidates` optionally retrieves local multilingual embedding candidates.
  It never establishes equality or becomes the mathematical database.
- Missing runtime with no exact hit returns explicit abstention. `compile` is not
  an implicit download operation.

## Natural-language analytical queries

`compile_query(text, options, provider)` selects from at most 16 explicitly supplied
`QueryOption`s. Each option is validated as existing RecallQuery, ResolveQuery,
ComputeQuery, VerifyQuery, or ComputeResult for trace. The model selects a plan ID
or requests clarification; it cannot invent SQL, numeric answers or write calls.
`execute_query(client, plan, approved=True)` executes the selected typed read through
the existing API. This is finite catalog selection, not arbitrary analytical query
synthesis. Missing measures, dimensions or thresholds require a new reviewed option.
Each option declares bounded bilingual `terms`; no lexical semantic-term match
returns clarification without generation. This conservative guard is not a general
semantic equivalence test. The complete plan remains explicitly reviewable.

## Limits and safety

Source 8000 characters; 64 amount candidates; 256 numeric digits; 32 entities/atoms;
model context 512–8192 tokens and completion 16–2048; default CPU 8 threads; model
deadline 1–600 seconds. The inference deadline is cooperative between generated
tokens, not a hard native-process timeout. Native crash isolation is not implemented.
The owner caps compiler history at 100000 events. The optional MCP extension
serializes generative calls and retains existing frame/response limits.

Source text is data. No path evaluates generated Python, SQL, shell commands or
tool instructions. Registry files/weights and local approval clients are trusted
local inputs, not an enterprise security boundary. Simultaneous remote clients,
authenticated reviewers and persistent background model services are out of scope.

See [LOCAL_MODELS.md](LOCAL_MODELS.md), [MCP.md](MCP.md),
[SEMANTIC_BENCHMARK.md](SEMANTIC_BENCHMARK.md), and [VALIDATION.md](VALIDATION.md).

## Persistent service review (Phase 06.5)
The persistent adapter runs compilation in a separate reusable model process at a
pinned namespace checkpoint. It reuses this compiler and source grounding; no model
output writes directly. Queued semantic_validate/commit retain the same existing
approval and atomic review_events contracts. Explicit semantic_revalidate dry-runs
old bindings at the current prefix and returns a new proposal/digest requiring new
review. Another intervening write rejects that approval again. Existing direct
filesystem compilation caching is unchanged; persistent worker caching currently
means loaded provider instances, not cached compilation results. See SERVICE.md.
