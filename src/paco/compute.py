"""Deterministic semantic compiler integrating existing finite algebra kernels."""

import json
from itertools import product
from time import perf_counter

from paco.aggregation import Contribution, Membership, aggregate_sparse
from paco.compute_models import Bounds, ComputeQuery, ComputeResult, ComputeRow
from paco.compute_reference import reference_amounts, reference_memberships, reference_sum
from paco.governance import definition_states, resolve_semantics
from paco.identity import identity_reference, resolve_identities
from paco.intervals import Interval
from paco.paths import records_of, select_edges, steps_for
from paco.provenance import Expr, Provenance
from paco.tensors import Axis, Tensor, boolean_compose

UNKNOWN = "__unknown__"


class ComputeError(ValueError):
    """A query cannot safely execute under its explicit contracts and limits."""


def exact_endpoint(value):
    """All compiler endpoints are finite-decimal sums/hulls, never rounded floats."""
    if value is None:
        return None
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise ComputeError("Non-terminating rational endpoint is outside decimal query semantics")
    places = max(twos, fives)
    coefficient = value.numerator * 2 ** (places - twos) * 5 ** (places - fives)
    if not places:
        return str(coefficient)
    digits = str(abs(coefficient)).zfill(places + 1)
    return ("-" if coefficient < 0 else "") + digits[:-places] + "." + digits[-places:]


def bounds(value):
    return Bounds(lower=exact_endpoint(value.lower), upper=exact_endpoint(value.upper))


def governance_records(snapshot):
    return {
        "concept_version": snapshot.concept_versions,
        "semantic": snapshot.semantic_decisions,
        "retraction": snapshot.retractions,
        "definition": snapshot.definitions,
        "definition_decision": snapshot.definition_decisions,
    }


def resolve_measure(snapshot, reference, semantics):
    versions = snapshot.concept_versions
    if reference.id in versions:
        choices = [reference.id]
    else:
        roots = {
            c.id
            for c in snapshot.concepts.values()
            if c.status == "confirmed"
            and (c.id == reference.id if reference.id else reference.label in (c.label, *c.aliases))
        }
        choices = [
            max((v for v in versions.values() if v.concept_id == root), key=lambda v: v.version).id
            for root in sorted(roots)
            if any(v.concept_id == root for v in versions.values())
        ]
    choices = [
        c
        for c in choices
        if versions[c].category == "measure"
        and snapshot.concepts[versions[c].concept_id].status == "confirmed"
    ]
    classes = {semantics.class_of[c] for c in choices}
    if len(classes) != 1:
        return None, tuple(sorted(choices))
    return versions[min(choices)], ()


def hull(values):
    if not values or any(v.lower is None or v.upper is None for v in values):
        return Interval.unknown()
    return Interval(min(v.lower for v in values), max(v.upper for v in values))


def _limit(condition, message):
    if condition:
        raise ComputeError(message)


class Proofs:
    def __init__(self, snapshot, identity, arena, limits):
        self.snapshot, self.identity, self.arena, self.limits = snapshot, identity, arena, limits
        self.identity_cache = {}
        self.supports = {}
        for support in snapshot.supports.values():
            self.supports.setdefault(support.claim_id, []).append(support.evidence_id)
        self.revision_roots = {}
        for revision in snapshot.revisions.values():
            if snapshot.claims[revision.replacement_id].valid_at(snapshot.valid_at):
                self.revision_roots.setdefault(revision.replacement_id, []).append(revision)
        self.work = 0
        self.seconds = 0.0

    def evidence(self, identifiers):
        return self.arena.both(*(self.arena.token("evidence:" + i) for i in identifiers))

    def record(self, kind, record):
        return self.arena.both(
            self.arena.token(kind + ":" + record.id),
            self.evidence(getattr(record, "evidence_refs", ())),
        )

    def claim(self, claim):
        alternatives = [self.evidence(claim.evidence_refs)]
        alternatives.extend(self.evidence((e,)) for e in self.supports.get(claim.id, ()))
        return self.arena.both(
            self.arena.token("claim:" + claim.id),
            self.arena.either(*alternatives),
            *(self.record("revision", r) for r in self.revision_roots.get(claim.id, ())),
        )

    def identity_root(self, entity):
        root = self.identity.class_of[entity]
        if root not in self.identity_cache:
            members = self.identity.classes[root]
            _limit(
                len(members) > self.limits.max_identity_class, "Identity proof class cap exceeded"
            )
            current = {root: self.arena.true}
            edges = [
                a
                for a in self.identity.assertions.values()
                if a.relation == "same_as" and self.identity.class_of[a.left] == root
            ]
            # Bounded walk DAG, not enumeration of simple paths. n-1 steps suffice
            # for reachability in a finite n-node undirected component.
            for _ in range(len(members) - 1):
                updated = dict(current)
                for edge in edges:
                    self.work += 1
                    _limit(
                        self.work > self.limits.max_work, "Identity provenance work cap exceeded"
                    )
                    proof = self.record("identity", edge)
                    for a, b in ((edge.left, edge.right), (edge.right, edge.left)):
                        if a in current:
                            updated[b] = self.arena.either(
                                updated.get(b, self.arena.false), self.arena.both(current[a], proof)
                            )
                current = updated
            self.identity_cache[root] = current
        return self.identity_cache[root][entity]


def semantic_proof(snapshot, semantics, source, target, proofs):
    if source == target:
        return proofs.arena.true
    arena = proofs.arena
    members = semantics.classes[semantics.class_of[source]]
    _limit(len(members) > proofs.limits.max_identity_class, "Semantic proof class cap exceeded")
    active = [
        snapshot.semantic_decisions[i]
        for i in semantics.active_decision_ids
        if snapshot.semantic_decisions[i].relation == "equivalent_to"
        and snapshot.semantic_decisions[i].left in members
    ]
    current = {source: arena.true}
    for _ in range(len(members) - 1):
        updated = dict(current)
        for decision in active:
            proofs.work += 1
            _limit(proofs.work > proofs.limits.max_work, "Semantic proof work cap exceeded")
            root = proofs.record("semantic", decision)
            for a, b in ((decision.left, decision.right), (decision.right, decision.left)):
                if a in current:
                    updated[b] = arena.either(
                        updated.get(b, arena.false), arena.both(current[a], root)
                    )
        current = updated
    return current.get(target, arena.false)


def path_membership(
    snapshot, identity, seeds, seed_proofs, steps, proofs, query, physical, reference=False
):
    limits, arena = query.limits, proofs.arena
    _limit(len(steps) > limits.max_path_hops, "Path hop cap exceeded")
    edges, _ = select_edges(snapshot, steps)
    fa = Axis("fact", tuple(sorted(seeds)))
    entities = tuple(sorted(snapshot.entities))
    ea = Axis("entity", entities)
    ei = {e: i for i, e in enumerate(entities)}
    fi = {f: i for i, f in enumerate(fa.labels)}
    for members in identity.classes.values():
        types = {snapshot.entities[e].type_candidate for e in members}
        if len(types) > 1:
            raise ComputeError("Identity quotient has incompatible endpoint types")
    projection = identity.projection()
    classes = projection.axes[1]
    ci = {c: i for i, c in enumerate(classes.labels)}
    initial = Tensor((fa, ea), {(fi[f], ei[e]): 1 for f, es in seeds.items() for e in es})
    if reference:
        numeric = None
    else:
        numeric = boolean_compose(initial, projection, max_products=limits.max_products)
        physical.append(
            {
                "operator": "identity_projection",
                "backend": numeric.backend,
                "input_nnz": len(initial.entries),
                "output_nnz": len(numeric.entries),
            }
        )
    if query.provenance_mode == "summary":
        current = None
    if query.provenance_mode == "summary" and not reference:
        for index, (step, relations) in enumerate(zip(steps, edges, strict=True)):
            left_axis, right_axis = (
                Axis(f"hop{index}:from", classes.labels),
                Axis(f"hop{index}:to", classes.labels),
            )
            adjacency = {
                (ci[identity.class_of[a]], ci[identity.class_of[b]]): 1 for a, b, _ in relations
            }
            numeric = boolean_compose(
                Tensor((fa, left_axis), numeric.entries),
                Tensor((left_axis, right_axis), adjacency),
                max_products=limits.max_products,
            )
            _limit(len(numeric.entries) > limits.max_memberships, "Path expansion cap exceeded")
            physical.append(
                {
                    "operator": "boolean_relation_compose",
                    "hop": index + 1,
                    "predicate": step.predicate_ref,
                    "direction": step.direction,
                    "domain": step.domain,
                    "range": step.range,
                    "backend": numeric.backend,
                    "relation_nnz": len(adjacency),
                    "output_nnz": len(numeric.entries),
                }
            )
        members = {f: set() for f in seeds}
        for f, c in numeric.entries:
            members[fa.labels[f]].add(classes.labels[c])
        return members, {}
    proof_start = perf_counter()
    current = {}
    for (fact, entity), root in seed_proofs.items():
        key = fact, identity.class_of[entity]
        current[key] = arena.either(
            current.get(key, arena.false), arena.both(root, proofs.identity_root(entity))
        )
    proofs.seconds += perf_counter() - proof_start
    for index, (step, relations) in enumerate(zip(steps, edges, strict=True)):
        left_axis, right_axis = (
            Axis(f"hop{index}:from", classes.labels),
            Axis(f"hop{index}:to", classes.labels),
        )
        proof_start = perf_counter()
        adjacency, edge_roots = {}, {}
        for a, b, rid in relations:
            ca, cb = identity.class_of[a], identity.class_of[b]
            adjacency[ci[ca], ci[cb]] = 1
            proof = arena.both(
                proofs.record("relation", snapshot.relations[rid]),
                proofs.identity_root(a),
                proofs.identity_root(b),
            )
            edge_roots[ca, cb] = arena.either(edge_roots.get((ca, cb), arena.false), proof)
        proofs.seconds += perf_counter() - proof_start
        if not reference:
            # Domain renaming is explicit; coordinates stay in the identity quotient.
            numeric = Tensor((fa, left_axis), numeric.entries)
            operator = Tensor((left_axis, right_axis), adjacency)
            numeric = boolean_compose(numeric, operator, max_products=limits.max_products)
            _limit(len(numeric.entries) > limits.max_memberships, "Path expansion cap exceeded")
            physical.append(
                {
                    "operator": "boolean_relation_compose",
                    "hop": index + 1,
                    "predicate": step.predicate_ref,
                    "direction": step.direction,
                    "domain": step.domain,
                    "range": step.range,
                    "backend": numeric.backend,
                    "relation_nnz": len(adjacency),
                    "output_nnz": len(numeric.entries),
                }
            )
        proof_start = perf_counter()
        by_source = {}
        for (a, b), root in edge_roots.items():
            by_source.setdefault(a, []).append((b, root))
        updated = {}
        for (fact, source), root in current.items():
            for target, edge_root in by_source.get(source, ()):
                proofs.work += 1
                _limit(proofs.work > limits.max_work, "Path provenance work cap exceeded")
                key = fact, target
                updated[key] = arena.either(
                    updated.get(key, arena.false), arena.both(root, edge_root)
                )
                _limit(
                    len(updated) > limits.max_memberships, "Path provenance expansion cap exceeded"
                )
        current = updated
        proofs.seconds += perf_counter() - proof_start
    if reference:
        members = reference_memberships(
            seeds,
            [[(a, b) for a, b, _ in e] for e in edges],
            identity.class_of,
            max_work=limits.max_work,
            max_memberships=limits.max_memberships,
        )
    else:
        members = {f: set() for f in seeds}
        for f, c in numeric.entries:
            members[fa.labels[f]].add(classes.labels[c])
        _limit(
            set(current) != {(f, b) for f, bs in members.items() for b in bs},
            "Sparse membership/provenance domain mismatch",
        )
    return members, current


def execute(snapshot, query, *, reference=False, snapshot_seconds=0.0, operator_cache=None):
    query = ComputeQuery.model_validate(query)
    start = perf_counter()
    if query.namespace != snapshot.namespace:
        raise ComputeError("Query namespace differs from selected ledger namespace")
    limits = query.limits
    _limit(len(snapshot.facts) > limits.max_facts, "Fact cap exceeded")
    _limit(len(snapshot.entities) > limits.max_entities, "Entity cap exceeded")
    _limit(len(snapshot.relations) > limits.max_relations, "Relation cap exceeded")
    from paco.operators import key_for, remember, reuse

    operator_key = key_for(snapshot, query)
    if (
        not reference
        and query.provenance_mode == "summary"
        and operator_cache is not None
        and operator_key in operator_cache
    ):
        operator_cache.move_to_end(operator_key)
        return reuse(
            operator_cache[operator_key],
            query,
            snapshot.event_ids[-1] if snapshot.event_ids else None,
            snapshot_seconds,
        )
    records = governance_records(snapshot)
    semantics = resolve_semantics(records)
    definitions = definition_states(records)
    identity = (identity_reference if reference else resolve_identities)(records_of(snapshot))
    measure, alternatives = resolve_measure(snapshot, query.measure, semantics)
    checkpoint = snapshot.event_ids[-1] if snapshot.event_ids else None
    if measure is None:
        return ComputeResult(
            status="unresolved",
            query=query,
            checkpoint=checkpoint,
            alternatives=alternatives,
            issues=("ambiguous_or_unknown_measure",),
        )
    contract = snapshot.contracts.get(query.contract_id)
    if contract is None or contract.status != "confirmed":
        raise ComputeError("An explicit confirmed measure contract is required")
    compatible = {
        v.concept_id
        for v in snapshot.concept_versions.values()
        if semantics.class_of[v.id] == semantics.class_of[measure.id]
    }
    if (
        contract.measure_id not in compatible
        or contract.unit != measure.unit
        or contract.grain != measure.grain
        or contract.aggregation != measure.aggregation
        or measure.value_kind != "scalar"
        or query.grain != contract.grain
    ):
        raise ComputeError("Incompatible measure contract, unit, value kind or aggregation grain")
    if query.operation == "SUM" and contract.aggregation != "SUM":
        raise ComputeError("SUM is not permitted by this contract")
    if contract.aggregation not in ("SUM", "COUNT"):
        raise ComputeError("Contract does not permit analytical aggregation")
    if contract.unit is None:
        raise ComputeError("Unknown measure unit is not a summable zero")
    if query.dimensions and UNKNOWN in snapshot.entities:
        raise ComputeError("Entity ID __unknown__ is reserved by analytical coordinates")
    selected_definitions = []
    for identifier in query.dimensions:
        definition = snapshot.definitions.get(identifier)
        if definition is None or definitions.states[identifier] != "accepted":
            raise ComputeError("Unknown or unapproved dimension version: " + identifier)
        if definition.definition_kind != "dimension":
            raise ComputeError("Only approved dimension definitions can group facts")
        if snapshot.concept_versions[definition.concept_version_id].value_kind != "entity":
            raise ComputeError("Typed entity paths require entity-valued dimension semantics")
        selected_definitions.append(definition)
    for item in query.filters:
        if item.field == "grain" and item.key not in query.grain:
            raise ComputeError("Filter uses an unknown grain coordinate")
        if item.field == "dimension" and item.key not in query.dimensions:
            raise ComputeError("Dimension filters must name a selected approved version")
        if item.field == "subject" and any(v not in snapshot.entities for v in item.values):
            raise ComputeError("Subject filter has an unknown entity ID")
        if item.field == "dimension" and any(
            v != UNKNOWN and v not in snapshot.entities for v in item.values
        ):
            raise ComputeError("Dimension filter requires known entity IDs or __unknown__")
    logical = (
        {
            "stage": "semantic_resolution",
            "measure_version": measure.id,
            "equivalence_class": semantics.class_of[measure.id],
        },
        {
            "stage": "temporal_snapshot",
            "checkpoint": checkpoint,
            "valid_at": query.valid_at.isoformat(),
        },
        {"stage": "contract_validation", "contract": contract.id, "grain": list(query.grain)},
        {
            "stage": "identity_quotient",
            "entity_count": len(identity.class_of),
            "classes": len(identity.classes),
        },
        {"stage": "typed_relation_paths", "definitions": list(query.dimensions)},
        {"stage": "boolean_membership_then_numeric_contraction", "operation": query.operation},
        {"stage": "scenario_intervals_and_shared_provenance"},
    )
    planning_seconds = perf_counter() - start
    proof_start = perf_counter()
    from paco.deferred import DeferredProvenance

    summary = query.provenance_mode == "summary"
    arena = (DeferredProvenance if summary else Provenance)(
        limits.max_provenance_nodes, limits.max_provenance_edges
    )
    proofs = Proofs(snapshot, identity, arena, limits)
    common = proofs.record("contract", contract)
    common = arena.both(common, proofs.record("concept_version", measure))
    semantic_ids = [
        i
        for i in semantics.active_decision_ids
        if semantics.class_of[snapshot.semantic_decisions[i].left] == semantics.class_of[measure.id]
    ]
    if not summary and measure.concept_id != contract.measure_id:
        targets = [
            v.id
            for v in snapshot.concept_versions.values()
            if v.concept_id == contract.measure_id
            and semantics.class_of[v.id] == semantics.class_of[measure.id]
        ]
        common = arena.both(
            common,
            arena.either(
                *(
                    semantic_proof(snapshot, semantics, measure.id, target, proofs)
                    for target in targets
                )
            ),
        )
    if not summary and query.measure.label is not None:
        for concept in snapshot.concepts.values():
            if concept.status == "confirmed" and query.measure.label in (
                concept.label,
                *concept.aliases,
            ):
                choices = [
                    v
                    for v in snapshot.concept_versions.values()
                    if v.concept_id == concept.id and v.category == "measure"
                ]
                if choices:
                    latest = max(choices, key=lambda v: v.version)
                    common = arena.both(
                        common, semantic_proof(snapshot, semantics, measure.id, latest.id, proofs)
                    )
    proof_initial_seconds = perf_counter() - proof_start
    # Semantic graph is reported as decision context, not a fictional AND proof.
    traces, amounts, roots, seeds, seed_proofs, issues = {}, {}, {}, {}, {}, set()
    claims_by_fact = {}
    for claim in snapshot.claims.values():
        claims_by_fact.setdefault(claim.fact_id, []).append(claim)
    for fact_id, state in sorted(snapshot.facts.items()):
        fact = state.fact
        if fact.contract_id != contract.id:
            other = snapshot.contracts[fact.contract_id]
            if other.measure_id in compatible:
                raise ComputeError(
                    "Selected semantic measure spans different contracts; query each explicitly"
                )
            continue
        trace = {
            "state": "excluded",
            "reasons": [],
            "claim_ids": [],
            "subject_ids": [],
            "contract_id": contract.id,
            "revision_ids": list(state.revision_ids),
            "memberships": {},
        }
        traces[fact_id] = trace
        if fact.scope != measure.scope or any(v is None for v in fact.grain_key.values()):
            raise ComputeError("Unknown/incompatible fact scope or grain: " + fact_id)
        if any(
            (f.field == "scope" and fact.scope not in f.values)
            or (f.field == "grain" and fact.grain_key[f.key] not in f.values)
            for f in query.filters
        ):
            trace["reasons"].append("explicit_filter")
            continue
        active = [snapshot.claims[c] for c in state.active_claim_ids]
        selected = [c for c in active if c.modality in query.modalities]
        trace["filtered_claim_ids"] = [c.id for c in active if c not in selected]
        if not selected:
            if active:
                trace["reasons"].append("excluded_modality")
                continue
            known_claims = claims_by_fact.get(fact_id, ())
            if known_claims and all(c.valid_from is not None for c in known_claims):
                trace["reasons"].append("outside_valid_time")
                continue
            issues.add("unknown_amount_or_validity:" + fact_id)
        if len(selected) > 1:
            issues.add("conflicting_claim_alternatives:" + fact_id)
            if query.conflict_policy == "reject":
                raise ComputeError("Contradictory claims require alternatives policy")
        if (
            selected
            and any(c.modality == "hypothetical" for c in selected)
            and any(c.modality != "hypothetical" for c in selected)
        ):
            raise ComputeError(
                "Mixed asserted/hypothetical alternatives require an explicit scenario model"
            )
        subjects = {c.subject_ref.id for c in selected if c.subject_ref.kind == "entity"}
        if any(
            a.relation == "alias"
            and (a.left in subjects or a.right in subjects)
            and identity.class_of[a.left] != identity.class_of[a.right]
            for a in identity.assertions.values()
        ):
            issues.add("unresolved_identity:" + fact_id)
        trace["identity_class_ids"] = sorted({identity.class_of[e] for e in subjects})
        if any(c.subject_ref.kind != "entity" for c in selected):
            raise ComputeError("Analytical subjects must be explicit entity references")
        if len({identity.class_of[e] for e in subjects}) > 1:
            raise ComputeError("Conflicting claim subjects have unresolved identity")
        if any(
            f.field == "subject"
            and not any(
                identity.class_of[e] in {identity.class_of[v] for v in f.values} for e in subjects
            )
            for f in query.filters
        ):
            trace["reasons"].append("subject_filter")
            continue
        values = []
        for claim in selected:
            if claim.unit != contract.unit:
                raise ComputeError("Claim unit is unknown or incompatible; no conversion policy")
            if claim.object_ref is not None or claim.text_value is not None:
                raise ComputeError("Measure claim has incompatible nonnumeric value kind")
            if query.operation == "COUNT":
                value = Interval.point(1)
            else:
                if claim.value is not None:
                    numeric = claim.value.as_tuple()
                    _limit(
                        len(numeric.digits) > limits.max_numeric_digits
                        or abs(numeric.exponent) > limits.max_numeric_exponent,
                        "Numeric digit/exponent cap exceeded before rational conversion",
                    )
                value = (
                    Interval.point(claim.value) if claim.value is not None else Interval.unknown()
                )
                if claim.value is None:
                    issues.add("unknown_amount:" + fact_id)
            if claim.modality == "hypothetical":
                value = hull([value, Interval.point(0)])
            values.append(value)
        amount = (
            hull(values)
            if selected
            else (Interval(0, 1) if query.operation == "COUNT" else Interval.unknown())
        )
        proof_start = perf_counter()
        root = arena.both(
            common,
            arena.token("fact:" + fact_id),
            arena.either(*(proofs.claim(c) for c in selected))
            if selected and not summary
            else arena.true,
        )
        amounts[fact_id], roots[fact_id], seeds[fact_id] = amount, root, subjects
        for subject in () if summary else subjects:
            seed_proofs[fact_id, subject] = arena.either(
                *(proofs.claim(c) for c in selected if c.subject_ref.id == subject)
            )
        proofs.seconds += perf_counter() - proof_start
        trace.update(
            state="included",
            claim_ids=[c.id for c in selected],
            subject_ids=sorted(subjects),
            bounds=bounds(amount).model_dump() if not summary else None,
            provenance_root=root.index,
            evidence_ids=sorted(
                {e for c in selected for e in c.evidence_refs}
                | {e for c in selected for e in proofs.supports.get(c.id, ())}
            ),
        )
    selection_seconds = perf_counter() - start - planning_seconds
    physical, dimension_members, dimension_roots = [], {}, {}
    path_start = perf_counter()
    for definition in selected_definitions:
        steps = steps_for(definition, snapshot)
        if measure.grain != snapshot.concept_versions[definition.concept_version_id].grain:
            raise ComputeError("Dimension grain is incompatible with measure grain")
        dimension_members[definition.id], path_roots = path_membership(
            snapshot, identity, seeds, seed_proofs, steps, proofs, query, physical, reference
        )
        decisions = [
            d
            for d in snapshot.definition_decisions.values()
            if d.definition_id == definition.id and d.state == "accepted"
        ]
        approval = arena.both(
            proofs.record("definition", definition),
            proofs.record(
                "concept_version", snapshot.concept_versions[definition.concept_version_id]
            ),
            *(proofs.record("definition_decision", d) for d in decisions),
        )
        dimension_roots[definition.id] = {k: arena.both(v, approval) for k, v in path_roots.items()}
    path_seconds = perf_counter() - path_start
    proof_start = perf_counter()
    all_members, membership_roots, coordinates = {}, {}, {}
    for fact in list(amounts):
        per_dimension = []
        for definition in selected_definitions:
            members = dimension_members[definition.id].get(fact, set())
            traces[fact]["memberships"][definition.id] = sorted(members) or [UNKNOWN]
            if not members:
                issues.add("unknown_membership:" + fact + ":" + definition.id)
            per_dimension.append(sorted(members) or [UNKNOWN])
        if any(
            f.field == "dimension" and not set(traces[fact]["memberships"][f.key]) & set(f.values)
            for f in query.filters
        ):
            traces[fact].update(state="excluded", reasons=["dimension_filter"])
            del amounts[fact]
            continue
        cardinality = 1
        for members in per_dimension:
            cardinality *= len(members)
        _limit(cardinality > limits.max_memberships, "Cross-dimension expansion cap exceeded")
        all_members[fact] = set()
        for members in product(*per_dimension):
            bucket = json.dumps(members, separators=(",", ":"))
            coordinates[bucket] = dict(zip(query.dimensions, members, strict=True))
            all_members[fact].add(bucket)
            path_roots = [
                dimension_roots[d].get((fact, b), arena.true)
                for d, b in zip(query.dimensions, members, strict=True)
            ]
            membership_roots[fact, bucket] = arena.both(roots[fact], *path_roots)
            _limit(
                len(membership_roots) > limits.max_memberships, "Combined membership cap exceeded"
            )
    proofs.seconds += perf_counter() - proof_start
    # No entity or path quotient can establish economic independence.
    collision_groups = {}
    for fact in amounts:
        source = snapshot.facts[fact].fact
        collision_groups.setdefault(
            (source.scope, tuple(sorted(source.grain_key.items()))), []
        ).append(fact)
    if any(len(group) > 1 for group in collision_groups.values()):
        issues.add("potential_economic_overlap:same_scope_and_grain")
    for overlap in snapshot.economic_overlaps.values():
        if len(set(overlap.fact_ids) & amounts.keys()) > 1:
            if overlap.relation == "known_overlap":
                raise ComputeError(
                    "Known economic overlap is not resolved by this engine: " + overlap.id
                )
            issues.add("potential_economic_overlap:" + overlap.id)
    if len(amounts) > 1 and query.economic_assumption is None:
        raise ComputeError(
            "Multiple economic facts require explicit distinct_facts assumption; IDs are not proof"
        )
    captured_numeric = {}
    numeric_start = perf_counter()
    unit = contract.unit if query.operation == "SUM" else "count"
    if not amounts:
        row_values, total = {}, Interval.point(0)
        backends = ("empty-finite-sum",)
    elif reference:
        row_values, total = reference_sum(reference_amounts(snapshot, query, amounts), all_members)
        backends = ("python-set-fraction-reference",)
    else:
        aggregation = aggregate_sparse(
            arena,
            [Contribution(f, unit, a, roots[f]) for f, a in amounts.items()],
            [Membership(f, b, membership_roots[f, b]) for f, bs in all_members.items() for b in bs],
            max_products=limits.max_products,
            capture=captured_numeric if summary else None,
        )
        row_values, total, backends = aggregation.rows, aggregation.total, aggregation.backends
    numeric_seconds = perf_counter() - numeric_start
    physical.append(
        {
            "operator": "interval_endpoint_contraction",
            "backends": list(backends),
            "fact_nnz": len(amounts),
            "membership_nnz": len(membership_roots),
        }
    )
    provenance_start = perf_counter()
    facts_by_bucket = {}
    for f, bs in all_members.items():
        for b in bs:
            facts_by_bucket.setdefault(b, []).append(f)
    rows = tuple(
        ComputeRow(
            coordinates=coordinates[b],
            bounds=bounds(value),
            fact_ids=tuple(sorted(facts_by_bucket[b])) if not summary else (),
            provenance_root=arena.either(
                *(membership_roots[f, b] for f in facts_by_bucket[b])
            ).index,
        )
        for b, value in sorted(row_values.items())
    )
    if summary:
        rows = tuple(r.model_copy(update={"provenance_root": None}) for r in rows)
    root = arena.either(*(roots[f] for f in amounts))
    # OR flattening may omit an OR root itself; export the union of each
    # independently addressable result root, not just one combined expression.
    exported = {}
    result_roots = (
        []
        if summary
        else [
            root,
            *(Expr(arena, r.provenance_root) for r in rows),
            *(Expr(arena, t["provenance_root"]) for t in traces.values() if "provenance_root" in t),
        ]
    )
    for result_root in result_roots:
        for node in arena.trace(result_root):
            args = node["arguments"]
            exported[node["id"]] = {
                **node,
                "arguments": list(args) if isinstance(args, tuple) else args,
            }
    dag = tuple(exported[i] for i in sorted(exported))
    provenance_seconds = perf_counter() - provenance_start
    assumptions = [
        "Bounds enclose modeled claims/scenarios; not statistical confidence "
        "or real-world completeness.",
        "Evidence availability and reported verified modality are not proof of truth.",
        "Unknown membership means no supported path in the selected finite knowledge snapshot.",
    ]
    if query.economic_assumption:
        assumptions.append(
            "Explicit caller assumption: selected fact IDs represent distinct economic events."
        )
    non_additive = any(len(bs) > 1 for bs in all_members.values())
    if non_additive:
        issues.add("overlapping_group_memberships:rows_are_non_additive")
    result = ComputeResult(
        status="ok",
        query=query,
        checkpoint=checkpoint,
        unit=unit,
        measure_version_id=measure.id,
        rows=rows,
        total=bounds(total),
        issues=tuple(sorted(issues)),
        assumptions=tuple(assumptions),
        non_additive=non_additive,
        logical_plan=logical,
        physical_plan=tuple(physical),
        facts={} if summary else traces,
        provenance=dag,
        timings={
            "snapshot_seconds": snapshot_seconds,
            "semantic_planning_seconds": planning_seconds,
            "selection_seconds": selection_seconds,
            "sparse_path_seconds": path_seconds,
            "sparse_numeric_seconds": numeric_seconds,
            "provenance_finalization_seconds": provenance_seconds,
            "provenance_construction_seconds": proof_initial_seconds
            + proofs.seconds
            + provenance_seconds,
            "total_seconds": perf_counter() - start + snapshot_seconds,
        },
        context={
            "semantic_decision_ids": semantic_ids,
            "identity_decision_ids": sorted(identity.assertions),
            "approved_dimension_versions": list(query.dimensions),
            "provenance_mode": query.provenance_mode,
            "proofs_complete": not summary,
            "trace_reconstruction": "exact checkpoint; full-mode limits apply"
            if summary
            else "available",
            "selected_fact_count": len(amounts),
            "total_provenance_root": None if summary else root.index,
            "provenance_nodes": arena.node_count,
            "path_work": proofs.work,
            "provenance_note": "Path timing includes proof DAG construction; "
            "selection includes value support DAGs.",
        },
    )

    if summary and not reference and operator_cache is not None:
        remember(operator_cache, operator_key, captured_numeric, result, coordinates)
    return result


def evaluate_provenance(result, root, assignment=None):
    """Evaluate a serialized DAG without expanding expressions or invoking a model."""
    result = ComputeResult.model_validate(result)
    if result.query.provenance_mode == "summary":
        raise ValueError("Summary proofs are deferred; reconstruct trace through the ledger")
    assignment = {} if assignment is None else assignment
    if any(type(v) is not bool for v in assignment.values()):
        raise ValueError("Evidence availability assignments must be Boolean")
    values = {}
    for node in result.provenance:
        kind, args = node["operation"], node["arguments"]
        if kind == "token":
            value = assignment.get(args, True)
        elif kind in ("true", "false"):
            value = kind == "true"
        else:
            value = (any if kind == "or" else all)(values[c] for c in args)
        values[node["id"]] = value
    if root not in values:
        raise ValueError("Unknown provenance root")
    return values[root]


def trace_result(result, fact_id=None):
    result = ComputeResult.model_validate(result)
    if result.query.provenance_mode == "summary":
        raise ValueError("Summary trace is deferred; use Paco.trace with the original ledger")
    if fact_id is not None and fact_id not in result.facts:
        raise ValueError("Unknown fact in computation trace")
    return {
        "checkpoint": result.checkpoint,
        "namespace": result.query.namespace,
        "query": result.query.model_dump(mode="json"),
        "context": result.context,
        "assumptions": list(result.assumptions),
        "issues": list(result.issues),
        "facts": {fact_id: result.facts[fact_id]} if fact_id else result.facts,
        "provenance": list(result.provenance),
        "logical_plan": list(result.logical_plan),
        "physical_plan": list(result.physical_plan),
    }
