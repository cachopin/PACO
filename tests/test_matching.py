"""Sparse scoring is a proposal mechanism, never transitive equality."""

from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from paco.matching import (
    Profile,
    match_candidates,
    score_reference,
    signals_reference,
    sparse_scores,
)


def test_acme_acronym_legal_forms_context_and_unrelated_tech():
    profiles = [
        Profile("a", "ACME", ("sustainability", "Spain")),
        Profile("b", "ACME S.L.", ("sustainability", "Spain")),
        Profile("c", "Asociación Cárnica Matanza Enterprises", ("sustainability", "Spain")),
        Profile("x", "ACME Technologies", ("semiconductors", "USA")),
    ]
    result = match_candidates(profiles, top_k=10)
    pairs = {(x.left, x.right): x for x in result.candidates}
    assert pairs["a", "b"].score == 1
    assert pairs["a", "c"].signals["acronym"] == 1
    assert pairs["a", "c"].score > pairs["a", "x"].score
    assert result.feature_values.shape == (len(result.pairs), 4)
    assert result.observed_mask.dtype.kind == "b"
    assert not result.truncated
    # Ranking creates no union, even with lexical/acronym chains.
    assert all(x.blocked_reason is None for x in result.candidates)


def test_missing_features_and_zero_denominator_are_unknown():
    signals = signals_reference(Profile("a", "ACME"), Profile("b", "ACME SL"))
    assert "context" not in signals and "identifier" not in signals
    score = score_reference(signals, {"lexical": 1, "context": 999})
    assert score == 1
    scores, values, mask = sparse_scores(
        [signals, {}, {"lexical": 0}], {"lexical": 1, "context": 999}
    )
    assert scores == (1, None, 0)
    assert mask[2, 0]
    assert values[2, 0] == 0
    assert sparse_scores([signals], {"lexical": 0})[0] == (None,)


@settings(max_examples=40, deadline=None)
@given(
    st.dictionaries(
        st.sampled_from(["lexical", "acronym", "context", "identifier"]),
        st.fractions(min_value=0, max_value=1, max_denominator=50),
    ),
    st.lists(st.integers(0, 100), min_size=4, max_size=4),
)
def test_sparse_masked_scores_match_exact_fraction_reference(signals, weights):
    names = ("lexical", "acronym", "context", "identifier")
    weights = dict(zip(names, weights, strict=True))
    expected = score_reference(signals, weights)
    actual = sparse_scores([signals], weights)[0][0]
    assert (
        actual is None if expected is None else actual == pytest.approx(float(expected), abs=1e-12)
    )


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf"), True, "oops"])
def test_invalid_weights_are_rejected(bad):
    with pytest.raises(ValueError):
        sparse_scores([{"lexical": 1}], {"lexical": bad})


def test_generation_caps_are_deterministic_and_explicit():
    profiles = [Profile(str(i), "ACME") for i in range(12)]
    skipped = match_candidates(profiles, max_block_size=3)
    assert skipped.truncated and skipped.skipped_blocks
    assert skipped.pairs == ()
    capped = match_candidates(profiles, max_pairs=4, max_block_size=20)
    repeated = match_candidates(reversed(profiles), max_pairs=4, max_block_size=20)
    assert capped.truncated
    assert len(capped.pairs) == 4
    assert capped.pairs == repeated.pairs
    assert match_candidates([]).feature_values.shape == (0, 4)
    with pytest.raises(ValueError):
        match_candidates([Profile("a", "A"), Profile("a", "B")])
    with pytest.raises(ValueError):
        Profile("a", "ACME", context="Spain")


def test_scores_never_override_verified_identifier_conflicts():
    from paco.ledger import LedgerError, Paco
    from paco.models import Entity, Identifier

    events = [
        {
            "id": "ev",
            "recorded_at": "2026-01-01T00:00:00Z",
            "transaction_id": "tx",
            "payload": {
                "kind": "evidence",
                "id": "e",
                "source_id": "human",
                "source_text": "Synthetic identity evidence",
                "observed_at": "2026-01-01T00:00:00Z",
            },
        }
    ]
    for record in [
        Entity(id="a", label="ACME"),
        Entity(id="b", label="ACME SL"),
        Identifier(
            id="ia",
            entity_id="a",
            namespace="registry",
            value="1",
            verified=True,
            evidence_refs=["e"],
        ),
        Identifier(
            id="ib",
            entity_id="b",
            namespace="registry",
            value="2",
            verified=True,
            evidence_refs=["e"],
        ),
    ]:
        events.append(
            {
                "id": record.id,
                "recorded_at": "2026-01-01T00:00:00Z",
                "transaction_id": "tx",
                "payload": record.model_dump(mode="json"),
            }
        )
    with Paco() as db:
        db.ingest_json(events)
        original = len(db.history())
        result = db.candidates()
        assert result.candidates[0].blocked_reason == "verified_identifier_conflict"
        assert result.candidates[0].score > 0
        assert len(db.history()) == original
        assert len(db.identities().classes) == 2
        with pytest.raises(LedgerError):
            db.equate(
                "a",
                "b",
                assertion_id="bad",
                recorded_at="2026-01-02T00:00:00Z",
                evidence_refs=["e"],
            )


def test_nontransitive_similarities_never_create_equality():
    # Adjacent token overlap does not imply similarity or identity at the endpoints.
    a, b, c = Profile("a", "red"), Profile("b", "red blue"), Profile("c", "blue")
    assert signals_reference(a, b)["lexical"] == Fraction(1, 2)
    assert signals_reference(b, c)["lexical"] == Fraction(1, 2)
    assert signals_reference(a, c)["lexical"] == 0
    result = match_candidates([a, b, c])
    assert all((x.left, x.right) != ("a", "c") for x in result.candidates)
