"""Finite polynomial containers P(X) = sum_s X**positions(s), with bounded expansion."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import product
from types import MappingProxyType


def key_ok(key):
    pending, visited = [(key, 0)], 0
    while pending:
        value, depth = pending.pop()
        visited += 1
        if depth > 64 or visited > 100000:
            return False
        if isinstance(value, str):
            if not value.strip():
                return False
        elif isinstance(value, tuple):
            pending.extend((child, depth + 1) for child in value)
        else:
            return False
    return True


@dataclass(frozen=True)
class Position:
    key: str | tuple
    role: tuple[str, ...] = ()
    type_hint: str | None = None

    def __post_init__(self):
        if not key_ok(self.key) or isinstance(self.role, str):
            raise ValueError("Positions require structural keys and a tuple of role components")
        object.__setattr__(self, "role", tuple(self.role))
        if any(not isinstance(x, str) or not x.strip() for x in self.role):
            raise ValueError("Role components must be nonblank strings")
        if self.type_hint is not None and (
            not isinstance(self.type_hint, str) or not self.type_hint.strip()
        ):
            raise ValueError("Type hints must be nonblank strings or None")


@dataclass(frozen=True)
class Shape:
    key: str | tuple
    positions: tuple[Position, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "positions", tuple(self.positions))
        if any(not isinstance(p, Position) for p in self.positions):
            raise ValueError("Shape positions must be Position objects")
        if not key_ok(self.key) or len({p.key for p in self.positions}) != len(self.positions):
            raise ValueError(
                "Shape/position keys must be valid and positions distinct within a shape"
            )


@dataclass(frozen=True)
class Container:
    shapes: tuple[Shape, ...]

    def __post_init__(self):
        object.__setattr__(self, "shapes", tuple(self.shapes))
        if any(not isinstance(s, Shape) for s in self.shapes):
            raise ValueError("Container shapes must be Shape objects")
        if len({s.key for s in self.shapes}) != len(self.shapes):
            raise ValueError("Container shape keys must be distinct")
        if len(self.shapes) > 10000 or sum(len(s.positions) for s in self.shapes) > 100000:
            raise ValueError("Explicit input container cap exceeded")

    @classmethod
    def identity(cls):
        return cls((Shape("identity", (Position("value"),)),))

    @classmethod
    def zero(cls):
        return cls(())

    @classmethod
    def one(cls):
        return cls((Shape("constant"),))

    def degree_profile(self):
        return dict(sorted(Counter(len(s.positions) for s in self.shapes).items()))

    def map_values(self, shape_key, values, function):
        """The actual polynomial functor action: keep shape and map each X-coordinate."""
        shape = next((s for s in self.shapes if s.key == shape_key), None)
        if shape is None or set(values) != {p.key for p in shape.positions}:
            raise ValueError("Element does not match the container shape positions")
        if not callable(function):
            raise ValueError("Functor action requires a callable from trusted application code")
        return shape_key, {p.key: function(values[p.key]) for p in shape.positions}


@dataclass(frozen=True)
class Expansion:
    shapes: tuple[Shape, ...]
    complete: bool
    total_shapes: int | None
    reason: str | None = None

    def require_complete(self):
        if not self.complete:
            raise ValueError(f"Incomplete expansion: {self.reason}")
        return Container(self.shapes)


def _limits(max_shapes, max_positions):
    if type(max_shapes) is not int or not 1 <= max_shapes <= 10000:
        raise ValueError("Shape cap must be in [1,10000]")
    if type(max_positions) is not int or not 0 <= max_positions <= 100000:
        raise ValueError("Position cap must be in [0,100000]")


def _operands(left, right):
    if not isinstance(left, Container) or not isinstance(right, Container):
        raise ValueError("Operations require complete Container inputs, not expansion prefixes")


def _bounded_power(base, exponent, cap):
    result = 1
    while exponent:
        if exponent & 1:
            if base and result > cap // base:
                return cap + 1
            result *= base
        exponent //= 2
        if exponent:
            base = cap + 1 if base and base > cap // base else base * base
    return result


def _count_composition(left, right, cap):
    total = 0
    for shape in left.shapes:
        total += _bounded_power(len(right.shapes), len(shape.positions), cap)
        if total > cap:
            return None
    return total


def _collect(iterator, total, max_shapes, max_positions):
    output, used = [], 0
    # Iterator yields (required position count, factory). Check before allocating positions.
    for count, factory in iterator:
        if len(output) >= max_shapes:
            return Expansion(tuple(output), False, total, "shape_cap")
        if used + count > max_positions:
            return Expansion(tuple(output), False, total, "position_cap")
        output.append(factory())
        used += count
    return Expansion(tuple(output), True, len(output))


def sum_containers(left, right, *, max_shapes=256, max_positions=4096):
    _operands(left, right)
    _limits(max_shapes, max_positions)

    def stream():
        for side, container in (("left", left), ("right", right)):
            for shape in container.shapes:
                yield (
                    len(shape.positions),
                    lambda shape=shape, side=side: Shape(("sum", side, shape.key), shape.positions),
                )

    return _collect(stream(), len(left.shapes) + len(right.shapes), max_shapes, max_positions)


def product_containers(left, right, *, max_shapes=256, max_positions=4096):
    _operands(left, right)
    _limits(max_shapes, max_positions)

    def stream():
        for a, b in product(left.shapes, right.shapes):

            def build(a=a, b=b):
                positions = tuple(
                    Position((side, p.key), p.role, p.type_hint)
                    for side, shape in (("left", a), ("right", b))
                    for p in shape.positions
                )
                return Shape(("product", a.key, b.key), positions)

            yield len(a.positions) + len(b.positions), build

    return _collect(stream(), len(left.shapes) * len(right.shapes), max_shapes, max_positions)


def compose_containers(left, right, *, max_shapes=256, max_positions=4096):
    _operands(left, right)
    _limits(max_shapes, max_positions)
    total = _count_composition(left, right, max_shapes)
    if right.shapes and any(len(shape.positions) > 256 for shape in left.shapes):
        return Expansion((), False, total, "choice_depth_cap")

    def stream():
        for outer in left.shapes:
            if not right.shapes and outer.positions:
                continue
            for choices in product(right.shapes, repeat=len(outer.positions)):

                def build(outer=outer, choices=choices):
                    positions = tuple(
                        Position(
                            ("compose", p.key, q.key),
                            p.role + q.role,
                            q.type_hint if q.type_hint is not None else p.type_hint,
                        )
                        for p, inner in zip(outer.positions, choices, strict=True)
                        for q in inner.positions
                    )
                    shape_key = (
                        "compose",
                        outer.key,
                        tuple(
                            (p.key, inner.key)
                            for p, inner in zip(outer.positions, choices, strict=True)
                        ),
                    )
                    return Shape(shape_key, positions)

                yield sum(len(s.positions) for s in choices), build

    return _collect(stream(), total, max_shapes, max_positions)


@dataclass(frozen=True)
class ContainerMap:
    source: Container
    target: Container
    shape_map: dict
    position_map: dict

    def __post_init__(self):
        _operands(self.source, self.target)
        object.__setattr__(self, "shape_map", MappingProxyType(dict(self.shape_map)))
        object.__setattr__(self, "position_map", MappingProxyType(dict(self.position_map)))
        source, target = (
            {s.key: s for s in self.source.shapes},
            {s.key: s for s in self.target.shapes},
        )
        if (
            set(self.shape_map) != source.keys()
            or not set(self.shape_map.values()) <= target.keys()
        ):
            raise ValueError("A transformation must select a target shape for every source shape")
        expected = set()
        for key, shape in source.items():
            source_positions = {p.key for p in shape.positions}
            for position in target[self.shape_map[key]].positions:
                pair = key, position.key
                expected.add(pair)
                if self.position_map.get(pair) not in source_positions:
                    raise ValueError("Target positions must map back to source positions")
        if set(self.position_map) != expected:
            raise ValueError("Position pullback domain must match the selected target positions")

    def semantic_issues(self):
        source, target = (
            {s.key: s for s in self.source.shapes},
            {s.key: s for s in self.target.shapes},
        )
        issues = []
        for key, shape in source.items():
            lookup = {p.key: p for p in shape.positions}
            for position in target[self.shape_map[key]].positions:
                original = lookup[self.position_map[key, position.key]]
                if original.role != position.role:
                    issues.append((key, position.key, "role_mismatch"))
                if original.type_hint != position.type_hint:
                    issues.append((key, position.key, "type_mismatch_or_unknown"))
        return tuple(issues)

    def apply(self, shape_key, values, *, require_semantics=True):
        source = next((s for s in self.source.shapes if s.key == shape_key), None)
        if source is None or set(values) != {p.key for p in source.positions}:
            raise ValueError("Element does not match the source shape positions")
        if require_semantics and self.semantic_issues():
            raise ValueError("Transformation roles/types are not compatible")
        target_key = self.shape_map[shape_key]
        target = next(s for s in self.target.shapes if s.key == target_key)
        return target_key, {
            p.key: values[self.position_map[shape_key, p.key]] for p in target.positions
        }

    def is_bijection(self):
        if len(set(self.shape_map.values())) != len(self.target.shapes) or len(
            self.source.shapes
        ) != len(self.target.shapes):
            return False
        targets = {s.key: s for s in self.target.shapes}
        return all(
            len(shape.positions) == len(targets[self.shape_map[shape.key]].positions)
            and len(
                {
                    self.position_map[shape.key, p.key]
                    for p in targets[self.shape_map[shape.key]].positions
                }
            )
            == len(shape.positions)
            for shape in self.source.shapes
        )


def canonical_isomorphism(source, target):
    """Explicit role/type-preserving finite bijections, not semantic equivalence of labels."""

    _operands(source, target)

    def signature(shape):
        return tuple(sorted(((p.role, p.type_hint) for p in shape.positions), key=repr))

    groups = defaultdict(list)
    for shape in target.shapes:
        groups[signature(shape)].append(shape)
    for group in groups.values():
        group.sort(key=lambda s: repr(s.key), reverse=True)
    shape_map, position_map = {}, {}
    for shape in sorted(source.shapes, key=lambda s: repr(s.key)):
        choices = groups[signature(shape)]
        if not choices:
            raise ValueError("Containers are not role/type-preserving isomorphic")
        selected = choices.pop()
        shape_map[shape.key] = selected.key

        def order(p):
            return repr((p.role, p.type_hint, p.key))

        for a, b in zip(
            sorted(shape.positions, key=order), sorted(selected.positions, key=order), strict=True
        ):
            position_map[shape.key, b.key] = a.key
    if any(groups.values()):
        raise ValueError("Containers have different shape multiplicities")
    result = ContainerMap(source, target, shape_map, position_map)
    if not result.is_bijection() or result.semantic_issues():
        raise ValueError("Canonical relabeling failed validation")
    return result
