"""Typed finite relation-path selection reused by proposal validation and compute."""

from paco.compute_reference import reference_memberships
from paco.identity import resolve_identities
from paco.models import RelationStep


def records_of(snapshot):
    return {
        "entity": snapshot.entities,
        "identity": snapshot.identity_assertions,
        "identifier": snapshot.identifiers,
        "retraction": snapshot.retractions,
    }


def steps_for(definition, snapshot):
    if definition.relation_path:
        return definition.relation_path
    # Legacy one-hop definitions have no declared endpoint types: compute refuses
    # to guess an analytical path. They remain valid historical approvals.
    raise ValueError("Approved dimension needs an explicit typed relation_path for compute")


def select_edges(snapshot, steps):
    edge_sets, source_ids = [], set()
    for step in steps:
        concept = snapshot.concepts.get(step.predicate_ref)
        if concept is None or concept.status != "confirmed":
            raise ValueError("Path predicate requires a confirmed stable concept ID")
        edges = []
        for identifier in snapshot.active_relation_ids:
            relation = snapshot.relations[identifier]
            if relation.predicate_ref != step.predicate_ref:
                continue
            if relation.modality not in ("asserted", "verified"):
                continue
            if relation.subject_ref.kind != "entity" or relation.object_ref.kind != "entity":
                raise ValueError("Only entity-to-entity analytical relation paths are supported")
            left, right = relation.subject_ref.id, relation.object_ref.id
            if step.direction == "reverse":
                left, right = right, left
            if (
                snapshot.entities[left].type_candidate != step.domain
                or snapshot.entities[right].type_candidate != step.range
            ):
                raise ValueError("Relation endpoint domain/range is unknown or incompatible")
            edges.append((left, right, identifier))
            source_ids.update(relation.evidence_refs)
        edge_sets.append(tuple(edges))
    return tuple(edge_sets), source_ids


def observed_path(snapshot, steps):
    if (
        len(snapshot.facts) > 10000
        or len(snapshot.entities) > 100000
        or len(snapshot.relations) > 100000
    ):
        raise ValueError("Historical path proposal discovery cap exceeded")
    steps = tuple(RelationStep.model_validate(s) for s in steps)
    identity = resolve_identities(records_of(snapshot))
    edges, sources = select_edges(snapshot, steps)
    seeds = {}
    for fact_id, state in snapshot.facts.items():
        seeds[fact_id] = {
            snapshot.claims[c].subject_ref.id
            for c in state.active_claim_ids
            if snapshot.claims[c].subject_ref.kind == "entity"
        }
    for assertion in identity.assertions.values():
        if assertion.relation == "same_as":
            sources.update(assertion.evidence_refs)
    return reference_memberships(
        seeds, [[(a, b) for a, b, _ in e] for e in edges], identity.class_of
    ), sources
