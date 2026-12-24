# Historical validation · 08.1

See the [final assessment](../benchmarks/REPORT.md) for the later decision.


Investigation finished. Automation acceptance failed. Decision **LIMITED RESEARCH
CONTINUATION**. Read RETEST.md for caveats and reproduction, RETEST_PLAN.md for
criteria, RETEST_RESEARCH.md for alternatives and the mathematical audit.


- Verified clean (private revision). Initial pytest
  229 passed in 89.79 s. Final 234 passed in 83.86 s, zero skips or failures.
  Existing Pydantic settings lifespan forward-reference warning in semantic MCP.
  Ruff check and format --check passed (157 files formatted).
- 30 development and 72 target local calls plus three targeted JSON runs.
  Original ten failures retained. See RETEST_DATA.json, RETEST_DIRECT.json,
  RETEST_REPLAY.json. Null token counters are unavailable, not zero usage.
  Old mode is unavailable and zero hits in the raw table are not a mode score.
- Numeric, evidence, replay and bounded scanning checks passed. Entity,
  modality and relationship requirements missed. No human sign-off or
  general autonomous compilation. No changes to the authoritative compiler.
- Chrome via Playwright on loopback passed source selection, policy inspection
  and all three inference-off queries on disposable copies. Historical
  official-data check passed on 200 retained records. No release testing
  across platforms. No distribution or publication.
