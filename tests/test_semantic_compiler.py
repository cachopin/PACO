"""Deterministic compiler safety tests; these do not substitute for real-model evaluation."""

from decimal import Decimal

import pytest

from paco.local_providers import InferenceResult
from paco.semantic_compiler import SemanticCompiler, amounts
from paco.semantic_models import Approval, Binding, Source
from paco.shared import KnowledgeService

TIME = "2026-12-08T00:00:00+00:00"
WRITER = {"type": "agent", "id": "semantic-test", "agent_id": "test", "run_id": "run-1"}


class ControlledProvider:
    identity = "controlled-test-only-v1"

    def __init__(self):
        self.calls = 0

    def generate(self, instruction, data, schema):
        self.calls += 1
        return InferenceResult(
            provider=self.identity,
            output=dict(
                entities=["ACME"],
                atoms=[
                    dict(
                        subject="ACME",
                        predicate="budget",
                        object=None,
                        amount=0,
                        modality="asserted",
                        quote=data["source"],
                    )
                ],
            ),
        )


def source(text="ACME has 100k euros."):
    return Source(
        id="message-1", text=text, language="en", writer=WRITER, observed_at=TIME, recorded_at=TIME
    )


@pytest.mark.parametrize(
    ("text", "language", "expected", "unit"),
    [
        ("100k euros", "es", "100000", "EUR"),
        ("1.234,56 EUR", "es", "1234.56", "EUR"),
        ("1,234.56 dollars", "en", "1234.56", "USD"),
        ("-1.5k USD", "en", "-1500", "USD"),
        ("50k", "en", "50000", None),
    ],
)
def test_exact_amounts(text, language, expected, unit):
    result = amounts(text, language)
    assert len(result) == 1 and result[0].value == Decimal(expected) and result[0].unit == unit


def test_dates_and_ambiguous_numbers():
    assert amounts("2026-12-08T00:00:00+00:00", "en") == ()
    with pytest.raises(ValueError, match="Ambiguous"):
        amounts("1,23,456 EUR", "en")


def test_read_only_cache_grounding_and_disabled_runtime(tmp_path):
    with KnowledgeService(tmp_path / "db.duckdb") as service:
        client = service.client("default", WRITER)
        provider = ControlledProvider()
        compiler = SemanticCompiler(client, provider, cache=tmp_path / "cache")
        first = compiler.compile(source())
        assert first.inference_calls == 1 and not client.history()
        offline = SemanticCompiler(
            client, None, provider_identity=provider.identity, cache=tmp_path / "cache"
        )
        second = offline.compile(source())
        assert (
            second.route == "exact-cache"
            and second.avoided_calls == 1
            and second.inference_calls == 0
        )
        assert provider.calls == 1
        assert offline.compile(source("ACME has 200k euros.")).route == "abstain"
        with pytest.raises(ValueError, match="Hypothetical"):
            compiler.compile(source("ACME might have 100k euros."))


def test_review_dry_run_atomic_commit_and_stale_checkpoint(tmp_path):
    with KnowledgeService(tmp_path / "db.duckdb") as service:
        client = service.client("default", WRITER)
        foundation = [
            dict(
                kind="evidence",
                id="review",
                source_id="human",
                source_text="Reviewed contract",
                observed_at=TIME,
            ),
            dict(kind="entity", id="acme", label="ACME"),
            dict(
                kind="concept",
                id="budget",
                label="budget",
                concept_kind="measure",
                status="confirmed",
            ),
            dict(
                kind="contract",
                id="budget-v1",
                measure_id="budget",
                grain=["company"],
                unit="EUR",
                aggregation="SUM",
                temporal_rule="valid_at",
                overlap_policy="non_additive",
                version=1,
                status="confirmed",
                evidence_refs=["review"],
            ),
        ]
        client.learn(
            [
                dict(id=r["id"] + "-event", transaction_id="review", recorded_at=TIME, payload=r)
                for r in foundation
            ]
        )
        compiler = SemanticCompiler(client, ControlledProvider())
        proposal = compiler.compile(source())
        approval = Approval(
            proposal_key=proposal.key,
            proposal_digest=proposal.review_digest,
            reviewer="human",
            approved=True,
            note="Explicitly reviewed",
            bindings=(
                Binding(
                    atom=0,
                    subject_id="acme",
                    predicate_id="budget",
                    fact_id="budget-acme",
                    contract_id="budget-v1",
                    grain_key={"company": "acme"},
                ),
            ),
        )
        assert compiler.validate(proposal, approval)["proposed_events"] == 4
        assert len(client.history()) == 4
        assert compiler.commit(proposal, approval) == 4
        assert len(client.history()) == 8
        assert compiler.commit(proposal, approval) == 0
        with pytest.raises(ValueError, match="checkpoint changed"):
            compiler.validate(proposal, approval)
        assert client.history()[-1].payload.value == Decimal("100000")
        assert client.history()[-1].payload.valid_from is None


def test_unsupported_unknown_unit_and_explicit_review(tmp_path):
    with KnowledgeService(tmp_path / "db.duckdb") as service:
        compiler = SemanticCompiler(service.client("default", WRITER), ControlledProvider())
        proposal = compiler.compile(source("ACME has 50k."))
        assert "atom:0:unknown_unit" in proposal.issues
        approval = Approval(
            proposal_key=proposal.key,
            proposal_digest=proposal.review_digest,
            reviewer="human",
            approved=True,
            note="Reject missing unit",
            bindings=(),
            rejected_atoms=(0,),
        )
        assert compiler.commit(proposal, approval) == 1
        assert len(service.call("history")) == 1


def test_tampered_approval_source_namespace_and_cache(tmp_path):
    import json

    with KnowledgeService(tmp_path / "db.duckdb") as service:
        client = service.client("default", WRITER)
        compiler = SemanticCompiler(client, ControlledProvider(), cache=tmp_path / "cache")
        proposal = compiler.compile(source())
        approval = Approval(
            proposal_key=proposal.key,
            proposal_digest=proposal.review_digest,
            reviewer="reviewer",
            approved=True,
            note="Reject atom",
            bindings=(),
            rejected_atoms=(0,),
        )
        modified = proposal.model_copy(
            update={"extraction": proposal.extraction.model_copy(update={"atoms": []})}
        )
        with pytest.raises(ValueError, match="content changed"):
            compiler.commit(modified, approval)
        with pytest.raises(ValueError, match="attribution"):
            compiler.compile(source().model_copy(update={"namespace": "other"}))
        path = next((tmp_path / "cache").glob("*.json"))
        cached = json.loads(path.read_text(encoding="utf-8"))
        cached["extraction"]["atoms"][0]["subject"] = "invented"
        path.write_text(json.dumps(cached), encoding="utf-8")
        with pytest.raises(ValueError, match="integrity mismatch"):
            compiler.compile(source())
        assert not client.history()


def test_missing_references_rollback_and_source_id_collision(tmp_path):
    from paco.models import Event

    with KnowledgeService(tmp_path / "db.duckdb") as service:
        client = service.client("default", WRITER)
        evidence = Event.model_validate(
            dict(
                id="ev",
                transaction_id="tx",
                recorded_at=TIME,
                writer=WRITER,
                payload=dict(
                    kind="evidence",
                    id="source",
                    source_id="external",
                    source_text="raw",
                    observed_at=TIME,
                ),
            )
        )
        bad = Event.model_validate(
            dict(
                id="bad",
                transaction_id="tx",
                recorded_at=TIME,
                writer=WRITER,
                payload=dict(kind="mention", id="m", evidence_id="missing", text="x", span=[0, 1]),
            )
        )
        with pytest.raises(ValueError, match="Missing evidence"):
            service.call(
                "review_events", records=[evidence, bad], expected_checkpoint=None, commit=True
            )
        assert not client.history()
        assert (
            service.call(
                "review_events", records=[evidence], expected_checkpoint=None, commit=False
            )
            == 1
        )
        assert not client.history()
        assert client.learn([evidence]) == 1
        altered = evidence.model_copy(
            update={"payload": evidence.payload.model_copy(update={"source_text": "changed"})}
        )
        with pytest.raises(ValueError):
            client.learn([altered])
        assert len(client.history()) == 1


def test_explicit_dates_and_resource_bounds():
    from paco.semantic_compiler import explicit_dates

    assert len(explicit_dates("desde 2026-12-08T00:00:00Z")) == 1
    assert explicit_dates("next Tuesday, 2026-12-08") == ()
    with pytest.raises(ValueError):
        explicit_dates("2026-99-08T00:00:00Z")
    with pytest.raises(ValueError, match="digit budget"):
        amounts("9" * 257 + " EUR", "en")
    with pytest.raises(ValueError):
        source("x" * 8001)


def test_constraint_cannot_be_committed_as_actual_amount(tmp_path):
    with KnowledgeService(tmp_path / "db.duckdb") as service:
        compiler = SemanticCompiler(service.client("default", WRITER), ControlledProvider())
        proposal = compiler.compile(source("ACME must not exceed 100k euros."))
        assert "atom:0:unsupported_constraint" in proposal.issues
        approval = Approval(
            proposal_key=proposal.key,
            proposal_digest=proposal.review_digest,
            reviewer="reviewer",
            approved=True,
            note="Incorrect mapping must fail",
            bindings=(
                Binding(
                    atom=0, subject_id="acme", predicate_id="budget", fact_id="f", contract_id="c"
                ),
            ),
        )
        with pytest.raises(ValueError, match="Unsupported atomic semantics"):
            compiler.commit(proposal, approval)
        assert not service.call("history")


def test_context_reuses_confirmed_identity_without_merging(tmp_path):
    from paco.semantic_context import review_context

    with KnowledgeService(tmp_path / "db.duckdb") as service:
        client = service.client("default", WRITER)
        client.learn(
            [
                dict(
                    id="entity-event",
                    transaction_id="tx",
                    recorded_at=TIME,
                    payload=dict(kind="entity", id="acme", label="ACME"),
                )
            ]
        )
        result = review_context(client, "ACME has a budget")
        assert result["exact_label_candidates"] == [
            dict(id="acme", label="ACME", confirmed_class=["acme"])
        ]
        assert len(client.history()) == 1
