# Phase 04: finite containers and observed structure discovery

This phase implements finite polynomial container operations, formal concept
analysis (FCA), evidence-linked structural proposals and a late-dimension example.
It does not infer a business ontology or confirm semantic relationships. The
general guarded SUM/COUNT compiler remains phase 05.

## Run the offline example

```powershell
uv run --offline --locked paco emergence-example
```

The example shows actual nested polynomial shape composition, then loads the
original synthetic ledger, discovers observed structure, and appends four JSON
events declaring ACME's industry. Both original ACME project facts acquire a
candidate industry coordinate through the new explicit relation; their fact
records, claim values and original evidence are unchanged. A query at the older
knowledge-time cutoff reconstructs the earlier observed context.

The example reports before/after attributes, formal concepts with extent/intent
and support, candidate shapes/dimensions with evidence IDs, unresolved cases and
completeness. The new industry dimension remains **candidate**, even if its source
concept were declared confirmed. This is a structural proposal, not automatic
approval of an aggregation contract.

For an existing ledger, discovery is read-only:

```powershell
uv run --offline --locked paco emerge --database work/example.duckdb --valid-at 2026-01-05T00:00:00Z
uv run --offline --locked paco emerge --database work/example.duckdb --valid-at 2026-01-05T00:00:00Z --max-concepts 1
```

The second command may report an incomplete collection; it does not pretend a
truncated enumeration is a complete concept lattice. The Python SDK exposes
`db.emerge(valid_at=..., as_of=..., through_event_id=..., **limits)` and
`db.lattice(...)`. No model, network connection or new dependency is required.

## Polynomial containers

`paco.polynomials` models a finite polynomial
`P(X) = sum(shape in S) X**positions(shape)` using immutable Container, Shape and
Position objects. Shape/position keys are distinct structural strings/tuples;
positions may carry named role paths and optional type hints. Tags and nested
coordinate pairs are retained, rather than flattening composition into a dict.

| Operation | Shapes | Positions |
|---|---|---|
| Sum | Tagged left/right shape union | Positions of the selected summand |
| Product | Shape pairs | Tagged union of left and right positions |
| Composition P after Q | Outer shape plus one inner shape choice per outer position | Pairs of outer and chosen inner positions |

Zero has no shapes; one is a single nullary shape; identity has one shape and
one position. Composition handles empty choices correctly: a nullary outer shape
still has one choice over an empty inner container, while a positive-arity outer
shape has none. Polynomial cardinalities use the finite convention `0**0 = 1`.

The example outer opportunity has two positions. The inner container offers a
two-position organization shape and a one-position scalar shape. Actual
substitution produces four shapes of arities 4, 3, 3, 2: it independently chooses
an inner shape at every outer position. That is an untyped structural operation;
it does not assert that every resulting form is business-valid.

```python
from paco.polynomials import Container, Position, Shape, compose_containers

outer = Container((Shape("record", (Position("organization"),)),))
inner = Container((Shape("organization", (Position("name"), Position("country"))),))
expanded = compose_containers(outer, inner)
result = expanded.require_complete()
assert len(result.shapes[0].positions) == 2
```

Role paths concatenate during composition. Type hints retain the rightmost
non-None annotation, treating the identity position as neutral. These annotations
are metadata, not runtime value validation, semantic inference or a multivariate
type solver. All polynomial laws apply to the explicitly supported structural
subset; semantic admissibility remains a separate decision.

### Transformations and relabeling

`Container.map_values(shape_key, values, function)` implements the polynomial
functor's action on a trusted application function: it retains the shape and maps
every named value coordinate. Identity/composition laws and transformation
naturality are tested on actual values, not just shape counts. Source evidence
text is never evaluated as a function.

ContainerMap selects a target shape for each source shape and maps every selected
target position back to a source position. This contravariant position map is
validated exactly and can be applied to an element's actual coordinate values.
Dropping or duplicating source positions is structurally permitted; inventing a
source coordinate is not. `semantic_issues()` separately checks declared role and
type equality; `apply()` requires these checks unless explicitly overridden for
an untyped structural experiment.

`canonical_isomorphism(P,Q)` constructs explicit shape/position bijections grouped
by position role/type signatures. `is_bijection()` and semantic checks validate
the result. This supports identity and associativity laws up to deterministic
relabeling, including nullary and empty cases. It is not a claim that different
business labels have equal meaning. With unspecified annotations the bijection
is structural only, and may permute otherwise indistinguishable positions.

### Expansion limits

Operations lazily generate shape choices internally and return Expansion with
`shapes`, `complete`, `total_shapes` and `reason`. Defaults cap output at 256 shapes
and 4096 total positions. Position counts are checked before allocating each
shape's positions. Composition estimates shape cardinality using capped integer
arithmetic before enumeration; when it exceeds the shape budget, total_shapes is
None rather than constructing an enormous exact integer.

Choice depth is capped at 256 outer positions for a nonempty inner container.
Explicit input containers permit at most 10000 shapes and 100000 positions;
structural keys have depth/node validation (64 levels / 100000 nodes). Unsupported
keys are rejected. Expansion is a deterministic prefix, not a ranked sample.
Partial prefixes cannot be passed directly as complete operation inputs, and
`require_complete()` rejects truncated results. A caller can deliberately declare
a new container from a subset, but it no longer represents the full expansion.

## Formal concept analysis

`paco.fca.Context` declares finite object and attribute domains and a binary
incidence set. Derivation of an object set returns attributes shared by every
object; derivation of an attribute set returns objects containing every attribute.
Closure is B''. Empty derivations use vacuous quantification: the intent of no
objects is all declared attributes, including in an empty context.

`concepts_reference()` independently enumerates subsets for tiny contexts with
preflight subset/work caps. `next_closure()` implements lectic NextClosure using
object/attribute bitsets, without enumerating the attribute powerset. Both return
actual formal concepts satisfying A'=B and B'=A. Support is observed extent size,
not probability or real-world confidence.

NextClosure defaults to 256 concepts, 100000 closure calls and 2000000 domain-sweep
work units. Contexts are bounded to 10000 objects, 512 attributes and 100000
incidences. Work and closure limits can stop before even the first concept; the
result explicitly reports incomplete status and reason. No partial result is
silently treated as complete. The reference powerset budget is at most 65536
subsets and also checks total work before enumeration.

Concept collections expose their strict extent-inclusion order, subject to a
comparison cap. This is the full inclusion relation, not just Hasse cover edges.
For a complete enumeration, meet and join use the actual closure/derivation laws.
They reject incomplete collections rather than inventing missing lattice bounds.
An incomplete collection's inclusion relation is only the induced observed order.

This is a declared **binary observed context**. Missing incidence means that the
attribute was not observed in this context; it is not evidence that the attribute
is false in the real world. FCA here does not implement a three-valued missing-data
lattice or prove the validity of business relationships.

## Evidence-linked discovery

`paco.emergence.discover(snapshot)` uses original fact IDs as objects. It observes
declared technical fields such as amount, unit, validity, modality and nonmissing
grain coordinates, plus explicitly asserted/verified one-hop relations on the
same exact subject reference. Business predicate and grain names come from input.
No sector, budget ontology, acronym identity propagation or semantic mapper is
built into discovery.

Every incidence carries source evidence pointers; fact metadata cites its measure
contract sources, selected claim fields cite claim/support sources, and relation
presence cites relation sources. These are source links, not an AND/OR proof of
every metadata value or an extraction model. Existing unresolved fact/time cases
remain visible. Conflicting or absent selected claims do not create amount fields.
Hypothetical/inferred relations are not used as asserted dimension membership.

Formal concepts with nonempty support propose shared-attribute patterns as finite
shape candidates. Unsupported bottom concepts are retained in FCA but do not
become business shape proposals. Candidate output has its own total-position cap.
`candidate_container()` refuses incomplete discovery. Enumeration completeness
means completeness within the declared observed context, not complete knowledge.

Dimension candidates retain predicate labels, source concept status, exact target
kind/ID memberships, supporting relations/evidence and unknown fact IDs. Multiple
memberships remain explicit. A concept's confirmed label does not automatically
confirm the proposed dimension's semantics. All proposal statuses are candidate;
they are derived views, not automatic schema writes or persisted approvals.
Explicit concept/relation input can be appended through the existing ledger, as
the late-dimension fixture does. This phase adds no new database schema version.

Discovery does not implement identity-aware multi-hop joins, dimension allocation,
the general rollup compiler, automatic NLP, or acceptance/rejection workflow UI.
Those belong to later phases. The late industry fixture uses two ACME projects
and one exact subject relation; an unrelated fact remains in unknown coverage,
not an invented industry or a zero-valued fact. No performance or scientific
novelty claim is made. Actual local validation is recorded in
[VALIDATION.md](VALIDATION.md).

## Phase 04.5 extension
The phase 04 implementation and its 104-test baseline were verified before hardening. The earlier descriptions of unpersisted candidates describe phase 04 behavior. Discovery itself remains read-only and unchanged. Phase 04.5 adds an explicit separate persistence/approval path for actual historical candidates, contiguous dimension/shape definition versions and evidence-linked lifecycle decisions. Concept confirmation still does not approve dimensions or contracts. See SHARED_KNOWLEDGE.md for current behavior and limitations.

## Phase 05 path execution
Read-only FCA/polynomial discovery remains unchanged. Explicit typed relation paths extend separately persisted analytical definitions, validated against actual historical supported paths and separately approved. Their execution now supports bounded identity-aware multi-hop membership, unknown/multiple groups and retroactive classification, without rewriting facts. Structural discovery still does not approve business semantics or measure contracts. See COMPUTE.md.
