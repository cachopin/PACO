"""Bounded read-only presentations of existing kernels; no UI or alternate engine."""

from typing import Literal

from pydantic import Field

from paco.agent_models import ReadQuery


class InspectQuery(ReadQuery):
    view: Literal["graph", "discovery", "education"]
    root: str | None = Field(default=None, max_length=128)
    max_nodes: int = Field(default=40, ge=1, le=60)
    max_edges: int = Field(default=80, ge=1, le=120)


def tensor_json(tensor):
    return dict(
        shape=tensor.shape,
        axes=[dict(name=a.name, labels=a.labels) for a in tensor.axes],
        coordinates=[dict(coordinate=list(c), value=v) for c, v in tensor.entries.items()],
        nonzero=len(tensor.entries),
        backend=tensor.backend,
    )


def educational_operators():
    from paco.polynomials import Container, Position, Shape, compose_containers
    from paco.tensors import Axis, Tensor, contract_sparse

    facts = Axis("fact", ("budget-a", "budget-b", "budget-c"))
    sectors = Axis("sector", ("energy", "food"))
    vector = Tensor((facts,), {(0,): 100000, (1,): 200000, (2,): 80000})
    membership = Tensor((facts, sectors), {(0, 0): 1, (1, 1): 1, (2, 0): 1})
    result = contract_sparse(vector, membership, ("fact",))
    outer = Container((Shape("budget", (Position("organization", ("organization",)),)),))
    inner = Container(
        (Shape("organization", (Position("name", ("name",)), Position("country", ("country",)))),)
    )
    composition = compose_containers(outer, inner)
    return dict(
        label="Executed educational fixture, not the current ledger query",
        interpretation="A budget vector and Boolean sector membership yield exact sector totals.",
        expression="r[s] = SUM_f b[f] * M[f,s]",
        unit="EUR",
        vector=tensor_json(vector),
        membership=tensor_json(membership),
        result=tensor_json(result),
        polynomial=dict(
            total_shapes=composition.total_shapes,
            complete=composition.complete,
            shapes=[
                dict(key=s.key, positions=[p.key for p in s.positions]) for s in composition.shapes
            ],
        ),
    )


def inspect(db, request):
    from paco.agent_api import selected
    from paco.emergence import discover

    q = InspectQuery.model_validate(request)
    if q.namespace != db.namespace:
        raise ValueError("Inspection namespace differs from owner context")
    if q.view == "education":
        return educational_operators()
    snapshot, _ = selected(db, q)
    checkpoint = snapshot.event_ids[-1] if snapshot.event_ids else None
    if q.view == "graph":
        nodes, edges = {}, []
        omitted = 0
        for rid in snapshot.active_relation_ids:
            relation = snapshot.relations[rid]
            a, b = relation.subject_ref, relation.object_ref
            if q.root and q.root not in (a.id, b.id):
                continue
            keys = {(a.kind, a.id), (b.kind, b.id)}
            if len(edges) >= q.max_edges or len(nodes.keys() | keys) > q.max_nodes:
                omitted += 1
                continue
            for ref in (a, b):
                record = (snapshot.entities if ref.kind == "entity" else snapshot.concepts).get(
                    ref.id
                )
                nodes[(ref.kind, ref.id)] = dict(
                    id=ref.kind + ":" + ref.id,
                    record_id=ref.id,
                    label=getattr(record, "label", ref.id),
                    kind=ref.kind,
                )
            edges.append(
                dict(
                    id=rid,
                    source=a.kind + ":" + a.id,
                    target=b.kind + ":" + b.id,
                    predicate=relation.predicate_ref,
                    modality=relation.modality,
                    evidence=list(relation.evidence_refs),
                )
            )
        return dict(
            checkpoint=checkpoint,
            nodes=list(nodes.values()),
            edges=edges,
            omitted_edges=omitted,
            scope="Bounded explicit relation sample; root expansion is one hop, no inferred edges",
        )
    if len(snapshot.facts) > 1000:
        raise ValueError(
            "Interactive discovery is bounded to 1000 facts; select a smaller namespace/checkpoint"
        )
    discovery = discover(snapshot, max_concepts=32, max_closures=2000, max_work=200000)
    return dict(
        checkpoint=checkpoint,
        complete=discovery.complete,
        reason=discovery.lattice.reason,
        object_count=len(discovery.context.objects),
        objects=discovery.context.objects[:100],
        attributes=discovery.context.attributes[:100],
        incidence=sorted(discovery.context.incidence)[:500],
        preview_limits=dict(objects=100, attributes=100, incidence=500),
        concepts=[
            dict(extent=sorted(c.extent)[:100], intent=sorted(c.intent)[:100], support=c.support)
            for c in discovery.lattice.concepts
        ],
        inclusion_order=discovery.lattice.order(),
        shapes=[
            dict(
                key=s.shape.key,
                positions=[p.key for p in s.shape.positions][:100],
                support=s.support_fact_ids[:100],
                status=s.status,
            )
            for s in discovery.shapes[:16]
        ],
        dimensions=[
            dict(
                predicate=d.predicate_id,
                label=d.label,
                status=d.status,
                memberships=dict(list(d.memberships.items())[:100]),
                unknown_facts=d.unknown_fact_ids[:100],
            )
            for d in discovery.dimensions[:16]
        ],
        assumptions=discovery.assumptions,
    )
