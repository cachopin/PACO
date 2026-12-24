"""Independent expectations for the bounded agent API."""

import pytest

from paco import KnowledgeService
from paco.compute_example import query, submit

VALID = "2026-02-01T00:00:00Z"


def test_recall_pins_pages_and_preserves_history():
    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        client = service.client("golden", {"id": "reader", "type": "human"})
        request = dict(namespace="golden", valid_at=VALID, kinds=["fact"], limit=1)
        first = client.recall(request)
        assert len(first.items) == 1 and first.next_offset == 1
        submit(service, "B")
        second = client.recall(dict(request, offset=1, through_event_id=first.checkpoint))
        assert second.checkpoint == first.checkpoint
        assert first.items[0].record_id != second.items[0].record_id
        with pytest.raises(ValueError):
            client.recall(dict(request, offset=1))
        with pytest.raises(ValueError):
            client.recall(dict(request, namespace="other"))


@pytest.mark.parametrize(
    "op,threshold,status",
    [
        ("le", "320000", "satisfied"),
        ("lt", "320000", "violated"),
        ("ge", "320001", "violated"),
        ("eq", "320000", "satisfied"),
        ("unknown", "0", "unsupported"),
    ],
)
def test_verify_exact_reference(op, threshold, status):
    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        client = service.client("golden", {"id": "reader", "type": "human"})
        result = client.verify(
            dict(
                query=query().model_dump(mode="json"),
                comparator=op,
                threshold=threshold,
                unit="EUR",
            )
        )
        assert result.status == status


def test_verify_missing_is_indeterminate_and_unit_is_explicit():
    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        client = service.client("golden", {"id": "reader", "type": "human"})
        q = query(filters=[{"field": "scope", "values": ["missing"]}])
        request = dict(query=q.model_dump(mode="json"), comparator="le", threshold="1", unit="EUR")
        assert client.verify(request).status == "indeterminate"
        request["query"] = query().model_dump(mode="json")
        request["unit"] = "USD"
        assert client.verify(request).status == "unsupported"


def test_resolve_measure_and_unknown_entity_are_read_only():
    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        client = service.client("golden", {"id": "reader", "type": "human"})
        before = client.history()
        r = client.resolve(
            dict(namespace="golden", valid_at=VALID, target="measure", reference={"id": "budget:1"})
        )
        assert r.status == "resolved" and "budget:1" in r.members
        unknown = client.resolve(
            dict(namespace="golden", valid_at=VALID, reference={"id": "missing"})
        )
        assert unknown.status == "unresolved"
        assert client.history() == before


def test_identity_reversal_candidates_and_original_checkpoint():
    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        submit(service, "B")
        client = service.client("golden", {"id": "reader", "type": "human"})
        # Select the actual fixture equality endpoints, independently of class representation.
        equality = next(
            e.payload
            for e in client.history()
            if e.payload.kind == "identity" and e.payload.relation == "same_as"
        )
        request = dict(
            namespace="golden",
            valid_at=VALID,
            reference={"id": equality.left},
            include_candidates=True,
        )
        before = client.resolve(request)
        assert equality.right in before.members and before.evidence_ids
        submit(service, "undo")
        assert equality.right not in client.resolve(request).members
        assert (
            client.resolve(dict(request, through_event_id=before.checkpoint)).members
            == before.members
        )
        assert (
            service.client("empty", {"id": "r", "type": "human"})
            .recall(dict(namespace="empty", valid_at=VALID))
            .items
            == ()
        )


def test_conflicting_bounds_unknown_and_semantic_recall():
    from paco.compute_example import fixture

    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        submit(service, "B")
        submit(service, "D")
        client = service.client("golden", {"id": "r", "type": "human"})
        request = dict(
            query=query().model_dump(mode="json"), comparator="le", threshold="330000", unit="EUR"
        )
        assert client.verify(request).status == "indeterminate"
        recalled = client.recall(
            dict(namespace="golden", valid_at=VALID, measure={"id": "budget:1"})
        )
        assert any("conflicting_claims" in r.unresolved for r in recalled.items)
        data = fixture()
        for event in data["batches"]["A"]:
            if event["payload"]["kind"] == "claim":
                event["payload"]["value"] = None
        service.client("unknown", data["writers"]["A"]).learn(data["batches"]["A"])
        other = service.client("unknown", {"id": "r", "type": "human"})
        request["query"] = query(namespace="unknown").model_dump(mode="json")
        assert other.verify(request).status == "indeterminate"


def test_read_limits_invalid_inputs_and_temporal_filters():
    with KnowledgeService(":memory:") as service:
        submit(service, "A")
        c = service.client("golden", {"id": "r", "type": "human"})
        base = dict(namespace="golden", valid_at=VALID)
        for change in ({"limit": 101}, {"max_events": 1}, {"extra": 1}, {"valid_at": 0}):
            with pytest.raises(ValueError):
                c.recall(dict(base, **change))
        assert not c.recall(dict(base, as_of="2020-01-01T00:00:00Z")).items
        r = c.recall(dict(base, kinds=["claim"], predicate="budget"))
        assert all(x.payload["predicate_ref"] == "budget" for x in r.items)
        with pytest.raises(ValueError):
            c.resolve(dict(base, reference={"id": "x"}, max_entities=1))
