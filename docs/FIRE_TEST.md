# PACO — Real-World Fire Test

**Conditional go for remediation. Defer competitive benchmarks.** Mathematical
reuse was exact in the structured sample. The current single-message compiler
did not produce reliable reusable business knowledge from these text windows.
No changes to production code or the existing model prompts. See the
[hypotheses](FIRE_TEST_HYPOTHESES.md),
[failure gallery](FIRE_TEST_FAILURES.md), [datasets](FIRE_TEST_DATASETS.md)
and [selected measurements](../benchmarks/historical.json).

## Text results

Windows, Python 3.11, Qwen3-4B Q4_K_M via the existing isolated CPU worker,
four threads, local MCP. First 400 characters of each body. Development and
held-out windows each contain 50 distinct records per source. Coverage is
narrow and cannot be extrapolated to all Slack channels or corporate mail.

| Observation | Slack | Enron |
|---|---:|---:|
| Submitted | 100 | 100 |
| Failed | 0 | 42 |
| Completed with no atoms | 87 | 41 |
| Nonempty development / held-out | 10 / 3 | 8 / 9 |
| Proposed atoms / binary atoms | 14 / 4 | 44 / 2 |
| Entity occurrences / distinct strings | 16 / 14 | 57 / 54 |
| Strings in multiple messages | 2 | 2 |
| Distinct proposed predicates | 11 | 34 |
| Approved text facts | 0 | 0 |
| Job wall time summed, seconds | 276.87 | 2281.27 |
| Median / p95 seconds | 1.94 / 8.42 | 16.83 / 58.24 |
| Messages / minute | 21.67 | 2.63 |
| Proposed atoms / minute | 3.03 | 1.16 |
| Completed calls with counters | 100 | 58 |
| Input / generated tokens for completed jobs | 54213 / 1969 | 42579 / 3732 |
| Median diagnostics during running jobs, ms | 106 | 142 |

Wall time includes admission and status polling at roughly 350 ms intervals.
Combined observed jobs took 2558.15 seconds excluding controls. Peak reported
worker working set 5219426304 bytes across the shared process. No NLI or
embedding requests were made. No observed cache reuse. Failed job token
counts and complete generative call totals are unavailable. The diagnostic
times reported above are medians over all observations
with a running-state probe. No native cancellation experiment here.

The first identical control utterance took 17.579 s inside the job, then
5.625 and 5.594 s with fresh IDs, 53 generated tokens each. The earlier
5.09 warm and 19.09 Playground numbers describe different loading states.
This supports a cold-start explanation, without isolating every contributing
factor or establishing a warm regression. Short sessions still incur setup
overhead. No free-form analytical planning was used.

## Reference quality and review

Fifty AI-assisted annotations (25 per corpus) were stored separately. These
are selective positives and interpretation notes, without human verification.
Development examples were reviewed with access to some failures. Reserved
annotations were set before the corresponding generations. No tuning.
Exact case-folded mention coverage on the annotated held-out records was
0/13 and 0/15. On development records it was 1/10 and 0/6. Failures count as
misses. The annotation lists deliberately omit private person names. There
is no valid full-corpus precision estimate from these selective labels.

Separate diagnostic slices in quality.py use stricter closed targets.
On Slack 50–59 no technology was returned for nine mentions. Recall and F1
zero, precision undefined. On the first Enron table, six complete person rows
matched seven predictions (precision 6/7, recall 1, F1 12/13). The seventh
row was truncated. Seven title atoms had no title object. Exact pair precision,
recall and F1 were zero. This single table is a development diagnostic.
In Enron 61 the isolated parser recovered four dollar-prefixed figures,
without a resolved currency code. Decimal reconciliation of the reported
amount due less net interest matched the stated wire. The end-to-end proposal
failed grounding, so no transaction or unit was committed. A dollar sign alone
does not uniquely establish USD. Messages 51, 57, 59 and 61 failed to preserve
their claims. Message 63 lost proposal scope. A June request and July follow-up
in 69 yielded no atom. These events cannot support a reliable corporate timeline.

The 42 email errors comprise 24 subject/quote mismatches, 13 invalid or truncated
generations, two amounts outside quotes, two hypothetical-to-asserted conflicts
and one undeclared subject. These last five are grouped under other in JSON.
No exact repeated binary tuple appeared. That does not measure economic duplicate
rates. No automatic cross-message identity decisions. No generic human review
cost, corpus-wide modality, time, unit, relation quality, unsupported assertion
rate, or calibrated candidate precision is available. All 158 completed jobs
remain unapproved, including empty results. No human acceptance is implied.
Lack of reliable links ruled out the conditional 500-message expansion.

## Mathematical results

The three independent client processes wrote 525, 531 and 12 events with zero
new events on retry. Client 3 supplies the agreement, reviewed identity and
two analytical definitions. The fourth process received no corpus. Two reads
with a service restart and no configured worker agreed on all 200 source
values, evidence IDs, 12 administrative groups, joint recipient classification,
nonnegative verification and the original first-100 prefix. The observed
total was EUR 30895172.18, historical EUR 21730921.41. The UPM class contained
three grants worth EUR 1575503, independently confirmed by filtering award IDs.
The other 197 recipient memberships are unknown. All modeled intervals here
are point bounds. No nondegenerate interval or actual revision is demonstrated.
The separate text worker could not service these databases. The owner processes
had no registry or worker launch. After the text worker stopped, Chrome repeated the queries on a fresh copy without models.

Formal discovery returned two shapes and two concepts, with two candidate
dimensions. The two approved dimensions are mapped, reviewed paths. Their
existence cannot establish unsupervised ontology discovery. The 1000-fact
interactive discovery cap was respected. No large graph was materialized.
Cold total calls took 2.81 and 3.08 s. Subsequent grouped and historical calls
took 0.16–0.34 s including transport. The main database occupied 13643776 bytes.

The separate stress sample excluded 200 overlaps, 104 loans and one other
instrument. First 1000 grants summed to EUR 9563039.26. Cumulative 9695
summed to EUR 171337577.34. All six SDK comparisons matched Decimal exactly.
Incremental ingestion took 0.587 and 7.029 s for 4000 and 34780 events plus
a separate ten-event setup. At 9695 facts the first call took 609 ms and
repeats 33 and 29 ms. This compact workload differs from prior 100k tests.
Active CPU inference may affect these timings.
