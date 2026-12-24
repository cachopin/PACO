"""Finite observed binary contexts, exact closure and bounded NextClosure."""

from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class Context:
    objects: tuple[str, ...]
    attributes: tuple[str, ...]
    incidence: frozenset[tuple[str, str]]

    def __post_init__(self):
        if isinstance(self.objects, str) or isinstance(self.attributes, str):
            raise ValueError("Context domains must be collections of IDs, not strings")
        object.__setattr__(self, "objects", tuple(self.objects))
        object.__setattr__(self, "attributes", tuple(self.attributes))
        object.__setattr__(self, "incidence", frozenset(self.incidence))
        for domain in (self.objects, self.attributes):
            if len(set(domain)) != len(domain) or any(
                not isinstance(x, str) or not x.strip() for x in domain
            ):
                raise ValueError("Context domains must contain distinct nonblank IDs")
        if len(self.objects) > 10000 or len(self.attributes) > 512 or len(self.incidence) > 100000:
            raise ValueError("Observed context input cap exceeded")
        objects, attributes = set(self.objects), set(self.attributes)
        if any(o not in objects or a not in attributes for o, a in self.incidence):
            raise ValueError("Incidence lies outside declared context domains")

    def extent(self, attributes):
        attributes = frozenset(attributes)
        if not attributes <= set(self.attributes):
            raise ValueError("Unknown context attribute")
        return frozenset(
            o for o in self.objects if all((o, a) in self.incidence for a in attributes)
        )

    def intent(self, objects):
        objects = frozenset(objects)
        if not objects <= set(self.objects):
            raise ValueError("Unknown context object")
        return frozenset(
            a for a in self.attributes if all((o, a) in self.incidence for o in objects)
        )

    def closure(self, attributes):
        return self.intent(self.extent(attributes))


@dataclass(frozen=True)
class Concept:
    extent: frozenset[str]
    intent: frozenset[str]

    @property
    def support(self):
        return len(self.extent)


@dataclass(frozen=True)
class Concepts:
    context: Context
    concepts: tuple[Concept, ...]
    complete: bool
    reason: str | None
    closure_calls: int

    def order(self, *, max_comparisons=100000):
        count = len(self.concepts)
        if (
            type(max_comparisons) is not int
            or max_comparisons < 0
            or count * (count - 1) > max_comparisons
        ):
            raise ValueError("Concept inclusion-order comparison cap exceeded")
        return tuple(
            (i, j)
            for i, a in enumerate(self.concepts)
            for j, b in enumerate(self.concepts)
            if a.extent < b.extent
        )

    def _lattice(self, left, right, meet):
        if not self.complete:
            raise ValueError("Incomplete concept collection cannot claim lattice operations")
        if left not in self.concepts or right not in self.concepts:
            raise ValueError("Lattice arguments must belong to this context collection")
        intent = (
            self.context.closure(left.intent | right.intent) if meet else left.intent & right.intent
        )
        result = Concept(self.context.extent(intent), intent)
        if result not in self.concepts:
            raise ValueError("Concept enumeration is inconsistent")
        return result

    def meet(self, left, right):
        return self._lattice(left, right, True)

    def join(self, left, right):
        return self._lattice(left, right, False)


def concepts_reference(context, *, max_subsets=65536, max_work=2000000):
    """Independent powerset reference, preflight-capped and intended for tiny contexts."""
    if (
        type(max_subsets) is not int
        or not 1 <= max_subsets <= 65536
        or (1 << len(context.attributes)) > max_subsets
    ):
        raise ValueError("Reference powerset cap exceeded before enumeration")
    cost = (
        (1 << len(context.attributes))
        * max(1, len(context.objects))
        * max(1, len(context.attributes))
    )
    if type(max_work) is not int or not 1 <= max_work <= 10000000 or cost > max_work:
        raise ValueError("Reference work cap exceeded before enumeration")
    found = set()
    for size in range(len(context.attributes) + 1):
        for subset in combinations(context.attributes, size):
            intent = context.closure(subset)
            found.add(Concept(context.extent(intent), intent))
    return frozenset(found)


def next_closure(context, *, max_concepts=256, max_closures=100000, max_work=2000000):
    """Ganter lectic enumeration; bitsets stay within the explicitly finite context."""
    if type(max_concepts) is not int or not 1 <= max_concepts <= 10000:
        raise ValueError("Concept cap must be in [1,10000]")
    if type(max_closures) is not int or max_closures < 1:
        raise ValueError("Closure-call cap must be positive")
    if type(max_work) is not int or not 1 <= max_work <= 10000000:
        raise ValueError("Closure work cap must be in [1,10000000]")
    attributes = context.attributes
    ai, oi = {a: i for i, a in enumerate(attributes)}, {o: i for i, o in enumerate(context.objects)}
    object_rows, attribute_extents = [0] * len(oi), [0] * len(ai)
    for o, a in context.incidence:
        object_rows[oi[o]] |= 1 << ai[a]
        attribute_extents[ai[a]] |= 1 << oi[o]
    calls, work, cap_reason = 0, 0, None

    def close(mask):
        nonlocal calls, work, cap_reason
        if calls >= max_closures:
            cap_reason = "closure_cap"
            return None
        if work + len(ai) + len(oi) > max_work:
            cap_reason = "closure_work_cap"
            return None
        calls += 1
        work += len(ai) + len(oi)
        extent = (1 << len(oi)) - 1
        for i in range(len(ai)):
            if mask & (1 << i):
                extent &= attribute_extents[i]
        intent = (1 << len(ai)) - 1
        for i, row in enumerate(object_rows):
            if extent & (1 << i):
                intent &= row
        return intent, extent

    initial = close(0)
    if initial is None:
        return Concepts(context, (), False, cap_reason, calls)
    current, extent = initial
    output = []
    while True:
        output.append(
            Concept(
                frozenset(o for o, i in oi.items() if extent & (1 << i)),
                frozenset(a for a, i in ai.items() if current & (1 << i)),
            )
        )
        successor = None
        for i in reversed(range(len(ai))):
            if not current & (1 << i):
                prefix = (1 << i) - 1
                closed = close((current & prefix) | (1 << i))
                if closed is None:
                    return Concepts(context, tuple(output), False, cap_reason, calls)
                candidate, candidate_extent = closed
                if candidate & prefix == current & prefix:
                    successor = candidate, candidate_extent
                    break
        if successor is None:
            return Concepts(context, tuple(output), True, None, calls)
        if len(output) >= max_concepts:
            return Concepts(context, tuple(output), False, "concept_cap", calls)
        current, extent = successor
