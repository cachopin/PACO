# Phase 07 - Knowledge Playground plan

The explicit Phase 07 user attachment authorizes this phase and supersedes earlier
stop-before-UI restrictions. Baseline (private revision) was
clean; 224 tests passed, zero failures/skips, 82.89 seconds before production changes.
Keep the current project/license and one owner. Stop before Phase 08 or publication.

## Architecture and technology

Use optional Streamlit/Plotly, evaluated against the installed versions and official
fragment/AppTest documentation. No frontend build, CDN, hosted fonts, map tiles or
external services. Streamlit serves local assets and disables usage telemetry.
The browser talks only to loopback Streamlit; Python sends authenticated official
MCP requests to the separately started persistent service. It never opens DuckDB.
Each short UI RPC owns and closes its MCP session; model jobs outlive those sessions.
Compilation polling uses a fragment; navigation and deterministic reads stay available.
No automatic service ownership or shutdown of another application.

Keep six workspaces: Learn, Knowledge Explorer, Identity, Compute, Algebra Lab,
Observatory. English UI, Spanish/English Source. Explicit proposed/committed/retracted
states and review; no automatic equivalence, dimension or truth approval.
Extend the service job envelope only for finite analytical query compilation using
the existing compiler/isolated provider and bounded read-only mathematical inspection.
UI modules only validate inputs/present results; they do not implement business math.
Actual executed plans stay distinct from labeled kernel educational examples.

## Bounds and fixed validation expectations

- Imports <=1 MB, <=100 structured events or <=16 raw messages, each <=8000 chars.
- Fact/entity pages <=50; exact ID filters and within-page search explicitly labeled.
- Graph <=60 nodes /120 edges, explicit bounded expansion and historical prefix.
- Discovery previews <=100 objects/attributes and 32 concepts, using existing FCA.
  Existing server discovery limits remain; no full 100k graph or dense tensor transfer.
- UI retained requests/results <=16; poll only explicitly admitted jobs. Unsupported
  queries/units and missing data remain explicit, never manufactured numerical answers.
- At 1k/10k/100k feasible scales measure startup, pages, graph and actual compute;
  verify oracle parity and bounded payloads. Separate first-use preparation and warm
  calls, no fabricated universal latency SLA. Compare engine timings to existing data.
- During a real model job, another workspace/query must respond before inference
  completes. Inspect actual rendered pages and retain screenshots; backend-only tests
  do not satisfy visual acceptance. Use AppTest plus actual local Chrome/Playwright.
- Structured fictional guided scenario must work without weights; separate real local
  registry workflow must compile/review/commit and survive restart. Label all fixture
  approvals; show preview and require explicit review before writes.

## Gates and stop rules

A: reproduced baseline and preserved math/semantic/temporal/concurrency guarantees.
B: actual local interface and persistent-service connection, no external infrastructure.
C: ingest, inspect, review, commit, identity and uncertainty through real interfaces.
D: actual computations, verification, exact checkpoint trace, faithful algebra display.
E: inference-free and real-model demonstrations, persistent knowledge after restart.
F: visually inspected workflows, bounded large-data exploration, usable UI during
inference, actual timings/memory and limitations retained.
G: full regression, Ruff, wheel/sdist, isolated installed UI, screenshots/raw data,
updated docs/skill and local Git checkpoint.

Only all gates means COMPLETED. An unmet mandatory gate means PARTIALLY VALIDATED
or BLOCKED. After three distinct unsuccessful approaches to a genuine blocker,
reassess, preserve work, document exact error and minimum user intervention. Do not
substitute mocked backend/model/transport for real acceptance. No Phase 08, cloud,
orchestration, distributed infrastructure, new math, billing, mass data, public
release or license change. Stop after acceptance.

References: https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment
and https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest.
