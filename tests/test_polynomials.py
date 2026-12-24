"""Finite container laws and explicit contravariant position transformations."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from paco.polynomials import (
    Container,
    ContainerMap,
    Position,
    Shape,
    canonical_isomorphism,
    compose_containers,
    product_containers,
    sum_containers,
)


def container(arities, prefix="s", typed=False):
    return Container(
        tuple(
            Shape(
                f"{prefix}{i}",
                tuple(
                    Position(f"p{j}", (f"role{j}",) if typed else (), "text" if typed else None)
                    for j in range(arity)
                ),
            )
            for i, arity in enumerate(arities)
        )
    )


def evaluate(c, n):
    return sum(n ** len(s.positions) for s in c.shapes)


@settings(max_examples=35, deadline=None)
@given(
    st.lists(st.integers(0, 2), max_size=3),
    st.lists(st.integers(0, 2), max_size=3),
    st.integers(0, 3),
)
def test_finite_polynomial_operations_match_independent_cardinality(a, b, n):
    p, q = container(a, "a"), container(b, "b")
    added = sum_containers(p, q).require_complete()
    multiplied = product_containers(p, q).require_complete()
    composed = compose_containers(p, q).require_complete()
    assert evaluate(added, n) == evaluate(p, n) + evaluate(q, n)
    assert evaluate(multiplied, n) == evaluate(p, n) * evaluate(q, n)
    assert evaluate(composed, n) == evaluate(p, evaluate(q, n))
    assert len(composed.shapes) == sum(len(q.shapes) ** arity for arity in a)


@settings(max_examples=25, deadline=None)
@given(
    st.lists(st.integers(0, 2), max_size=2),
    st.lists(st.integers(0, 2), max_size=2),
    st.lists(st.integers(0, 2), max_size=2),
)
def test_composition_associativity_and_identity_have_explicit_bijections(a, b, c):
    p, q, r = container(a, "p", True), container(b, "q", True), container(c, "r", True)
    left = compose_containers(compose_containers(p, q).require_complete(), r).require_complete()
    right = compose_containers(p, compose_containers(q, r).require_complete()).require_complete()
    assert canonical_isomorphism(left, right).is_bijection()
    for operand in (
        compose_containers(p, Container.identity()).require_complete(),
        compose_containers(Container.identity(), p).require_complete(),
    ):
        iso = canonical_isomorphism(operand, p)
        assert iso.is_bijection()
        assert iso.semantic_issues() == ()
        for shape in operand.shapes:
            values = {position.key: f"marker:{i}" for i, position in enumerate(shape.positions)}
            _, mapped = iso.apply(shape.key, values)
            assert sorted(mapped.values()) == sorted(values.values())


def test_nullary_empty_sum_product_and_associative_relabeling():
    zero, one, identity = Container.zero(), Container.one(), Container.identity()
    assert compose_containers(one, zero).require_complete().degree_profile() == {0: 1}
    assert compose_containers(identity, zero).require_complete() == zero
    assert product_containers(one, zero).require_complete() == zero
    assert canonical_isomorphism(
        sum_containers(zero, identity).require_complete(), identity
    ).is_bijection()
    p, q, r = container([0, 2], "p"), container([1], "q"), container([0, 1], "r")
    for operation in (sum_containers, product_containers):
        left = operation(operation(p, q).require_complete(), r).require_complete()
        right = operation(p, operation(q, r).require_complete()).require_complete()
        assert canonical_isomorphism(left, right).is_bijection()


def test_caps_are_visible_and_checked_before_materialization():
    p, q = container([10000]), container([0, 1])
    result = compose_containers(p, q, max_shapes=2, max_positions=1)
    assert not result.complete and result.total_shapes is None
    assert len(result.shapes) <= 2
    with pytest.raises(ValueError, match="Incomplete"):
        result.require_complete()
    with pytest.raises(ValueError, match="complete Container"):
        compose_containers(result, q)
    assert compose_containers(p, Container.zero()).require_complete() == Container.zero()
    positions = product_containers(container([4]), container([4]), max_positions=7)
    assert not positions.complete and positions.shapes == ()
    assert positions.reason == "position_cap"
    assert sum_containers(container([0, 0]), Container.zero(), max_shapes=2).complete


def test_contravariant_transformation_and_separate_role_type_validation():
    source = Container(
        (
            Shape(
                "full",
                (Position("name", ("name",), "text"), Position("amount", ("amount",), "decimal")),
            ),
        )
    )
    target = Container((Shape("label", (Position("label", ("name",), "text"),)),))
    transform = ContainerMap(source, target, {"full": "label"}, {("full", "label"): "name"})
    assert transform.semantic_issues() == ()
    assert transform.apply("full", {"name": "ACME", "amount": "120000"}) == (
        "label",
        {"label": "ACME"},
    )
    bad = ContainerMap(source, target, {"full": "label"}, {("full", "label"): "amount"})
    assert bad.semantic_issues()
    with pytest.raises(ValueError, match="compatible"):
        bad.apply("full", {"name": "ACME", "amount": "120000"})
    with pytest.raises(ValueError):
        ContainerMap(source, target, {"full": "label"}, {("full", "label"): "missing"})
    with pytest.raises(ValueError):
        canonical_isomorphism(source, target)


def test_nested_organization_is_actual_container_composition():
    opportunity = Container(
        (
            Shape(
                "opportunity",
                (Position("organization", ("organization",)), Position("budget", ("budget",))),
            ),
        )
    )
    nested = Container(
        (
            Shape(
                "organization",
                (Position("name", ("name",), "text"), Position("country", ("country",), "text")),
            ),
            Shape("scalar", (Position("value", (), "decimal"),)),
        )
    )
    result = compose_containers(opportunity, nested).require_complete()
    assert len(result.shapes) == 4  # independent inner shape choice at each outer position
    assert sorted(len(s.positions) for s in result.shapes) == [2, 3, 3, 4]
    assert any(p.role == ("organization", "country") for s in result.shapes for p in s.positions)


def test_invalid_keys_and_ambiguous_shape_names_are_rejected():
    with pytest.raises(ValueError):
        Container((Shape("duplicate"), Shape("duplicate")))
    with pytest.raises(ValueError):
        Shape("s", (Position("x"), Position("x")))
    key = "leaf"
    for _ in range(70):
        key = (key,)
    with pytest.raises(ValueError):
        Position(key)


def test_actual_functor_action_and_transformation_naturality():
    source = container([2])
    target = Container((Shape("one", (Position("target"),)),))
    transform = ContainerMap(source, target, {"s0": "one"}, {("s0", "target"): "p1"})
    element = {"p0": 2, "p1": 5}
    assert source.map_values("s0", element, lambda x: x) == ("s0", element)
    _, first = source.map_values("s0", element, lambda x: x + 1)
    staged = source.map_values("s0", first, lambda x: x * 3)
    assert staged == source.map_values("s0", element, lambda x: (x + 1) * 3)
    _, transformed = transform.apply("s0", element)
    lhs = target.map_values("one", transformed, lambda x: x * 7)
    _, mapped = source.map_values("s0", element, lambda x: x * 7)
    assert lhs == transform.apply("s0", mapped)
