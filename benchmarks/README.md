# PACO | Replaying a negative result

The original benchmark code is covered by the repository's [MIT License](../LICENSE). External datasets and model weights are excluded.
From the PACO root with Python 3.11 and uv, install the locked core with
`uv sync --locked --no-dev` in a fresh environment. In an existing installation
use the installed interpreter directly. Run `python benchmarks/replay.py`.
The replay has no network, weights, credentials or private document dependency.
It uses the PACO package in this repository. Outputs go to work/feasibility.
Run normally with assertions enabled. Use a single local process.

## Demonstration in 90 seconds

1. Inspect feasibility/captures/-1.json and 0.json. The same fictional sentence
   becomes two incomplete statements and one role-bearing frame respectively.
2. Run replay.py. Rows 0 and 1 still total 240000. Row 3 adds a second ID.
   Row 4 exposes a missed conflict. Row 12 shows a retained conflict.
3. Compare actual and oracle in feasibility/results.json. End with the
   production synthetic fixture: optional and contradictory amounts, retry
   and historical replay. These are separate experiments.

## Evidence classes

| Class | Material | Reproduction boundary |
|---|---|---|
| Established external benchmarks | None executed | No leaderboard, LongMemEval or competitive ranking |
| Synthetic, executable | cases.json, captures, original results and scripts, paco.compute_example | Recompute all prefix bounds, evidence sets, slot groups and production fixture without AI |
| Synthetic, historical | 100k series in historical.json, PERFORMANCE.md | Three process medians, third warm summary read. Historical aggregates only, raw profiles excluded |
| Public-data studies | historical.json, FIRE_TEST_DATASETS.md, FIRE_TEST.md and RETEST.md under docs | Summary only. No raw email or chat. Exact replication requires lawful retained snapshots and model setup. Official figures are grants, not payments |
| Engineering integration | [Service validation](../docs/VALIDATION_PHASE065.md) | Historical measurements under a separate workload |

To regenerate local inferences separately, use the local-ai extra and verified
work/phase06/registry.json described in docs/LOCAL_MODELS.md. Run
`python benchmarks/feasibility/extract.py` followed by
`python benchmarks/feasibility/compare.py --fresh`. This replaces disposable
work files only. Local generations and timings may vary. The frozen replay
never fetches a model. cases.json columns are register, source, mode, code,
origin, recipient, magnitude, unit, year and cumulative bounds. The model
gets only the source. Captures contain generated text from fictional inputs.
Read feasibility/protocol.md and REPORT.md before interpreting scores.
