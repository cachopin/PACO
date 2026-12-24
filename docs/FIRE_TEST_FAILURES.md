# Diagnostic gallery

Examples use zero-based local indexes. Raw correspondence and local review UI are excluded. All labels below are AI-assisted judgments.
No production correction was made. These are retained observations, including
errors, abstentions and positive cases. Never interpret a missing atom as proof
that the source denies a claim.

| Record | Reference | Observed behavior and classification |
|---|---|---|
| slack-0 | Question about switching two tools | Both mentions missed. Generic recall weakness. |
| slack-1 | Dependency question | No useful mention. Generic recall weakness. |
| slack-2 | A named fork is mentioned | One partial entity hit, unsupported fork direction. Literal containment did not ensure entailment. |
| slack-3 | Opinion about two managers | Both mentions lost. Missing comparison structure. |
| slack-4 | Open question | Correct abstention on a context-dependent prompt. |
| slack-5 | Unspecified referent | Abstention, unresolved reference. |
| slack-6 | Tentative suggestion | No action extracted. No fabricated decision. |
| slack-7 | Activation advice | No structured representation of the procedure. |
| slack-8 | Suggested tool use | Useful tool references missed. |
| slack-9 | Shell instruction as text | Command turned into a subject. No command was executed. |
| slack-10 | Question about language versions | Two asserted numeric atoms. Modality and measure failure. |
| slack-14 | Tentative issue, person addressed | Addressee chosen as subject. Unknown modality alone does not repair attribution. |
| slack-15 | Reply fragment | Version number used as numeric subject. |
| slack-28 | Issue link question | URL and question became one entity. |
| enron-0 | Personnel table | Names recognized but title objects null. Incomplete relations. |
| enron-1 | Training evaluation | Empty proposal. Subjective feedback unsupported. |
| enron-2 | Meeting and contact details | Invalid or truncated generation, rejected. |
| enron-3 | Invitation request | Quote/subject validation rejected the atom. |
| enron-4 | Draft agenda | Contact metadata dominates the proposal. |
| enron-18 | Reported attendance | Group-to-meeting relation captured. Never infer each individual's attendance from group text. |
| BDNS | Grant administration | Mapping initially lost coverage and omitted temporal validity. Owner refused the path. Explicit snapshot validity, full support and evidence fixed the adapter. |
| BDNS | Measure version | Missing semantic version initially produced unresolved. Registering the mapped measure fixed the experiment. No engine change. |

The initial structured harness also compared string bounds with Decimal values.
The retained evaluator now converts both sides explicitly. Earlier runs remain
outside Git under work/fire. No output-driven semantic tuning or reclassification
of failed jobs as empty completions. No unaudited text proposal was promoted.
