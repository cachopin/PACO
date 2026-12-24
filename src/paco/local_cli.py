"""Explicit offline model inventory and diagnostics, without automatic downloads."""

import json
from pathlib import Path
from typing import Annotated

import typer

from paco.local_models import ModelRegistry

models_app = typer.Typer(help="Import and verify separately acquired local model weights.")


@models_app.command("list")
def list_models(registry: Annotated[Path, typer.Option("--registry")]):
    typer.echo(
        json.dumps(
            {key: value.model_dump() for key, value in ModelRegistry(registry).list().items()},
            indent=2,
        )
    )


@models_app.command("import")
def import_model(
    identifier: str,
    directory: Path,
    capability: str,
    registry: Annotated[Path, typer.Option("--registry")],
):
    try:
        entry = ModelRegistry(registry).import_directory(identifier, directory, capability)
        typer.echo(entry.model_dump_json(indent=2))
    except (ValueError, OSError, KeyError) as exc:
        raise typer.BadParameter(str(exc)) from exc


@models_app.command("doctor")
def model_doctor(identifier: str, registry: Annotated[Path, typer.Option("--registry")]):
    try:
        entry = ModelRegistry(registry).get(identifier)
        from importlib.metadata import PackageNotFoundError, version

        packages = {}
        for package in ("llama-cpp-python", "onnxruntime", "tokenizers"):
            try:
                packages[package] = version(package)
            except PackageNotFoundError:
                packages[package] = "not installed"
        typer.echo(
            json.dumps(
                dict(
                    model=entry.id,
                    integrity="verified",
                    license=entry.license,
                    bytes=sum(f.bytes for f in entry.files.values()),
                    packages=packages,
                    note="Integrity only; semantic-example checks actual runtime loading.",
                )
            )
        )
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
