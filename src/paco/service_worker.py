"""One reusable spawned inference process, with no ledger connection or write access API."""

import multiprocessing
import os
import socket
from threading import Lock
from time import monotonic, perf_counter
from types import SimpleNamespace

from pydantic import Field

from paco.compute_models import Model


class WorkerConfig(Model):
    registry: str | None = None
    generative_model: str = "qwen3-4b"
    decision_model: str | None = None
    embedding_model: str | None = None
    threads: int = Field(default=4, ge=1, le=16)
    context: int = Field(default=4096, ge=512, le=8192)
    max_tokens: int = Field(default=512, ge=16, le=2048)
    timeout_seconds: int = Field(default=180, ge=1, le=600)


def memory_usage():
    """Observed process working set/peak on Windows; RSS units explicit elsewhere."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                *[
                    (name, ctypes.c_size_t)
                    for name in (
                        "PeakWorkingSetSize",
                        "WorkingSetSize",
                        "QuotaPeakPagedPoolUsage",
                        "QuotaPagedPoolUsage",
                        "QuotaPeakNonPagedPoolUsage",
                        "QuotaNonPagedPoolUsage",
                        "PagefileUsage",
                        "PeakPagefileUsage",
                    )
                ],
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        if not psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            return dict(available=False)
        return dict(
            working_set_bytes=counters.WorkingSetSize,
            peak_working_set_bytes=counters.PeakWorkingSetSize,
        )
    try:
        import resource
        import sys

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return dict(peak_working_set_bytes=peak if sys.platform == "darwin" else peak * 1024)
    except ImportError:
        return dict(available=False)


def deny_network(*args, **kwargs):
    raise RuntimeError("Inference worker external network disabled")


def worker_main(connection, config):
    """Fixed local protocol; no execution of code/paths supplied by source text."""
    socket.socket.connect = deny_network
    socket.getaddrinfo = deny_network
    from paco.local_models import ModelRegistry
    from paco.local_providers import LlamaCppProvider, OnnxDecisionProvider, OnnxEmbeddingProvider
    from paco.semantic_compiler import SemanticCompiler
    from paco.semantic_models import Source

    config = WorkerConfig.model_validate(config)
    providers = {}
    loads = {}
    operations = 0

    def provider(kind):
        if kind not in providers:
            if not config.registry:
                raise ValueError(
                    "No local model registry configured; structured operations remain available"
                )
            identifier = getattr(config, kind + "_model")
            if not identifier:
                raise ValueError(f"No {kind} model configured")
            start = perf_counter()
            entry = ModelRegistry(config.registry).get(identifier)
            if kind == "generative":
                instance = LlamaCppProvider(
                    entry,
                    threads=config.threads,
                    context=config.context,
                    max_tokens=config.max_tokens,
                    deadline=min(120, config.timeout_seconds),
                )
            elif kind == "decision":
                instance = OnnxDecisionProvider(entry)
            else:
                instance = OnnxEmbeddingProvider(entry)
            providers[kind] = instance
            loads[kind] = dict(
                total_seconds=perf_counter() - start,
                native_load_seconds=instance.load_seconds,
                identity=instance.identity,
            )
        return providers[kind]

    class PinnedCompiler(SemanticCompiler):
        def checkpoint(self):
            return self.pinned_checkpoint

    try:
        while True:
            message = connection.recv()
            if message is None:
                return
            start = perf_counter()
            try:
                operation, payload = message["operation"], message["payload"]
                if operation == "model_warmup":
                    targets = payload.get("targets", ["generative"])
                    if (
                        not targets
                        or len(targets) > 3
                        or any(k not in ("generative", "decision", "embedding") for k in targets)
                    ):
                        raise ValueError("Invalid warmup targets")
                    for target in targets:
                        provider(target)
                    result = dict(warmed=targets)
                elif operation == "query_compile":
                    from paco.semantic_query import compile_query

                    result = compile_query(
                        payload["text"], payload["options"], provider("generative")
                    )
                elif operation == "semantic_compile":
                    source = Source.model_validate(payload["source"])
                    compiler = PinnedCompiler(
                        SimpleNamespace(namespace=source.namespace, writer=source.writer),
                        provider("generative"),
                        decision=provider("decision") if config.decision_model else None,
                    )
                    compiler.pinned_checkpoint = payload["checkpoint"]
                    proposal = compiler.compile(source, context=payload.get("context"))
                    result = dict(
                        proposal=proposal.model_dump(mode="json"),
                        review_digest=proposal.review_digest,
                    )
                elif operation == "model_decide":
                    result = (
                        provider("decision")
                        .decide(payload["premise"], payload["hypothesis"])
                        .model_dump()
                    )
                elif operation == "model_embed":
                    result = dict(vectors=provider("embedding").embed(payload["texts"]))
                else:
                    raise ValueError("Unknown worker operation")
                operations += 1
                connection.send(
                    dict(
                        ok=True,
                        result=result,
                        diagnostics=dict(
                            pid=os.getpid(),
                            loads=loads,
                            operations=operations,
                            elapsed_seconds=perf_counter() - start,
                            memory=memory_usage(),
                        ),
                    )
                )
            except Exception as exc:
                connection.send(
                    dict(
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}"[:2000],
                        diagnostics=dict(pid=os.getpid(), loads=loads, memory=memory_usage()),
                    )
                )
    except (EOFError, BrokenPipeError, OSError):
        return
    finally:
        for instance in providers.values():
            if hasattr(instance, "close"):
                instance.close()
        connection.close()


class InferenceProcess:
    def __init__(self, config, *, target=worker_main):
        self.config = WorkerConfig.model_validate(config)
        self.target = target
        self.guard = Lock()
        self.process = None
        self.connection = None
        self.last = {}
        self.generation = 0
        self.closed = False

    def _ensure(self):
        with self.guard:
            if self.closed:
                raise RuntimeError("Inference worker is closing")
            if self.process is None or not self.process.is_alive():
                if self.connection:
                    self.connection.close()
                if self.process:
                    self.process.join(timeout=1)
                context = multiprocessing.get_context("spawn")
                parent, child = context.Pipe()
                process = context.Process(
                    target=self.target,
                    args=(child, self.config.model_dump()),
                    name="paco-local-inference",
                    daemon=True,
                )
                process.start()
                child.close()
                self.connection, self.process = parent, process
                self.generation += 1
            return self.process, self.connection

    def execute(self, operation, payload):
        process, connection = self._ensure()
        deadline = monotonic() + self.config.timeout_seconds
        try:
            connection.send(dict(operation=operation, payload=payload))
            while not connection.poll(0.05):
                if not process.is_alive():
                    raise RuntimeError(
                        "Inference worker exited; ledger remains available; warm up to recover"
                    )
                if monotonic() >= deadline:
                    self.reset()
                    raise TimeoutError(
                        "Inference deadline exceeded; worker terminated, no ledger writes"
                    )
            response = connection.recv()
            with self.guard:
                self.last = response.get("diagnostics", {})
            if not response["ok"]:
                raise ValueError(response["error"])
            return dict(result=response["result"], worker=response["diagnostics"])
        except TimeoutError:
            raise
        except (EOFError, BrokenPipeError, OSError) as exc:
            raise RuntimeError(
                "Inference worker unavailable; ledger unaffected; warm up to recover"
            ) from exc

    def diagnostics(self):
        with self.guard:
            return dict(
                configured=bool(self.config.registry),
                pid=self.process.pid if self.process else None,
                alive=self.process.is_alive() if self.process else False,
                generation=self.generation,
                last=self.last.copy(),
            )

    def reset(self, *, closing=False):
        with self.guard:
            self.closed = closing
            if self.process:
                if self.process.is_alive():
                    self.process.terminate()
                self.process.join(timeout=10)
                if self.process.is_alive():
                    raise RuntimeError("Worker did not terminate")
            if self.connection:
                self.connection.close()
            self.process, self.connection = None, None
            self.last = {}
