"""Admission, deadlines and cancellation are explicit, not rollback promises."""

from threading import Event
from time import sleep

import pytest

from paco.service_jobs import JobRequest, JobStore


def test_independent_lanes_bounded_admission_timeout_cancel_retry():
    started, release = Event(), Event()

    def handler(request):
        if request.operation == "model_warmup":
            started.set()
            assert release.wait(5)
        return {"id": request.id}

    jobs = JobStore(handler, inference_capacity=1)
    try:
        first = JobRequest(id="first", operation="model_warmup")
        jobs.submit(first, "inference")
        assert started.wait(2)
        assert jobs.wait("default", "first", 0.01).state == "running"
        assert jobs.cancel("default", "first").cancellation == "running_work_not_interrupted"
        queued = JobRequest(id="queued", operation="model_warmup")
        assert jobs.submit(queued, "inference").state == "queued"
        assert (
            jobs.submit(JobRequest(id="excess", operation="model_warmup"), "inference").state
            == "rejected"
        )
        assert jobs.cancel("default", "queued").state == "cancelled"
        jobs.submit(JobRequest(id="read", operation="recall"), "deterministic")
        assert jobs.wait("default", "read", 2).state == "completed"
        assert jobs.submit(first, "inference").state == "running"
        with pytest.raises(ValueError, match="collision"):
            jobs.submit(first.model_copy(update={"arguments": {"different": True}}), "inference")
        release.set()
        assert jobs.wait("default", "first", 2).state == "completed"
    finally:
        release.set()
        jobs.close()


def test_retention_failures_namespace_and_shutdown():
    def handler(request):
        if request.id == "failure":
            raise ValueError("controlled failure")
        return "ok"

    jobs = JobStore(handler, retention_count=2, retention_seconds=0.1)
    try:
        for namespace in ("one", "two"):
            jobs.submit(
                JobRequest(id="same", namespace=namespace, operation="recall"), "deterministic"
            )
            assert jobs.wait(namespace, "same", 1).result == "ok"
        jobs.submit(JobRequest(id="failure", operation="recall"), "deterministic")
        assert jobs.wait("default", "failure", 1).state == "failed"
        sleep(0.11)
        with pytest.raises(ValueError, match="expired"):
            jobs.status("default", "failure")
        jobs.begin_close()
        assert jobs.submit(JobRequest(operation="recall"), "deterministic").state == "rejected"
    finally:
        jobs.close()
