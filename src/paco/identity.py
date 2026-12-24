"""Reversible quotient sets of entity IDs; never quotients of economic facts."""

from dataclasses import dataclass
from types import MappingProxyType

from paco.models import Identifier, IdentityAssertion
from paco.tensors import Axis, Tensor, boolean_compose


class IdentityConflict(ValueError):
    """An explicit decision contradicts a hard constraint."""


@dataclass(frozen=True)
class IdentityState:
    classes: dict[str, tuple[str, ...]]
    class_of: dict[str, str]
    assertions: dict[str, IdentityAssertion]
    identifiers: dict[str, Identifier]
    retracted: tuple[tuple[str, str], ...]
    assumptions: tuple[str, ...] = (
        "Confirmed same_as is global over entity IDs at the selected knowledge-time prefix.",
        "Verified identifier namespaces are explicitly declared single-valued identity schemes.",
        "Entity equivalence does not imply equality of claims, evidence or economic facts.",
    )

    def __post_init__(self):
        for field in ("classes", "class_of", "assertions", "identifiers"):
            object.__setattr__(self, field, MappingProxyType(dict(getattr(self, field))))
        cannot = frozenset(
            frozenset((self.class_of[a.left], self.class_of[a.right]))
            for a in self.assertions.values()
            if a.relation == "cannot_link"
        )
        verified = {}
        for identifier in self.identifiers.values():
            if identifier.verified:
                verified.setdefault(self.class_of[identifier.entity_id], {})[
                    identifier.namespace
                ] = identifier.value
        object.__setattr__(self, "_cannot_classes", cannot)
        object.__setattr__(
            self,
            "_verified_by_class",
            MappingProxyType({key: MappingProxyType(value) for key, value in verified.items()}),
        )

    def conflict(self, left, right):
        if left not in self.class_of or right not in self.class_of:
            raise ValueError("Unknown entity ID")
        a, b = self.class_of[left], self.class_of[right]
        if frozenset((a, b)) in self._cannot_classes:
            return "cannot_link"
        av, bv = self._verified_by_class.get(a, {}), self._verified_by_class.get(b, {})
        return (
            "verified_identifier_conflict"
            if any(av[k] != bv[k] for k in av.keys() & bv.keys())
            else None
        )

    def projection(self):
        entities, classes = tuple(sorted(self.class_of)), tuple(sorted(self.classes))
        ci = {key: i for i, key in enumerate(classes)}
        return Tensor(
            (Axis("entity", entities), Axis("identity_class", classes)),
            {(i, ci[self.class_of[entity]]): 1 for i, entity in enumerate(entities)},
        )

    def project_membership(self, membership):
        return boolean_compose(membership, self.projection())

    def trace(self, entity_id):
        representative = self.class_of[entity_id]
        decisions = tuple(
            sorted(
                a.id
                for a in self.assertions.values()
                if a.relation == "same_as" and self.class_of[a.left] == representative
            )
        )
        sources = {e for key in decisions for e in self.assertions[key].evidence_refs}
        return {
            "representative": representative,
            "members": self.classes[representative],
            "decision_ids": decisions,
            "evidence_ids": tuple(sorted(sources)),
        }


def _active(records):
    removed = {(r.target_kind, r.target_id) for r in records["retraction"].values()}
    assertions = {k: v for k, v in records["identity"].items() if ("identity", k) not in removed}
    identifiers = {
        k: v for k, v in records["identifier"].items() if ("identifier", k) not in removed
    }
    entities = tuple(sorted(records["entity"]))
    for assertion in assertions.values():
        if assertion.left not in records["entity"] or assertion.right not in records["entity"]:
            raise ValueError("Identity references an unknown entity")
    for identifier in identifiers.values():
        if identifier.entity_id not in records["entity"]:
            raise ValueError("Identifier references an unknown entity")
    return entities, assertions, identifiers, tuple(sorted(removed))


def _state(entities, assertions, identifiers, removed, groups):
    classes = {min(group): tuple(sorted(group)) for group in groups}
    class_of = {entity: key for key, group in classes.items() for entity in group}
    for assertion in assertions.values():
        if (
            assertion.relation == "cannot_link"
            and class_of[assertion.left] == class_of[assertion.right]
        ):
            raise IdentityConflict(f"cannot_link violated: {assertion.id}")
    values = {}
    for identifier in identifiers.values():
        if identifier.verified:
            key = class_of[identifier.entity_id], identifier.namespace
            values.setdefault(key, set()).add(identifier.value)
    if any(len(v) > 1 for v in values.values()):
        raise IdentityConflict("Conflicting verified identifiers in an identity class")
    return IdentityState(classes, class_of, assertions, identifiers, removed)


def identity_reference(records):
    """Independent graph connected components; aliases/candidates never add edges."""
    entities, assertions, identifiers, removed = _active(records)
    edges = {entity: set() for entity in entities}
    for assertion in assertions.values():
        if assertion.relation == "same_as":
            edges[assertion.left].add(assertion.right)
            edges[assertion.right].add(assertion.left)
    unseen, groups = set(entities), []
    while unseen:
        pending, group = [min(unseen)], set()
        while pending:
            current = pending.pop()
            if current not in group:
                group.add(current)
                pending.extend(edges[current] - group)
        unseen -= group
        groups.append(group)
    return _state(entities, assertions, identifiers, removed, groups)


def resolve_identities(records):
    """Full deterministic union-find rebuild after each identity intervention."""
    entities, assertions, identifiers, removed = _active(records)
    parent = {entity: entity for entity in entities}

    def find(entity):
        while parent[entity] != entity:
            parent[entity] = parent[parent[entity]]
            entity = parent[entity]
        return entity

    for assertion in assertions.values():
        if assertion.relation == "same_as":
            a, b = find(assertion.left), find(assertion.right)
            parent[max(a, b)] = min(a, b)
    groups = {}
    for entity in entities:
        groups.setdefault(find(entity), set()).add(entity)
    return _state(entities, assertions, identifiers, removed, groups.values())


def records_from_events(events):
    records = {kind: {} for kind in ("entity", "identity", "identifier", "retraction")}
    for event in events:
        if event.payload.kind in records:
            records[event.payload.kind][event.payload.id] = event.payload
    return records
