# Frozen Phase 06 golden expectations

Declared before the real-model golden run. This synthetic conversation is not a
public dataset or an autonomous truth claim. Explicit scripted reviewer decisions
are part of the demonstration and are reported separately from model accuracy.

Independent expected values, in EUR:

1. ACME asserted budget 100000 + Orion asserted budget 200000 = 300000.
2. A separate hypothetical ACME project of 50000 yields [300000, 350000].
3. An alternative assertion of 120000 for the SAME original ACME fact yields
   asserted [300000, 320000], optional [300000, 370000]. It is not a new amount to add.
4. An explicitly reviewed revision superseding the old 100000 claim with the
   120000 alternative yields asserted 320000, optional [320000, 370000].
5. Asserted total <= 330000 is satisfied after revision. Optional total <= 330000
   is indeterminate. Optional total >= 400000 is violated.
6. Exact historical query at step 1 still returns 300000 after all later writes.
7. Detailed trace contains the original raw monetary messages. Restarting the
   owner and querying with inference providers disabled returns identical bounds.

The reviewer explicitly establishes business concepts, the additive EUR contract,
entity bindings, fact grain/scope, economic independence, common validity timestamp,
same-fact alternatives and revision. None is automatically authorized by the LLM.
Aliases, employment and classification are separately reviewed relationships;
unsupported constraints/ambiguous pronouns are retained as evidence and rejected
as factual monetary writes. No source text is executable.

The 100-message synthetic extraction fixture is frozen in
`src/paco/fixtures/semantic_messages.json`: 20 development and 80 held-out messages,
balanced English/Spanish, sustainability budgets and logistics costs. Templates
overlap across splits, while messages/entity-value combinations differ. This is a
finite compositional sanity benchmark, not evidence of broad language generalization.
Entity exact-match and monetary (subject, exact value, unit, modality) precision/
recall/F1 are measured; predicate interpretation requires review and is not included
in that monetary-tuple metric. Relation direction and unsupported cases are separate.
