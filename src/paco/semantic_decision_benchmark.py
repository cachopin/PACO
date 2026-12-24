"""Paired actual generative/specialized NLI and optional bilingual retrieval checks."""

import json
import socket
from pathlib import Path
from time import perf_counter

from paco.local_models import ModelRegistry
from paco.local_providers import LlamaCppProvider, OnnxDecisionProvider, OnnxEmbeddingProvider
from paco.semantic_benchmark import deny_network
from paco.semantic_decision import decide_relation, rank_candidates

PAIRS = [
    ("ACME has a budget of 100 euros.", "ACME has a budget.", "entailment"),
    ("ACME has no budget.", "ACME has a budget.", "contradiction"),
    ("ACME has a budget.", "Pablo works for ACME.", "neutral"),
    ("ACME tiene un presupuesto de 100 euros.", "ACME tiene presupuesto.", "entailment"),
    ("ACME no tiene presupuesto.", "ACME tiene presupuesto.", "contradiction"),
    ("ACME tiene presupuesto.", "Pablo trabaja para ACME.", "neutral"),
    ("Alice works at Orion.", "Alice is employed by Orion.", "entailment"),
    ("Alice never worked for Orion.", "Alice works for Orion.", "contradiction"),
    ("Alice works for Orion.", "Alice lives in Madrid.", "neutral"),
    ("Pablo trabaja en ACME.", "Pablo es empleado de ACME.", "entailment"),
    ("Pablo nunca ha trabajado en ACME.", "Pablo trabaja en ACME.", "contradiction"),
    ("Pablo trabaja en ACME.", "Pablo vive en Madrid.", "neutral"),
]


def run(registry_path, output):
    socket.socket.connect = deny_network
    socket.getaddrinfo = deny_network
    registry = ModelRegistry(registry_path)
    gen = LlamaCppProvider(registry.get("qwen3-4b"), max_tokens=128)
    nli = OnnxDecisionProvider(registry.get("nli"))
    embedding = OnnxEmbeddingProvider(registry.get("embedding"))
    rows = []
    for premise, hypothesis, truth in PAIRS:
        baseline = decide_relation(premise, hypothesis, generative=gen)
        start = perf_counter()
        routed = decide_relation(premise, hypothesis, decision=nli, generative=gen)
        rows.append(
            dict(
                premise=premise,
                hypothesis=hypothesis,
                truth=truth,
                baseline=baseline,
                routed=routed,
                routed_wall_seconds=perf_counter() - start,
            )
        )
    retrieval = rank_candidates(
        "presupuesto para sostenibilidad",
        {
            "budget": "sustainability budget",
            "logistics": "shipping and logistics costs",
            "staff": "employee headcount",
        },
        embedding,
    )
    result = dict(
        pairs=rows,
        generative_baseline_correct=sum(r["baseline"]["label"] == r["truth"] for r in rows),
        routed_correct=sum(r["routed"]["label"] == r["truth"] for r in rows),
        generative_calls=gen.calls,
        avoided_calls=sum(r["routed"]["avoided_generative_calls"] for r in rows),
        embedding_candidates=retrieval,
        models=dict(generative=gen.identity, decision=nli.identity, embedding=embedding.identity),
        note="12 fixed sanity pairs; uncalibrated scores, no general accuracy claim. "
        "Fallback calls are measured.",
    )
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    gen.close()
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.registry, args.output), ensure_ascii=False))
