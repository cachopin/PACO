"""Explicit persistent-service commands; the older learn-only serve command is unchanged."""

import json
from pathlib import Path
from typing import Annotated

import typer

service_app = typer.Typer(help="Persistent trusted-local MCP service.")


@service_app.command("start")
def start(
    database: Annotated[Path, typer.Option("--database")],
    port: Annotated[int, typer.Option(min=0, max=65535)] = 8766,
    token_file: Annotated[Path | None, typer.Option()] = None,
    ready_file: Annotated[Path | None, typer.Option()] = None,
    registry: Annotated[Path | None, typer.Option(exists=True)] = None,
    threads: Annotated[int, typer.Option(min=1, max=16)] = 4,
    decision_model: Annotated[str | None, typer.Option()] = None,
    embedding_model: Annotated[str | None, typer.Option()] = None,
):
    """Start one owner on 127.0.0.1. Models load lazily in an isolated process."""
    try:
        from paco.service_http import run_service
        from paco.service_worker import WorkerConfig

        run_service(
            database,
            port=port,
            token_file=token_file,
            ready_file=ready_file,
            worker_config=WorkerConfig(
                registry=str(registry.resolve()) if registry else None,
                threads=threads,
                decision_model=decision_model,
                embedding_model=embedding_model,
            ),
        )
    except ImportError as exc:
        raise typer.BadParameter(
            "Install paco-engine[mcp]; local-ai is optional for model work"
        ) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise typer.BadParameter(str(exc)) from exc


def control(url, token_file, endpoint, method="GET"):
    from urllib.parse import urlparse
    from urllib.request import ProxyHandler, Request, build_opener

    parsed = urlparse(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in ("127.0.0.1", "localhost")
        or parsed.username
    ):
        raise ValueError("Only explicit loopback HTTP URLs are supported")
    request = Request(
        url.rstrip("/") + endpoint,
        method=method,
        headers={"Authorization": "Bearer " + Path(token_file).read_text().strip()},
    )
    with build_opener(ProxyHandler({})).open(request, timeout=10) as response:
        return json.load(response)


@service_app.command("status")
def status(
    token_file: Annotated[Path, typer.Option(exists=True)], url: str = "http://127.0.0.1:8766"
):
    """Read health, readiness, queues and model diagnostics."""
    typer.echo(json.dumps(control(url, token_file, "/health"), indent=2))


@service_app.command("stop")
def stop(
    token_file: Annotated[Path, typer.Option(exists=True)], url: str = "http://127.0.0.1:8766"
):
    """Stop admission, cancel queued work and drain admitted ledger work."""
    typer.echo(json.dumps(control(url, token_file, "/shutdown", "POST")))
