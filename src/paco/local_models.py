"""Explicit local model import and integrity registry; never downloads weights."""

import hashlib
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import Field

from paco.compute_models import Model


class ModelFile(Model):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(gt=0)


class LocalModel(Model):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    capability: Literal["generative", "decision", "embedding"]
    repository: str
    revision: str
    license: str = Field(min_length=1)
    files: dict[str, ModelFile]

    @property
    def fingerprint(self):
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class ModelRegistry:
    """Registry metadata only; authoritative knowledge remains in the PACO ledger."""

    def __init__(self, path):
        self.path = Path(path)

    def list(self):
        if not self.path.exists():
            return {}
        if self.path.stat().st_size > 1_000_000:
            raise ValueError("Model registry exceeds 1 MB")
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if len(data) > 16:
            raise ValueError("Model registry exceeds 16 entries")
        return {key: LocalModel.model_validate(value) for key, value in data.items()}

    def import_directory(self, identifier, directory, capability):
        directory = Path(directory).resolve()
        manifest_path = directory / "acquisition.json"
        if not manifest_path.is_file() or manifest_path.stat().st_size > 100_000:
            raise ValueError("Import requires a bounded acquisition.json with license and hashes")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = {}
        for name, metadata in manifest["files"].items():
            path = (directory / name).resolve()
            if not path.is_relative_to(directory) or not path.is_file():
                raise ValueError("Model file missing or outside imported directory")
            files[name] = ModelFile(
                path=str(path), sha256=metadata["sha256"], bytes=metadata["bytes"]
            )
        entry = LocalModel(
            id=identifier,
            capability=capability,
            repository=manifest["repository"],
            revision=manifest["revision"],
            license=manifest["license"],
            files=files,
        )
        self.verify(entry)
        entries = self.list()
        if identifier in entries and entries[identifier] != entry:
            raise ValueError("Model ID collision; import under a new ID/version")
        if identifier not in entries and len(entries) >= 16:
            raise ValueError("Model registry cap exceeded")
        entries[identifier] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({k: v.model_dump() for k, v in entries.items()}, indent=2), encoding="utf-8"
        )
        os.replace(temporary, self.path)
        return entry

    @staticmethod
    def verify(entry):
        for metadata in entry.files.values():
            path = Path(metadata.path)
            if not path.is_file():
                raise ValueError(f"Missing model file: {path}; import local weights first")
            if path.stat().st_size != metadata.bytes or file_hash(path) != metadata.sha256:
                raise ValueError(f"Model integrity mismatch: {path.name}")
        if entry.capability == "generative":
            paths = [f.path for n, f in entry.files.items() if n.endswith(".gguf")]
            if len(paths) != 1:
                raise ValueError("Generative models require one GGUF file")
            with Path(paths[0]).open("rb") as stream:
                if stream.read(4) != b"GGUF":
                    raise ValueError("Unsupported model format; GGUF required")
        elif (
            not any(n.endswith(".onnx") for n in entry.files) or "tokenizer.json" not in entry.files
        ):
            raise ValueError("ONNX models require model weights and tokenizer.json")

    def get(self, identifier):
        entries = self.list()
        if identifier not in entries:
            raise ValueError(f"Model {identifier!r} is not registered; use paco models import")
        entry = entries[identifier]
        self.verify(entry)
        return entry
