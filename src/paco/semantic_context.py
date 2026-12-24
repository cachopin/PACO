"""Bounded read-only reuse of existing entity and governed semantic candidates."""


def review_context(client, text, *, embedding=None):
    from paco.semantic_decision import rank_candidates

    if not isinstance(text, str) or len(text) > 8000:
        raise ValueError("Context text budget exceeded")
    history = client.history(max_events=100000)
    entities = {
        event.payload.id: event.payload.label for event in history if event.payload.kind == "entity"
    }
    concepts = {
        event.payload.id: event.payload.label
        for event in history
        if event.payload.kind == "concept" and event.payload.status == "confirmed"
    }
    exact = [
        dict(id=identifier, label=label)
        for identifier, label in entities.items()
        if label and label in text
    ][:32]
    identities = client.service.call("identities", namespace=client.namespace)
    for candidate in exact:
        candidate["confirmed_class"] = list(
            identities.classes[identities.class_of[candidate["id"]]]
        )
    ranked = []
    if embedding and entities:
        ranked = rank_candidates(text, dict(list(entities.items())[:31]), embedding)
    return dict(
        checkpoint=history[-1].id if history else None,
        exact_label_candidates=exact,
        confirmed_concepts=dict(list(concepts.items())[:32]),
        embedding_candidates=ranked,
        truncated=len(entities) > 31 or len(concepts) > 32,
        rule="All bindings require explicit review; label/similarity alone never merges entities.",
    )
