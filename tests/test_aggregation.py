"""Exact supported sums, evidence interventions and explicit plan limitations."""

from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from paco.aggregation import (
    UNKNOWN,
    Contribution,
    Membership,
    aggregate_reference,
    aggregate_sparse,
)
from paco.algebra_example import run_example
from paco.intervals import Interval
from paco.provenance import Provenance


@settings(max_examples=25, deadline=None)
@given(st.lists(st.integers(-100000, 100000), min_size=4, max_size=4))
def test_sparse_interval_aggregation_parity(values):
    p = Provenance()
    facts = [
        Contribution(str(i), "EUR", Interval(min(a, b), max(a, b)), p.token(str(i)))
        for i, (a, b) in enumerate(zip(values[::2], values[1::2], strict=True))
    ]
    memberships = [
        Membership("0", "Europe", p.token("path1")),
        Membership("0", "Europe", p.token("path2")),
        Membership("0", "Other", p.true),
    ]
    actual = aggregate_sparse(p, facts, memberships)
    expected = aggregate_reference(p, facts, memberships)
    assert actual.rows == expected.rows
    assert actual.total == expected.total
    assert actual.overlapping_facts == ("0",)
    assert actual.unknown_facts == ("1",)
    assert actual.rows["Europe"] == facts[0].amount
    assert actual.total == facts[0].amount + facts[1].amount


def test_evidence_alternatives_and_dynamic_unknown_membership():
    p = Provenance()
    root = p.either(p.token("a"), p.token("b"))
    facts = [Contribution("fact", "EUR", Interval.point("120000.01"), root)]
    links = [Membership("fact", "Europe", p.token("location"))]
    baseline = aggregate_sparse(p, facts, links)
    one = aggregate_sparse(p, facts, links, assignment={"a": False})
    assert baseline.total == one.total
    absent = aggregate_sparse(p, facts, links, assignment={"a": False, "b": False})
    assert absent.rows == {}
    assert absent.total == Interval.point(0)
    unknown = aggregate_sparse(p, facts, links, assignment={"location": False})
    assert unknown.rows == {UNKNOWN: Interval.point("120000.01")}
    assert unknown.unknown_facts == ("fact",)
    assert unknown.assignment == (("location", False),)


@given(st.booleans(), st.booleans(), st.booleans())
@settings(deadline=None)
def test_evidence_substitution_matches_full_plan_reevaluation(a, b, location):
    p = Provenance()
    root = p.either(p.token("a"), p.token("b"))
    path = p.token("location")
    assignment = {"a": a, "b": b, "location": location}
    original = [Contribution("fact", "EUR", Interval(1, 3), root)]
    links = [Membership("fact", "Europe", path)]
    rebuilt = aggregate_reference(p, original, links, assignment=assignment)
    replaced = [Contribution("fact", "EUR", Interval(1, 3), p.substitute(root, assignment))]
    substituted = aggregate_sparse(
        p, replaced, [Membership("fact", "Europe", p.substitute(path, assignment))]
    )
    assert substituted.rows == rebuilt.rows
    assert substituted.total == rebuilt.total
    assert substituted.unknown_facts == rebuilt.unknown_facts


def test_rational_and_unbounded_fallbacks_and_incompatible_units():
    p = Provenance()
    facts = [
        Contribution("a", "EUR", Interval.point(Fraction(1, 3)), p.true),
        Contribution("b", "EUR", Interval.point(10**60), p.true),
    ]
    links = [Membership("a", "bucket", p.true), Membership("b", "bucket", p.true)]
    result = aggregate_sparse(p, facts, links)
    assert result.rows["bucket"] == Interval.point(Fraction(10**60) + Fraction(1, 3))
    assert result.backends == ("python-exact", "python-exact")
    with pytest.raises(ValueError, match="compatible unit"):
        aggregate_sparse(p, [facts[0], Contribution("b", "USD", Interval.point(1), p.true)], links)
    with pytest.raises(ValueError, match="unique"):
        aggregate_sparse(p, [facts[0], facts[0]], links)
    unknown = aggregate_sparse(p, [Contribution("a", "EUR", Interval.unknown(), p.true)], [])
    assert unknown.total == Interval.unknown()
    assert unknown.rows[UNKNOWN] == Interval.unknown()


def test_example_json_to_rollup_and_structural_rebuild():
    result = run_example()
    assert result["rows"] == {"entity:madrid": ["120000", "200000"]}
    assert result["unknown_facts"] == []
    assert result["total"] == ["120000", "200000"]
    assert result["unresolved"] == []
    assert run_example(include_hypothetical=False)["total"] == ["120000", "120000"]
    assert run_example(removed=["evidence:correction"])["total"] == ["100000", "180000"]
    no_location = run_example(removed=["evidence:location"])
    assert no_location["rows"] == {"__unknown__": ["120000", "200000"]}
    assert no_location["total"] == result["total"]
    assert run_example(removed=["evidence:alternative"])["total"] == result["total"]
    assert run_example(removed=["evidence:hypothesis"])["total"] == ["120000", "120000"]
    no_contract = run_example(removed=["evidence:budget"])
    assert no_contract["total"] is None
    assert any("unsupported_contract" in issue for issue in no_contract["unresolved"])
    with pytest.raises(ValueError, match="Unknown evidence"):
        run_example(removed=["invented"])
