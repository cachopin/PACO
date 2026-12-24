"""Evidence-linked structural proposals over an explicitly observed snapshot."""

from dataclasses import dataclass
from types import MappingProxyType

from paco.fca import Concepts, Context, next_closure
from paco.polynomials import Container, Position, Shape


@dataclass(frozen=True)
class ShapeCandidate:
    shape: Shape
    support_fact_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    status: str = "candidate"


@dataclass(frozen=True)
class DimensionCandidate:
    predicate_id: str
    label: str
    memberships: dict[str, tuple[tuple[str, str], ...]]
    relation_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    unknown_fact_ids: tuple[str, ...]
    source_concept_status: str
    status: str = "candidate"

    def __post_init__(self):
        object.__setattr__(self, "memberships", MappingProxyType(dict(self.memberships)))


@dataclass(frozen=True)
class Discovery:
    context: Context
    lattice: Concepts
    shapes: tuple[ShapeCandidate, ...]
    dimensions: tuple[DimensionCandidate, ...]
    observation_evidence: dict[tuple[str, str], tuple[str, ...]]
    complete: bool
    unresolved: tuple[str, ...]
    assumptions: tuple[str, ...] = (
        "FCA operates on this finite binary observed context, not on real-world absence.",
        "Shared-attribute candidates do not confirm business schemas or semantic relations.",
        "Dimension proposals use explicit one-hop asserted/verified links on exact subjects.",
        "No identity propagation, aggregation contract or automatic confirmation is inferred.",
    )

    def __post_init__(self):
        object.__setattr__(
            self, "observation_evidence", MappingProxyType(dict(self.observation_evidence))
        )

    def candidate_container(self):
        if not self.complete:
            raise ValueError(
                "Incomplete discovery cannot be treated as the full candidate container"
            )
        return Container(tuple(candidate.shape for candidate in self.shapes))


def discover(
    snapshot, *, max_concepts=256, max_closures=100000, max_work=2000000, max_shape_positions=4096
):
    if type(max_shape_positions) is not int or not 0 <= max_shape_positions <= 100000:
        raise ValueError("Candidate position cap must be in [0,100000]")
    objects = tuple(sorted(snapshot.facts))
    if len(objects) > 10000:
        raise ValueError("Discovery fact cap exceeded before context construction")
    observations, attributes, by_subject = {}, set(), {}
    unresolved = set(snapshot.unresolved)

    def add(fact, attribute, sources):
        attributes.add(attribute)
        if len(attributes) > 512:
            raise ValueError("Discovery attribute cap exceeded")
        observations.setdefault((fact, attribute), set()).update(sources)
        if len(observations) > 100000:
            raise ValueError("Discovery incidence cap exceeded")

    for fact_id, state in snapshot.facts.items():
        unresolved.update(f"{fact_id}:{issue}" for issue in state.unresolved)
        contract = snapshot.contracts[state.fact.contract_id]
        if state.fact.scope is not None:
            add(fact_id, "field:scope", contract.evidence_refs)
        for key, value in state.fact.grain_key.items():
            if value is not None:
                add(fact_id, f"grain:{key}", contract.evidence_refs)
        if len(state.active_claim_ids) != 1:
            continue
        claim = snapshot.claims[state.active_claim_ids[0]]
        sources = state.evidence_ids
        add(fact_id, "field:subject", sources)
        add(fact_id, f"predicate:{claim.predicate_ref}", sources)
        add(fact_id, f"modality:{claim.modality}", sources)
        if claim.value is not None:
            add(fact_id, "field:amount", sources)
        if claim.unit is not None:
            add(fact_id, f"unit:{claim.unit}", sources)
        if claim.valid_from is not None:
            add(fact_id, "field:validity", sources)
        by_subject.setdefault((claim.subject_ref.kind, claim.subject_ref.id), []).append(fact_id)
    dimension_data = {}
    for relation_id in snapshot.active_relation_ids:
        relation = snapshot.relations[relation_id]
        if relation.modality not in ("asserted", "verified"):
            unresolved.add(f"{relation_id}:nonasserted_relation_not_used")
            continue
        if relation.object_ref.kind not in ("entity", "concept"):
            unresolved.add(f"{relation_id}:unstable_dimension_target")
            continue
        facts = by_subject.get((relation.subject_ref.kind, relation.subject_ref.id), ())
        if not facts:
            continue
        entry = dimension_data.setdefault(
            relation.predicate_ref, {"members": {}, "relations": set(), "evidence": set()}
        )
        entry["relations"].add(relation_id)
        entry["evidence"].update(relation.evidence_refs)
        for fact_id in facts:
            entry["members"].setdefault(fact_id, set()).add(
                (relation.object_ref.kind, relation.object_ref.id)
            )
            add(fact_id, f"relation:{relation.predicate_ref}", relation.evidence_refs)
    context = Context(objects, tuple(sorted(attributes)), frozenset(observations))
    lattice = next_closure(
        context, max_concepts=max_concepts, max_closures=max_closures, max_work=max_work
    )
    if not lattice.complete:
        unresolved.add(f"fca:{lattice.reason}")
    shapes, positions, shapes_complete = [], 0, True
    for concept in lattice.concepts:
        if not concept.extent:
            continue  # An unsupported bottom pattern is not an observed business shape.
        if positions + len(concept.intent) > max_shape_positions:
            shapes_complete = False
            unresolved.add("shape_position_cap")
            break
        positions += len(concept.intent)
        attrs = tuple(sorted(concept.intent))
        evidence = {
            e
            for fact in concept.extent
            for attribute in attrs
            for e in observations[fact, attribute]
        }
        shapes.append(
            ShapeCandidate(
                Shape(
                    ("observed-pattern", attrs),
                    tuple(Position(a, (a,), "observed_presence") for a in attrs),
                ),
                tuple(sorted(concept.extent)),
                tuple(sorted(evidence)),
            )
        )
    dimensions = []
    for predicate, entry in sorted(dimension_data.items()):
        concept = snapshot.concepts[predicate]
        dimensions.append(
            DimensionCandidate(
                predicate,
                concept.label,
                {f: tuple(sorted(values)) for f, values in entry["members"].items()},
                tuple(sorted(entry["relations"])),
                tuple(sorted(entry["evidence"])),
                tuple(sorted(set(objects) - entry["members"].keys())),
                concept.status,
            )
        )
    return Discovery(
        context,
        lattice,
        tuple(shapes),
        tuple(dimensions),
        {key: tuple(sorted(sources)) for key, sources in observations.items()},
        lattice.complete and shapes_complete,
        tuple(sorted(unresolved)),
    )
