"""Optional local generation. Write disposable captures outside the source tree."""

import json
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from paco.local_models import ModelRegistry
from paco.local_providers import LlamaCppProvider
from paco.semantic_compiler import SemanticCompiler
from paco.service_worker import WorkerConfig
from paco.shared import KnowledgeService

ROOT = Path(__file__).parent
D = Path("work/feasibility")


class Frame(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["report", "correction", "question", "possibility", "other"]
    identifier: str
    origin: str
    recipient: str
    amount: str
    unit: str
    year: str
    relation: str


PROMPT = (
    "Extract one event. mode is report for a factual statement, correction for an "
    "explicit revision, question for a question, possibility for a hypothetical, other "
    "if unclear. Copy exact substrings only. identifier is the event code, origin the "
    "initiating organization, recipient the receiving organization, amount digits "
    "including original separators, unit the literal unit, year the four digit year, "
    "relation the verb phrase. Keep company suffixes. Use empty strings for missing "
    "fields. Do not invent missing information."
)


def run():
    D.mkdir(exist_ok=True, parents=True)
    model = LlamaCppProvider(
        ModelRegistry("work/phase06/registry.json").get(WorkerConfig().generative_model),
        threads=4,
        max_tokens=384,
    )
    cases = json.loads((ROOT / "cases.json").read_text())
    with KnowledgeService(":memory:") as s:
        client = s.client("trial", dict(type="human", id="operator"))
        compiler = SemanticCompiler(client, model)
        for i in [-1, *range(len(cases))]:
            t = time.perf_counter()
            text = cases[max(i, 0)][1]
            try:
                if i < 0:
                    stamp = "2026-01-01T00:00:00Z"
                    out = compiler.compile(
                        dict(
                            id="case",
                            namespace="trial",
                            text=text,
                            language="en",
                            writer=client.writer,
                            recorded_at=stamp,
                            observed_at=stamp,
                        )
                    ).model_dump(mode="json")
                else:
                    out = model.generate(
                        PROMPT, dict(document=text), Frame.model_json_schema()
                    ).model_dump(mode="json", exclude={"raw"})
            except (ValueError, RuntimeError) as e:
                out = dict(error=str(e))
            out["wall"] = time.perf_counter() - t
            out["document"] = text
            (D / f"{i}.json").write_text(json.dumps(out))
            print(i, round(out["wall"], 2), out.get("error", "ok"), flush=True)
    model.close()


if __name__ == "__main__":
    run()
