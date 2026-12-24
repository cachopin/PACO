"""Serializable contracts for deterministic finite analytical execution."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from paco.models import Id, Timestamp


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SemanticRef(Model):
    id: Id | None = None
    label: Id | None = None

    @model_validator(mode="after")
    def exactly_one(self):
        if (self.id is None) == (self.label is None):
            raise ValueError("Specify exactly one stable semantic ID or exact label")
        return self


class QueryFilter(Model):
    field: Literal["scope", "grain", "subject", "dimension"]
    key: Id | None = None
    values: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def keyed(self):
        if (self.field in ("grain", "dimension")) != (self.key is not None):
            raise ValueError("Only grain/dimension filters require an explicit key")
        return self


class ComputeLimits(Model):
    max_numeric_digits: Annotated[StrictInt, Field(ge=1, le=1024)] = 256
    max_numeric_exponent: Annotated[StrictInt, Field(ge=0, le=1024)] = 256
    max_events: Annotated[StrictInt, Field(ge=1, le=2000000)] = 500000
    max_facts: Annotated[StrictInt, Field(ge=1, le=1000000)] = 100000
    max_entities: Annotated[StrictInt, Field(ge=1, le=1000000)] = 100000
    max_relations: Annotated[StrictInt, Field(ge=1, le=1000000)] = 200000
    max_memberships: Annotated[StrictInt, Field(ge=1, le=1000000)] = 200000
    max_products: Annotated[StrictInt, Field(ge=1, le=1000000000000)] = 100000000
    max_provenance_nodes: Annotated[StrictInt, Field(ge=2, le=2000000)] = 200000
    max_provenance_edges: Annotated[StrictInt, Field(ge=1, le=10000000)] = 1000000
    max_path_hops: Annotated[StrictInt, Field(ge=1, le=16)] = 8
    max_identity_class: Annotated[StrictInt, Field(ge=1, le=256)] = 64
    max_work: Annotated[StrictInt, Field(ge=1, le=100000000)] = 2000000


class ComputeQuery(Model):
    provenance_mode: Literal["summary", "standard", "full"] = "full"
    namespace: Id = "default"
    measure: SemanticRef
    contract_id: Id
    dimensions: Annotated[tuple[Id, ...], Field(max_length=8)] = ()
    filters: tuple[QueryFilter, ...] = ()
    operation: Literal["SUM", "COUNT"] = "SUM"
    grain: Annotated[tuple[Id, ...], Field(min_length=1)]
    valid_at: Timestamp
    as_of: Timestamp | None = None
    through_event_id: Id | None = None
    modalities: tuple[Literal["asserted", "verified", "inferred", "hypothetical"], ...] = (
        "asserted",
        "verified",
    )
    hypothetical_policy: Literal["exclude", "optional"] = "exclude"
    conflict_policy: Literal["alternatives", "reject"] = "alternatives"
    economic_assumption: Literal["distinct_facts"] | None = None
    limits: ComputeLimits = Field(default_factory=ComputeLimits)

    @model_validator(mode="after")
    def policies(self):
        for values in (self.dimensions, self.grain, self.modalities):
            if len(values) != len(set(values)):
                raise ValueError("Query coordinates/modalities must be distinct")
        if ("hypothetical" in self.modalities) != (self.hypothetical_policy == "optional"):
            raise ValueError("Hypothetical modality requires explicit optional scenario policy")
        return self


class Bounds(Model):
    lower: str | None
    upper: str | None


class ComputeRow(Model):
    coordinates: dict[str, str]
    bounds: Bounds
    fact_ids: tuple[str, ...]
    provenance_root: int | None


class ComputeResult(Model):
    schema_version: Literal[1] = 1
    status: Literal["ok", "unresolved"]
    query: ComputeQuery
    checkpoint: str | None
    unit: str | None = None
    measure_version_id: str | None = None
    rows: tuple[ComputeRow, ...] = ()
    total: Bounds | None = None
    alternatives: tuple[str, ...] = ()
    issues: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    non_additive: bool = False
    logical_plan: tuple[dict, ...] = ()
    physical_plan: tuple[dict, ...] = ()
    facts: dict[str, dict] = Field(default_factory=dict)
    provenance: tuple[dict, ...] = ()
    timings: dict[str, float] = Field(default_factory=dict)
    context: dict = Field(default_factory=dict)

    def export_json(self, path):
        from pathlib import Path

        Path(path).write_text(self.model_dump_json(indent=2), encoding="utf-8")

    def export_parquet(self, path):
        # Use the already required DuckDB dependency; no pandas/pyarrow dependency.
        import json

        import duckdb

        rows = [r.model_dump(mode="json") for r in self.rows]
        con = duckdb.connect(
            ":memory:",
            config={"autoload_known_extensions": False, "autoinstall_known_extensions": False},
        )
        try:
            con.execute(
                "CREATE TABLE result (coordinates VARCHAR, lower_bound VARCHAR, "
                "upper_bound VARCHAR, fact_ids VARCHAR, provenance_root BIGINT)"
            )
            if rows:
                con.executemany(
                    "INSERT INTO result VALUES (?,?,?,?,?)",
                    [
                        (
                            json.dumps(r["coordinates"], sort_keys=True),
                            r["bounds"]["lower"],
                            r["bounds"]["upper"],
                            json.dumps(r["fact_ids"]),
                            r["provenance_root"],
                        )
                        for r in rows
                    ],
                )
            con.execute("COPY result TO ? (FORMAT PARQUET)", [str(path)])
        finally:
            con.close()
