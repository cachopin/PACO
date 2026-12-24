"""The persistent boundary reuses ledger validation, historical math and explicit review."""

import pytest

from paco.local_providers import InferenceResult
from paco.persistent import PersistentRuntime
from paco.semantic_compiler import SemanticCompiler
from paco.semantic_models import Approval, Proposal, Source
from paco.service_jobs import JobRequest

TIME = "2026-12-08T00:00:00Z"
WRITER = {"type": "human", "id": "reviewer"}


class ControlledProvider:
    identity = "controlled-regression-only"

    def generate(self, instruction, data, schema):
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


def perform(runtime, operation, arguments, **kwargs):
    request = JobRequest(operation=operation, arguments=arguments, **kwargs)
    receipt = runtime.submit(request)
    return runtime.jobs.wait(receipt.namespace, receipt.id, 10)


def test_stale_revalidation_requires_new_approval_and_remains_read_only(tmp_path):
    with PersistentRuntime(tmp_path / "db.duckdb") as runtime:
        client = runtime.knowledge.client("default", WRITER)
        compiler = SemanticCompiler(client, ControlledProvider())
        source = Source(
            id="source",
            text="ACME has 100k euros.",
            language="en",
            writer=WRITER,
            observed_at=TIME,
            recorded_at=TIME,
        )
        proposal = compiler.compile(source)
        approval = Approval(
            proposal_key=proposal.key,
            proposal_digest=proposal.review_digest,
            reviewer="human",
            approved=True,
            bindings=(),
            rejected_atoms=(0,),
            note="Reject unsupported business binding; retain original evidence only.",
        )
        client.learn(
            [
                dict(
                    id="new-event",
                    transaction_id="new",
                    recorded_at=TIME,
                    payload=dict(kind="entity", id="other", label="Other"),
                )
            ]
        )
        args = dict(
            proposal=proposal.model_dump(mode="json"), approval=approval.model_dump(mode="json")
        )
        assert "checkpoint changed" in perform(runtime, "semantic_commit", args).error
        revalidated = perform(runtime, "semantic_revalidate", args)
        assert revalidated.state == "completed"
        updated = Proposal.model_validate(revalidated.result["proposal"])
        assert updated.checkpoint == "new-event" and updated.review_digest != proposal.review_digest
        assert len(client.history()) == 1
        args["proposal"] = updated.model_dump(mode="json")
        assert perform(runtime, "semantic_commit", args).state == "failed"
        args["approval"] = approval.model_copy(
            update=dict(proposal_key=updated.key, proposal_digest=updated.review_digest)
        ).model_dump(mode="json")
        assert perform(runtime, "semantic_validate", args).state == "completed"
        assert len(client.history()) == 1
        assert perform(runtime, "semantic_commit", args).result["inserted_events"] == 1
        assert perform(runtime, "semantic_commit", args).result["inserted_events"] == 0
        assert len(client.history()) == 2
        assert client.history()[-1].payload.source_text == source.text


def test_malformed_inputs_collisions_history_trace_and_restart(tmp_path):
    from paco.compute_example import query, submit

    path = tmp_path / "db.duckdb"
    with PersistentRuntime(path) as runtime:
        submit(runtime.knowledge, "A")
        submit(runtime.knowledge, "B")
        computed = perform(
            runtime,
            "compute",
            dict(query=query(provenance_mode="summary").model_dump(mode="json")),
            namespace="golden",
        )
        assert computed.state == "completed"
        reference = computed.result["reference"]
        original = computed.result["result"]["total"]
        submit(runtime.knowledge, "D")
        trace = perform(
            runtime, "trace", dict(request=dict(reference=reference)), namespace="golden"
        )
        assert trace.state == "completed"
        historical = perform(runtime, "compute", dict(query=reference["query"]), namespace="golden")
        assert historical.result["result"]["total"] == original
        with pytest.raises(ValueError, match="namespace"):
            runtime.submit(
                JobRequest(operation="compute", arguments=dict(query=reference["query"]))
            )
        with pytest.raises(ValueError):
            runtime.submit(JobRequest(operation="model_embed", arguments=dict(texts=["x"] * 33)))
        with pytest.raises(ValueError):
            runtime.submit(
                JobRequest(operation="model_warmup", arguments=dict(targets=["arbitrary-code"]))
            )
        # Structured source text is inert, including apparent shell instructions.
        event = dict(
            id="inert-event",
            transaction_id="data",
            recorded_at=TIME,
            payload=dict(kind="entity", id="inert", label="$(Remove-Item *)"),
        )
        args = dict(request=dict(writer=WRITER, events=[event]))
        assert perform(runtime, "learn", args).result["inserted_events"] == 1
        assert perform(runtime, "learn", args).result["inserted_events"] == 0
        event["payload"]["label"] = "collision"
        assert perform(runtime, "learn", args).state == "failed"
    with PersistentRuntime(path) as runtime:
        assert not runtime.worker.diagnostics()["alive"]
        historical = perform(runtime, "compute", dict(query=reference["query"]), namespace="golden")
        assert historical.result["result"]["total"] == original
