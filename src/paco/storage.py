"""Private incremental record indexes; the immutable event log remains authoritative."""

from collections.abc import Mapping

from paco.models import FactState, Snapshot
from paco.snapshot import KINDS, TIME


class EventBodies(Mapping):
    def __init__(self, events):
        self.events = events

    def __getitem__(self, key):
        return self.events[key].model_dump_json()

    def __iter__(self):
        return iter(self.events)

    def __len__(self):
        return len(self.events)


class StateProjection:
    def __init__(self, events=()):
        self.events = {}
        self.order = []
        self.times = []
        self.positions = {}
        self.records = {kind: {} for kind in KINDS}
        self.keys = {}
        self.sources = {}
        self.claims_by_fact = {}
        self.supports_by_claim = {}
        self.revisions_by_fact = {}
        self.revision_edges = {}
        self.latest = None
        self.extend(events)

    @staticmethod
    def source_key(event):
        w = event.writer
        return (w.type, w.id, w.agent_id, event.source_event_id)

    def extend(self, events):
        for event in events:
            record = event.payload
            self.positions[event.id] = len(self.order)
            self.order.append(event.id)
            self.times.append(event.recorded_at)
            self.events[event.id] = event
            self.records[record.kind][record.id] = record
            self.keys[event.idempotency_key or event.id] = event.id
            if event.source_event_id:
                self.sources[self.source_key(event)] = event.id
            if record.kind == "claim":
                self.claims_by_fact.setdefault(record.fact_id, []).append(record)
            elif record.kind == "support":
                self.supports_by_claim.setdefault(record.claim_id, []).append(record.evidence_id)
            elif record.kind == "revision":
                self.revisions_by_fact.setdefault(record.fact_id, []).append(record.id)
            self.latest = event.recorded_at

    def snapshot(self, *, valid_at, as_of=None, namespace="default"):
        valid_at = TIME.validate_python(valid_at)
        as_of = TIME.validate_python(as_of) if as_of is not None else self.latest
        r = self.records
        suppressed = {
            old
            for rev in r["revision"].values()
            if r["claim"][rev.replacement_id].valid_at(valid_at)
            for old in rev.supersedes
        }
        states = {}
        for key, fact in r["fact"].items():
            candidates = self.claims_by_fact.get(key, ())
            active = tuple(
                sorted(c.id for c in candidates if c.id not in suppressed and c.valid_at(valid_at))
            )
            issues = ["unknown_validity:" + c.id for c in candidates if c.valid_from is None]
            if len(active) > 1:
                issues.append("conflicting_claims")
            if not active:
                issues.append("no_active_claim")
            contract = r["contract"][fact.contract_id]
            if contract.status != "confirmed":
                issues.append("unconfirmed_contract")
            if contract.unit is None:
                issues.append("unknown_contract_unit")
            if fact.scope is None:
                issues.append("unknown_scope")
            if any(v is None for v in fact.grain_key.values()):
                issues.append("unknown_grain")
            evidence = set()
            for cid in active:
                claim = r["claim"][cid]
                if claim.value is None:
                    issues.append("unknown_numeric_value:" + cid)
                if claim.unit is None:
                    issues.append("unknown_unit:" + cid)
                evidence.update(claim.evidence_refs)
                evidence.update(self.supports_by_claim.get(cid, ()))
            states[key] = FactState.model_construct(
                fact=fact,
                active_claim_ids=active,
                revision_ids=tuple(sorted(self.revisions_by_fact.get(key, ()))),
                evidence_ids=tuple(sorted(evidence)),
                unresolved=tuple(sorted(issues)),
            )
        return Snapshot.model_construct(
            as_of=as_of,
            valid_at=valid_at,
            event_ids=tuple(self.events),
            evidence=r["evidence"],
            mentions=r["mention"],
            entities=r["entity"],
            concepts=r["concept"],
            contracts=r["contract"],
            claims=r["claim"],
            relations=r["relation"],
            revisions=r["revision"],
            supports=r["support"],
            facts=states,
            active_relation_ids=tuple(
                sorted(x.id for x in r["relation"].values() if x.valid_at(valid_at))
            ),
            unresolved=tuple(
                sorted(
                    "unknown_validity:" + x.id
                    for k in ("claim", "relation")
                    for x in r[k].values()
                    if x.valid_from is None
                )
            ),
            identity_assertions=r["identity"],
            identifiers=r["identifier"],
            retractions=r["retraction"],
            namespace=namespace,
            concept_versions=r["concept_version"],
            semantic_decisions=r["semantic"],
            definitions=r["definition"],
            definition_decisions=r["definition_decision"],
            economic_overlaps=r["economic_overlap"],
        )
