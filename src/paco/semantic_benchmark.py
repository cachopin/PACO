"""Frozen synthetic bilingual development/held-out evaluation using real local providers."""

import json
import platform
import socket
from importlib.resources import files
from pathlib import Path
from time import perf_counter

from paco.local_models import ModelRegistry
from paco.local_providers import LlamaCppProvider, OnnxDecisionProvider
from paco.semantic_compiler import SemanticCompiler
from paco.shared import KnowledgeService


def deny_network(*args, **kwargs):
    raise RuntimeError("External network disabled for semantic acceptance")


class RecordingProvider:
    def __init__(self, provider):
        self.provider = provider
        self.identity = provider.identity
        self.last = None

    def generate(self, *args):
        self.last = self.provider.generate(*args)
        return self.last


def run(registry_path, output, *, split="heldout", model="qwen3-4b"):
    socket.socket.connect = deny_network
    socket.getaddrinfo = deny_network
    registry = ModelRegistry(registry_path)
    rows = json.loads(
        files("paco").joinpath("fixtures/semantic_messages.json").read_text(encoding="utf-8")
    )
    selected = [r for r in rows if r["split"] == split]
    model_provider = LlamaCppProvider(registry.get(model), max_tokens=512)
    provider = RecordingProvider(model_provider)
    decision = OnnxDecisionProvider(registry.get("nli"))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    cache = output.parent / (output.stem + "-cache")
    writer = dict(type="agent", id="benchmark", agent_id="benchmark", run_id=split)
    results = []
    counts = dict(
        entity_tp=0,
        entity_fp=0,
        entity_fn=0,
        fact_tp=0,
        fact_fp=0,
        fact_fn=0,
        modality_correct=0,
        modality_total=0,
        numeric_correct=0,
        numeric_total=0,
        failures=0,
        cache_hits=0,
        relationship_correct=0,
        relationship_total=0,
    )
    with KnowledgeService(":memory:") as service:
        client = service.client("default", writer)
        compiler = SemanticCompiler(client, provider, cache=cache)
        reuse = SemanticCompiler(client, None, provider_identity=provider.identity, cache=cache)
        for row in selected:
            source = dict(
                id=row["id"],
                text=row["text"],
                language=row["language"],
                writer=writer,
                observed_at="2026-12-08T00:00:00+00:00",
                recorded_at="2026-12-08T00:00:00+00:00",
            )
            provider.last = None
            start = perf_counter()
            result = dict(id=row["id"], truth=row, proposal=None, error=None)
            predicted_entities = set()
            predicted_facts = set()
            try:
                proposal = compiler.compile(source)
                result["proposal"] = proposal.model_dump(mode="json")
                predicted_entities = set(proposal.extraction.entities)
                for atom in proposal.extraction.atoms:
                    if atom.amount is not None:
                        amount = proposal.amounts[atom.amount]
                        predicted_facts.add(
                            (atom.subject, str(amount.value), amount.unit, atom.modality)
                        )
                        counts["numeric_total"] += 1
                        counts["numeric_correct"] += int(
                            any(
                                str(amount.value) == f[1] and amount.unit == f[2]
                                for f in row["facts"]
                            )
                        )
                        for expected in row["facts"]:
                            if atom.subject == expected[0] and str(amount.value) == expected[1]:
                                counts["modality_total"] += 1
                                counts["modality_correct"] += int(atom.modality == expected[3])
                    elif atom.object is not None:
                        counts["relationship_correct"] += int(
                            [atom.subject, atom.object] in row["relations"]
                        )
                # Configuration B reuses A's frozen outputs, measuring added NLI cost only.
                checks = []
                for atom in proposal.extraction.atoms:
                    value = (
                        proposal.amounts[atom.amount].text
                        if atom.amount is not None
                        else atom.object or ""
                    )
                    hypothesis = f"{atom.subject} {atom.predicate} {value}"
                    checks.append(
                        dict(
                            hypothesis=hypothesis,
                            **decision.decide(atom.quote, hypothesis).model_dump(),
                        )
                    )
                result["nli_added_checks"] = checks
                repeated = reuse.compile(source)
                counts["cache_hits"] += int(
                    repeated.route == "exact-cache" and repeated.inference_calls == 0
                )
                result["reuse"] = dict(
                    route=repeated.route, inference_calls=repeated.inference_calls
                )
            except Exception as exc:
                counts["failures"] += 1
                result["error"] = f"{type(exc).__name__}: {exc}"
            actual_entities = set(row["entities"])
            actual_facts = {tuple(f) for f in row["facts"]}
            for kind, predicted, actual in [
                ("entity", predicted_entities, actual_entities),
                ("fact", predicted_facts, actual_facts),
            ]:
                counts[kind + "_tp"] += len(predicted & actual)
                counts[kind + "_fp"] += len(predicted - actual)
                counts[kind + "_fn"] += len(actual - predicted)
            counts["relationship_total"] += len(row["relations"])
            result["inference"] = provider.last.model_dump() if provider.last else None
            result["wall_seconds"] = perf_counter() - start
            results.append(result)
            output.write_text(
                json.dumps(
                    dict(split=split, counts=counts, results=results), ensure_ascii=False, indent=2
                ),
                encoding="utf-8",
            )
            print(
                json.dumps(
                    dict(
                        id=row["id"],
                        error=result["error"],
                        completed=len(results),
                        total=len(selected),
                    )
                ),
                flush=True,
            )
    metrics = {}
    for kind in ("entity", "fact"):
        tp, fp, fn = (counts[kind + "_" + suffix] for suffix in ("tp", "fp", "fn"))
        metrics[kind + "_precision"] = tp / (tp + fp) if tp + fp else 0
        metrics[kind + "_recall"] = tp / (tp + fn) if tp + fn else 0
        metrics[kind + "_f1"] = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0
    inference = [r["inference"] for r in results if r["inference"]]
    report = dict(
        split=split,
        counts=counts,
        metrics=metrics,
        results=results,
        runtime=dict(
            python=platform.python_version(),
            platform=platform.platform(),
            cpu_threads=8,
            gpu_layers=0,
            model=provider.identity,
            load_seconds=model_provider.load_seconds,
            network="socket connect and DNS denied before model loading",
        ),
        totals=dict(
            calls=model_provider.calls,
            input_tokens=sum(r["input_tokens"] for r in inference),
            generated_tokens=sum(r["generated_tokens"] for r in inference),
            inference_seconds=sum(r["seconds"] for r in inference),
        ),
        comparison="A: real generation. B: same frozen A outputs + measured NLI checks, "
        "not independent regeneration. C: exact cache, providers disabled.",
    )
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    model_provider.close()
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--split", choices=["dev", "heldout"], default="heldout")
    args = parser.parse_args()
    report = run(args.registry, args.output, split=args.split)
    print(json.dumps({key: report[key] for key in ("counts", "metrics", "totals")}, indent=2))
