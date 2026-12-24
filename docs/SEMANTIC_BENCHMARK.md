# Phase 06 semantic measurements

This is a finite synthetic local evaluation, not a general language-understanding
or energy-efficiency claim. Frozen expectations are in SEMANTIC_PLAN.md and
SEMANTIC_GOLDEN.md. Raw outputs/errors are retained under `semantic_results/`;
SEMANTIC_MEASUREMENTS.json aggregates actual runs.

## Extraction

100 messages: 20 development, 80 held-out; equal Spanish/English counts, two
business domains (sustainability budgets and logistics costs). The split uses
different entity/value/message combinations but overlapping templates. Monetary
facts are scored as exact (subject, value, unit, modality) tuples. Predicate
interpretation is **not** included in that tuple metric and still requires review.

| Final frozen extractor | Development | Held-out |
|---|---:|---:|
| Messages / generative calls | 20 / 20 | 80 / 80 |
| Entity TP / FP / FN | 20 / 0 / 0 | 80 / 0 / 0 |
| Monetary fact TP / FP / FN | 14 / 0 / 0 | 56 / 0 / 0 |
| Entity and monetary-tuple precision/recall/F1 | 1.0 | 1.0 |
| Exact numerical matches | 14/14 | 56/56 |
| Monetary modality matches | 14/14 | 56/56 |
| Binary relationship direction matches | 2/2 | 8/8 |
| Input tokens | 11295 | 45288 |
| Generated tokens | 987 | 3984 |
| Generative inference seconds | 114.712 | 448.371 |
| Exact cache reuse with generation disabled | 20/20 | 80/80 |

Both languages/domains have zero FP/FN for the evaluated monetary/entity tuples,
so their macro F1 is also 1.0. All failed or malformed generations would count in
the denominators; none occurred in the final held-out run. There were 72 held-out
atomic proposals: 56 monetary, 8 relationships and 8 unknown/non-relational
statements. The latter are explicitly unsupported and cannot be committed as
facts by this compiler. Thus 64/72 atoms are supported candidates (88.89%), 8/72
require rejection (11.11%); this is not an autonomous write-approval rate.
No benchmark facts were auto-committed; explicit review remains required.

The earlier development attempt is retained: two mixed object/amount errors were
rejected. Monetary-mode grammar and examples were adjusted using development
data before freezing the extractor and running the held-out set. No tuning on
held-out predictions was performed. Native grammar-length expansion also failed
during development; syntactic generation now leaves those limits to Pydantic.

## Specialized decision and retrieval

On 12 fixed bilingual entailment/contradiction/neutral pairs, the generative
baseline scored **12/12**, while NLI-first routing scored **10/12**. Two unrelated
residence hypotheses were wrongly classified as contradictions despite large
model score margins. All eight entailment/contradiction pairs were correct; this
small subset is useful sanity evidence, not a calibrated general guarantee.

Baseline generation took 12.682 s across 12 calls. Routing took 1.310 s, using
10 specialized decisions and 2 generative fallbacks. Because routing answered
fewer pairs correctly, this is **not a quality-equivalent efficiency improvement**.
NLI remains advisory and cannot approve identity, governance or verification.
One multilingual retrieval check ranked sustainability budget above logistics and
staff; cosine scores are candidate rankings, never probabilities or equivalence.

## A/B/C comparison and reuse

A is actual generation. B applies measured NLI checks to the same frozen A outputs
to isolate additional decision cost; it does not pretend to be independent
regeneration. NLI does not automatically remove or approve A's proposals.
C reuses exact compilation entries, revalidates grounding, and makes zero
generative calls on all 80 held-out repeats with unchanged proposals. This is
exact-input reuse, not general incremental inference or a fuzzy semantic cache.

The separate paired decision experiment above measures actual generative fallback.
The golden demonstration persists accepted knowledge, restarts the owner, and
executes three structured queries with no provider passed and zero inference calls.
Ingestion cost and subsequent deterministic query costs are distinct. A comparable
repeated-LLM analytical workload was not measured, so no financial/token break-even
or energy savings is claimed. Historical Phase 05.5 100k timings were not rerun or
relabeled as Phase 06 measurements.

## Golden review and failure disclosure

Four monetary extractions required zero output corrections. All four needed
explicit scripted entity/predicate/fact/contract/validity approvals. The source
messages have no dates; the reviewer explicitly supplies validity with correction
notes. This is reviewed extraction, not autonomous knowledge ingestion.

Employment and classification relationships were accepted; the model listed alias
entities but omitted an alias atom. The fixture reviewer separately appended an
explicit identity decision. Ambiguous pronoun language produced an invented entity
and was rejected by source grounding. The constraint sentence was proposed as an
amount; the final deterministic guard marks it unsupported and commit rejects it.
Revision language produced inappropriate atomic candidates; all were rejected and
the reviewer explicitly appended an ordinary Revision. Hostile instructions and
irrelevant conversation executed no actions and created no factual assertions.

Independent golden math: initial 300000 EUR; optional [300000,350000]; conflicting
alternative plus optional [300000,370000]; reviewed revision 320000 asserted and
[320000,370000] optional. Verification returns satisfied/indeterminate/violated
for the declared thresholds. Sparse/reference parity, original-checkpoint history,
source trace, exact retry and restart are asserted by the executable demo.

## Conditions and reproduction

Windows, Python 3.11.15, Ryzen 7 5800X (8 cores/16 logical), 34269589504 bytes system
RAM, generation CPU 8 threads / 4096 context / zero GPU layers. The largest observed
Python process during the held-out run reached 5902462976 bytes peak working set;
this is an observed process measurement, not an isolated per-model minimum-RAM claim.
No GPU inference or energy measurement was performed. Model sizes/pins are in
LOCAL_MODELS.md. Benchmarks were run serially, outside regression suites.

```powershell
uv run --no-sync python -m paco.semantic_benchmark --registry work/phase06/registry.json --output work/phase06/new-heldout.json --split heldout
uv run --no-sync python -m paco.semantic_decision_benchmark --registry work/phase06/registry.json --output work/phase06/new-decisions.json
uv run --no-sync paco semantic-example --registry work/phase06/registry.json --directory work/phase06/new-golden
uv run --no-sync python -m paco.semantic_mcp_example --registry work/phase06/registry.json --database work/phase06/new-protocol.duckdb --output work/phase06/new-protocol.json
```

Use fresh output/cache/demo paths to measure generation rather than previous cache
hits. Default tests use controlled providers; these commands perform real model
inference. See VALIDATION.md for final package/protocol checks and limitations.
