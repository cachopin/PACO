"""Reproducible exploratory local measurements, never production benchmarks."""

import json
import os
import platform
from pathlib import Path
from time import perf_counter

from paco.compute_example import fixture, query
from paco.shared import KnowledgeService


def memory():
    if os.name != "nt":
        import resource

        return {
            "peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            * (1 if platform.system() == "Darwin" else 1024)
        }
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t)
            for name in (
                "peak_ws",
                "ws",
                "peak_paged",
                "paged",
                "peak_nonpaged",
                "nonpaged",
                "pagefile",
                "peak_pagefile",
            )
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = ctypes.c_void_p
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(process()), ctypes.byref(counters), counters.cb
    ):
        return {"memory_unavailable": True}
    return {"rss_bytes": counters.ws, "peak_rss_bytes": counters.peak_ws}


def events_for(count):
    data = fixture()
    foundation = [
        e
        for e in data["batches"]["A"]
        if e["payload"]["id"]
        in ("e:a", "e:contract", "acme", "budget", "budget:contract", "budget:1")
    ]
    events = []
    for i in range(count):
        fact = {
            "kind": "fact",
            "id": f"benchmark:fact:{i}",
            "contract_id": "budget:contract",
            "grain_key": {"organization": "acme", "project": f"project:{i}", "period": "2026"},
            "scope": "synthetic:annual-budget",
        }
        claim = {
            "kind": "claim",
            "id": f"benchmark:claim:{i}",
            "fact_id": fact["id"],
            "subject_ref": {"kind": "entity", "id": "acme"},
            "predicate_ref": "budget",
            "value": str(-(i % 97 + 1) if i % 20 == 1 else i % 97 + 1),
            "unit": "EUR",
            "modality": "hypothetical" if i % 10 == 0 else "asserted",
            "valid_from": "2026-01-01T00:00:00Z",
            "evidence_refs": ["e:a"],
        }
        for payload in (fact, claim):
            events.append(
                {
                    "id": "event:" + payload["id"],
                    "recorded_at": "2026-01-02T00:00:00Z",
                    "transaction_id": "benchmark",
                    "idempotency_key": "event:" + payload["id"],
                    "payload": payload,
                }
            )
    return foundation, events


def measure(count, path):
    foundation, events = events_for(count)

    def writer(i):
        return {
            "id": f"benchmark-agent:{i}",
            "type": "agent",
            "agent_id": f"benchmark-agent:{i}",
            "run_id": "benchmark-run:1",
        }

    with KnowledgeService(path, request_timeout=600) as service:
        start = perf_counter()
        service.client("golden", writer(0)).learn(foundation)
        for start_index in range(0, len(events), 2000):
            service.client("golden", writer(start_index // 2000 % 4)).learn(
                events[start_index : start_index + 2000]
            )
        ingestion = perf_counter() - start
        result = {
            "facts": count,
            "events": len(foundation) + len(events),
            "ingestion_seconds": ingestion,
            "memory_after_ingestion": memory(),
            "queries": {},
        }
        for key in ("first", "repeated"):
            start = perf_counter()
            output = service.call("compute", namespace="golden", query=query(scenario=True))
            result["queries"][key] = {
                **output.timings,
                "wall_seconds": perf_counter() - start,
                "memory": memory(),
                "bounds": output.total.model_dump(),
                "backends": output.physical_plan[-1]["backends"],
            }
        additional = {
            "id": "event:benchmark:new-knowledge",
            "recorded_at": "2026-01-03T00:00:00Z",
            "transaction_id": "benchmark:append",
            "payload": {
                "kind": "entity",
                "id": "benchmark:new-knowledge",
                "label": "Unrelated later knowledge",
            },
        }
        service.client("golden", writer(1)).learn(additional)
        start = perf_counter()
        output = service.call("compute", namespace="golden", query=query(scenario=True))
        result["queries"]["after_append"] = {
            **output.timings,
            "wall_seconds": perf_counter() - start,
            "memory": memory(),
            "bounds": output.total.model_dump(),
        }
        assert all(
            q["bounds"] == result["queries"]["first"]["bounds"] for q in result["queries"].values()
        )
        return result


def run(output, *, counts=(1000, 10000), directory="work/phase05-benchmark"):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": os.environ.get("PROCESSOR_IDENTIFIER", platform.processor()),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
        },
        "distribution": "One subject; unique project grain; exact integer EUR i%97+1; "
        "10% optional hypothetical; 5% signed negative; up to four round-robin writers; "
        "1000-fact atomic batches. No dimensions or entity merges in scale fixture.",
        "method": "Single trial per size; no result cache. "
        "First includes process JIT/import costs; "
        "repeated reconstructs snapshot. "
        "Provenance instrumented regions overlap selection/path timings. "
        "RSS/peak includes interpreter, libraries and earlier measurements; "
        "not isolated allocation. Record concurrent machine load externally.",
        "measurements": [],
    }
    for count in counts:
        path = directory / f"facts-{count}.duckdb"
        if path.exists():
            raise ValueError("Benchmark file already exists; choose a fresh directory")
        print(f"Starting {count} facts", flush=True)
        result = measure(count, path)
        report["measurements"].append(result)
        Path(output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(result), flush=True)
    report["100000_facts"] = {
        "status": "not_run",
        "reason": "Exploratory gate: ingestion uses per-event SQL round trips "
        "and full-prefix replay per batch. "
        "100k needs 200006 events and exceeds the default 100M product cap "
        "for 100k x 100k nnz. "
        "Optimize local ingestion/indexing before increasing caps; "
        "no distributed storage or production scalability claim.",
    }
    if any(item["facts"] == 100000 for item in report["measurements"]):
        report["100000_facts"] = {"status": "measured", "reason": None}
    Path(output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
