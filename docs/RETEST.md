# 08.1 | Limited research continuation

Moderate confidence in pausing product expansion. Strong confidence that this
compiler is inadequate for unattended ingestion. No basis to reject all future
models. Read [protocol](RETEST_PLAN.md), [architecture and sources](RETEST_RESEARCH.md),
[paired data](RETEST_DATA.json), [direct generation](RETEST_DIRECT.json) and
[paired replay](RETEST_REPLAY.json). Historical [08.0](FIRE_TEST.md) stands.

## Results

Windows local environment, Ryzen 7 5800X, 32 GB, four inference threads,
Qwen3-4B Q4_K_M via the existing verified registry. No external API. Same host,
serial model arms, cold first call in each, direct SDK (08.0 used service jobs).
One AI developer annotated before target inference, inspected outputs for
support afterwards. No human adjudication or independent inter-rater score.
Only two chat threads. No statistically defensible population estimate.
Under an illustrative independent binomial model even 0/24 failures permits
about 14% failure at the upper Wilson 95% limit. Clustering weakens inference.

|24 same IDs|Original 400|Compact 400|Compact 1600 + prior|
|---|---:|---:|---:|
|Failures|10|0|0|
|Exact selected names /17|1|7|9|
|Boundary containment /17|1|8|12|
|Primary speech act /24|unavailable|7|8|
|Explicit probes /4|0|0|0|
|Any name, marker or binary link|2|17|19|
|Dollar magnitudes /22 with marker|no equivalent field|10|22|
|Calls|24|24|24|
|Input/output tokens, successes only|8432/271|4696/1113|7802/1431|
|Total wall seconds|341.17|119.94|183.44|

Short model arm added as a diagnostic after primary evaluation without changing
the candidate. No extra prior records existed for these emails. Ten Slack
messages had earlier turns. Gains on long emails thus cannot be attributed
to thread reasoning. On the ten development examples the original took
154.02 s, compact 62.10 s and with history 62.42 s. Each had one failure.
Context recovered two software names in Slack 8, lost a useful mention in
Slack 2 and gave no binary links. This was weak justification to try context,
not evidence of general coreference. Development 69 exposed a split thousands
separator. The scanner was tightened before test. Development raw outputs
preserve the earlier false partial hit. Scoring was checked for overlapping
numeric IDs (Slack 155 and email 155 have different references).

The old parser alone returned 69 generic numbers at 400, nine magnitude
matches by multiset. The new scanner at 400 captured ten. More space explains
12 extra matches. All 22 offsets correspond to literal markers, including an
idiom, conditional prices, repeated financing and a per-unit fee. Zero false
dollar occurrences. No ISO inference. Explicit USD 70/night was missed,
and 0/22 occurrences received automatic verified economic roles. Only four
were approved for a common statement-local sum. The two systems have
different output obligations. Technical completion of an index is easier.

Five immutable quote/subject failures, two entity failures, one amount outside
quote, two truncated/invalid JSON. The first eight are failed validations,
not crashes. Old Slack 189 asserts a question. 190 treats a version as an
amount. Both asserted interpretations are unsafe as modeled (2/2). Compact
190 preserves the negated surface but drops the uncertainty qualifier and
violates the positive-only instruction. One grounded literal link, zero
safe unqualified positive links, zero automatically admitted assertions.
The unsupported assertion rate on an empty admitted set is undefined.
Five windows produced no candidates. No full semantic conversion claimed.
The primary arm yielded 92 review items (3.83/window) plus 24 mode labels,
7.64 s/window. Passes technical, item-count, latency, occurrence and raw
coverage screens. Fails relationship, modality and entity gates. 9/11 email
anchors but 0/6 Slack names. Even generously counting two descriptive
product phrases, VBA, virtualenv, one handle and the guide slug gives only
6/11 Slack name precision. Changes, replicated, client, workbook and an emoji
are poor names. Old Slack 1/3 precision. No estimated human minutes.
Single-mode judgments penalize mixed text, but even crediting ten more
messages cannot reach 20. No silent merges, no general linking test.

## Useful computation and strongest counterexample

Review is AI-assisted offline annotation, not user approval. An explicit
SHA-256 guard binds the fixed fixture. IDs encode source and start offset.
Retain two exact organization headings even when the shared name suggests a
merge. Two distinct rows on the same day also remain distinct. Four received
rows in 219 give 292122.73 at the first ledger prefix and 528393.84 after the
second import. These are printed magnitudes, not audited balances. A separate
namespace accumulates 22 printed occurrences across ten documents. This
answers a corpus question, not cross-mail financial reconciliation. No
addition of competing caps in 146 or fee in 171. Fixed observation time is
a fixture clock. No historical business revision inferred from ingestion.
Real independent-agent transfer and reversal are inherited tests, not a
new discovery on these emails. Rechecked retained official outputs against
200 BDNS records, EUR 30895172.18 and prefix EUR 21730921.41. No new download.

Identical reviewed rows, closed and reopened connections, exact decimals,
all evidence IDs, 20 runs per task, 60/60 each. Warm medians in ms (exclude
first per task) SQL/PACO: prefix 1.412/2.228, full 1.340/2.430, mentions
1.176/4.231. First prefix 2.54/1721.40 ms includes lazy initialization.
First batch 514/48 ms in SQL-first order with shared process initialization,
second batch 4.62/24.78 ms. Do not rank ingest from one order. Database
bytes 798720/17313792 including minimum allocations. These are tiny tables.
PACO constructs full proofs. SQL returns sorted evidence keys and stores
the source, not a general provenance DAG. No claim of equal governance.
The reference totals are hand-entered. Expected ID sets derive from common
rows, so they check transport and lineage, not independent source semantics.

Target-specific Qwen JSON plus DuckDB got the same sum three times in
12.80/10.32/10.32 s. Cold load 2.16 s. Process peak working set 5.16 GB
(including runtime). Each used 216 input and 109/105/105 generated tokens.
All four headings matched. One space after a marker was normalized so literal
grounding was 3/4 each. No cache in that repeated-generation control.
Compiling once saves two calls on three identical reads if permissible.
Both persisted systems need zero calls. A normal cache or parameterized SQL
does this too. Deterministic scan of the frozen set including digest and row
assembly took 0.63 ms excluding prior annotation. Review requires checking
22 occurrences, four payment attachments and two headings. Neither human
review cost nor conflict maintenance cost was timed. No credible overall
break-even, FLOP or energy claim.

## Structure and decision

Development table 0 returned six complete name-title rows by tab runs at 400
versus no prior pairs. 326 preserved four schedules including a projection.
452 preserved 20 policy rows, including two distinct IDs with one job label.
These are selected structural diagnostics, not held-out language accuracy.
FCA finds a shared spend profile over groups 1–7 and four joint profiles,
including 13 groups with zero approval. Exact exhaustive agreement. A simple
counter returns all four too. Columns were manually chosen. No autonomous
equivalence, cross-domain transfer, emergent ontology or semantic hierarchy
advantage demonstrated.

Preserve deterministic governance as an embeddable research library. Keep
the generative prototype out of automatic writes. Do not fund additional UI,
new engines or a general memory product now. Local privacy and reproducible
answers are useful possibilities, not demand evidence. Two decision tests:
blind double review on fresh multi-document revisions with explicit unknowns,
then compare developer time, reviewer time and silent errors against a
well-maintained SQL event log with the same proofs and corrections. Require
lower total burden or a verified safety gain with comparable effort before
a product pivot. Stop investment if neither emerges.
