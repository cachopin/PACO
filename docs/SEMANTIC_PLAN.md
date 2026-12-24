# Phase 06 plan and acceptance contract

Authorized 2026-12-08. Baseline fb72b8d: 195 tests passed, zero failed/skipped,
51.21 s before production changes. Work in place; no Phase 06.5, cloud inference,
mandatory Ollama/server, UI, new store/math, public datasets or publication.

## Architecture and fixed safety expectations

Optional outer compiler: local provider -> source-grounded typed proposals ->
explicit validation/review -> ordinary Event batches through the existing owner.
Generative output never executes code or directly approves governance. Original
source/writer/observation time is retained. Exact source spans, decimal numbers and
explicit units/dates are checked deterministically. Missingness remains unresolved.
Existing 18 record kinds and mathematical kernels remain authoritative.

Use embedded llama-cpp-python with local GGUF; investigate Qwen3-4B Q4_K_M first.
Use local ONNX multilingual NLI for a narrow evidence-entailment/contradiction
decision with abstention. Optional local multilingual embeddings propose candidates
only. Registry imports local files with licenses, revisions and SHA-256 integrity;
no implicit runtime acquisition. Models remain outside the wheel.

Reuse only exact source/model/runtime/compiler/prompt/schema/context keys. Revalidate
every reused proposal. No fuzzy cache hit or governance bypass. Explain routing and
retain actual calls/tokens/timings. Structured learn/compute never require inference.

## Gates A–G

A: reproduce 05.5 regression; preserve kernels/history and AI-free structured paths.
B: real embedded generative and specialized local decision inference; complete
offline demo with network denied; installation/acquisition separate from runtime.
C: bilingual raw text -> actual typed proposals, source-grounding, unknowns,
hypotheses/conflicts, explicit sensitive approval and existing-ledger persistence.
D: raw ingestion, bounded NL query -> existing API execution, verify/trace,
restart and repeated structured queries with inference disabled.
E: >=100 bilingual messages/two domains, separate development/held-out truth,
quality/correction and calls/tokens/latency/resources, decision-model comparison,
actual reproducible avoided inference. No unmeasured savings claims.
F: malformed/hostile input cannot execute or corrupt; no automatic equivalence,
truth/hypothesis promotion; cache validation and historical attribution retained.
G: all old/new mandatory tests, Ruff, wheel/sdist and isolated install, real model
demo, coherent lock, accurate docs/raw results, local checkpoint without publication.

## Evaluation expectations fixed before held-out execution

Generate at least 100 bilingual synthetic messages in two business domains with
independent ground truth. Reserve 20 development messages and at least 80 held-out
messages; prompts may be adjusted using development data only. Report macro and
micro counts with denominators, raw outputs and rejection reasons. No exclusion
of failed/malformed generations from denominators.

For the finite supported monetary-assertion subset: target at least 0.85 entity
and atomic monetary fact F1, at least 0.90 modality accuracy, and exact numerical
correctness of 1.0 among accepted monetary proposals. Unsupported accepted claims
must be zero in the fixed adversarial/grounding checks. Thresholds apply only to
this fixture and subset, not arbitrary business language. Other relationship,
contradiction and NLI/embedding measures are reported without invented universal
thresholds. Human correction counts are explicit, not relabeled autonomous success.

The mandatory golden conversation must produce the independently declared exact
totals after its documented review/approval workflow. Publish that fixture's
expected results before running it. Model predictions must not supply expected
answers. Generative-only vs generative+decision comparisons share equivalent tasks;
if outputs are reused to isolate decision cost, report this clearly. Repeated
structured queries with providers disabled must match the initial results and
perform zero inference calls. Break-even/energy claims require actual comparable
measurements; otherwise mark unsupported.

## Stop

Stop successfully only after every mandatory gate passes. On a genuine model,
runtime, resource, offline-test or integrity blocker, investigate up to three
technically distinct reasonable alternatives, preserve unaffected work and record
the exact error/minimum user action. No mock/cloud substitution for real acceptance.
Any unsatisfied mandatory gate means BLOCKED or PARTIALLY VALIDATED, never COMPLETED.
