"""Reference and law tests for the finite phase 02 algebra subset."""

from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import product

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from paco.intervals import Interval
from paco.provenance import Provenance
from paco.tensors import Axis, Tensor, boolean_reference, contract_reference


@settings(max_examples=25, deadline=None)
@given(st.lists(st.integers(-20, 20), min_size=12, max_size=12))
def test_sparse_nd_contraction_matches_exact_reference(values):
    import numpy as np

    from paco.tensors import contract_sparse

    batch = Axis("batch", ("b0", "b1"))
    i, j, k = Axis("i", ("0", "1")), Axis("j", ("0", "1")), Axis("k", ("0", "1"))
    a = Tensor((batch, i, j), {c: values[n] for n, c in enumerate(product(range(2), repeat=3))})
    b = Tensor((j, k), {c: values[n + 8] for n, c in enumerate(product(range(2), repeat=2))})
    actual = contract_sparse(a, b, ["j"])
    assert actual == contract_reference(a, b, ["j"])
    assert actual.backend == "sparse-coo-int64"
    dense_a, dense_b = np.zeros(a.shape, dtype=np.int64), np.zeros(b.shape, dtype=np.int64)
    for coordinate, value in a.entries.items():
        dense_a[coordinate] = value
    for coordinate, value in b.entries.items():
        dense_b[coordinate] = value
    dense = np.tensordot(dense_a, dense_b, axes=([2], [0]))
    for coordinate in product(range(2), repeat=3):
        assert actual.entries.get(coordinate, 0) == int(dense[coordinate])


def test_sparse_scalar_empty_and_overflow_fallback():
    from paco.tensors import contract_sparse

    x = Axis("x", ("a", "b"))
    a, b = Tensor((x,), {(0,): 2, (1,): 3}), Tensor((x,), {(0,): 4, (1,): 5})
    assert contract_sparse(a, b, ["x"]).entries == {(): 23}
    empty = Tensor((Axis("x", ()), Axis("y", ("a",))), {})
    other = Tensor((Axis("y", ("a",)),), {(0,): 1})
    assert contract_sparse(empty, other, ["y"]).entries == {}
    big = Tensor((x,), {(0,): 2**80, (1,): -(2**80)})
    actual = contract_sparse(big, b, ["x"])
    assert actual == contract_reference(big, b, ["x"])
    assert actual.backend == "python-exact"
    assert contract_sparse(big, Tensor((x,), {}), ["x"]).entries == {}


@settings(max_examples=25, deadline=None)
@given(st.lists(st.booleans(), min_size=24, max_size=24))
def test_boolean_csr_parity_and_no_path_count_overflow(flags):
    from paco.tensors import boolean_compose

    a, b, c = (
        Axis("a", ("0", "1", "2")),
        Axis("b", ("0", "1", "2", "3")),
        Axis("c", ("0", "1", "2")),
    )
    left = Tensor(
        (a, b),
        {
            coordinate: 1
            for coordinate, flag in zip(product(range(3), range(4)), flags[:12], strict=True)
            if flag
        },
    )
    right = Tensor(
        (b, c),
        {
            coordinate: 1
            for coordinate, flag in zip(product(range(4), range(3)), flags[12:], strict=True)
            if flag
        },
    )
    assert boolean_compose(left, right) == boolean_reference(left, right)


@pytest.mark.parametrize("path_count", [256, 300])
def test_boolean_alternative_paths_do_not_wrap_to_zero(path_count):
    from paco.tensors import boolean_compose

    a, b, c = Axis("a", ("f",)), Axis("b", tuple(map(str, range(path_count)))), Axis("c", ("r",))
    left = Tensor((a, b), {(0, i): 1 for i in range(path_count)})
    right = Tensor((b, c), {(i, 0): 1 for i in range(path_count)})
    assert boolean_compose(left, right).entries == {(0, 0): 1}


def test_dag_sharing_caps_and_nonrecursive_evaluation():
    p = Provenance(max_nodes=20000)
    root = p.token("a")
    for i in range(1500):
        root = (p.both if i % 2 else p.either)(root, p.token(str(i)))
    assert p.evaluate(root)
    assert len(p.tokens(root)) == 1501
    before = p.node_count
    assert p.either(root, root) == root
    assert p.node_count == before
    limited = Provenance(max_nodes=2)
    with pytest.raises(ValueError, match="cap"):
        limited.token("x")
    edge_limited = Provenance(max_edges=1)
    with pytest.raises(ValueError, match="edge cap"):
        edge_limited.both(edge_limited.token("a"), edge_limited.token("b"))
    with pytest.raises(ValueError, match="different"):
        p.both(p.false, Provenance().true)


def test_multiple_axes_outer_product_and_empty_boolean_domains():
    from paco.tensors import boolean_compose, contract_sparse

    a, b, c, d = [Axis(name, ("0", "1")) for name in "abcd"]
    left = Tensor((a, b, c), {(0, 0, 1): 3, (1, 1, 0): -2})
    right = Tensor((c, b, d), {(1, 0, 0): 5, (0, 1, 1): 7})
    assert contract_sparse(left, right, ["b", "c"]) == contract_reference(left, right, ["b", "c"])
    assert contract_sparse(Tensor((a,), {(0,): 2}), Tensor((d,), {(1,): 3}), []).entries == {
        (0, 1): 6
    }
    empty = Tensor((a, Axis("middle", ())), {})
    tail = Tensor((Axis("middle", ()), d), {})
    assert boolean_compose(empty, tail).entries == {}
    assert boolean_reference(empty, tail).entries == {}


def test_five_hop_boolean_reachability_deduplicates_paths():
    from paco.tensors import boolean_compose

    axes = [Axis(f"layer{i}", ("a", "b")) for i in range(6)]
    result = Tensor((axes[0], axes[1]), {c: 1 for c in product(range(2), repeat=2)})
    for i in range(1, 5):
        edge = Tensor((axes[i], axes[i + 1]), {c: 1 for c in product(range(2), repeat=2)})
        result = boolean_compose(result, edge)
    assert result.entries == {c: 1 for c in product(range(2), repeat=2)}


def test_large_logical_tensor_uses_sparse_coordinate_reference_without_shape_expansion():
    from paco.tensors import contract_sparse

    axes = tuple(Axis(f"x{i}", ("0", "1")) for i in range(22))
    left = Tensor(axes, {(0,) * 22: 3})
    right = Tensor((axes[-1],), {(0,): 7})
    result = contract_sparse(left, right, [axes[-1].name])
    assert result.backend == "python-exact"
    assert result.entries == {(0,) * 21: 21}


def test_interval_division_outward_rounding_and_unknowns():
    third = Interval.point(1) / Interval.point(3)
    assert third == Interval(Fraction(1, 3), Fraction(1, 3))
    lower, upper = third.decimal_bounds(8)
    assert Fraction(Decimal(lower)) <= Fraction(1, 3) <= Fraction(Decimal(upper))
    assert Interval.unknown() + Interval.point(0) == Interval.unknown()
    assert (Interval(None, 1) + Interval(2, 4)) == Interval(None, 5)
    assert (Interval(-3, -1) * Interval(-2, 4)) == Interval(-12, 6)
    assert (Interval.point(1) / Interval(1, None)) == Interval(0, 1)
    with pytest.raises(ZeroDivisionError):
        Interval.point(1) / Interval(-1, 2)
    with pytest.raises(ValueError):
        Interval(2, 1)
    with pytest.raises(ValueError):
        Interval.point(0.1)
    with localcontext() as ctx:
        ctx.prec = 2
        assert Interval.point("100000000000000000000.01") + Interval.point(".02") == (
            Interval.point("100000000000000000000.03")
        )


@given(
    st.integers(-1000, 1000),
    st.integers(-1000, 1000),
    st.integers(-1000, 1000),
    st.integers(-1000, 1000),
)
def test_interval_enclosures(a, b, c, d):
    x, y = Interval(min(a, b), max(a, b)), Interval(min(c, d), max(c, d))
    for u, v in product(
        (x.lower, x.upper, (x.lower + x.upper) / 2), (y.lower, y.upper, (y.lower + y.upper) / 2)
    ):
        assert (x + y).contains(u + v)
        assert (x - y).contains(u - v)
        assert (x * y).contains(u * v)
        if not y.contains(0):
            assert (x / y).contains(u / v)


def test_provenance_semiring_laws_substitution_and_alternatives():
    p = Provenance()
    a, b, c = (p.token(name) for name in ("a", "b", "c"))
    assert p.either(a, a, p.false) == a
    assert p.both(a, a, p.true) == a
    assert p.either(a, b) == p.either(b, a)
    left = p.both(a, p.either(b, c))
    right = p.either(p.both(a, b), p.both(a, c))
    for values in product((True, False), repeat=3):
        assignment = dict(zip(("a", "b", "c"), values, strict=True))
        assert p.evaluate(left, assignment) == p.evaluate(right, assignment)
    alternatives = p.either(a, b)
    assert p.evaluate(alternatives, {"a": False})
    assert not p.evaluate(alternatives, {"a": False, "b": False})
    assert p.substitute(left, {"a": True, "b": False}) == c
    assert p.tokens(left) == frozenset(("a", "b", "c"))
    with pytest.raises(ValueError):
        p.evaluate(left, {"a": 0.8})
    with pytest.raises(ValueError):
        p.both(a, Provenance().token("a"))


def matrices():
    f = Axis("fact", ("f1", "f2"))
    e = Axis("entity", ("a", "b", "c"))
    r = Axis("region", ("Europe",))
    return Tensor((f, e), {(0, 0): 1, (0, 1): 1, (1, 2): 1}), Tensor(
        (e, r), {(0, 0): 1, (1, 0): 1, (2, 0): 1}
    )


def test_reference_paths_boolean_before_numeric():
    a, b = matrices()
    numeric = contract_reference(a, b, ["entity"])
    membership = boolean_reference(a, b)
    assert numeric.entries[(0, 0)] == 2
    assert membership.entries[(0, 0)] == 1
    money = Tensor((a.axes[0],), {(0,): 12000000, (1,): 20000000})
    assert contract_reference(money, membership, ["fact"]).entries[(0,)] == 32000000


def test_tensor_domains_and_caps_are_explicit():
    a, b = matrices()
    with pytest.raises(ValueError):
        contract_reference(a, b, ["other"])
    with pytest.raises(ValueError):
        contract_reference(a, b, ["entity"], max_products=1)
    with pytest.raises(ValueError):
        Tensor((a.axes[0],), {(2,): 1})
    with pytest.raises(ValueError):
        Tensor((a.axes[0],), {(0,): 1.0})
    reversed_axis = Tensor((Axis("entity", ("c", "b", "a")), b.axes[1]), dict(b.entries))
    with pytest.raises(ValueError):
        contract_reference(a, reversed_axis, ["entity"])
