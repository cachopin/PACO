# Optional embedded local models

The core has no AI dependency. Install local inference separately:

```powershell
uv sync --locked --extra local-ai --extra mcp
uv run --no-sync paco models list --registry work/phase06/registry.json
uv run --no-sync paco models doctor qwen3-4b --registry work/phase06/registry.json
```

The lock pins `llama-cpp-python==0.3.19` to the explicit official CPU wheel index
`https://abetlen.github.io/llama-cpp-python/whl/cpu`, plus `onnxruntime==1.32.0`
and `tokenizers==0.23.3`. This Windows/Python 3.11 CPU path was selected after the
0.3.38 wheel failed native initialization with illegal instruction
`0xc000001d` / WinError `-1073741795`. Other platforms are not claimed verified.
Pip installation of the wheel's local-ai extra also needs that CPU extra index;
the project uv source configuration is not embedded into wheel dependency metadata.

No Ollama, HTTP inference server, API key, account or network is required at runtime.
Provider loading uses local paths only. Acquisition and package installation may
need a network connection; neither happens implicitly during inference.

## Separately acquired weights

| Capability | Repository and revision | Weight file | Bytes | License |
|---|---|---|---:|---|
| Generative | Qwen/Qwen3-4B-GGUF, `bc640142c66e1fdd12af0bd68f40445458f3869b` | Qwen3-4B-Q4_K_M.gguf | 2497280256 | Apache-2.0 |
| Decision | MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli, `0a71e92a985b6e1ad1828cf67ce9c459639c1dca` | onnx/model.onnx | 428127016 | MIT (model card) |
| Embedding | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2, `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` | onnx/model_quint8_avx2.onnx | 118453870 | Apache-2.0 |

Weights, local tokenizers, configs and license/model cards live outside the wheel.
The acquisition manifests record SHA-256 and exact sizes, verified against upstream
LFS metadata during explicit acquisition. Qwen uses CPU, zero GPU layers, greedy
generation, seed 0, explicit ChatML non-thinking template and JSON grammar.
NLI uses ONNX CPU and paired local tokenization; labels are entailment, neutral and
contradiction, with a default uncalibrated score-margin abstention threshold of 0.20.
Embeddings use ONNX token output, masked mean pooling and normalization.

The 4B model is the evaluated baseline. Smaller generative models were considered
for latency but were not evaluated: the selected baseline met the finite development
target on the available hardware. No claim of optimal model choice is made.

## Import a local directory

Acquire the pinned files explicitly from their model repositories, retaining license
information. Place `model.onnx`, `tokenizer.json`, `config.json` for NLI; the embedding
ONNX and tokenizer/config; or the single `.gguf` for generation, in separate folders.
Each directory requires `acquisition.json`:

```json
{
  "repository": "owner/model",
  "revision": "exact-upstream-revision",
  "license": "license-identifier",
  "files": {
    "model.gguf": {"sha256": "64 lowercase hexadecimal characters", "bytes": 123}
  }
}
```

Use actual verified hashes/sizes, not the illustrative values above. Import rejects
missing files, path escape, hash/size mismatch, invalid GGUF magic, and model-ID
replacement. Model updates require a new ID/version; at most 16 registry entries.

Exact manifests used in acceptance are included in `docs/model_manifests/` for
`qwen3-4b`, `nli`, and `embedding`. Each file's `source_path` resolves under
`https://huggingface.co/{repository}/resolve/{revision}/{source_path}`. Explicitly
download those pinned files into the target directory using the manifest's local
file names, then copy the corresponding manifest there as `acquisition.json`.
Import verifies every retained weight/config/tokenizer/license/model-card file;
no generation command performs this acquisition step.

```powershell
uv run --no-sync paco models import qwen3-4b work/phase06/models/Qwen3-4B-GGUF generative --registry work/phase06/registry.json
uv run --no-sync paco models import nli work/phase06/models/multilingual-MiniLMv2-L6-mnli-xnli decision --registry work/phase06/registry.json
uv run --no-sync paco models import embedding work/phase06/models/paraphrase-multilingual-MiniLM-L12-v2 embedding --registry work/phase06/registry.json
uv run --no-sync paco semantic-example --registry work/phase06/registry.json --directory work/phase06/new-demo
```

Use a fresh demo directory: existing ledgers are never deleted or overwritten.
The demo blocks Python socket connection/DNS calls before loading providers; the
installed-wheel check repeats that path. This is runtime evidence, not an OS firewall
or proof that arbitrary native binaries cannot access a network.

Missing weights produce actionable import errors; wrong native wheels, memory/context
limits, invalid/truncated JSON and unavailable packages fail explicitly without writes.
The registry verifies file integrity, not model safety or license suitability for
every downstream use. CPU and memory measurements are in SEMANTIC_MEASUREMENTS.json.

## Persistent process reuse (Phase 06.5)
`paco service start --database shared.duckdb --registry registry.json` loads no model
until an explicit warmup or inference request. One spawned process caches providers
for all clients; default generation uses four CPU threads to leave capacity for
ledger/math. Optional `--decision-model nli --embedding-model embedding` selects
registered ONNX capabilities. Weights remain separate, verified local files; the
worker disables socket/DNS access. Model memory, load and call diagnostics are in
SERVICE_MEASUREMENTS.json. Worker failure/reset is isolated from the database, and
structured service operation works without a registry or AI packages. See SERVICE.md.
