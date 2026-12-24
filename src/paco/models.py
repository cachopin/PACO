"""Finite technical metamodel for the phase 01 append-only ledger."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    StrictInt,
    field_validator,
    model_validator,
)


def identifier(value: str) -> str:
    if not value.strip():
        raise ValueError("IDs must not be blank")
    return value


Id = Annotated[str, Field(strict=True, min_length=1), AfterValidator(identifier)]


def explicit_time(value):
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        raise ValueError("Time must be an aware datetime or ISO timestamp, never an epoch number")
    return value


Timestamp = Annotated[AwareDatetime, BeforeValidator(explicit_time)]


def exact_decimal(value):
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, str | int | Decimal)
    ):
        raise ValueError("Numeric values must be decimal strings or integers, never floats/bools")
    return value


Exact = Annotated[Decimal, BeforeValidator(exact_decimal), Field(allow_inf_nan=False)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: Id


class Ref(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["entity", "mention", "concept"]
    id: Id


class Evidence(Record):
    kind: Literal["evidence"] = "evidence"
    source_id: Id
    source_text: str
    observed_at: Timestamp
    author_label: str | None = None
    span: tuple[StrictInt, StrictInt] | None = None
    content_hash: str = ""

    @model_validator(mode="after")
    def valid_span(self):
        if self.span is not None and not 0 <= self.span[0] <= self.span[1] <= len(self.source_text):
            raise ValueError("Evidence span must be inside source text")
        digest = sha256(self.source_text.encode("utf-8")).hexdigest()
        if self.content_hash and self.content_hash != digest:
            raise ValueError("Evidence hash does not match source text")
        object.__setattr__(self, "content_hash", digest)
        return self


class Mention(Record):
    kind: Literal["mention"] = "mention"
    evidence_id: Id
    text: str
    span: tuple[StrictInt, StrictInt]
    type_candidate: Id | None = None


class Entity(Record):
    kind: Literal["entity"] = "entity"
    label: str
    type_candidate: Id | None = None


class Concept(Record):
    kind: Literal["concept"] = "concept"
    label: str
    concept_kind: Id
    aliases: tuple[str, ...] = ()
    definition: str | None = None
    status: Literal["candidate", "confirmed"] = "candidate"


class Contract(Record):
    kind: Literal["contract"] = "contract"
    measure_id: Id
    grain: tuple[Id, ...]
    unit: Id | None
    aggregation: Literal["SUM", "COUNT", "NONE"]
    temporal_rule: Literal["valid_at"]
    overlap_policy: Literal["non_additive"]
    version: Annotated[StrictInt, Field(ge=1)]
    status: Literal["candidate", "confirmed"] = "candidate"
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @field_validator("grain")
    @classmethod
    def distinct_grain(cls, value):
        if not value or len(set(value)) != len(value):
            raise ValueError("Contract grain must contain distinct named coordinates")
        return value


class Fact(Record):
    kind: Literal["fact"] = "fact"
    contract_id: Id
    grain_key: dict[Id, Id | None]
    scope: Id | None = None


class Temporal(Record):
    valid_from: Timestamp | None = None
    valid_to: Timestamp | None = None

    @model_validator(mode="after")
    def ordered_validity(self):
        if self.valid_to is not None:
            if self.valid_from is None or self.valid_to <= self.valid_from:
                raise ValueError("Validity must be half-open [from,to), with from < to")
        return self

    def valid_at(self, instant: datetime) -> bool:
        return (
            self.valid_from is not None
            and self.valid_from <= instant
            and (self.valid_to is None or instant < self.valid_to)
        )


class Claim(Temporal):
    kind: Literal["claim"] = "claim"
    subject_ref: Ref
    predicate_ref: Id
    fact_id: Id | None = None
    object_ref: Ref | None = None
    value: Exact | None = None
    text_value: str | None = None
    unit: Id | None = None
    qualifiers: dict[str, JsonValue] = Field(default_factory=dict)
    modality: Literal["asserted", "inferred", "hypothetical", "verified"]
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def single_object(self):
        if sum(x is not None for x in (self.object_ref, self.value, self.text_value)) > 1:
            raise ValueError("A claim may have at most one object/value; no value means unknown")
        return self


class Relation(Temporal):
    kind: Literal["relation"] = "relation"
    subject_ref: Ref
    predicate_ref: Id
    object_ref: Ref
    modality: Literal["asserted", "inferred", "hypothetical", "verified"]
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]


class Revision(Record):
    kind: Literal["revision"] = "revision"
    fact_id: Id
    supersedes: Annotated[tuple[Id, ...], Field(min_length=1)]
    replacement_id: Id
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]


class Support(Record):
    kind: Literal["support"] = "support"
    claim_id: Id
    evidence_id: Id


class IdentityAssertion(Record):
    kind: Literal["identity"] = "identity"
    left: Id
    right: Id
    relation: Literal["same_as", "cannot_link", "alias"]
    scope: Id | None = None
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def valid_decision(self):
        if self.left == self.right:
            raise ValueError("Identity decisions require two distinct entity IDs")
        if (self.relation == "alias") != (self.scope is not None):
            raise ValueError("Aliases require a scope; same_as/cannot_link are global decisions")
        return self


class Identifier(Record):
    kind: Literal["identifier"] = "identifier"
    entity_id: Id
    namespace: Id
    value: Id
    verified: bool = Field(strict=True)
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]


class Retraction(Record):
    kind: Literal["retraction"] = "retraction"
    target_kind: Literal["identity", "identifier", "semantic"]
    target_id: Id
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]


class Writer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: Id
    type: Literal["human", "agent", "system", "imported"]
    agent_id: Id | None = None
    run_id: Id | None = None

    @model_validator(mode="after")
    def agent_execution(self):
        if self.type == "agent" and (self.agent_id is None or self.run_id is None):
            raise ValueError("Agent writers require agent_id and run_id")
        if self.type != "agent" and (self.agent_id is not None or self.run_id is not None):
            raise ValueError("Agent execution metadata belongs only to agent writers")
        return self


class Authority(BaseModel):
    """Reported authority, not an authenticated grant or a truth guarantee."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    authority_id: Id
    scope: Id
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]


class Verification(BaseModel):
    """An attributed verification assertion, never inferred from writer/confidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["reported", "verified", "rejected"]
    verifier_id: Id
    method: Id
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]


class ConceptVersion(Record):
    kind: Literal["concept_version"] = "concept_version"
    concept_id: Id
    version: Annotated[StrictInt, Field(ge=1)]
    previous_id: Id | None = None
    category: Literal["concept", "measure", "dimension"]
    definition: Id
    scope: Id
    unit: Id | None = None
    grain: tuple[Id, ...] = ()
    aggregation: Literal["SUM", "COUNT", "NONE"] | None = None
    value_kind: Literal["entity", "concept", "scalar"] = "entity"
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def analytical_signature(self):
        if len(set(self.grain)) != len(self.grain):
            raise ValueError("Semantic grain coordinates must be distinct")
        if self.category == "measure" and (
            not self.grain or self.unit is None or self.aggregation is None
        ):
            raise ValueError("Measures require explicit unit, grain and aggregation")
        if self.category == "dimension" and (
            not self.grain or self.unit is not None or self.aggregation is not None
        ):
            raise ValueError("Dimensions require grain and cannot imply a numeric aggregation")
        if self.category == "concept" and (
            self.grain or self.unit is not None or self.aggregation is not None
        ):
            raise ValueError("Plain concepts do not declare measure contracts")
        return self


class SemanticDecision(Record):
    kind: Literal["semantic"] = "semantic"
    left: Id
    right: Id
    relation: Literal[
        "equivalent_to", "broader_than", "narrower_than", "related_to", "incompatible_with"
    ]
    confirmed: bool = Field(strict=True)
    compatibility: Literal["unreviewed", "compatible", "incompatible"] = "unreviewed"
    rationale: Id
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def reviewed_equivalence(self):
        if self.left == self.right:
            raise ValueError("Semantic decisions require distinct concept version IDs")
        if (
            self.relation == "equivalent_to"
            and self.confirmed
            and self.compatibility != "compatible"
        ):
            raise ValueError("Confirmed equivalence requires explicit compatibility review")
        return self


class ShapePosition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: Id
    role: tuple[Id, ...] = ()
    type_hint: Id | None = None


class ShapeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: Id
    positions: tuple[ShapePosition, ...]

    @model_validator(mode="after")
    def finite_shape(self):
        from paco.polynomials import Position, Shape

        if len(self.positions) > 4096:
            raise ValueError("Persisted proposal position cap exceeded")
        Shape(self.key, tuple(Position(p.key, p.role, p.type_hint) for p in self.positions))
        return self


class RelationStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    predicate_ref: Id
    direction: Literal["forward", "reverse"] = "forward"
    domain: Id
    range: Id


class EconomicOverlap(Record):
    kind: Literal["economic_overlap"] = "economic_overlap"
    fact_ids: Annotated[tuple[Id, ...], Field(min_length=2)]
    relation: Literal["known_overlap", "potential_overlap"]
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @field_validator("fact_ids")
    @classmethod
    def distinct_facts(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Overlap requires distinct fact IDs")
        return value


class AnalyticalDefinition(Record):
    kind: Literal["definition"] = "definition"
    family_id: Id
    version: Annotated[StrictInt, Field(ge=1)]
    previous_id: Id | None = None
    definition_kind: Literal["shape", "dimension"]
    concept_version_id: Id | None = None
    predicate_ref: Id | None = None
    shape: ShapeSpec | None = None
    relation_path: Annotated[tuple[RelationStep, ...], Field(max_length=16)] = ()
    unknown_policy: Literal["preserve"] = "preserve"
    multiple_policy: Literal["preserve"] = "preserve"
    membership_policy: Literal["exact_subject_one_hop"] = "exact_subject_one_hop"
    support_fact_ids: Annotated[tuple[Id, ...], Field(min_length=1)]
    source_checkpoint_id: Id
    valid_at: Timestamp
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def separate_definition_kinds(self):
        if self.relation_path and self.definition_kind != "dimension":
            raise ValueError("Only dimensions have relation paths")
        for left, right in zip(self.relation_path, self.relation_path[1:], strict=False):
            if left.range != right.domain:
                raise ValueError("Relation path domain/range are not composable")
        if self.definition_kind == "dimension":
            if (
                self.concept_version_id is None
                or self.predicate_ref is None
                or self.shape is not None
            ):
                raise ValueError("Dimensions require semantic version and predicate, not a shape")
        elif (
            self.shape is None
            or self.predicate_ref is not None
            or self.concept_version_id is not None
        ):
            raise ValueError("Shapes require a finite structural specification only")
        return self


class DefinitionDecision(Record):
    kind: Literal["definition_decision"] = "definition_decision"
    definition_id: Id
    state: Literal["accepted", "rejected", "superseded"]
    supersedes: Id | None = None
    superseded_by: Id | None = None
    rationale: Id
    evidence_refs: Annotated[tuple[Id, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def explicit_supersession(self):
        if self.supersedes is not None and self.state != "accepted":
            raise ValueError("Only acceptance can atomically supersede the prior active definition")
        if (self.state == "superseded") != (self.superseded_by is not None):
            raise ValueError("Superseded state requires an accepted replacement")
        return self


Payload = Annotated[
    Evidence
    | Mention
    | Entity
    | Concept
    | Contract
    | Fact
    | Claim
    | Relation
    | Revision
    | Support
    | IdentityAssertion
    | Identifier
    | Retraction
    | ConceptVersion
    | SemanticDecision
    | AnalyticalDefinition
    | DefinitionDecision
    | EconomicOverlap,
    Field(discriminator="kind"),
]


class Event(Record):
    recorded_at: Timestamp
    transaction_id: Id
    payload: Payload
    namespace: Id = "default"
    writer: Writer | None = None
    source_event_id: Id | None = None
    idempotency_key: Id | None = None
    authority: Authority | None = None
    verification: Verification | None = None
    reported_confidence: Annotated[Exact, Field(ge=0, le=1)] | None = None

    @model_validator(mode="after")
    def source_attribution(self):
        if self.source_event_id is not None and self.writer is None:
            raise ValueError("Source event identifiers require explicit writer attribution")
        return self


class FactState(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    fact: Fact
    active_claim_ids: tuple[str, ...]
    revision_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    unresolved: tuple[str, ...]


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    as_of: Timestamp | None
    valid_at: Timestamp
    event_ids: tuple[str, ...]
    evidence: dict[str, Evidence]
    mentions: dict[str, Mention]
    entities: dict[str, Entity]
    concepts: dict[str, Concept]
    contracts: dict[str, Contract]
    claims: dict[str, Claim]
    relations: dict[str, Relation]
    revisions: dict[str, Revision]
    supports: dict[str, Support]
    facts: dict[str, FactState]
    active_relation_ids: tuple[str, ...]
    unresolved: tuple[str, ...]
    identity_assertions: dict[str, IdentityAssertion] = Field(default_factory=dict)
    identifiers: dict[str, Identifier] = Field(default_factory=dict)
    retractions: dict[str, Retraction] = Field(default_factory=dict)
    namespace: Id = "default"
    concept_versions: dict[str, ConceptVersion] = Field(default_factory=dict)
    semantic_decisions: dict[str, SemanticDecision] = Field(default_factory=dict)
    definitions: dict[str, AnalyticalDefinition] = Field(default_factory=dict)
    definition_decisions: dict[str, DefinitionDecision] = Field(default_factory=dict)
    economic_overlaps: dict[str, EconomicOverlap] = Field(default_factory=dict)
