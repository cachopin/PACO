"""Deterministic four-agent knowledge sharing with attributed, versioned review."""

import json
from importlib.resources import files

from paco.shared import KnowledgeService


def fixture():
    return json.loads(files("paco").joinpath("fixtures/shared_knowledge.json").read_bytes())


def review_event(identifier, day, payload):
    return {
        "id": identifier,
        "recorded_at": f"2026-01-{day:02d}T00:00:00Z",
        "transaction_id": "review:" + identifier,
        "idempotency_key": identifier,
        "payload": payload,
    }


def dimension_events(checkpoint, *, version=1):
    semantic = {
        "kind": "concept_version",
        "id": f"industry:meaning:{version}",
        "concept_id": "industry",
        "version": version,
        "previous_id": f"industry:meaning:{version - 1}" if version > 1 else None,
        "category": "dimension",
        "definition": "Explicit organization industry classification; "
        "unknown and multiple memberships preserved.",
        "scope": "synthetic:organization-industry",
        "grain": ["organization"],
        "evidence_refs": ["e:c"],
    }
    proposal = {
        "kind": "definition",
        "id": f"industry:definition:{version}",
        "family_id": "industry:dimension",
        "version": version,
        "previous_id": f"industry:definition:{version - 1}" if version > 1 else None,
        "definition_kind": "dimension",
        "concept_version_id": semantic["id"],
        "predicate_ref": "industry",
        "support_fact_ids": ["budget:fact"],
        "source_checkpoint_id": checkpoint,
        "valid_at": "2026-01-05T00:00:00Z",
        "evidence_refs": ["e:c"],
    }
    decision = {
        "kind": "definition_decision",
        "id": f"industry:review:{version}",
        "definition_id": proposal["id"],
        "state": "accepted",
        "supersedes": f"industry:definition:{version - 1}" if version > 1 else None,
        "rationale": "Explicit synthetic approval of the definition, not of budget truth.",
        "evidence_refs": ["e:c"],
    }
    day = 3 if version == 1 else 5
    return [
        review_event(f"event:{payload['id']}", day, payload)
        for payload in (semantic, proposal, decision)
    ]


def populate(service):
    data = fixture()
    namespace = data["namespace"]
    clients = {key: service.client(namespace, writer) for key, writer in data["writers"].items()}
    counts = {}
    for key in ("A", "B", "C"):
        counts[key] = clients[key].learn(data["batches"][key])
    before_conflict = clients["A"].snapshot(valid_at="2026-01-05T00:00:00Z")
    original = service.call("emerge", namespace=namespace, valid_at="2026-01-05T00:00:00Z")
    checkpoint = clients["C"].history()[-1].id
    reviewer = service.client(namespace, {"id": "reviewer:human", "type": "human"})
    reviewer.learn(dimension_events(checkpoint))
    counts["D"] = clients["D"].learn(data["batches"]["D"])
    retried = clients["A"].learn(data["batches"]["A"])
    reviewer.learn(dimension_events(checkpoint, version=2))
    after_conflict = clients["D"].snapshot(valid_at="2026-01-05T00:00:00Z")
    confirmed = service.call("identities", namespace=namespace)
    reviewer.learn(
        review_event(
            "event:undo-identity",
            6,
            {
                "kind": "retraction",
                "id": "undo-identity",
                "target_kind": "identity",
                "target_id": "identity:acme",
                "evidence_refs": ["e:b"],
            },
        )
    )
    restored = service.call("identities", namespace=namespace)
    definitions = service.call("definitions", namespace=namespace)
    isolated = service.client("isolated", data["writers"]["A"])
    isolated.learn(data["batches"]["A"])
    return {
        "namespace": namespace,
        "writer_insert_counts": counts,
        "retried_insert_count": retried,
        "fact_count": len(after_conflict.facts),
        "claim_count": len(after_conflict.claims),
        "contradictions": after_conflict.facts["budget:fact"].unresolved,
        "original_budget": str(before_conflict.claims["budget:a"].value),
        "conflicting_budget": str(after_conflict.claims["budget:d"].value),
        "identity_confirmed": confirmed.class_of["acme"] == confirmed.class_of["acme-sl"],
        "identity_retracted": restored.class_of["acme"] != restored.class_of["acme-sl"],
        "late_dimension_candidates": [d.predicate_id for d in original.dimensions],
        "multiple_memberships": len(original.dimensions[0].memberships["budget:fact"]),
        "definition_states": dict(definitions.states),
        "approved_definitions": dict(definitions.approved),
        "historical_reproduced": clients["A"].snapshot(
            valid_at="2026-01-05T00:00:00Z", through_event_id=checkpoint
        )
        == before_conflict,
        "authorship": [
            {
                "writer": e.writer.id,
                "agent_id": e.writer.agent_id,
                "run_id": e.writer.run_id,
                "original_author": e.payload.author_label,
            }
            for e in clients["A"].history()
            if e.payload.kind == "evidence"
        ],
        "isolated_fact_count": len(isolated.snapshot(valid_at="2026-01-05T00:00:00Z").facts),
        "default_namespace_event_count": len(service.call("history")),
        "compute_available": True,
    }


def run_shared_example(path=":memory:"):
    with KnowledgeService(path) as service:
        return populate(service)
