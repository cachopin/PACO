"""Finite, explicitly supplied fact-to-bucket plans; not the phase 05 compiler."""

from dataclasses import dataclass
from fractions import Fraction
from math import lcm

from paco.intervals import Interval
from paco.provenance import Expr, Provenance
from paco.tensors import Axis, Tensor, contract_sparse

UNKNOWN = "__unknown__"


@dataclass(frozen=True)
class Contribution:
    fact_id: str
    unit: str
    amount: Interval
    support: Expr


@dataclass(frozen=True)
class Membership:
    fact_id: str
    bucket: str
    support: Expr


@dataclass(frozen=True)
class Aggregation:
    unit: str
    rows: dict[str, Interval]
    total: Interval
    support: dict[tuple[str, str], Expr]
    unknown_facts: tuple[str, ...]
    overlapping_facts: tuple[str, ...]
    backends: tuple[str, ...]
    assignment: tuple[tuple[str, bool], ...] = ()
    assumptions: tuple[str, ...] = (
        "Bounds cover only the explicitly modeled facts and scenarios.",
        "Distinct supplied fact IDs represent distinct economic facts; "
        "duplicate-fact ambiguity is not solved.",
        "Unknown membership denotes no supported path in the supplied finite plan, "
        "not real-world absence.",
    )


def _plan(arena, contributions, memberships, assignment):
    facts = {}
    for item in contributions:
        if not isinstance(item.fact_id, str) or not item.fact_id.strip() or item.fact_id in facts:
            raise ValueError("Contribution fact IDs must be nonblank and unique")
        if not isinstance(item.unit, str) or not item.unit.strip():
            raise ValueError("A known explicit unit is required; unknown is not a summable zero")
        arena._check(item.support)
        facts[item.fact_id] = item
    units = {item.unit for item in facts.values()}
    if len(units) != 1:
        raise ValueError("Plan requires a nonempty set of contributions with one compatible unit")
    alternatives = {}
    for link in memberships:
        if link.fact_id not in facts or not isinstance(link.bucket, str) or not link.bucket.strip():
            raise ValueError("Membership must reference a supplied fact and nonblank bucket")
        if link.bucket == UNKNOWN:
            raise ValueError("Unknown bucket is reserved for unresolved membership")
        arena._check(link.support)
        alternatives.setdefault((link.fact_id, link.bucket), []).append(link.support)
    availability = arena.evaluate_all(assignment)
    active = {key: item for key, item in facts.items() if availability[item.support.index]}
    supported = {}
    for (fact_id, bucket), paths in alternatives.items():
        root = arena.both(facts[fact_id].support, arena.either(*paths))
        if (
            fact_id in active
            and root != arena.false
            and (not assignment or arena.evaluate(root, assignment))
        ):
            supported[fact_id, bucket] = root
    buckets_by_fact = {}
    for fact_id, bucket in supported:
        buckets_by_fact.setdefault(fact_id, []).append(bucket)
    unknown, overlap = [], []
    for fact_id, item in active.items():
        buckets = buckets_by_fact.get(fact_id, ())
        if not buckets:
            unknown.append(fact_id)
            supported[fact_id, UNKNOWN] = item.support
        if len(buckets) > 1:
            overlap.append(fact_id)
    return (
        facts,
        active,
        supported,
        tuple(sorted(unknown)),
        tuple(sorted(overlap)),
        next(iter(units)),
    )


def _reference_rows(active, supported):
    rows = {}
    for fact_id, bucket in supported:
        rows[bucket] = rows.get(bucket, Interval.point(0)) + active[fact_id].amount
    return rows


def aggregate_reference(arena: Provenance, contributions, memberships, *, assignment=None):
    _, active, supported, unknown, overlap, unit = _plan(
        arena, contributions, memberships, assignment
    )
    total = Interval.point(0)
    for item in active.values():
        total = total + item.amount
    return Aggregation(
        unit,
        _reference_rows(active, supported),
        total,
        supported,
        unknown,
        overlap,
        ("python-rational",),
        assignment=tuple(sorted((assignment or {}).items())),
    )


def aggregate_sparse(
    arena: Provenance,
    contributions,
    memberships,
    *,
    assignment=None,
    max_products=1_000_000,
    capture=None,
):
    _, active, supported, unknown, overlap, unit = _plan(
        arena, contributions, memberships, assignment
    )
    total = Interval.point(0)
    for item in active.values():
        total = total + item.amount
    # Unknown/unbounded values stay unknown, rather than silently becoming zero.
    bounds = [x for item in active.values() for x in (item.amount.lower, item.amount.upper)]
    if any(x is None for x in bounds):
        return Aggregation(
            unit,
            _reference_rows(active, supported),
            total,
            supported,
            unknown,
            overlap,
            ("python-unbounded",),
            assignment=tuple(sorted((assignment or {}).items())),
        )
    denominator = 1
    for value in bounds:
        denominator = lcm(denominator, value.denominator)
        if denominator.bit_length() > 4096:
            return Aggregation(
                unit,
                _reference_rows(active, supported),
                total,
                supported,
                unknown,
                overlap,
                ("python-rational",),
                assignment=tuple(sorted((assignment or {}).items())),
            )
    fact_ids = tuple(sorted(active))
    bucket_ids = tuple(sorted({bucket for _, bucket in supported}))
    fa, ba = Axis("fact", fact_ids), Axis("bucket", bucket_ids)
    fi, bi = {f: i for i, f in enumerate(fact_ids)}, {b: i for i, b in enumerate(bucket_ids)}
    incidence = Tensor((fa, ba), {(fi[f], bi[b]): 1 for f, b in supported})
    endpoints, backends = [], []
    vectors = []
    for side in ("lower", "upper"):
        values = Tensor(
            (fa,), {(fi[f],): int(getattr(active[f].amount, side) * denominator) for f in fact_ids}
        )
        vectors.append(values)
        output = contract_sparse(values, incidence, ["fact"], max_products=max_products)
        endpoints.append(
            {b: Fraction(output.entries.get((bi[b],), 0), denominator) for b in bucket_ids}
        )
        backends.append(output.backend)
    rows = {b: Interval(endpoints[0][b], endpoints[1][b]) for b in bucket_ids}
    if capture is not None:
        capture.update(
            vectors=tuple(vectors),
            incidence=incidence,
            denominator=denominator,
            bucket_ids=bucket_ids,
            max_products=max_products,
        )
    return Aggregation(
        unit,
        rows,
        total,
        supported,
        unknown,
        overlap,
        tuple(backends),
        assignment=tuple(sorted((assignment or {}).items())),
    )


def run_numeric_operator(operator):
    """Reexecute prepared sparse inputs; no result values are cached."""
    sides = []
    totals = []
    backends = []
    for vector in operator["vectors"]:
        output = contract_sparse(
            vector, operator["incidence"], ["fact"], max_products=operator["max_products"]
        )
        sides.append(
            {
                b: Fraction(output.entries.get((i,), 0), operator["denominator"])
                for i, b in enumerate(operator["bucket_ids"])
            }
        )
        totals.append(Fraction(sum(vector.entries.values()), operator["denominator"]))
        backends.append(output.backend)
    return (
        {b: Interval(sides[0][b], sides[1][b]) for b in operator["bucket_ids"]},
        Interval(*totals),
        tuple(backends),
    )
