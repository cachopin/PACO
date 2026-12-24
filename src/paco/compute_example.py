"""Offline multi-agent golden scenario with independently fixed expected totals."""

import json
from importlib.resources import files

from paco.compute_models import ComputeQuery
from paco.shared import KnowledgeService


def fixture():
    return json.loads(files("paco").joinpath("fixtures/compute.json").read_bytes())


def query(*, dimensions=(), scenario=False, **changes):
    values = {
        "namespace": "golden",
        "measure": {"id": "budget:1"},
        "contract_id": "budget:contract",
        "grain": ["organization", "project", "period"],
        "valid_at": "2026-02-01T00:00:00Z",
        "dimensions": dimensions,
        "economic_assumption": "distinct_facts",
    }
    if scenario:
        values.update(
            modalities=["asserted", "verified", "hypothetical"], hypothetical_policy="optional"
        )
    values.update(changes)
    return ComputeQuery.model_validate(values)


def submit(service, key):
    data = fixture()
    count = 0
    batch = []
    bound = None
    for event in data["batches"][key]:
        writer = event.get("writer", data["writers"][key])
        if bound is not None and writer != bound:
            count += service.client(data["namespace"], bound).learn(batch)
            batch = []
        bound = writer
        batch.append(event)
    if batch:
        count += service.client(data["namespace"], bound).learn(batch)
    return count


def summary(result):
    return {
        "total": result.total.model_dump(),
        "rows": [r.model_dump() for r in result.rows],
        "checkpoint": result.checkpoint,
        "issues": list(result.issues),
    }


def run_compute_example(path=":memory:"):
    with KnowledgeService(path) as service:
        submit(service, "A")
        baseline = service.call("compute", namespace="golden", query=query())
        submit(service, "B")
        geographical = service.call(
            "compute", namespace="golden", query=query(dimensions=("region:definition:1",))
        )
        earlier = geographical.checkpoint
        scenario = service.call(
            "compute",
            namespace="golden",
            query=query(dimensions=("region:definition:1",), scenario=True),
        )
        submit(service, "C")
        industry = service.call(
            "compute",
            namespace="golden",
            query=query(dimensions=("industry:definition:1",), scenario=True),
        )
        submit(service, "C2")
        versioned = service.call(
            "compute", namespace="golden", query=query(dimensions=("industry:definition:2",))
        )
        submit(service, "D")
        conflict = service.call("compute", namespace="golden", query=query(scenario=True))
        retry = submit(service, "A")
        submit(service, "undo")
        historical = service.call(
            "compute",
            namespace="golden",
            query=query(dimensions=("region:definition:1",), through_event_id=earlier),
        )
        retracted = service.call(
            "compute",
            namespace="golden",
            query=query(dimensions=("region:definition:1",), through_event_id="event:undo:acme"),
        )
        assert baseline.total.lower == baseline.total.upper == "320000"
        assert scenario.total.lower == "320000" and scenario.total.upper == "400000"
        assert conflict.total.lower == "320000" and conflict.total.upper == "430000"
        assert historical.total == geographical.total and historical.rows == geographical.rows
        assert retry == 0
        return {
            "baseline": summary(baseline),
            "region": summary(geographical),
            "optional_opportunity": summary(scenario),
            "late_industry": summary(industry),
            "versioned_industry": summary(versioned),
            "contradictory_alternatives": summary(conflict),
            "identity_retracted": summary(retracted),
            "historical_reproduced": True,
            "retried_insert_count": retry,
            "logical_plan": list(geographical.logical_plan),
            "physical_plan": list(geographical.physical_plan),
            "trace": service.call("trace", namespace="golden", result=geographical),
            "compute_available": True,
        }
