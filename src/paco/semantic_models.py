"""Bounded source proposals, never authoritative facts until explicit review."""

from typing import Literal

from pydantic import Field, StrictInt

from paco.compute_models import Model
from paco.models import Exact, Timestamp, Writer


class Source(Model):
    id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=8000)
    language: Literal["es", "en"]
    namespace: str = Field(default="default", min_length=1, max_length=128)
    writer: Writer
    observed_at: Timestamp
    recorded_at: Timestamp


class Amount(Model):
    text: str
    start: int
    end: int
    value: Exact
    unit: str | None


class Atom(Model):
    subject: str = Field(min_length=1, max_length=160)
    predicate: str = Field(min_length=1, max_length=160)
    object: str | None = Field(max_length=160)
    amount: StrictInt | None = Field(ge=0, le=63)
    modality: Literal["asserted", "hypothetical", "unknown"]
    quote: str = Field(min_length=1, max_length=2000)


class Extraction(Model):
    entities: list[str] = Field(max_length=32)
    atoms: list[Atom] = Field(max_length=32)
    unresolved: list[str] = Field(default_factory=list, max_length=32)


class Proposal(Model):
    source: Source
    key: str
    checkpoint: str | None
    extraction: Extraction
    amounts: tuple[Amount, ...]
    issues: tuple[str, ...]
    route: Literal["generative", "exact-cache", "abstain"]
    provider: str
    input_tokens: int = 0
    generated_tokens: int = 0
    seconds: float = 0
    inference_calls: int = 0
    avoided_calls: int = 0
    decisions: tuple[dict, ...] = ()

    @property
    def review_digest(self):
        from paco.semantic_compiler import digest

        return digest(
            self.model_dump(
                mode="json",
                include={"source", "key", "checkpoint", "extraction", "amounts", "provider"},
            )
        )


class Binding(Model):
    """Explicit reviewer mappings; labels/similarity alone never establish identity."""

    atom: StrictInt = Field(ge=0, le=31)
    subject_id: str
    predicate_id: str
    object_id: str | None = None
    fact_id: str | None = None
    contract_id: str | None = None
    grain_key: dict[str, str | None] = Field(default_factory=dict)
    scope: str | None = None
    valid_from: Timestamp | None = None
    valid_to: Timestamp | None = None
    correction_note: str | None = None


class Approval(Model):
    proposal_key: str
    proposal_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=160)
    approved: Literal[True]
    bindings: tuple[Binding, ...] = Field(max_length=32)
    rejected_atoms: tuple[StrictInt, ...] = Field(default=(), max_length=32)
    note: str = Field(min_length=1, max_length=2000)
