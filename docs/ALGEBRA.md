# Phase 02: finite algebra kernels

This phase adds actual sparse contractions, a shared Boolean evidence DAG and
exact interval arithmetic. The general SUM/COUNT compiler, identity quotient,
polynomial containers and FCA remain later roadmap phases.

## Run the offline slice

```powershell
uv sync --locked
uv run --offline --locked paco algebra-example
uv run --offline --locked paco algebra-example --asserted-only
uv run --offline --locked paco algebra-example --remove-evidence evidence:correction
uv run --offline --locked paco algebra-example --remove-evidence evidence:location
```

The example reads the existing packaged phase 01 JSON fixture in memory. It does
not alter a ledger or call a model. Expected modeled results:

| Intervention | Total EUR bounds | Membership |
|---|---|---|
| None, optional hypothetical scenario enabled | [120000, 200000] | Madrid |
| Asserted only | [120000, 120000] | Madrid |
| Remove correction evidence | [100000, 180000] | Madrid |
| Remove location evidence | [120000, 200000] | Unknown |
| Remove hypothetical evidence | [120000, 120000] | Madrid |
| Remove original budget/contract evidence | No supported total; unresolved contract support | Unresolved |

Both projects in this fixture belong to ACME, so both inherit its explicit
location relation. The hypothetical project is not the Initech/unknown-location
case from the future full golden scenario. No EUR320k/EUR400k claim is made here.

The example explicitly selects one-hop `relation:located-in` links and a SUM
contract; that predicate is fixture configuration, not a built-in engine ontology.
It accepts asserted/verified claims and, only under the scenario option,
nonnegative hypothetical values as optional [0,value]. Inferred claims are
unresolved. Its evidence policy is explicit: a claim's cited evidence is joint
support, and separate Support records provide alternative support. The phase 01
ledger itself did not assign OR/AND meaning to evidence lists.

Removing evidence rebuilds the working event view, revision selection and
membership from the original JSON, with disabled sources retained in the original
input. This is necessary because substituting false into a previously compiled
120k contribution cannot reveal the superseded 100k claim. Contract and revision
evidence participate in the trace. Removing the original budget source also
removes the fixture contract's support; it is surfaced rather than silently
assuming the contract remains valid. No identity assertions are present.

## Exact intervals

`paco.intervals.Interval` stores Fraction endpoints, accepting integers, Decimal,
decimal/rational strings and Fraction inputs. Floats, bools and nonfinite numeric
inputs are rejected. Arithmetic never relies on the ambient Decimal precision.
Finite addition, subtraction and multiplication use exact endpoint operations;
division uses an exact reciprocal and rejects a denominator containing zero.

`None` is minus infinity for the lower endpoint and plus infinity for the upper.
`Interval.unknown()` is the whole real line, distinct from `Interval.point(0)`.
Unbounded multiplication deliberately returns the whole line, a conservative
enclosure rather than a tight answer. Unbounded addition/subtraction and
zero-excluding reciprocal bounds are supported. Correlated quantities can widen
bounds; affine arithmetic and dependency solving are not implemented.

`decimal_bounds(precision)` presents the exact endpoints with directed floor and
ceiling rounding. Nonterminating values such as 1/3 remain exact internally;
the displayed decimal enclosure never rounds inward. These are unitless numeric
intervals; business-unit compatibility is enforced by the aggregation plan.

## Shared Boolean evidence DAG

`paco.provenance.Provenance` owns interned nodes: false, true, evidence tokens,
OR and AND. `either()` / `both()` flatten the same operation, deduplicate children
and simplify constants. Evaluation satisfies the Boolean idempotent semiring
laws, including distributivity. Interning is structural, not a complete canonical
normal form for all equivalent Boolean expressions. No expanded polynomial or
DNF is constructed.

Expressions belong to one arena. Cross-arena inputs are rejected, including
inputs following an absorbing constant. Assignment values must be actual bools;
unspecified tokens mean present. `substitute()` performs simultaneous symbolic
substitution using booleans or expressions from the same arena. Replacement
expressions are not recursively substituted again. Evaluation, token collection,
trace and substitution use iterative topological traversal, avoiding recursion
limits on deep DAGs.

Node and edge caps bound stored DAG growth (defaults 100000 nodes, 500000 edges).
The DAG is mutable through its builder and is not a concurrent shared service.
Evidence tokens indicate support under a supplied assignment, never probability,
confidence or numeric multiplicity.

## Named sparse contractions

`paco.tensors.Axis` declares an ordered finite coordinate domain. `Tensor` has
distinct named axes and an immutable sparse coordinate map with exact integer
coefficients. Zero entries are omitted. Axis labels must match in both name and
order; no silent positional alignment or broadcasting is performed. All and only
shared axes must be explicitly contracted. Remaining axes appear in left-then-
right order. Empty axes, scalar outputs and outer products are supported.

`contract_reference()` is a direct coordinate join with Python integer sums.
`contract_sparse()` performs actual zero-fill `sparse.COO` tensordot. Before
casting, Python integer checks prove every operand fits signed int64 and
`sum(abs(left))*sum(abs(right)) <= 2**63-1`. This bounds products and partial
accumulators even under cancellation. If the proof fails, the exact reference
algorithm is used and the returned backend reports `python-exact`. Scalar inputs
and flattened contracted/free domains above 1000000 also use that reference path
to avoid large internal row-index allocations. Scalar outputs may extract one scalar; production
operations never convert a full sparse tensor to a dense array.

The conservative work cap checks `nnz(left)*nnz(right)` before expansion (default
1000000). It can reject a join that an optimized planner could execute more
cheaply; caps do not silently truncate results. Arbitrary floating-point tensors,
Einstein broadcasting, general unit algebra and GPU kernels are unsupported.

`boolean_compose()` performs SciPy Boolean CSR matrix multiplication. Its operands
must be 0/1 incidence matrices with matching left-column/right-row domains.
Alternative paths combine with OR and edges with AND, so no integer path counter
can overflow. `boolean_reference()` independently joins coordinates and binarizes
the result. Compose these matrices before a numeric contraction; a numeric path
count must never be treated as a membership weight.

Primary API references: [PyData sparse tensordot](https://sparse.pydata.org/en/latest/api/tensordot/)
and [SciPy CSR](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.csr_matrix.html).

## Finite supported aggregation plans

`paco.aggregation` accepts explicit Contributions (fact ID, unit, interval,
support expression) and Memberships (fact ID, bucket, path-support expression).
It is a numeric/provenance primitive, not a general ledger query compiler.

```python
from paco.aggregation import Contribution, Membership, aggregate_sparse
from paco.intervals import Interval
from paco.provenance import Provenance

p = Provenance()
amount = p.either(p.token("message-a"), p.token("message-b"))
facts = [Contribution("budget-1", "EUR", Interval.point("120000.01"), amount)]
links = [Membership("budget-1", "Europe", p.token("location"))]
result = aggregate_sparse(p, facts, links, assignment={"message-a": False})
assert result.rows["Europe"] == Interval.point("120000.01")
```

Repeated membership paths for one fact/bucket combine by OR; each fact contributes
once per bucket. Duplicate contribution fact IDs and mixed/unknown units are
rejected. The total is computed over unique supported fact IDs independently of
bucket sums. Facts in multiple buckets are flagged as overlapping/non-additive.
A supported fact with no supported path moves to the reserved `__unknown__`
bucket; this describes the finite plan's coverage, not negative real-world
knowledge. Unknown membership is an absence condition and therefore is not
represented as a fictitious positive OR/AND evidence token. Rebuild membership
when substituting evidence.

Numeric interval endpoints are scaled by an exact common rational denominator,
contracted as sparse integers, then converted back to Fraction endpoints. Large
integer accumulators fall back to the exact reference path; a denominator exceeding
4096 bits and unbounded endpoints use rational/unbounded reference aggregation.
The reported `backends` reveal these choices. Unknown amounts stay unbounded.
Results carry support roots, the evaluation assignment, unknown/overlapping fact
IDs and modeled-scope assumptions. A plan with all evidence disabled sums to zero
over its empty supported modeled set; it does not assert a real-world zero.

The caller must supply economically distinct facts and valid scope/grain;
duplicate-fact ambiguity, overlapping economic scopes, conversion/allocation
policies, multi-hop ledger traversal and COUNT compilation are not solved here.
The general compiler with those checks remains phase 05. No speed or scalability
claims are made; resource limits are conservative and Python reference fallbacks
can be slow.

## Validation scope

Tests compare sparse outputs with exact Python coordinate/rational references,
and NumPy dense tensordot on tiny fixtures only. Randomized/property tests cover
integer tensors, Boolean membership and interval enclosure. Regressions cover
256/300 alternative paths, five-hop composition, empty domains, outer/multi-axis
contractions, scalar outputs, large-integer overflow fallback, nonterminating
division and hostile Decimal precision, DAG laws/caps/sharing/depth, alternative
evidence, symbolic substitution versus full-plan reevaluation, bucket overlap,
unit mismatch and structural fixture rebuilds. Actual results are recorded in
[VALIDATION.md](VALIDATION.md), including installed offline execution and unrun CI.

## Phase 05 integration
The phase 02 algebra kernels now feed the semantic compute compiler described in COMPUTE.md. Real CSR Boolean products compose typed paths after identity projection; the existing finite aggregator and COO contractions execute exact endpoint sums. Formulae are unchanged. Only two supporting scan indexes and a caller-supplied contraction cap were added to aggregation.py; tensors.py, intervals.py and provenance.py remain unchanged. No general economic overlap solver or probabilistic interpretation was added.
