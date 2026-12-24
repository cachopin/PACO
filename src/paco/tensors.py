"""Named finite sparse integer tensors and exact reference contractions."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import prod
from types import MappingProxyType


@dataclass(frozen=True)
class Axis:
    name: str
    labels: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "labels", tuple(self.labels))
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Axis name must be nonblank")
        if any(not isinstance(x, str) or not x.strip() for x in self.labels):
            raise ValueError("Axis labels must be nonblank strings")
        if len(set(self.labels)) != len(self.labels):
            raise ValueError("Axis labels must be unique")


@dataclass(frozen=True)
class Tensor:
    axes: tuple[Axis, ...]
    entries: Mapping[tuple[int, ...], int]
    backend: str = field(default="input", compare=False)

    def __post_init__(self):
        object.__setattr__(self, "axes", tuple(self.axes))
        if len({a.name for a in self.axes}) != len(self.axes):
            raise ValueError("Tensor axes must have distinct names")
        copied = {}
        for coordinate, value in self.entries.items():
            if not isinstance(coordinate, tuple) or len(coordinate) != len(self.axes):
                raise ValueError("Coordinate rank does not match tensor axes")
            if any(
                type(i) is not int or not 0 <= i < len(a.labels)
                for i, a in zip(coordinate, self.axes, strict=True)
            ):
                raise ValueError("Coordinate outside named axis domain")
            if type(value) is not int:
                raise ValueError("Tensor coefficients must be exact Python integers")
            if value:
                copied[coordinate] = value
        object.__setattr__(self, "entries", MappingProxyType(copied))

    @property
    def shape(self):
        return tuple(len(a.labels) for a in self.axes)


def contraction_plan(left, right, over, max_products):
    if type(max_products) is not int or max_products < 1:
        raise ValueError("Product cap must be a positive integer")
    over = tuple(over)
    la = {a.name: (i, a) for i, a in enumerate(left.axes)}
    ra = {a.name: (i, a) for i, a in enumerate(right.axes)}
    if len(set(over)) != len(over) or set(over) != la.keys() & ra.keys():
        raise ValueError("Specify all and only shared named axes, without duplicates")
    for name in over:
        if la[name][1] != ra[name][1]:
            raise ValueError("Contracted axes must have identical ordered coordinate labels")
    li, ri = [la[n][0] for n in over], [ra[n][0] for n in over]
    # Count only coordinate-compatible products, without expanding them.
    counts = {}
    for coordinate in left.entries:
        key = tuple(coordinate[i] for i in li)
        counts[key] = counts.get(key, 0) + 1
    work = 0
    for coordinate in right.entries:
        work += counts.get(tuple(coordinate[i] for i in ri), 0)
        if work > max_products:
            raise ValueError("Sparse contraction product cap exceeded before expansion")
    lf = [i for i, a in enumerate(left.axes) if a.name not in over]
    rf = [i for i, a in enumerate(right.axes) if a.name not in over]
    axes = tuple(left.axes[i] for i in lf) + tuple(right.axes[i] for i in rf)
    return li, ri, lf, rf, axes


def contract_reference(left: Tensor, right: Tensor, over, *, max_products=1_000_000) -> Tensor:
    """Python integer coordinate join; no fixed-width arithmetic or dense arrays."""
    li, ri, lf, rf, axes = contraction_plan(left, right, over, max_products)
    if len(left.entries) * len(right.entries) > max_products:
        raise ValueError("Reference Cartesian work cap exceeded")
    output = {}
    for lc, lv in left.entries.items():
        for rc, rv in right.entries.items():
            if all(lc[i] == rc[j] for i, j in zip(li, ri, strict=True)):
                coordinate = tuple(lc[i] for i in lf) + tuple(rc[i] for i in rf)
                output[coordinate] = output.get(coordinate, 0) + lv * rv
    return Tensor(axes, output, "python-exact")


def boolean_reference(left: Tensor, right: Tensor, *, max_products=1_000_000) -> Tensor:
    if len(left.axes) != 2 or len(right.axes) != 2:
        raise ValueError("Boolean incidence composition requires two matrix axes")
    if left.axes[1] != right.axes[0]:
        raise ValueError("Incidence matrices must join left columns to right rows")
    if any(v != 1 for tensor in (left, right) for v in tensor.entries.values()):
        raise ValueError("Incidence coefficients must be 0 or 1, never path counts")
    result = contract_reference(left, right, [left.axes[1].name], max_products=max_products)
    return Tensor(result.axes, {c: 1 for c in result.entries}, "python-boolean")


def contract_sparse(left: Tensor, right: Tensor, over, *, max_products=1_000_000) -> Tensor:
    """Real COO tensordot when a Python-int proof guarantees int64 safety.

    sum(abs(a))*sum(abs(b)) bounds every product and partial accumulator, even
    under cancellation. Larger coefficients use the exact coordinate reference.
    """
    li, ri, lf, rf, axes = contraction_plan(left, right, over, max_products)
    bound = sum(abs(v) for v in left.entries.values()) * sum(abs(v) for v in right.entries.values())
    operands_fit = all(
        abs(v) <= 2**63 - 1 for tensor in (left, right) for v in tensor.entries.values()
    )
    flattened_extents = (
        prod(left.shape[i] for i in li),
        prod(left.shape[i] for i in lf),
        prod(right.shape[i] for i in rf),
    )
    if (
        not operands_fit
        or bound > 2**63 - 1
        or not left.axes
        or not right.axes
        or max(flattened_extents) > 1_000_000
    ):
        buckets = {}
        for coordinate, value in right.entries.items():
            buckets.setdefault(tuple(coordinate[i] for i in ri), []).append((coordinate, value))
        output = {}
        for lc, lv in left.entries.items():
            for rc, rv in buckets.get(tuple(lc[i] for i in li), ()):
                coordinate = tuple(lc[i] for i in lf) + tuple(rc[i] for i in rf)
                output[coordinate] = output.get(coordinate, 0) + lv * rv
        return Tensor(axes, output, "python-exact")
    import numpy as np
    import sparse

    def coo(tensor):
        coordinates = (
            np.array(list(tensor.entries), dtype=np.int64).T
            if tensor.entries
            else (np.empty((len(tensor.axes), 0), dtype=np.int64))
        )
        data = np.array(list(tensor.entries.values()), dtype=np.int64)
        return sparse.COO(coordinates, data, shape=tensor.shape, fill_value=0)

    result = sparse.tensordot(coo(left), coo(right), axes=(li, ri))
    if not axes:
        scalar = int(result.item()) if hasattr(result, "item") else int(result[()])
        return Tensor((), {(): scalar}, "sparse-coo-int64")
    entries = {
        tuple(int(c) for c in coordinate): int(value)
        for coordinate, value in zip(result.coords.T, result.data, strict=True)
    }
    return Tensor(axes, entries, "sparse-coo-int64")


def boolean_compose(left: Tensor, right: Tensor, *, max_products=1_000_000) -> Tensor:
    """SciPy Boolean CSR matrix product: OR of AND paths, no integer path counts."""
    if len(left.axes) != 2 or len(right.axes) != 2 or left.axes[1] != right.axes[0]:
        raise ValueError("Incidence composition requires matching left-column/right-row axes")
    if any(v != 1 for tensor in (left, right) for v in tensor.entries.values()):
        raise ValueError("Incidence coefficients must be Boolean 0/1")
    _, _, _, _, axes = contraction_plan(left, right, [left.axes[1].name], max_products)
    import numpy as np
    from scipy.sparse import csr_matrix

    def csr(tensor):
        coordinates = list(tensor.entries)
        return csr_matrix(
            (
                np.ones(len(coordinates), dtype=bool),
                ([c[0] for c in coordinates], [c[1] for c in coordinates]),
            ),
            shape=tensor.shape,
            dtype=bool,
        )

    result = (csr(left) @ csr(right)).tocoo()
    return Tensor(
        axes,
        {(int(i), int(j)): 1 for i, j in zip(result.row, result.col, strict=True)},
        "scipy-csr-boolean",
    )
