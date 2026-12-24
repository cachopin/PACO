# Phase 05 integration plan (before optimized execution)

Starting checkpoint: 83673ce, validated Phase 04.5. No starter reset.

| Existing component | Integration |
|---|---|
| tensors.boolean_compose | Q quotient and bounded typed relation-path CSR composition, binarized every hop |
| tensors.contract_sparse / aggregation.aggregate_sparse | Deduplicated fact/bucket incidence contracted with rational-scaled interval endpoints |
| identity.resolve_identities / projection | Historical entity quotient only; fact IDs never merged |
| intervals.Interval | Alternative-claim hulls, signed optional hypotheses, conservative interval sums |
| provenance.Provenance | Shared OR alternative support and AND joint dependencies, bounded nodes/edges |
| snapshot.replay | One selected knowledge prefix and valid-time selection per query |
| governance.resolve_semantics / definition_states | Confirmed exact-version equivalence and accepted dimension versions |
| models.Contract | Confirmed measure contracts, exact unit/scope/grain validation; no conversion |
| KnowledgeService | Same owner and namespace boundary; compute and trace operations added |

Pipeline: typed query -> one historical snapshot -> semantic resolution -> logical
plan -> contract checks -> Q projection -> typed finite relation composition ->
Boolean fact memberships -> existing numeric contraction -> interval/provenance
result. Plans expose actual operator domains, nnz and backend, not SQL reports.
Simple Python reference uses sets and Fraction/Interval addition, not sparse kernels.

New path definitions extend the existing evidence-linked approval model. Exact
one-hop/FCA candidate validation remains intact. Explicit typed paths need a
historical source checkpoint, source evidence and observed path support; approving
such a path is separate from semantic or aggregation approval. Temporal relation
selection uses the existing half-open validity semantics.

## Independently fixed golden expectations

Before conflict: ACME asserted EUR120000 plus Globex asserted EUR200000 = EUR320000.
Distinct hypothetical opportunity EUR80000 belongs to an unrelated entity without
supported region membership. Optional scenario total [320000,400000]. Region Europe
asserted total 320000 once despite two routes. Unknown optional [0,80000]. Five-hop
route: organization -> corporate parent -> headquarters -> city -> country -> region.
Industry discovered later: food 120000, energy 200000, unrelated Unknown [0,80000].
After entity equality retraction ACME's 120000 becomes Unknown region; Europe200000,
grand total320000. Historical prefix reproduces Europe320000. With contradictory
150000 on the original ACME fact, total alternatives are [320000,350000].
The bound is [320000,350000], not470000; optional opportunity extends upper430000.
COUNT counts distinct supplied fact IDs, never paths, evidence or claim rows.
Dimension memberships may overlap; rows are non-additive, grand total independently
deduplicated. Alternative evidence loss alone cannot multiply or increase amounts.

## Explicit unsupported cases

No general economic-event identity/overlap solver, currency conversion, allocation,
arbitrary recursion, NLP, fuzzy semantic matching, statistical confidence, automatic
truth verification, MCP, providers or UI. Explicit economic independence assumption
is required when multiple facts are aggregated; known overlap rejects execution.
Potential same-grain/scope overlap is reported. Path steps are entity-to-entity,
with declared endpoint types/direction, finite length and resource caps. Unknown
endpoint types or ambiguous semantic labels are not guessed. Evidence availability
is not truth. Numeric verify, broad recall/resolve remain unsupported in this phase.
