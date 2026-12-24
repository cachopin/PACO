"""Formal context laws, independent enumeration parity and incomplete lattice guards."""

from itertools import combinations, product

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from paco.fca import Context, concepts_reference, next_closure


def subsets(domain):
    return [frozenset(xs) for size in range(len(domain) + 1) for xs in combinations(domain, size)]


@settings(max_examples=45, deadline=None)
@given(st.sets(st.sampled_from(tuple(product(("o1", "o2", "o3"), ("a", "b", "c"))))))
def test_closure_laws_and_nextclosure_reference_parity(incidence):
    context = Context(("o1", "o2", "o3"), ("a", "b", "c"), incidence)
    for a in subsets(context.attributes):
        closed = context.closure(a)
        assert a <= closed
        assert context.closure(closed) == closed
        for b in subsets(context.attributes):
            if a <= b:
                assert closed <= context.closure(b)
    result = next_closure(context)
    assert result.complete
    assert frozenset(result.concepts) == concepts_reference(context)
    for concept in result.concepts:
        assert context.extent(concept.intent) == concept.extent
        assert context.intent(concept.extent) == concept.intent


def test_known_diamond_lattice_and_meet_join_laws():
    context = Context(("one", "two"), ("a", "b"), {("one", "a"), ("two", "b")})
    result = next_closure(context)
    assert len(result.concepts) == 4
    assert len(result.order()) == 5
    for a, b in product(result.concepts, repeat=2):
        meet, join = result.meet(a, b), result.join(a, b)
        assert meet.extent <= a.extent <= join.extent
        assert meet.extent <= b.extent <= join.extent
        assert result.join(a, result.meet(a, b)) == a
        assert result.meet(a, result.join(a, b)) == a


@pytest.mark.parametrize("objects,attributes", [((), ()), ((), ("a", "b")), (("o",), ())])
def test_empty_domains_follow_vacuous_quantification(objects, attributes):
    context = Context(objects, attributes, frozenset())
    result = next_closure(context, max_concepts=1)
    assert result.complete and len(result.concepts) == 1
    assert frozenset(result.concepts) == concepts_reference(context)
    assert result.concepts[0].intent == frozenset(attributes)
    assert result.concepts[0].extent == frozenset(objects)


def test_caps_do_not_claim_lattice_completeness():
    context = Context(("one", "two"), ("a", "b"), {("one", "a"), ("two", "b")})
    limited = next_closure(context, max_concepts=1)
    assert not limited.complete and limited.reason == "concept_cap"
    with pytest.raises(ValueError, match="Incomplete"):
        limited.join(limited.concepts[0], limited.concepts[0])
    closure_limited = next_closure(context, max_closures=1)
    assert not closure_limited.complete and closure_limited.reason == "closure_cap"
    with pytest.raises(ValueError, match="before enumeration"):
        concepts_reference(context, max_subsets=3)
    with pytest.raises(ValueError, match="comparison cap"):
        next_closure(context).order(max_comparisons=1)
    no_work = next_closure(context, max_work=1)
    assert not no_work.complete and not no_work.concepts
    assert no_work.reason == "closure_work_cap"
    with pytest.raises(ValueError, match="before enumeration"):
        concepts_reference(context, max_work=1)


@settings(max_examples=30, deadline=None)
@given(
    st.sets(st.sampled_from(tuple(product(("o1", "o2", "o3", "o4"), ("a", "b", "c", "d", "e")))))
)
def test_larger_context_and_reordered_attribute_domains_preserve_concepts(incidence):
    context = Context(("o1", "o2", "o3", "o4"), ("a", "b", "c", "d", "e"), incidence)
    reordered = Context(context.objects, tuple(reversed(context.attributes)), incidence)
    expected = concepts_reference(context)
    assert frozenset(next_closure(context).concepts) == expected
    assert frozenset(next_closure(reordered).concepts) == expected


def test_context_domains_and_unknown_attributes_are_validated():
    with pytest.raises(ValueError):
        Context(("o",), ("a",), {("missing", "a")})
    context = Context(("o",), ("a",), frozenset())
    with pytest.raises(ValueError):
        context.closure({"unknown"})
    with pytest.raises(ValueError):
        context.intent({"unknown"})
