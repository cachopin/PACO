"""Bounded independent work lanes; cancellation never implies rollback of running work."""

import json
from collections import OrderedDict, deque
from dataclasses import dataclass
from hashlib import sha256
from threading import Condition, Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

from pydantic import Field, JsonValue

from paco.compute_models import Model

TERMINAL = frozenset(("completed", "failed", "cancelled", "rejected"))


class JobStatus(Model):
    id: str
    namespace: str
    lane: Literal["deterministic", "inference"]
    operation: str
    state: Literal["queued", "running", "completed", "failed", "cancelled", "rejected"]
    queue_seconds: float
    execution_seconds: float
    result: JsonValue = None
    error: str | None = None
    cancellation: str | None = None


class JobRequest(Model):
    id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=128)
    namespace: str = Field(default="default", min_length=1, max_length=128)
    operation: Literal[
        "learn",
        "recall",
        "resolve",
        "compute",
        "verify",
        "trace",
        "semantic_compile",
        "semantic_validate",
        "semantic_commit",
        "semantic_revalidate",
        "model_warmup",
        "model_decide",
        "model_embed",
        "inspect",
        "query_compile",
    ]
    arguments: dict[str, JsonValue] = Field(default_factory=dict)


@dataclass
class Work:
    request: JobRequest
    fingerprint: str
    lane: str
    created: float
    state: str = "queued"
    started: float | None = None
    ended: float | None = None
    result: object = None
    error: str | None = None
    size: int = 0


class JobStore:
    def __init__(
        self,
        handler,
        *,
        deterministic_capacity=32,
        inference_capacity=4,
        retention_count=128,
        retention_bytes=32_000_000,
        retention_seconds=300,
    ):
        if (
            any(
                type(n) is not int or n < 1
                for n in (
                    deterministic_capacity,
                    inference_capacity,
                    retention_count,
                    retention_bytes,
                )
            )
            or retention_seconds <= 0
        ):
            raise ValueError("Job limits must be positive")
        self.handler = handler
        self.capacities = dict(deterministic=deterministic_capacity, inference=inference_capacity)
        self.queues = {lane: deque() for lane in self.capacities}
        self.jobs = OrderedDict()
        self.retention_count, self.retention_bytes, self.retention_seconds = (
            retention_count,
            retention_bytes,
            retention_seconds,
        )
        self.guard = Condition()
        self.closing = False
        self.threads = [
            Thread(target=self._run, args=(lane,), name="paco-" + lane, daemon=True)
            for lane in self.capacities
        ]
        for thread in self.threads:
            thread.start()

    def _prune(self, *, need_slot=False):
        now = monotonic()
        for key, work in list(self.jobs.items()):
            if work.state in TERMINAL and now - work.ended > self.retention_seconds:
                del self.jobs[key]
        while (
            len(self.jobs) >= self.retention_count
            if need_slot
            else len(self.jobs) > self.retention_count
        ) or sum(w.size for w in self.jobs.values()) > self.retention_bytes:
            key = next((k for k, w in self.jobs.items() if w.state in TERMINAL), None)
            if key is None:
                break
            del self.jobs[key]

    def submit(self, request, lane):
        request = JobRequest.model_validate_json(
            JobRequest.model_validate(request).model_dump_json()
        )
        body = request.model_dump_json()
        if len(body.encode()) > 2_000_000:
            raise ValueError("Request exceeds 2 MB")
        fingerprint = sha256(body.encode()).hexdigest()
        key = (request.namespace, request.id)
        with self.guard:
            self._prune()
            if key in self.jobs:
                work = self.jobs[key]
                if work.fingerprint != fingerprint or work.lane != lane:
                    raise ValueError("Request ID collision; retry the identical request")
                return self._view(work)
            if lane not in self.queues:
                raise ValueError("Unknown execution lane")
            self._prune(need_slot=True)
            if (
                self.closing
                or len(self.queues[lane]) >= self.capacities[lane]
                or len(self.jobs) >= self.retention_count
            ):
                return JobStatus(
                    id=request.id,
                    namespace=request.namespace,
                    lane=lane,
                    operation=request.operation,
                    state="rejected",
                    queue_seconds=0,
                    execution_seconds=0,
                    error="Service stopping or admission capacity exhausted; no work admitted",
                )
            work = Work(request, fingerprint, lane, monotonic())
            self.jobs[key] = work
            self.queues[lane].append(key)
            self.guard.notify_all()
            return self._view(work)

    def _view(self, work, include_result=True):
        now = monotonic()
        return JobStatus(
            id=work.request.id,
            namespace=work.request.namespace,
            lane=work.lane,
            operation=work.request.operation,
            state=work.state,
            queue_seconds=(work.started or work.ended or now) - work.created,
            execution_seconds=(work.ended or now) - work.started if work.started else 0,
            result=json.loads(json.dumps(work.result)) if include_result else None,
            error=work.error,
        )

    def status(self, namespace, identifier, *, include_result=True):
        with self.guard:
            self._prune()
            work = self.jobs.get((namespace, identifier))
            if work is None:
                raise ValueError("Request expired or unknown; this does not prove a write failed")
            return self._view(work, include_result)

    def wait(self, namespace, identifier, timeout=30):
        if not 0 <= timeout <= 3600:
            raise ValueError("Wait timeout must be 0..3600 seconds")
        deadline = monotonic() + timeout
        with self.guard:
            while True:
                result = self.status(namespace, identifier)
                if result.state in TERMINAL or monotonic() >= deadline:
                    return result
                self.guard.wait(deadline - monotonic())

    def cancel(self, namespace, identifier):
        with self.guard:
            self.status(namespace, identifier)
            key = (namespace, identifier)
            work = self.jobs[key]
            if work.state == "queued":
                self.queues[work.lane].remove(key)
                work.state, work.ended = "cancelled", monotonic()
                self.guard.notify_all()
                return self._view(work).model_copy(
                    update={"cancellation": "cancelled_before_execution"}
                )
            return self._view(work).model_copy(
                update={
                    "cancellation": "running_work_not_interrupted"
                    if work.state == "running"
                    else "already_terminal"
                }
            )

    def _run(self, lane):
        while True:
            with self.guard:
                while not self.queues[lane] and not self.closing:
                    self.guard.wait()
                if not self.queues[lane]:
                    return
                work = self.jobs[self.queues[lane].popleft()]
                work.state, work.started = "running", monotonic()
            try:
                result = self.handler(work.request)
                if isinstance(result, Model):
                    result = result.model_dump(mode="json")
                encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
                if len(encoded.encode()) > min(8_000_000, self.retention_bytes):
                    raise ValueError(
                        "Result retention byte cap exceeded; request summary or bounded pages"
                    )
                with self.guard:
                    work.result = json.loads(encoded)
                    work.size = len(encoded.encode())
                    work.state = "completed"
                    work.ended = monotonic()
            except Exception as exc:
                with self.guard:
                    work.error = f"{type(exc).__name__}: {exc}"[:2000]
                    work.state = "failed"
                    work.ended = monotonic()
            finally:
                with self.guard:
                    work.ended = monotonic()
                    self._prune()
                    self.guard.notify_all()

    def diagnostics(self):
        with self.guard:
            self._prune()
            return dict(
                closing=self.closing,
                queued={k: len(v) for k, v in self.queues.items()},
                running={
                    k: sum(w.lane == k and w.state == "running" for w in self.jobs.values())
                    for k in self.queues
                },
                retained=len(self.jobs),
                retained_bytes=sum(w.size for w in self.jobs.values()),
                capacities=self.capacities.copy(),
            )

    def begin_close(self):
        with self.guard:
            self.closing = True
            for queue in self.queues.values():
                while queue:
                    work = self.jobs[queue.popleft()]
                    work.state, work.ended = "cancelled", monotonic()
            self.guard.notify_all()

    def close(self, timeout=300):
        self.begin_close()
        deadline = monotonic() + timeout
        for thread in self.threads:
            thread.join(max(0, deadline - monotonic()))
        if any(t.is_alive() for t in self.threads):
            raise RuntimeError("Running work is still draining; do not start a second owner")
