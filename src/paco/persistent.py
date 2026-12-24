"""Persistent local lifecycle with independent deterministic and isolated inference lanes."""

import json
from hashlib import sha256
from time import perf_counter

from pydantic import Field

from paco.compute_models import Model
from paco.service_jobs import JobRequest, JobStore
from paco.service_worker import InferenceProcess, WorkerConfig, memory_usage
from paco.shared import KnowledgeService

INFERENCE = frozenset(
    ("semantic_compile", "model_warmup", "model_decide", "model_embed", "query_compile")
)


class CompileRequest(Model):
    source: dict
    context: dict = Field(default_factory=dict)


class ReviewRequest(Model):
    proposal: dict
    approval: dict


class PersistentRuntime:
    def __init__(self, path, *, worker_config=None, worker_target=None, **job_limits):
        started = perf_counter()
        self.knowledge = KnowledgeService(path, queue_size=32, request_timeout=3600)
        try:
            self.worker = InferenceProcess(
                worker_config or WorkerConfig(),
                **({"target": worker_target} if worker_target else {}),
            )
            self.jobs = JobStore(self._execute, **job_limits)
        except BaseException:
            self.knowledge.close()
            raise
        self.startup_seconds = perf_counter() - started
        self.closed = False

    def submit(self, request):
        request = JobRequest.model_validate(request)
        self._validate(request)
        return self.jobs.submit(
            request, "inference" if request.operation in INFERENCE else "deterministic"
        )

    @staticmethod
    def _validate(request):
        from paco.agent_models import RecallQuery, ResolveQuery
        from paco.mcp_server import (
            LearnRequest,
            MCPComputeQuery,
            MCPVerifyQuery,
            TraceRequest,
            check_limits,
        )
        from paco.semantic_models import Approval, Proposal, Source

        args = request.arguments
        operation = request.operation
        if operation == "inspect":
            from paco.inspection import InspectQuery

            if set(args) != {"query"}:
                raise ValueError("Inspection requires only a typed query")
            namespace = InspectQuery.model_validate(args["query"]).namespace
        elif operation == "query_compile":
            from paco.semantic_query import checked_option

            if (
                set(args) != {"text", "options"}
                or not isinstance(args["text"], str)
                or not 1 <= len(args["text"]) <= 2000
            ):
                raise ValueError("Query compilation requires bounded text and options")
            if (
                not isinstance(args["options"], list)
                or not 1 <= len(args["options"]) <= 16
                or len(json.dumps(args)) > 16000
            ):
                raise ValueError("Query catalog exceeds resource limits")
            for option in args["options"]:
                checked = checked_option(option)
                if checked.operation not in ("compute", "recall", "resolve", "verify"):
                    raise ValueError(
                        "Service query selection supports compute, recall, resolve and verify"
                    )
                nested = (
                    checked.arguments["query"]
                    if checked.operation == "verify"
                    else checked.arguments
                )
                if nested["namespace"] != request.namespace:
                    raise ValueError("Query option namespace mismatch")
                if checked.operation in ("compute", "verify"):
                    check_limits(MCPComputeQuery.model_validate(nested))
            namespace = request.namespace
        elif operation == "learn":
            if set(args) != {"request"}:
                raise ValueError("Learn requires only a typed request")
            typed = LearnRequest.model_validate(args["request"])
            namespace = typed.namespace
        elif operation in ("recall", "resolve", "compute", "verify"):
            if set(args) != {"query"}:
                raise ValueError("Read requires only a typed query")
            typed = {
                "recall": RecallQuery,
                "resolve": ResolveQuery,
                "compute": MCPComputeQuery,
                "verify": MCPVerifyQuery,
            }[operation].model_validate(args["query"])
            query = typed.query if operation == "verify" else typed
            namespace = query.namespace
            if operation in ("compute", "verify"):
                check_limits(query)
        elif operation == "trace":
            if set(args) != {"request"}:
                raise ValueError("Trace requires only a typed reference")
            typed = TraceRequest.model_validate(args["request"])
            namespace = typed.reference.query.namespace
            check_limits(typed.reference.query)
        elif operation == "semantic_compile":
            typed = CompileRequest.model_validate(args)
            namespace = Source.model_validate(typed.source).namespace
            if len(json.dumps(typed.context)) > 12000:
                raise ValueError("Semantic context exceeds character budget")
        elif operation in ("semantic_validate", "semantic_commit", "semantic_revalidate"):
            typed = ReviewRequest.model_validate(args)
            namespace = Proposal.model_validate(typed.proposal).source.namespace
            Approval.model_validate(typed.approval)
        elif operation == "model_warmup":
            if set(args) - {"targets"} or not isinstance(args.get("targets", ["generative"]), list):
                raise ValueError("Warmup requires a targets list")
            targets = args.get("targets", ["generative"])
            if not 1 <= len(targets) <= 3 or any(
                t not in ("generative", "decision", "embedding") for t in targets
            ):
                raise ValueError("Invalid warmup targets")
            namespace = request.namespace
        elif operation == "model_decide":
            if set(args) != {"premise", "hypothesis"} or any(
                not isinstance(v, str) or len(v) > 4000 for v in args.values()
            ):
                raise ValueError("Decision requires bounded premise/hypothesis strings")
            namespace = request.namespace
        elif operation == "model_embed":
            texts = args.get("texts")
            if (
                set(args) != {"texts"}
                or not isinstance(texts, list)
                or not 1 <= len(texts) <= 32
                or any(not isinstance(t, str) or len(t) > 8000 for t in texts)
            ):
                raise ValueError("Embedding requires 1..32 bounded texts")
            namespace = request.namespace
        else:
            raise ValueError("Unsupported service operation")
        if namespace != request.namespace:
            raise ValueError("Request namespace differs from its typed payload")

    def _execute(self, request):
        from paco.mcp_server import LearnRequest, TraceRequest, bounded, reference_for
        from paco.semantic_compiler import SemanticCompiler, digest, grounding
        from paco.semantic_models import Approval, Proposal, Source

        operation, args, namespace = request.operation, request.arguments, request.namespace
        if operation == "inspect":
            return bounded(self.knowledge.call("inspect", namespace=namespace, query=args["query"]))
        if operation in INFERENCE:
            payload = dict(args)
            if operation == "semantic_compile":
                source = Source.model_validate(args["source"])
                payload["checkpoint"] = self.knowledge.call("checkpoint", namespace=namespace)
            response = self.worker.execute(operation, payload)
            if operation == "semantic_compile":
                proposal = Proposal.model_validate(response["result"]["proposal"])
                if proposal.source != source or proposal.checkpoint != payload["checkpoint"]:
                    raise ValueError("Worker source/checkpoint mismatch")
                grounding(source, proposal.extraction, proposal.amounts)
                if proposal.review_digest != response["result"]["review_digest"]:
                    raise ValueError("Worker proposal digest mismatch")
            return response
        if operation == "learn":
            typed = LearnRequest.model_validate(args["request"])
            inserted = self.knowledge.client(namespace, typed.writer).learn(list(typed.events))
            return dict(namespace=namespace, inserted_events=inserted)
        if operation in ("recall", "resolve", "verify"):
            return bounded(self.knowledge.call(operation, namespace=namespace, query=args["query"]))
        if operation == "compute":
            result = self.knowledge.call("compute", namespace=namespace, query=args["query"])
            reference = reference_for(result)
            return bounded(
                dict(
                    result=result.model_dump(mode="json"),
                    reference=reference.model_dump(mode="json") if reference else None,
                )
            )
        if operation == "trace":
            typed = TraceRequest.model_validate(args["request"])
            ref = typed.reference
            body = ref.query.model_dump_json() + "\n" + ref.checkpoint
            if (
                ref.query.through_event_id != ref.checkpoint
                or sha256(body.encode()).hexdigest() != ref.digest
            ):
                raise ValueError("Reference checksum/checkpoint mismatch")
            result = self.knowledge.call(
                "compute",
                namespace=namespace,
                query=ref.query.model_copy(update={"provenance_mode": "full"}),
            )
            return bounded(
                self.knowledge.call(
                    "trace", namespace=namespace, result=result, fact_id=typed.fact_id
                )
            )
        proposal = Proposal.model_validate(args["proposal"])
        approval = Approval.model_validate(args["approval"])
        client = self.knowledge.client(namespace, proposal.source.writer)
        compiler = SemanticCompiler(client, None, provider_identity=proposal.provider)
        if operation == "semantic_validate":
            return compiler.validate(proposal, approval)
        if operation == "semantic_commit":
            return dict(inserted_events=compiler.commit(proposal, approval))
        if operation == "semantic_revalidate":
            # Validate explicit old bindings against current immutable dependencies;
            # rebase produces a new digest requiring another explicit approval.
            events = compiler.events(proposal, approval)
            current = self.knowledge.call("checkpoint", namespace=namespace)
            self.knowledge.call(
                "review_events",
                namespace=namespace,
                records=events,
                expected_checkpoint=current,
                commit=False,
            )
            updated = proposal.model_copy(
                update=dict(
                    checkpoint=current,
                    key=digest(
                        dict(previous=proposal.key, checkpoint=current, revalidation="06.5")
                    ),
                )
            )
            return dict(
                proposal=updated.model_dump(mode="json"),
                review_digest=updated.review_digest,
                previous_checkpoint=proposal.checkpoint,
                requires_new_approval=True,
            )
        raise ValueError("Unsupported operation")

    def diagnostics(self):
        import os

        return dict(
            owner_pid=os.getpid(),
            ready=not self.closed,
            startup_seconds=self.startup_seconds,
            jobs=self.jobs.diagnostics(),
            worker=self.worker.diagnostics(),
            memory=memory_usage(),
        )

    def close(self):
        if not self.closed:
            self.closed = True
            self.jobs.begin_close()
            self.worker.reset(closing=True)
            self.jobs.close()
            self.knowledge.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
