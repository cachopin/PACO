# PACO Knowledge Playground

Start from the repository root in PowerShell. Use a fresh demo database. The
first terminal owns DuckDB. The second runs the browser application.

```powershell
uv sync --locked --extra playground --extra mcp
uv run --no-sync paco service start --database shared.duckdb
```

```powershell
uv run --no-sync paco playground --token-file shared.duckdb.service-token
```

Open http://127.0.0.1:8501. For a different service port supply
`--service-url http://127.0.0.1:8767` and the matching token path. The Python
adapter reads the token locally. Only trusted local users should reach this UI.
Loopback, Streamlit XSRF protection and service checks provide no tenant isolation.
Stop the UI with Ctrl+C. Only the operator managing the service should run
`uv run --no-sync paco service stop --token-file shared.duckdb.service-token`.
If the database is occupied, connect to its owner or choose another database.
Check connection after a restart. Missing model weights affect compilation only.
A timeout can leave an admitted write running. Check history before retrying.
Retry exactly the same event IDs and content. Never resubmit a newly generated
identity event blindly.

## Fictional structured walkthrough

Keep namespace golden and the default valid time. Leave inference disabled.
In Learn choose Guided demo, inspect and approve each stage separately.
Each contributor batch is atomic. Repeating the same stage is idempotent.

1. Apply A. Inspect claims, revisions and source evidence in Knowledge Explorer.
   The original ACME 100000 becomes 120000. Globex adds 200000. In Compute
   acknowledge distinct economic facts and run the default query for 320000 EUR.
   Include hypothetical opportunities for 320000–400000. Save the checkpoint.
2. Apply B. Inspect acme and acme-sl in Identity. Confirmation preserves both
   original entities and economic facts. Review candidates separately. Alias
   needs a scope. Retraction needs the target decision ID. Notes become evidence.
   Enter region:definition:1 in Compute for the five-hop grouping.
3. Discover formal concepts in Algebra Lab before approving C and C2. Discovery
   proposes structures only. Compare industry:definition:1 and industry:definition:2
   separately. Inspect actual plans and the explicitly separate educational
   sparse contraction and polynomial fixture. Lattice edges show strict inclusion.
4. Apply D. Clear dimensions, include hypotheses and rerun. Alternative claims
   yield 320000–430000 EUR. Verify le 400000 for indeterminate. Reconstruct
   original provenance. Apply undo and use the sidebar checkpoint to replay A.
   Clear the checkpoint and refresh records for latest knowledge. Restart the
   service on the same file and repeat the query.

## Real local model walkthrough

Follow LOCAL_MODELS.md for a verified registry. Use a separate new file.

```powershell
uv sync --locked --extra playground --extra local-ai
uv run --no-sync paco service start --database reviewed.duckdb --registry work/phase06/registry.json
# Second terminal
uv run --no-sync paco playground --token-file reviewed.duckdb.service-token
```

Apply A only. Enable local inference. Compile “ACME has a budget of 100k euros.”
as English. Spanish input also uses the existing compiler. While running,
open Compute and verify the original total. Return to Learn and Review proposals.
Check the actual quote, modality and amount. Accept only if grounded. Map acme,
budget, budget:contract and a fresh fact ID, with grain acme / new-project / 2026,
scope synthetic:annual-budget and valid from 2026-01-01T00:00:00Z. Explain the
fictional project and date correction. Enter rationale, explicitly approve,
validate, then commit. A stale proposal requires revalidation and new review.
Restart without the registry and verify 420000 EUR with distinct facts.
Natural language in Compute selects the configured budget plan using budget or
presupuesto. Review the complete typed option before executing it. Unsupported
questions may require clarification. The model never calculates the answer.

## Boundaries

The UI uses short official MCP sessions. Inspect is a bounded owner read.
Query compilation runs in the isolated worker. Jobs can outlive browser sessions.
The UI retains 16 requests. Only queued work can be cancelled. Reloading loses
local review state. Diagnostics reflect the last check and retained proposals.
Token savings and aggregate client counts are unavailable. Review selectors show
up to 50 records. Use exact IDs for other lookups. Search covers the current page.
Graph expansion follows one explicit hop. See PLAYGROUND_PLAN.md for limits.
No external assets, hosted models or automatic server shutdown are required.
