"""Serial subprocess benchmark protocol and deterministic domain-independent fixtures."""

import json
from pathlib import Path

GRAIN = ["organization", "project", "period"]
SCOPE = "synthetic:annual-budget"
VALID = "2026-02-01T00:00:00Z"


def make_dataset(count, graph=False):
    from paco.compute_benchmark import events_for

    base, _ = events_for(0)

    def event(payload, day=1, agent=None):
        writer = (
            {"id": "benchmark:foundation", "type": "human"}
            if agent is None
            else {
                "id": f"benchmark:agent:{agent}",
                "type": "agent",
                "agent_id": f"benchmark:agent:{agent}",
                "run_id": "controlled:1",
            }
        )
        return {
            "id": "event:" + payload["id"],
            "recorded_at": f"2026-01-{day:02d}T00:00:00Z",
            "transaction_id": "controlled",
            "namespace": "golden",
            "writer": writer,
            "idempotency_key": "event:" + payload["id"],
            "payload": payload,
        }

    foundation = [event(e["payload"]) for e in base]
    path = []
    if graph:

        def entity(key, kind):
            foundation.append(
                event({"kind": "entity", "id": key, "label": key, "type_candidate": kind})
            )

        for key in ("region", "parent_link", "hq_link", "city_link", "country_link", "region_link"):
            foundation.append(
                event(
                    {
                        "kind": "concept",
                        "id": key,
                        "label": key,
                        "concept_kind": "dimension" if key == "region" else "relation",
                        "status": "confirmed",
                    }
                )
            )
        for i in range(3):
            entity(f"region:{i}", "region")
        for i in range(5):
            entity(f"country:{i}", "country")
        for i in range(10):
            entity(f"city:{i}", "city")
        for i in range(20):
            entity(f"office:{i}", "office")
        for i in range(100):
            for key in (f"org:{i}", f"org:{i}:alias", f"parent:{i}:a", f"parent:{i}:b"):
                entity(key, "organization")
            foundation.append(
                event(
                    {
                        "kind": "identity",
                        "id": f"identity:{i}",
                        "left": f"org:{i}",
                        "right": f"org:{i}:alias",
                        "relation": "same_as",
                        "evidence_refs": ["e:a"],
                    }
                )
            )

        def edge(key, a, p, b, valid_from="2026-01-01T00:00:00Z", valid_to=None):
            foundation.append(
                event(
                    {
                        "kind": "relation",
                        "id": key,
                        "subject_ref": {"kind": "entity", "id": a},
                        "predicate_ref": p,
                        "object_ref": {"kind": "entity", "id": b},
                        "modality": "asserted",
                        "valid_from": valid_from,
                        "valid_to": valid_to,
                        "evidence_refs": ["e:a"],
                    }
                )
            )

        for i in range(100):
            for suffix in ("a", "b"):
                if i % 10:
                    edge(
                        f"parent:{i}:{suffix}:edge",
                        f"org:{i}",
                        "parent_link",
                        f"parent:{i}:{suffix}",
                    )
                edge(f"hq:{i}:{suffix}", f"parent:{i}:{suffix}", "hq_link", f"office:{i // 5}")
        for i in range(20):
            edge(f"city:edge:{i}", f"office:{i}", "city_link", f"city:{i % 10}")
        for i in range(10):
            edge(f"country:edge:{i}", f"city:{i}", "country_link", f"country:{i % 5}")
        for i in range(5):
            edge(
                f"region:edge:{i}",
                f"country:{i}",
                "region_link",
                f"region:{i % 3}",
                valid_to="2026-01-20T00:00:00Z" if i == 4 else None,
            )
        edge(
            "region:later",
            "country:4",
            "region_link",
            "region:2",
            valid_from="2026-01-20T00:00:00Z",
        )
        edge("region:overlap", "country:0", "region_link", "region:2")
        path = [
            {"predicate_ref": p, "direction": "forward", "domain": a, "range": b}
            for p, a, b in (
                ("parent_link", "organization", "organization"),
                ("hq_link", "organization", "office"),
                ("city_link", "office", "city"),
                ("country_link", "city", "country"),
                ("region_link", "country", "region"),
            )
        ]
    facts = []
    prefix = []
    for i in range(count):
        subject = (f"org:{i % 100}:alias" if i % 2 else f"org:{i % 100}") if graph else "acme"
        value = -(i % 97 + 1) if i % 20 == 1 else i % 97 + 1
        modality = "hypothetical" if i % 10 == 0 else "asserted"
        f = {
            "kind": "fact",
            "id": f"benchmark:fact:{i}",
            "contract_id": "budget:contract",
            "grain_key": {"organization": subject, "project": f"project:{i}", "period": "2026"},
            "scope": SCOPE,
        }
        claim = {
            "kind": "claim",
            "id": f"benchmark:claim:{i}",
            "fact_id": f["id"],
            "subject_ref": {"kind": "entity", "id": subject},
            "predicate_ref": "budget",
            "value": str(value),
            "unit": "EUR",
            "modality": modality,
            "valid_from": "2026-01-01T00:00:00Z",
            "evidence_refs": ["e:a"],
        }
        records = [f, claim]
        if graph and i % 50 == 1:
            corrected = {
                **claim,
                "id": f"benchmark:corrected:{i}",
                "value": str(value + 7),
                "valid_from": "2026-01-15T00:00:00Z",
            }
            records += [
                corrected,
                {
                    "kind": "revision",
                    "id": f"benchmark:revision:{i}",
                    "fact_id": f["id"],
                    "supersedes": [claim["id"]],
                    "replacement_id": corrected["id"],
                    "evidence_refs": ["e:contract"],
                },
            ]
        if graph and i % 100 == 3:
            records.append({**claim, "id": f"benchmark:conflict:{i}", "value": str(value + 17)})
        target = prefix if graph and i < 32 else facts
        target.extend(event(p, day=2, agent=i % 4) for p in records)
    if graph:
        foundation += prefix
        anchor = foundation[-1]["id"]
        for payload in (
            {
                "kind": "concept_version",
                "id": "region:meaning:1",
                "concept_id": "region",
                "version": 1,
                "category": "dimension",
                "definition": "Reviewed finite geographical grouping; overlaps preserved",
                "scope": "synthetic:region",
                "grain": GRAIN,
                "value_kind": "entity",
                "evidence_refs": ["e:contract"],
            },
            {
                "kind": "definition",
                "id": "region:definition:1",
                "family_id": "region:dimension",
                "version": 1,
                "definition_kind": "dimension",
                "concept_version_id": "region:meaning:1",
                "predicate_ref": "region",
                "relation_path": path,
                "support_fact_ids": [f"benchmark:fact:{i}" for i in range(min(32, count))],
                "source_checkpoint_id": anchor,
                "valid_at": VALID,
                "evidence_refs": ["e:a", "e:contract"],
            },
            {
                "kind": "definition_decision",
                "id": "region:approval",
                "definition_id": "region:definition:1",
                "state": "accepted",
                "rationale": "Explicit synthetic path approval",
                "evidence_refs": ["e:contract"],
            },
        ):
            foundation.append(event(payload, day=2))
    q = {
        "namespace": "golden",
        "measure": {"id": "budget:1"},
        "contract_id": "budget:contract",
        "grain": GRAIN,
        "valid_at": VALID,
        "economic_assumption": "distinct_facts",
        "modalities": ["asserted", "verified", "hypothetical"],
        "hypothetical_policy": "optional",
        "dimensions": ["region:definition:1"] if graph else [],
    }
    return {
        "facts": count,
        "graph": graph,
        "events": foundation + facts,
        "query": q,
        "sizes": {
            "events": len(foundation) + len(facts),
            "facts": count,
            **{
                k: sum(e["payload"]["kind"] == k for e in foundation + facts)
                for k in ("entity", "identity", "relation", "claim", "revision")
            },
        },
    }


def oracle(events, query):
    """Independent Python sets and integer alternatives, no PACO snapshots/kernels."""
    records = {}
    for event in events:
        p = event["payload"]
        records.setdefault(p["kind"], {})[p["id"]] = p

    def active(p):
        return (
            p.get("valid_from") is not None
            and p["valid_from"] <= query["valid_at"]
            and (p.get("valid_to") is None or query["valid_at"] < p["valid_to"])
        )

    claims = records["claim"]
    suppressed = {
        old
        for r in records.get("revision", {}).values()
        if active(claims[r["replacement_id"]])
        for old in r["supersedes"]
    }
    parents = {e: e for e in records["entity"]}

    def root(e):
        while parents[e] != e:
            e = parents[e]
        return e

    removed = {
        p["target_id"]
        for p in records.get("retraction", {}).values()
        if p["target_kind"] == "identity"
    }
    for p in records.get("identity", {}).values():
        if p["relation"] == "same_as" and p["id"] not in removed:
            a, b = root(p["left"]), root(p["right"])
            parents[max(a, b)] = min(a, b)
    selected = {}
    for p in claims.values():
        if p["id"] not in suppressed and active(p):
            selected.setdefault(p["fact_id"], []).append(p)
    adjacency = {}
    for p in records.get("relation", {}).values():
        if active(p):
            adjacency.setdefault(p["predicate_ref"], {}).setdefault(
                root(p["subject_ref"]["id"]), set()
            ).add(root(p["object_ref"]["id"]))
    rows = {}
    membership = set()
    total = [0, 0]
    for fid, group in selected.items():
        lows = []
        highs = []
        for c in group:
            v = int(c["value"])
            lows.append(min(0, v) if c["modality"] == "hypothetical" else v)
            highs.append(max(0, v) if c["modality"] == "hypothetical" else v)
        lo, hi = min(lows), max(highs)
        total[0] += lo
        total[1] += hi
        members = {root(c["subject_ref"]["id"]) for c in group}
        if query["dimensions"]:
            for predicate in ("parent_link", "hq_link", "city_link", "country_link", "region_link"):
                members = {b for a in members for b in adjacency.get(predicate, {}).get(a, ())}
            buckets = members or {"__unknown__"}
        else:
            buckets = {"__total__"}
        for bucket in buckets:
            target = rows.setdefault(bucket, [0, 0])
            target[0] += lo
            target[1] += hi
            membership.add((fid, bucket))
    return rows, tuple(total), membership


def worker(spec):
    import gc
    import time

    import paco.ledger
    from paco.compute_benchmark import memory
    from paco.compute_models import ComputeQuery
    from paco.ledger import Paco

    source = json.loads(Path(spec["dataset"]).read_text())
    events = source["events"]
    expected, total, membership = oracle(events, source["query"])
    qvalues = dict(source["query"])
    if spec["revision"] == "after":
        qvalues["provenance_mode"] = "summary"
    q = ComputeQuery.model_validate(qvalues)

    def verify(result, db, reference_members=True):
        assert (int(result.total.lower), int(result.total.upper)) == total
        actual = {}
        for row in result.rows:
            key = next(iter(row.coordinates.values())) if row.coordinates else "__total__"
            actual[key] = [int(row.bounds.lower), int(row.bounds.upper)]
        assert actual == expected, (actual, expected)
        if reference_members:
            if spec["revision"] == "before":
                observed = {
                    (f, next(iter(r.coordinates.values())) if r.coordinates else "__total__")
                    for r in result.rows
                    for f in r.fact_ids
                }
            else:
                plan = next(reversed(db._operators.values()))["numeric"]
                observed = {
                    (
                        plan["incidence"].axes[0].labels[f],
                        json.loads(plan["bucket_ids"][b])[0] if source["graph"] else "__total__",
                    )
                    for f, b in plan["incidence"].entries
                }
            assert observed == membership

    output = {
        "engine_source": paco.ledger.__file__,
        "revision": spec["revision"],
        "repetition": spec["repetition"],
        "sizes": source["sizes"],
        "mode": "full" if spec["revision"] == "before" else "summary",
        "queries": {},
    }
    start = time.perf_counter()
    with Paco(spec["database"], namespace="golden") as db:
        t = time.perf_counter()
        db.learn(events)
        output["ingestion_seconds"] = time.perf_counter() - t
        output["events_per_second"] = len(events) / output["ingestion_seconds"]
        output["facts_per_second"] = source["facts"] / output["ingestion_seconds"]
        output["memory_after_ingestion"] = memory()
        for label in ("cold_no_query_cache_or_JIT", "warm_1", "warm_2", "warm_3"):
            t = time.perf_counter()
            result = db.compute(q)
            elapsed = time.perf_counter() - t
            verify(result, db, label == "cold_no_query_cache_or_JIT")
            output["queries"][label] = {
                "wall_seconds": elapsed,
                "timings": result.timings,
                "memory": memory(),
            }
        output["checkpoint"] = result.checkpoint
        for label, day, payload in (
            (
                "after_unrelated_write",
                3,
                {
                    "kind": "entity",
                    "id": "controlled:unrelated",
                    "label": "Later unrelated knowledge",
                },
            ),
            (
                "after_relevant_write",
                4,
                {
                    "kind": "claim",
                    "id": "controlled:conflict",
                    "fact_id": "benchmark:fact:3",
                    "subject_ref": next(
                        e["payload"]["subject_ref"]
                        for e in events
                        if e["payload"]["id"] == "benchmark:claim:3"
                    ),
                    "predicate_ref": "budget",
                    "value": "101",
                    "unit": "EUR",
                    "modality": "asserted",
                    "valid_from": "2026-01-01T00:00:00Z",
                    "evidence_refs": ["e:a"],
                },
            ),
        ):
            new = {
                "id": "event:" + payload["id"],
                "transaction_id": "controlled:append",
                "namespace": "golden",
                "writer": {"id": "reviewer", "type": "human"},
                "recorded_at": f"2026-01-{day:02d}T00:00:00Z",
                "payload": payload,
            }
            t = time.perf_counter()
            db.learn(new)
            write_time = time.perf_counter() - t
            events.append(new)
            expected, total, membership = oracle(events, source["query"])
            t = time.perf_counter()
            result = db.compute(q)
            elapsed = time.perf_counter() - t
            verify(result, db)
            output["queries"][label] = {
                "wall_seconds": elapsed,
                "write_seconds": write_time,
                "timings": result.timings,
                "memory": memory(),
            }
        if spec["revision"] == "after" and source["facts"] <= 10000:
            qfull = q.model_copy(update={"provenance_mode": "full"})
            t = time.perf_counter()
            try:
                full = db.compute(qfull)
                elapsed = time.perf_counter() - t
                assert full.total == result.total
                output["full_provenance_query"] = {
                    "status": "ok",
                    "wall_seconds": elapsed,
                    "nodes": full.context["provenance_nodes"],
                    "memory": memory(),
                }
            except ValueError as exc:
                if "cap" not in str(exc):
                    raise
                output["full_provenance_query"] = {
                    "status": "blocked_by_default_limit",
                    "error": str(exc),
                    "wall_seconds": time.perf_counter() - t,
                }
        output["reference_numerical_and_membership_parity"] = True
    output["database_bytes"] = Path(spec["database"]).stat().st_size
    gc.collect()
    # Storage-cold reopen, but process/JIT warm: reported separately.
    with Paco(spec["database"], read_only=True, namespace="golden") as db:
        t = time.perf_counter()
        result = db.compute(q)
        output["reopen_query_seconds"] = time.perf_counter() - t
        assert (int(result.total.lower), int(result.total.upper)) == total
    output["worker_seconds"] = time.perf_counter() - start
    Path(spec["result"]).write_text(json.dumps(output, indent=2))
    return output


def run(directory, baseline_source, *, repetitions=3):
    import os
    import platform
    import subprocess
    import sys
    import time

    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "method": "Serial independent subprocesses, no concurrent regression suites. "
        "Direct Paco SDK, one atomic typed batch. "
        "Timings exclude fixture generation and independent oracle checks. "
        "Cold query after ingest includes JIT; storage is warm. "
        "Reopen is storage-cold/process-warm. "
        "Baseline/optimized full compare at feasible scales. "
        "Optimized summary explicitly defers proofs. "
        "Summary repeats rerun sparse kernels over cached input operators; "
        "result rows are never cached. "
        "RSS includes Python/libraries; peaks are per-worker process, not allocation deltas.",
        "hardware": {
            "platform": platform.platform(),
            "processor": os.environ.get("PROCESSOR_IDENTIFIER"),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
        },
        "trials": [],
        "repetitions": repetitions,
    }
    module = Path(__file__).resolve()
    driver = directory / "driver.py"
    driver.write_text(
        "import sys,json,time,importlib.util\n"
        "spec=json.loads(open(sys.argv[1]).read())\n"
        "sys.path.insert(0,spec['source'])\n"
        "modspec=importlib.util.spec_from_file_location('controlled_driver',spec['module'])\n"
        "m=importlib.util.module_from_spec(modspec)\n"
        "modspec.loader.exec_module(m)\n"
        "m.worker(spec)\n"
    )
    current_source = str(module.parents[1])
    jobs = [("before", 1000, False)]
    jobs += [("after", n, g) for n in (1000, 10000, 100000) for g in (False, True)]
    for revision, count, graph in jobs:
        dataset = directory / f"dataset-{count}-{int(graph)}.json"
        if not dataset.exists():
            dataset.write_text(json.dumps(make_dataset(count, graph), separators=(",", ":")))
        for repetition in range(repetitions):
            name = f"{revision}-{count}-{'graph' if graph else 'simple'}-{repetition}"
            spec = {
                "module": str(module),
                "source": str(baseline_source) if revision == "before" else current_source,
                "dataset": str(dataset),
                "revision": revision,
                "repetition": repetition,
                "database": str(directory / (name + ".duckdb")),
                "result": str(directory / (name + ".json")),
            }
            path = directory / (name + "-spec.json")
            path.write_text(json.dumps(spec))
            print("Starting " + name, flush=True)
            t = time.perf_counter()
            process = subprocess.run(
                [sys.executable, "-I", str(driver), str(path)],
                capture_output=True,
                text=True,
                timeout=240,
            )
            if process.returncode:
                report["trials"].append({"name": name, "error": process.stderr, "status": "failed"})
                (directory / "report.json").write_text(json.dumps(report, indent=2))
                raise RuntimeError(process.stderr)
            value = json.loads(Path(spec["result"]).read_text())
            value["process_wall_seconds"] = time.perf_counter() - t
            report["trials"].append(value)
            (directory / "report.json").write_text(json.dumps(report, indent=2))
            print(
                json.dumps(
                    {
                        "finished": name,
                        "ingest_s": value["ingestion_seconds"],
                        "warm_s": value["queries"]["warm_3"]["wall_seconds"],
                    }
                ),
                flush=True,
            )
    report["not_run"] = {
        "baseline_10000_ingestion": "Previous 570.558 s exploratory trial; "
        "controlled budget excludes three 10-minute ingestion trials.",
        "baseline_100000": "Original nnz-product/provenance limits and slow ingestion; "
        "no successful run claimed.",
        "1000000": "At least 2000006 events exceed the 500000-event namespace budget; "
        "no allocation attempted.",
    }
    (directory / "report.json").write_text(json.dumps(report, indent=2))
    return report
