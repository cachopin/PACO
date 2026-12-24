"""Offline diagnostics, governed ledger operations and finite semantic compute."""

import json
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from paco import __version__
from paco.local_cli import models_app
from paco.service_cli import service_app

app = typer.Typer(
    help="PACO - Polynomial Algebra for Composable Ontologies. Local append-only ledger.",
    no_args_is_help=True,
)

app.add_typer(models_app, name="models")
app.add_typer(service_app, name="service")


@app.command("playground")
def playground_command(
    service_url: Annotated[str, typer.Option()] = "http://127.0.0.1:8766",
    token_file: Annotated[Path, typer.Option()] = Path("shared.duckdb.service-token"),
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8501,
):
    """Launch the optional local UI connected to an existing service; no database owner."""
    import importlib.util
    import os
    import subprocess
    import sys
    from urllib.parse import urlparse

    if importlib.util.find_spec("streamlit") is None:
        raise typer.BadParameter("Install paco-engine[playground] to use the optional local UI")
    parsed = urlparse(service_url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise typer.BadParameter("Playground supports an existing loopback HTTP service only")
    environment = {
        **os.environ,
        "PACO_SERVICE_URL": service_url,
        "PACO_TOKEN_FILE": str(token_file.resolve()),
    }
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(Path(__file__).with_name("playground.py")),
        "--server.address=127.0.0.1",
        f"--server.port={port}",
        "--server.headless=true",
        "--server.maxUploadSize=1",
        "--server.fileWatcherType=none",
        "--browser.gatherUsageStats=false",
        "--server.enableCORS=true",
        "--server.enableXsrfProtection=true",
        "--theme.base=dark",
        "--theme.primaryColor=#65dfc2",
        "--theme.backgroundColor=#0d1218",
        "--theme.secondaryBackgroundColor=#121c26",
        "--theme.textColor=#e8edf2",
        "--theme.font=sans serif",
    ]
    raise typer.Exit(subprocess.call(command, env=environment))


@app.command("service-example")
def service_example(
    registry: Annotated[Path, typer.Option("--registry", exists=True)],
    directory: Annotated[Path, typer.Option("--directory")],
):
    """Run four simultaneous independent MCP clients with real local inference."""
    from paco.service_example import run_example

    result = run_example(registry, directory)
    typer.echo(json.dumps(result["checks"]["total"]))


@app.command("semantic-example")
def semantic_example(
    registry: Annotated[Path, typer.Option("--registry", exists=True)],
    directory: Annotated[Path, typer.Option("--directory")],
):
    """Run real offline local inference and explicit reviewed golden computation."""
    from paco.semantic_example import run_semantic_example

    result = run_semantic_example(registry, directory)
    typer.echo(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "restart_total",
                    "restart_inference_calls",
                    "generative_calls",
                    "corrections",
                )
            },
            indent=2,
        )
    )


@app.command()
def version() -> None:
    """Print the installed package version."""
    typer.echo(__version__)


@app.command()
def doctor() -> None:
    """Report bootstrap status without network access or workspace writes."""
    typer.echo(
        json.dumps(
            {
                "package": "paco-engine",
                "version": __version__,
                "phase": "06.5",
                "status": "persistent-local-service",
                "persistent_service_available": True,
                "semantic_compiler_available": True,
                "local_ai_optional": True,
                "engine_available": True,
                "ledger_available": True,
                "algebra_available": True,
                "identity_available": True,
                "emergence_available": True,
                "shared_knowledge_available": True,
                "learn_available": True,
                "compute_available": True,
                "compute_scope": "finite-contract-checked",
                "trace_available": True,
                "bulk_ingestion_available": True,
                "provenance_modes": ["summary", "standard", "full"],
                "recall_available": True,
                "resolve_available": True,
                "verify_available": True,
                "mcp_available": __import__("importlib.util", fromlist=["find_spec"]).find_spec(
                    "mcp"
                )
                is not None,
                "llm_required": False,
            },
            sort_keys=True,
        )
    )


def open_ledger(path: Path, *, read_only: bool = False):
    from paco.ledger import Paco

    return Paco(path, read_only=read_only)


@app.command()
def ingest(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    database: Annotated[Path, typer.Option("--database")],
) -> None:
    """Explicitly commit a structured JSON event array (not free-text extraction)."""
    from paco.ledger import LedgerError

    try:
        with open_ledger(database) as ledger:
            inserted = ledger.ingest_json(source.read_bytes())
        typer.echo(json.dumps({"inserted_events": inserted}))
    except (ValidationError, LedgerError) as exc:
        raise typer.BadParameter(str(exc)) from exc


@app.command()
def history(database: Annotated[Path, typer.Option("--database", exists=True)]) -> None:
    """Show immutable event history without modifying the database."""
    with open_ledger(database, read_only=True) as ledger:
        typer.echo("[" + ",".join(e.model_dump_json() for e in ledger.history()) + "]")


@app.command()
def snapshot(
    database: Annotated[Path, typer.Option("--database", exists=True)],
    valid_at: Annotated[str, typer.Option("--valid-at")],
    as_of: Annotated[str | None, typer.Option("--as-of")] = None,
) -> None:
    """Reconstruct known records and active claims at explicit ISO timestamps."""
    try:
        with open_ledger(database, read_only=True) as ledger:
            result = ledger.snapshot(valid_at=valid_at, as_of=as_of)
        typer.echo(result.model_dump_json(indent=2))
    except ValidationError as exc:
        raise typer.BadParameter(str(exc)) from exc


@app.command("ledger-example")
def ledger_example(database: Annotated[Path, typer.Option("--database")]) -> None:
    """Commit a synthetic packaged fixture and show before/after claim selection."""
    source = files("paco").joinpath("fixtures/ledger.json").read_bytes()
    with open_ledger(database) as ledger:
        inserted = ledger.ingest_json(source)
        valid_at = datetime.fromisoformat("2026-01-03T00:00:00+00:00")
        before = ledger.snapshot(
            valid_at=valid_at, as_of=datetime.fromisoformat("2026-01-01T00:00:00+00:00")
        )
        after = ledger.snapshot(valid_at=valid_at)
    typer.echo(
        json.dumps(
            {
                "inserted_events": inserted,
                "before": list(before.facts["fact:budget"].active_claim_ids),
                "after": list(after.facts["fact:budget"].active_claim_ids),
                "previous_value": str(before.claims["claim:100k"].value),
                "revised_value": str(after.claims["claim:120k"].value),
                "aggregation_available": False,
            },
            sort_keys=True,
        )
    )


@app.command("algebra-example")
def algebra_example(
    remove_evidence: Annotated[list[str] | None, typer.Option("--remove-evidence")] = None,
    asserted_only: Annotated[bool, typer.Option("--asserted-only")] = False,
) -> None:
    """Run the finite JSON-to-sum example; evidence interventions rebuild selection."""
    from paco.algebra_example import run_example

    try:
        result = run_example(removed=remove_evidence or (), include_hypothetical=not asserted_only)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(result, sort_keys=True))


@app.command("identity-example")
def identity_example() -> None:
    """Run a synthetic in-memory identity review with reversible confirmations."""
    from paco.identity_example import run_identity_example

    typer.echo(json.dumps(run_identity_example(), sort_keys=True))


@app.command("identities")
def identities_command(database: Annotated[Path, typer.Option("--database", exists=True)]) -> None:
    """Inspect confirmed classes and decisions without modifying the ledger."""
    from paco.identity_example import state_json

    with open_ledger(database, read_only=True) as db:
        typer.echo(json.dumps(state_json(db.identities()), sort_keys=True))


@app.command("candidates")
def candidates_command(
    database: Annotated[Path, typer.Option("--database", exists=True)],
    top_k: Annotated[int, typer.Option("--top-k", min=1)] = 5,
) -> None:
    """Suggest bounded candidate matches without confirming identities."""
    from paco.identity_example import candidates_json

    with open_ledger(database, read_only=True) as db:
        typer.echo(json.dumps(candidates_json(db.candidates(top_k=top_k)), sort_keys=True))


@app.command("emergence-example")
def emergence_example() -> None:
    """Show actual polynomial composition and a late observed dimension, offline."""
    from paco.emergence_example import run_emergence_example

    typer.echo(json.dumps(run_emergence_example(), sort_keys=True))


@app.command("emerge")
def emerge_command(
    database: Annotated[Path, typer.Option("--database", exists=True)],
    valid_at: Annotated[str, typer.Option("--valid-at")],
    as_of: Annotated[str | None, typer.Option("--as-of")] = None,
    max_concepts: Annotated[int, typer.Option("--max-concepts", min=1, max=10000)] = 256,
) -> None:
    """Read-only proposals over a finite observed context; completeness is explicit."""
    from paco.emergence_example import discovery_json

    try:
        with open_ledger(database, read_only=True) as db:
            result = db.emerge(valid_at=valid_at, as_of=as_of, max_concepts=max_concepts)
        typer.echo(json.dumps(discovery_json(result), sort_keys=True))
    except (ValidationError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc


@app.command("shared-knowledge-example")
def shared_knowledge_example() -> None:
    """Run the deterministic four-agent fixture without any network or LLM."""
    from paco.shared_example import run_shared_example

    typer.echo(json.dumps(run_shared_example(), sort_keys=True))


@app.command("learn")
def learn_command(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    database: Annotated[Path, typer.Option("--database")],
    namespace: Annotated[str, typer.Option("--namespace")] = "default",
) -> None:
    """Commit an attributed structured event or atomic batch, without model inference."""
    from paco.ledger import LedgerError, Paco

    try:
        with Paco(database, namespace=namespace) as db:
            inserted = db.learn(source.read_bytes())
        typer.echo(json.dumps({"namespace": namespace, "inserted_events": inserted}))
    except (ValueError, LedgerError) as exc:
        raise typer.BadParameter(str(exc)) from exc


@app.command("serve")
def serve_command(
    database: Annotated[Path, typer.Option("--database")],
    port: Annotated[int, typer.Option("--port", min=1, max=65535)] = 8765,
) -> None:
    """Explicitly run the trusted-local loopback learn boundary; Ctrl+C stops it."""
    from paco.shared import serve

    serve(database, port=port)


@app.command("compute-example")
def compute_example() -> None:
    """Run the deterministic multi-agent semantic compute scenario offline."""
    from paco.compute_example import run_compute_example

    typer.echo(json.dumps(run_compute_example(), sort_keys=True))


@app.command("compute")
def compute_command(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    database: Annotated[Path, typer.Option("--database", exists=True)],
    output: Annotated[Path | None, typer.Option("--output")] = None,
    parquet: Annotated[Path | None, typer.Option("--parquet")] = None,
) -> None:
    """Execute a typed JSON ComputeQuery; stdout is the complete JSON result."""
    from paco.compute_models import ComputeQuery
    from paco.ledger import Paco

    try:
        query = ComputeQuery.model_validate_json(source.read_bytes())
        with Paco(database, read_only=True, namespace=query.namespace) as db:
            result = db.compute(query)
        if output is not None:
            result.export_json(output)
        if parquet is not None:
            result.export_parquet(parquet)
        typer.echo(result.model_dump_json())
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


@app.command("trace")
def trace_command(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    fact_id: Annotated[str | None, typer.Option("--fact-id")] = None,
    database: Annotated[Path | None, typer.Option("--database", exists=True)] = None,
) -> None:
    """Inspect an exported ComputeResult without rerunning its historical query."""
    from paco.compute import trace_result
    from paco.compute_models import ComputeResult

    try:
        result = ComputeResult.model_validate_json(source.read_bytes())
        if database is None:
            explanation = trace_result(result, fact_id)
        else:
            from paco.ledger import Paco

            with Paco(database, read_only=True, namespace=result.query.namespace) as db:
                explanation = db.trace(result, fact_id=fact_id)
        typer.echo(json.dumps(explanation, sort_keys=True))
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


@app.command("import-events")
def import_events(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    database: Annotated[Path, typer.Option("--database")],
    namespace: Annotated[str, typer.Option("--namespace")] = "default",
    format: Annotated[str, typer.Option("--format")] = "jsonl",
    chunk_size: Annotated[int | None, typer.Option("--chunk-size", min=1, max=250000)] = None,
) -> None:
    """Import typed JSONL/Parquet; explicit chunks commit independently."""
    from paco.ledger import Paco

    try:
        with Paco(database, namespace=namespace) as db:
            count = db.ingest_file(source, format=format, chunk_size=chunk_size)
        typer.echo(
            json.dumps(
                {
                    "inserted_events": count,
                    "atomicity": "whole_file" if chunk_size is None else "per_chunk",
                }
            )
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
