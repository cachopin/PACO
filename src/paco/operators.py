"""Bounded compiled numeric plans, deliberately excluding computed amounts/results."""

from copy import deepcopy
from time import perf_counter

from paco.aggregation import run_numeric_operator
from paco.compute_models import ComputeResult, ComputeRow


def key_for(snapshot, query):
    return (
        snapshot.namespace,
        snapshot.event_ids[-1] if snapshot.event_ids else None,
        snapshot.valid_at.isoformat(),
        query.model_dump_json(),
    )


def reuse(plan, query, checkpoint, snapshot_seconds):
    from paco.compute import bounds

    start = perf_counter()
    rows, total, backends = run_numeric_operator(plan["numeric"])
    numeric_time = perf_counter() - start
    physical = list(deepcopy(plan["physical"]))
    for operator in physical:
        operator["execution"] = (
            "executed"
            if operator["operator"] == "interval_endpoint_contraction"
            else "reused_preparation"
        )
    physical[-1]["backends"] = list(backends)
    physical.append({"operator": "reused_compiled_numeric_inputs", "results_cached": False})
    return ComputeResult(
        status="ok",
        query=query,
        checkpoint=checkpoint,
        unit=plan["unit"],
        measure_version_id=plan["measure"],
        rows=tuple(
            ComputeRow(
                coordinates=plan["coordinates"][b],
                bounds=bounds(value),
                fact_ids=(),
                provenance_root=None,
            )
            for b, value in sorted(rows.items())
        ),
        total=bounds(total),
        issues=plan["issues"],
        assumptions=plan["assumptions"],
        non_additive=plan["non_additive"],
        logical_plan=deepcopy(plan["logical"]),
        physical_plan=physical,
        context=deepcopy(plan["context"]),
        timings={
            "snapshot_seconds": snapshot_seconds,
            "semantic_planning_seconds": 0.0,
            "selection_seconds": 0.0,
            "sparse_path_seconds": 0.0,
            "sparse_numeric_seconds": numeric_time,
            "provenance_construction_seconds": 0.0,
            "total_seconds": perf_counter() - start + snapshot_seconds,
        },
    )


def remember(cache, key, numeric, result, coordinates):
    if not numeric:
        return
    weight = sum(len(v.entries) for v in numeric["vectors"]) + len(numeric["incidence"].entries)
    if weight > 600000:
        return
    metadata = {
        "coordinates": coordinates,
        "unit": result.unit,
        "measure": result.measure_version_id,
        "issues": result.issues,
        "assumptions": result.assumptions,
        "non_additive": result.non_additive,
        "logical": result.logical_plan,
        "physical": result.physical_plan,
        "context": result.context,
    }
    cache[key] = {"numeric": numeric, "weight": weight, **deepcopy(metadata)}
    cache.move_to_end(key)
    while len(cache) > 2 or sum(p["weight"] for p in cache.values()) > 600000:
        cache.popitem(last=False)
