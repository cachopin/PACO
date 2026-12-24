"""Transactional DuckDB ledger with deterministic, append-only public writes."""

import json
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from threading import RLock

import duckdb
from pydantic import TypeAdapter

from paco.models import Claim, Event, Ref
from paco.snapshot import KINDS, TIME, replay

EVENTS = TypeAdapter(list[Event])


class LedgerError(ValueError):
    """A proposed write would violate ledger integrity."""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise LedgerError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def canonical(event: Event) -> str:
    return json.dumps(
        event.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )


def validate_references(event: Event, records: dict, known_events=None) -> None:
    record = event.payload

    def need(kind, identifier):
        try:
            return records[kind][identifier]
        except KeyError as exc:
            raise LedgerError(f"Missing {kind} reference: {identifier}") from exc

    def ref(value: Ref):
        return need(value.kind, value.id)

    for evidence_id in getattr(record, "evidence_refs", ()):
        need("evidence", evidence_id)
    for metadata in (event.authority, event.verification):
        for evidence_id in metadata.evidence_refs if metadata else ():
            need("evidence", evidence_id)
    if record.kind == "evidence":
        if record.observed_at > event.recorded_at:
            raise LedgerError("Evidence cannot be observed after it is recorded")
    elif record.kind == "mention":
        source = need("evidence", record.evidence_id).source_text
        start, stop = record.span
        if not 0 <= start < stop <= len(source) or source[start:stop] != record.text:
            raise LedgerError("Mention span must match the immutable evidence text")
    elif record.kind == "contract":
        need("concept", record.measure_id)
        if any(
            c.measure_id == record.measure_id and c.version == record.version
            for c in records["contract"].values()
        ):
            raise LedgerError("Contract measure/version already exists; append a new version")
    elif record.kind == "economic_overlap":
        for fact_id in record.fact_ids:
            need("fact", fact_id)
    elif record.kind == "fact":
        contract = need("contract", record.contract_id)
        if set(record.grain_key) != set(contract.grain):
            raise LedgerError(
                "Fact grain keys must match the contract; use null for unknown values"
            )
    elif record.kind in ("claim", "relation"):
        ref(record.subject_ref)
        need("concept", record.predicate_ref)
        if record.object_ref is not None:
            ref(record.object_ref)
        if isinstance(record, Claim) and record.fact_id is not None:
            fact = need("fact", record.fact_id)
            contract = need("contract", fact.contract_id)
            if record.predicate_ref != contract.measure_id:
                raise LedgerError("Fact claim predicate must match its measure contract")
            if (
                record.unit is not None
                and contract.unit is not None
                and record.unit != contract.unit
            ):
                raise LedgerError("Incompatible claim/contract units; no implicit conversion")
    elif record.kind == "support":
        need("claim", record.claim_id)
        need("evidence", record.evidence_id)
    elif record.kind == "identity":
        need("entity", record.left)
        need("entity", record.right)
    elif record.kind == "identifier":
        need("entity", record.entity_id)
    elif record.kind == "retraction":
        need(record.target_kind, record.target_id)
        if any(
            r.target_kind == record.target_kind and r.target_id == record.target_id
            for r in records["retraction"].values()
        ):
            raise LedgerError(
                "Assertion is already retracted; append a new assertion to restore it"
            )
    elif record.kind == "revision":
        need("fact", record.fact_id)
        replacement = need("claim", record.replacement_id)
        if record.replacement_id in record.supersedes or len(set(record.supersedes)) != len(
            record.supersedes
        ):
            raise LedgerError("Revision must replace distinct old claims with a different claim")
        for claim_id in (*record.supersedes, record.replacement_id):
            if need("claim", claim_id).fact_id != record.fact_id:
                raise LedgerError("Revision cannot change fact identity")
        # Edges old -> replacement must remain acyclic, including across branches.
        edges = {}
        for revision in records["revision"].values():
            for old in revision.supersedes:
                edges.setdefault(old, set()).add(revision.replacement_id)
        stack, visited = [replacement.id], set()
        while stack:
            current = stack.pop()
            if current in record.supersedes:
                raise LedgerError("Cyclic revision history")
            if current not in visited:
                visited.add(current)
                stack.extend(edges.get(current, ()))
    if record.kind in ("identity", "identifier", "retraction"):
        from paco.identity import IdentityConflict, resolve_identities

        proposed = {**records, record.kind: {**records[record.kind], record.id: record}}
        try:
            resolve_identities(proposed)
        except IdentityConflict as exc:
            raise LedgerError(str(exc)) from exc
    if record.kind in (
        "concept_version",
        "semantic",
        "definition",
        "definition_decision",
        "retraction",
    ):
        from paco.governance import validate_governance

        try:
            validate_governance(record, records, known_events or {})
        except ValueError as exc:
            raise LedgerError(str(exc)) from exc


class Paco:
    """One-process POC ledger. Use as a context manager; callers serialize writers.

    There is no public update/delete/SQL interface. Direct database file edits are
    outside the integrity contract. Thread calls on this instance are serialized.
    """

    def __init__(
        self, path: str | Path = ":memory:", *, read_only: bool = False, namespace="default"
    ):
        self._lock = RLock()
        self._initialized_namespaces = set()
        self._operators = OrderedDict()
        self._states = OrderedDict()
        self._snapshots = OrderedDict()
        self.cache_stats = {"snapshot_hits": 0, "snapshot_misses": 0}

        self._lease = None
        if str(path) != ":memory:" and not read_only:
            from paco.ownership import WriterLease

            self._lease = WriterLease(path)
        try:
            self._connection = duckdb.connect(
                str(path),
                read_only=read_only,
                config={
                    "enable_external_access": False,
                    "autoload_known_extensions": False,
                    "autoinstall_known_extensions": False,
                },
            )
        except BaseException:
            if self._lease:
                self._lease.close()
            raise
        self._read_only = read_only
        try:
            self.namespace = namespace
            self._select_namespace(namespace)
            if not read_only:
                self._initialize()
            version = self._connection.execute("SELECT version FROM paco_schema").fetchall()
            if version not in ([(1,)], [(2,)], [(3,)]):
                raise LedgerError("Unsupported ledger schema version")
        except BaseException:
            self._connection.close()
            if self._lease:
                self._lease.close()
            raise

    def _select_namespace(self, namespace):
        if not isinstance(namespace, str) or not namespace.strip() or len(namespace) > 128:
            raise LedgerError(
                "Knowledge namespace must be a nonblank string of at most 128 characters"
            )
        schema = (
            "main"
            if namespace == "default"
            else "paco_ns_" + sha256(namespace.encode()).hexdigest()
        )
        con = self._connection
        if not self._read_only:
            con.execute(
                "CREATE TABLE IF NOT EXISTS main.paco_namespaces "
                "(name VARCHAR PRIMARY KEY, schema_name VARCHAR UNIQUE NOT NULL)"
            )
            existing = con.execute(
                "SELECT schema_name FROM main.paco_namespaces WHERE name=?", [namespace]
            ).fetchone()
            if existing is None:
                con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
                con.execute("INSERT INTO main.paco_namespaces VALUES (?,?)", [namespace, schema])
            elif existing[0] != schema:
                raise LedgerError("Namespace registry mismatch")
        elif namespace != "default":
            row = con.execute(
                "SELECT schema_name FROM main.paco_namespaces WHERE name=?", [namespace]
            ).fetchone()
            if row != (schema,):
                raise LedgerError("Unknown knowledge namespace")
        con.execute(f"SET schema = '{schema}'")  # schema is a constant or a SHA-256 identifier.

    @contextmanager
    def in_namespace(self, namespace):
        """Serialize logical namespace routing on this single owner connection."""
        with self._lock:
            previous = self.namespace
            try:
                self._select_namespace(namespace)
                self.namespace = namespace
                if not self._read_only:
                    self._initialize()
                yield self
            finally:
                self._select_namespace(previous)
                self.namespace = previous

    def _initialize(self):
        if self.namespace in self._initialized_namespaces:
            return
        con = self._connection
        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("CREATE TABLE IF NOT EXISTS paco_schema (version INTEGER PRIMARY KEY)")
            if not con.execute("SELECT version FROM paco_schema").fetchall():
                con.execute("INSERT INTO paco_schema VALUES (3)")
            migrate = con.execute("SELECT version FROM paco_schema").fetchall() != [(3,)]
            if con.execute("SELECT version FROM paco_schema").fetchall() not in (
                [(1,)],
                [(2,)],
                [(3,)],
            ):
                raise LedgerError("Unsupported ledger schema version")
            con.execute("""CREATE TABLE IF NOT EXISTS events (
                sequence BIGINT PRIMARY KEY, id VARCHAR UNIQUE NOT NULL,
                recorded_at TIMESTAMPTZ NOT NULL, transaction_id VARCHAR NOT NULL,
                kind VARCHAR NOT NULL, record_id VARCHAR NOT NULL, body JSON NOT NULL,
                UNIQUE(kind, record_id))""")
            # Per-kind append-only projections keep stable technical identities;
            # the event JSON is authoritative and preserves exact decimal strings.
            for kind in KINDS:
                con.execute(f"""CREATE TABLE IF NOT EXISTS records_{kind} (
                    id VARCHAR PRIMARY KEY, event_id VARCHAR UNIQUE NOT NULL,
                    body JSON NOT NULL, content_hash VARCHAR)""")
            con.execute(
                "CREATE TABLE IF NOT EXISTS event_keys "
                "(key VARCHAR PRIMARY KEY, event_id VARCHAR UNIQUE NOT NULL)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS source_keys "
                "(writer_key VARCHAR, source_event_id VARCHAR, event_id VARCHAR NOT NULL, "
                "PRIMARY KEY(writer_key,source_event_id))"
            )
            # Additive migration and index backfill: immutable original JSON bodies are untouched.
            old_rows = (
                con.execute("SELECT body FROM events ORDER BY sequence").fetchall()
                if migrate
                else ()
            )
            for (body,) in old_rows:
                event = Event.model_validate_json(body)
                con.execute(
                    "INSERT INTO event_keys VALUES (?,?) ON CONFLICT DO NOTHING",
                    [event.idempotency_key or event.id, event.id],
                )
                if event.source_event_id:
                    con.execute(
                        "INSERT INTO source_keys VALUES (?,?,?) ON CONFLICT DO NOTHING",
                        [self._writer_key(event), event.source_event_id, event.id],
                    )
            con.execute("UPDATE paco_schema SET version = 3 WHERE version IN (1,2)")
            con.execute("COMMIT")
            self._initialized_namespaces.add(self.namespace)
        except BaseException:
            con.execute("ROLLBACK")
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        with self._lock:
            self._connection.close()
            self._operators.clear()
            self._snapshots.clear()
            self._states.clear()
            if self._lease:
                self._lease.close()

    @staticmethod
    def _writer_key(event):
        writer = event.writer
        return json.dumps((writer.type, writer.id, writer.agent_id), separators=(",", ":"))

    def history(
        self,
        *,
        as_of: datetime | None = None,
        through_event_id: str | None = None,
        max_events: int | None = None,
    ) -> tuple[Event, ...]:
        with self._lock:
            conditions, parameters = [], []
            if as_of is not None:
                conditions.append("recorded_at <= ?")
                parameters.append(TIME.validate_python(as_of))
            if through_event_id is not None:
                anchor = self._connection.execute(
                    "SELECT sequence FROM events WHERE id = ?", [through_event_id]
                ).fetchone()
                if anchor is None:
                    raise LedgerError(f"Unknown event checkpoint: {through_event_id}")
                conditions.append("sequence <= ?")
                parameters.append(anchor[0])
            where = " WHERE " + " AND ".join(conditions) if conditions else ""
            suffix = ""
            if max_events is not None:
                if type(max_events) is not int or max_events < 1:
                    raise LedgerError("Event cap must be a positive integer")
                suffix = " LIMIT ?"
                parameters.append(max_events + 1)
            rows = self._connection.execute(
                "SELECT body FROM events" + where + " ORDER BY sequence" + suffix, parameters
            ).fetchall()
            if max_events is not None and len(rows) > max_events:
                raise LedgerError("Event cap exceeded before snapshot reconstruction")
            return tuple(Event.model_validate_json(row[0]) for row in rows)

    def _state(self):
        from paco.storage import StateProjection

        if self.namespace not in self._states:
            self._states[self.namespace] = StateProjection(self.history(max_events=500000))
        self._states.move_to_end(self.namespace)
        while len(self._states) > 2 or (
            len(self._states) > 1 and sum(len(s.events) for s in self._states.values()) > 500000
        ):
            self._states.popitem(last=False)
        return self._states[self.namespace]

    def ingest_json(self, records: str | bytes | list[dict] | list[Event], *, dry_run=False) -> int:
        """Sequential typed/governance validation, set-based atomic storage writes.

        A batch is atomic. References must precede use. No SQL is issued per event.
        The private projection is advanced only after a successful SQL commit.
        """
        from collections import ChainMap

        from paco.storage import EventBodies, StateProjection

        if isinstance(records, (str, bytes)):
            try:
                records = json.loads(records, object_pairs_hook=unique_keys)
            except (ValueError, UnicodeError) as exc:
                raise LedgerError(f"Invalid JSON input: {exc}") from exc
        if isinstance(records, (list, tuple)) and len(records) > 250000:
            raise LedgerError("Atomic batch event cap exceeded (250000)")
        events = EVENTS.validate_python(records)
        events = [Event.model_validate_json(e.model_dump_json()) for e in events]
        if len(events) > 250000:
            raise LedgerError(
                "Atomic batch event cap exceeded (250000); use explicit chunked import"
            )
        with self._lock:
            if self._read_only:
                raise LedgerError("Cannot append to a read-only ledger")
            state = self._state()
            additions = {k: {} for k in KINDS}
            known = {k: ChainMap(additions[k], state.records[k]) for k in KINDS}
            pending = {}
            keys = {}
            sources = {}
            latest = state.latest
            # Ordered mapping preserves the authoritative prefix for proposal validation.
            all_events = dict(state.events)
            accepted = []
            for event in events:
                if event.namespace != self.namespace:
                    raise LedgerError(
                        "Event namespace differs from the selected knowledge namespace"
                    )
                prior_event = pending.get(event.id) or state.events.get(event.id)
                if prior_event is not None and canonical(prior_event) != canonical(event):
                    raise LedgerError(f"Conflicting event ID / idempotency key: {event.id}")
                key = event.idempotency_key or event.id
                prior = keys.get(key, state.keys.get(key))
                if prior is not None and (prior != event.id or prior_event != event):
                    raise LedgerError(f"Idempotency key conflict: {key}")
                if event.source_event_id:
                    source = StateProjection.source_key(event)
                    previous = sources.get(source, state.sources.get(source))
                    if previous is not None and (previous != event.id or prior_event != event):
                        raise LedgerError("Source event identifier conflict for writer")
                    sources[source] = event.id
                if prior_event is not None:
                    continue
                record = event.payload
                if record.id in known[record.kind]:
                    raise LedgerError(
                        f"Immutable record ID already exists: {record.kind}:{record.id}"
                    )
                if latest is not None and event.recorded_at < latest:
                    raise LedgerError("Cannot backdate knowledge time; append a new observation")
                validate_references(event, known, EventBodies(all_events))
                additions[record.kind][record.id] = record
                accepted.append(event)
                pending[event.id] = event
                all_events[event.id] = event
                keys[key] = event.id
                latest = event.recorded_at
            if len(all_events) > 500000:
                raise LedgerError("Namespace projection event budget exceeded (500000)")
            if not accepted:
                return 0
            # A bounded JSON parameter acts as a typed staging relation. No pandas/Arrow.
            bodies = [e.model_dump_json() for e in accepted]
            wire = "[" + ",".join(bodies) + "]"
            if len(wire.encode("utf-8")) > 256000000:
                raise LedgerError("Atomic staging byte budget exceeded (256 MB)")
            if dry_run:
                return len(accepted)
            con = self._connection
            con.execute("BEGIN TRANSACTION")
            try:
                con.execute(
                    "CREATE TEMP TABLE paco_stage AS SELECT "
                    "? + CAST(key AS BIGINT) + 1 AS sequence, "
                    "json_extract_string(value,'$.id') AS id, "
                    "CAST(json_extract_string(value,'$.recorded_at') AS TIMESTAMPTZ) "
                    "AS recorded_at, "
                    "json_extract_string(value,'$.transaction_id') AS transaction_id, "
                    "json_extract_string(value,'$.payload.kind') AS kind, "
                    "json_extract_string(value,'$.payload.id') AS record_id, "
                    "CAST(value AS VARCHAR) AS body, "
                    "COALESCE(json_extract_string(value,'$.idempotency_key'),"
                    "json_extract_string(value,'$.id')) AS event_key, "
                    "CAST(json_extract(value,'$.payload') AS VARCHAR) AS payload, "
                    "json_extract_string(value,'$.source_event_id') AS source_event_id, "
                    "CAST(json_array(json_extract_string(value,'$.writer.type'), "
                    "json_extract_string(value,'$.writer.id'),"
                    "json_extract_string(value,'$.writer.agent_id')) AS VARCHAR) AS writer_key "
                    "FROM json_each(?)",
                    [len(state.events), wire],
                )
                con.execute(
                    "INSERT INTO events SELECT sequence,id,recorded_at,transaction_id,kind,"
                    "record_id,"
                    "body "
                    "FROM paco_stage ORDER BY sequence"
                )
                con.execute("INSERT INTO event_keys SELECT event_key,id FROM paco_stage")
                con.execute(
                    "INSERT INTO source_keys SELECT writer_key,source_event_id,id FROM paco_stage "
                    "WHERE source_event_id IS NOT NULL"
                )
                for kind in {e.payload.kind for e in accepted}:
                    con.execute(
                        f"INSERT INTO records_{kind} SELECT record_id,id,payload,"
                        "json_extract_string(payload,'$.content_hash') FROM paco_stage "
                        "WHERE kind=?",
                        [kind],
                    )
                con.execute("DROP TABLE paco_stage")
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
            state.extend(accepted)
            self._snapshots.clear()  # Conservative checkpoint invalidation, never result caching.
            self._operators.clear()
            return len(accepted)

    def review_events(self, records, *, expected_checkpoint, commit=False):
        """Validate or commit reviewed events at an exact prefix using the same validators."""
        if type(commit) is not bool:
            raise LedgerError("Commit must be an explicit boolean")
        with self._lock:
            events = EVENTS.validate_python(records)
            checkpoint = next(reversed(self._state().events), None)
            if checkpoint != expected_checkpoint:
                if (
                    commit
                    and events
                    and all(
                        event.id in self._state().events
                        and canonical(self._state().events[event.id]) == canonical(event)
                        for event in events
                    )
                ):
                    return 0
                raise LedgerError("Review checkpoint changed; review again before committing")
            if any(event.writer is None for event in events):
                raise LedgerError("Reviewed events require writer attribution")
            return self.ingest_json(events, dry_run=not commit)

    def checkpoint(self):
        """Return the immutable current prefix without copying the complete event history."""
        with self._lock:
            return next(reversed(self._state().events), None)

    def inspect(self, query):
        """Bounded read-only mathematical/graph inspection through the existing owner."""
        from paco.inspection import inspect

        with self._lock:
            return inspect(self, query)

    def ingest_file(self, path, *, format="jsonl", chunk_size=None):
        """Atomic bounded stream by default; chunk_size explicitly commits each chunk.

        Parquet input uses ordered columns sequence and event_json. JSONL has one
        full Event per nonblank line. A failed chunk leaves prior chunks committed.
        """
        if chunk_size is not None and (
            type(chunk_size) is not int or not 1 <= chunk_size <= 250000
        ):
            raise ValueError("chunk_size must be 1..250000")
        if format == "jsonl":

            def rows():
                with Path(path).open(encoding="utf-8") as source:
                    while line := source.readline(2000001):
                        if len(line) > 2000000:
                            raise LedgerError("JSONL record exceeds 2 million characters")
                        if line.strip():
                            yield json.loads(line, object_pairs_hook=unique_keys)
        elif format == "parquet":

            def rows():
                # Separate read cursor; no writable database connection per source.
                reader = duckdb.connect(
                    ":memory:",
                    config={
                        "autoload_known_extensions": False,
                        "autoinstall_known_extensions": False,
                    },
                )
                try:
                    columns = reader.execute(
                        "DESCRIBE SELECT sequence FROM read_parquet(?)", [str(path)]
                    ).fetchall()
                    if columns[0][1] not in ("BIGINT", "INTEGER", "UBIGINT", "UINTEGER"):
                        raise LedgerError("Parquet sequence must have integer type")
                    count, unique, nonnull = reader.execute(
                        "SELECT count(*),count(DISTINCT sequence),count(sequence) "
                        "FROM read_parquet(?)",
                        [str(path)],
                    ).fetchone()
                    if count != unique or count != nonnull:
                        raise LedgerError("Parquet sequence must be unique and nonnull")
                    cursor = reader.execute(
                        "SELECT event_json FROM read_parquet(?) ORDER BY sequence", [str(path)]
                    )
                    while batch := cursor.fetchmany(1000):
                        for (body,) in batch:
                            yield json.loads(body, object_pairs_hook=unique_keys)
                finally:
                    reader.close()
        else:
            raise ValueError("Only jsonl and parquet event streams are supported")
        count = 0
        batch = []
        batch_bytes = 0
        try:
            for row in rows():
                batch_bytes += len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
                if batch_bytes > 256000000:
                    raise LedgerError("Stream chunk exceeds 256 MB staging byte budget")
                batch.append(row)
                if chunk_size is None and len(batch) > 250000:
                    raise LedgerError("Atomic stream exceeds 250000 events; choose explicit chunks")
                if chunk_size is not None and len(batch) >= chunk_size:
                    count += self.learn(batch)
                    batch = []
                    batch_bytes = 0
            if batch:
                count += self.learn(batch)
            return count
        except Exception as exc:
            if chunk_size is not None:
                raise LedgerError(
                    f"Chunked import failed after {count} committed events: {exc}"
                ) from exc
            raise

    def _snapshot(
        self, *, valid_at, as_of=None, through_event_id=None, max_events=500000, cache_policy=None
    ):
        from bisect import bisect_right

        from paco.storage import StateProjection

        valid_at = TIME.validate_python(valid_at)
        as_of = TIME.validate_python(as_of) if as_of is not None else None
        state = self._state()
        size = len(state.order)
        if through_event_id is not None:
            if through_event_id not in state.positions:
                raise LedgerError(f"Unknown event checkpoint: {through_event_id}")
            size = min(size, state.positions[through_event_id] + 1)
        if as_of is not None:
            size = min(size, bisect_right(state.times, as_of))
        if size > max_events:
            raise LedgerError("Event cap exceeded before snapshot reconstruction")
        checkpoint = state.order[size - 1] if size else None
        key = (self.namespace, checkpoint, valid_at, as_of, cache_policy)
        if key in self._snapshots:
            self.cache_stats["snapshot_hits"] += 1
            self._snapshots.move_to_end(key)
            return self._snapshots[key]
        self.cache_stats["snapshot_misses"] += 1
        projection = (
            state
            if size == len(state.order)
            else StateProjection(state.events[e] for e in state.order[:size])
        )
        snapshot = projection.snapshot(valid_at=valid_at, as_of=as_of, namespace=self.namespace)
        weight = len(snapshot.event_ids) + len(snapshot.facts)
        if weight <= 400000:
            self._snapshots[key] = (snapshot, projection)
            while (
                len(self._snapshots) > 2
                or sum(len(s.event_ids) + len(s.facts) for s, _ in self._snapshots.values())
                > 400000
            ):
                self._snapshots.popitem(last=False)
        return snapshot, projection

    def snapshot(
        self,
        *,
        valid_at: datetime,
        as_of: datetime | None = None,
        through_event_id: str | None = None,
    ):
        """Replay a knowledge-time prefix; retain original records alongside selections."""
        with self._lock:
            snapshot, _ = self._snapshot(
                valid_at=valid_at, as_of=as_of, through_event_id=through_event_id
            )
            return snapshot.model_copy(deep=True)

    def learn(self, records):
        """Learn structured events/batches directly; no second model inference."""
        if isinstance(records, dict):
            records = [records]
        if isinstance(records, Event):
            records = [records]
        if isinstance(records, (str, bytes)):
            try:
                records = json.loads(records, object_pairs_hook=unique_keys)
            except ValueError as exc:
                raise LedgerError(f"Invalid structured input: {exc}") from exc
            if isinstance(records, dict):
                records = [records]
        if isinstance(records, (list, tuple)) and len(records) > 250000:
            raise LedgerError("Atomic batch event cap exceeded (250000)")
        events = EVENTS.validate_python(records)
        if any(event.writer is None for event in events):
            raise LedgerError(
                "learn requires explicit writer attribution; legacy imports use ingest_json"
            )
        return self.ingest_json(events)

    def recall(self, query=None):
        if query is None:
            raise NotImplementedError("Unstructured recall is unsupported; supply RecallQuery")
        from paco.agent_api import recall

        with self._lock:
            return recall(self, query)

    def resolve(self, query=None):
        if query is None:
            raise NotImplementedError("Unstructured resolve is unsupported; supply ResolveQuery")
        from paco.agent_api import resolve

        with self._lock:
            return resolve(self, query)

    def compute(self, query=None, *, reference=False):
        with self._lock:
            return self._compute(query, reference=reference)

    def _compute(self, query=None, *, reference=False):
        if query is None:
            raise NotImplementedError("Unstructured compute is unsupported; supply ComputeQuery")
        from time import perf_counter

        from paco.compute import execute
        from paco.compute_models import ComputeQuery

        query = ComputeQuery.model_validate(query)
        start = perf_counter()
        with self._lock:
            if query.namespace != self.namespace:
                raise LedgerError("Compute query namespace differs from selected ledger namespace")
            selected_namespace = self.namespace
            if reference:
                events = self.history(
                    as_of=query.as_of,
                    through_event_id=query.through_event_id,
                    max_events=query.limits.max_events,
                )
                snapshot = replay(events, valid_at=query.valid_at, as_of=query.as_of).model_copy(
                    update={"namespace": selected_namespace}
                )
            else:
                snapshot, projection = self._snapshot(
                    valid_at=query.valid_at,
                    as_of=query.as_of,
                    through_event_id=query.through_event_id,
                    max_events=query.limits.max_events,
                    cache_policy=query.model_dump_json(exclude={"as_of", "through_event_id"}),
                )
                events = (
                    tuple(projection.events.values()) if query.provenance_mode == "full" else ()
                )
        result = execute(
            snapshot,
            query,
            reference=reference,
            snapshot_seconds=perf_counter() - start,
            operator_cache=self._operators,
        )
        if query.provenance_mode != "full":
            events = ()
        tokens = {node["arguments"] for node in result.provenance if node["operation"] == "token"}
        context = dict(result.context)
        decision_ids = set(context.get("identity_decision_ids", ())) | set(
            context.get("semantic_decision_ids", ())
        )
        records = {}
        for event in events:
            payload = event.payload
            key = payload.kind + ":" + payload.id
            if key in tokens or payload.id in decision_ids:
                records[key] = {
                    "payload": payload.model_dump(mode="json"),
                    "event_id": event.id,
                    "recorded_at": event.recorded_at.isoformat(),
                    "writer": event.writer.model_dump(mode="json") if event.writer else None,
                    "source_event_id": event.source_event_id,
                }
        # Include the evidence behind semantic decisions even when used as context.
        evidence_ids = {
            e for item in records.values() for e in item["payload"].get("evidence_refs", ())
        }
        for event in events:
            if event.payload.kind == "evidence" and event.payload.id in evidence_ids:
                records["evidence:" + event.payload.id] = {
                    "payload": event.payload.model_dump(mode="json"),
                    "event_id": event.id,
                    "writer": event.writer.model_dump(mode="json") if event.writer else None,
                }
        context["records"] = records
        timings = dict(result.timings)
        timings["total_seconds"] = perf_counter() - start
        return result.model_copy(update={"context": context, "timings": timings})

    def verify(self, query=None):
        if query is None:
            raise NotImplementedError("Unstructured verify is unsupported; supply VerifyQuery")
        from paco.agent_api import verify

        with self._lock:
            return verify(self, query)

    def trace(self, result=None, *, fact_id=None):
        if result is None:
            raise NotImplementedError("Unstructured trace is unsupported; supply ComputeResult")
        from paco.compute import trace_result
        from paco.compute_models import ComputeResult

        result = ComputeResult.model_validate(result)
        if result.query.provenance_mode != "full":
            if result.checkpoint is None:
                raise LedgerError("Deferred trace requires a nonempty reproducible checkpoint")
            result = self.compute(
                result.query.model_copy(
                    update={"provenance_mode": "full", "through_event_id": result.checkpoint}
                )
            )
        if result.query.namespace != self.namespace:
            raise LedgerError("Trace result namespace differs from selected namespace")
        return trace_result(result, fact_id)

    def semantics(self, *, as_of=None, through_event_id=None):
        from paco.governance import resolve_semantics

        return resolve_semantics(self._governance_records(as_of, through_event_id))

    def definitions(self, *, as_of=None, through_event_id=None):
        from paco.governance import definition_states

        return definition_states(self._governance_records(as_of, through_event_id))

    def _governance_records(self, as_of, through_event_id):
        records = {kind: {} for kind in KINDS}
        for event in self.history(as_of=as_of, through_event_id=through_event_id):
            records[event.payload.kind][event.payload.id] = event.payload
        return records

    def identities(self, *, as_of=None, through_event_id=None):
        from paco.identity import records_from_events, resolve_identities

        return resolve_identities(
            records_from_events(self.history(as_of=as_of, through_event_id=through_event_id))
        )

    def candidates(self, *, contexts=None, as_of=None, through_event_id=None, **options):
        """Read-only bounded lexical/acronym/context/identifier suggestions."""
        from paco.identity import records_from_events, resolve_identities
        from paco.matching import Profile, match_candidates

        records = records_from_events(self.history(as_of=as_of, through_event_id=through_event_id))
        state = resolve_identities(records)
        contexts = {} if contexts is None else contexts
        if set(contexts) - records["entity"].keys():
            raise ValueError("Context references unknown entity IDs")
        ids = {}
        for identifier in state.identifiers.values():
            ids.setdefault(identifier.entity_id, []).append(
                (identifier.namespace, identifier.value)
            )
        profiles = [
            Profile(entity.id, entity.label, contexts.get(entity.id, ()), ids.get(entity.id, ()))
            for entity in records["entity"].values()
        ]
        return match_candidates(profiles, state=state, **options)

    def emerge(self, *, valid_at, as_of=None, through_event_id=None, **limits):
        """Propose evidence-linked structures from a snapshot; no ledger writes."""
        from paco.emergence import discover

        return discover(
            self.snapshot(valid_at=valid_at, as_of=as_of, through_event_id=through_event_id),
            **limits,
        )

    def lattice(self, *, valid_at, as_of=None, through_event_id=None, **limits):
        """Return the bounded observed concept collection, including completeness status."""
        return self.emerge(
            valid_at=valid_at, as_of=as_of, through_event_id=through_event_id, **limits
        ).lattice

    def _identity_decision(
        self,
        relation,
        left,
        right,
        *,
        assertion_id,
        recorded_at,
        evidence_refs,
        scope=None,
        event_id=None,
        transaction_id=None,
    ):
        return self.ingest_json(
            [
                {
                    "id": event_id or f"event:{assertion_id}",
                    "recorded_at": recorded_at,
                    "transaction_id": transaction_id or f"identity:{assertion_id}",
                    "namespace": self.namespace,
                    "payload": {
                        "kind": "identity",
                        "id": assertion_id,
                        "relation": relation,
                        "left": left,
                        "right": right,
                        "scope": scope,
                        "evidence_refs": evidence_refs,
                    },
                }
            ]
        )

    def equate(self, left, right, **metadata):
        """Append a confirmed same_as decision; hard constraints take precedence."""
        return self._identity_decision("same_as", left, right, **metadata)

    def distinguish(self, left, right, **metadata):
        """Append a hard cannot-link decision."""
        return self._identity_decision("cannot_link", left, right, **metadata)

    def alias(self, left, right, *, scope, **metadata):
        """Append a scoped naming assertion without changing the quotient."""
        return self._identity_decision("alias", left, right, scope=scope, **metadata)

    def retract(
        self,
        assertion_id,
        *,
        retraction_id,
        recorded_at,
        evidence_refs,
        target_kind="identity",
        event_id=None,
        transaction_id=None,
    ):
        """Retract a prior decision by appending an event; no deletion or update."""
        return self.ingest_json(
            [
                {
                    "id": event_id or f"event:{retraction_id}",
                    "recorded_at": recorded_at,
                    "transaction_id": transaction_id or f"identity:{retraction_id}",
                    "namespace": self.namespace,
                    "payload": {
                        "kind": "retraction",
                        "id": retraction_id,
                        "target_kind": target_kind,
                        "target_id": assertion_id,
                        "evidence_refs": evidence_refs,
                    },
                }
            ]
        )
