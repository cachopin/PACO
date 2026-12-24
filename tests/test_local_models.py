"""Local registry integrity and advisory routing without native inference dependencies."""

import json

import pytest

from paco.local_models import ModelRegistry, file_hash
from paco.local_providers import DecisionResult, InferenceResult, grammar_schema
from paco.semantic_decision import decide_relation, rank_candidates


def manifest(directory):
    model = directory / "test.gguf"
    model.write_bytes(b"GGUFtest fixture, not a real model")
    (directory / "acquisition.json").write_text(
        json.dumps(
            dict(
                repository="test/local",
                revision="fixed",
                license="test-only",
                files={"test.gguf": dict(sha256=file_hash(model), bytes=model.stat().st_size)},
            )
        ),
        encoding="utf-8",
    )


def test_registry_integrity_and_collision(tmp_path):
    manifest(tmp_path)
    registry = ModelRegistry(tmp_path / "registry.json")
    entry = registry.import_directory("test", tmp_path, "generative")
    assert registry.get("test") == entry
    assert registry.import_directory("test", tmp_path, "generative") == entry
    (tmp_path / "test.gguf").write_bytes(b"GGUFtampered")
    with pytest.raises(ValueError, match="integrity mismatch"):
        registry.get("test")
    with pytest.raises(ValueError, match="not registered"):
        registry.get("missing")


def test_registry_rejects_path_escape(tmp_path):
    manifest(tmp_path)
    path = tmp_path / "acquisition.json"
    data = json.loads(path.read_text())
    data["files"]["../outside.gguf"] = data["files"].pop("test.gguf")
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="outside imported"):
        ModelRegistry(tmp_path / "registry.json").import_directory("test", tmp_path, "generative")


def test_grammar_bounds_remain_in_pydantic_schema():
    from paco.semantic_models import Extraction

    schema = Extraction.model_json_schema()
    simplified = grammar_schema(schema)
    assert "maxItems" in schema["properties"]["atoms"]
    assert "maxItems" not in simplified["properties"]["atoms"]


class Decision:
    identity = "controlled-decision-test"

    def __init__(self, label):
        self.label = label

    def decide(self, premise, hypothesis):
        return DecisionResult(label=self.label, seconds=0, tokens=1)


class Generator:
    identity = "controlled-generator-test"

    def __init__(self):
        self.calls = 0

    def generate(self, *args):
        self.calls += 1
        return InferenceResult(provider=self.identity, output={"label": "neutral"})


def test_specialized_routing_and_abstention():
    generator = Generator()
    result = decide_relation(
        "premise", "hypothesis", decision=Decision("entailment"), generative=generator
    )
    assert result["avoided_generative_calls"] == 1 and generator.calls == 0
    result = decide_relation(
        "premise", "hypothesis", decision=Decision("abstain"), generative=generator
    )
    assert result["label"] == "neutral" and generator.calls == 1
    assert (
        decide_relation("premise", "hypothesis", decision=Decision("neutral"))["label"] == "abstain"
    )


def test_embedding_candidates_do_not_merge():
    class Embedding:
        def embed(self, texts):
            return [[1, 0], [1, 0], [0, 1]]

    result = rank_candidates("budget", {"a": "budget", "b": "staff"}, Embedding())
    assert [r["id"] for r in result] == ["a", "b"]
    assert all(r["status"] == "candidate_only" for r in result)
