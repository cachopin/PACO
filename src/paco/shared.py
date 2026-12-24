"""One DuckDB owner thread; independent clients submit structured commands."""

import json
from concurrent.futures import Future
from copy import deepcopy
from queue import Full, Queue
from threading import Lock, Thread

from paco.ledger import EVENTS, Paco, unique_keys
from paco.models import Event, Writer

OPERATIONS = frozenset(
    (
        "learn",
        "review_events",
        "checkpoint",
        "inspect",
        "history",
        "snapshot",
        "identities",
        "candidates",
        "emerge",
        "lattice",
        "semantics",
        "definitions",
        "recall",
        "resolve",
        "compute",
        "verify",
        "trace",
    )
)


class KnowledgeService:
    """Local serialized actor. Metadata/namespace separation is not authentication."""

    def __init__(self, path, *, queue_size=128, request_timeout=30):
        if type(queue_size) is not int or queue_size < 1:
            raise ValueError("Service queue size must be positive")
        if not isinstance(request_timeout, int) or not 1 <= request_timeout <= 3600:
            raise ValueError("Request timeout must be 1..3600 seconds")
        self._request_timeout = request_timeout
        self._queue = Queue(maxsize=queue_size)
        self._ready = Future()
        self._guard = Lock()
        self._closed = False
        self._thread = Thread(
            target=self._run, args=(path,), name="paco-single-writer", daemon=True
        )
        self._thread.start()
        self._ready.result(timeout=30)

    def _run(self, path):
        try:
            with Paco(path) as db:
                self._ready.set_result(True)
                while True:
                    request = self._queue.get()
                    if request is None:
                        break
                    method, namespace, kwargs, future = request
                    try:
                        with db.in_namespace(namespace):
                            result = getattr(db, method)(**kwargs)
                        future.set_result(result)
                    except Exception as exc:
                        future.set_exception(exc)
        except BaseException as exc:
            if not self._ready.done():
                self._ready.set_exception(exc)

    def call(self, method, *, namespace="default", **kwargs):
        if method not in OPERATIONS:
            raise ValueError("Unsupported service operation")
        future = Future()
        with self._guard:
            if self._closed:
                raise RuntimeError("Knowledge service is closed")
            try:
                self._queue.put_nowait((method, namespace, kwargs, future))
            except Full as exc:
                raise RuntimeError(
                    "Knowledge service queue is full; retry the same idempotency key"
                ) from exc
        return future.result(timeout=self._request_timeout)

    def client(self, namespace, writer):
        return KnowledgeClient(self, namespace, Writer.model_validate(writer))

    def close(self):
        with self._guard:
            if not self._closed:
                self._closed = True
                self._queue.put(None)
        self._thread.join(timeout=30)
        if self._thread.is_alive():
            raise RuntimeError("Writer is still draining; do not start a second owner")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class KnowledgeClient:
    def __init__(self, service, namespace, writer):
        self.service, self.namespace, self.writer = service, namespace, writer

    def learn(self, records):
        if isinstance(records, Event):
            records = [records.model_dump(mode="json")]
        elif isinstance(records, (str, bytes)):
            records = json.loads(records, object_pairs_hook=unique_keys)
        if isinstance(records, dict):
            records = [records]
        # Snapshot mutable inputs before enqueue, without interpreting evidence text.
        records = [r.model_dump(mode="json") if isinstance(r, Event) else r for r in records]
        records = deepcopy(records)
        for event in records:
            if event.get("namespace", self.namespace) != self.namespace:
                raise ValueError("Client cannot submit to a different namespace")
            supplied = event.get("writer")
            if supplied is not None and Writer.model_validate(supplied) != self.writer:
                raise ValueError("Event writer differs from the client attribution")
            event["namespace"] = self.namespace
            event["writer"] = self.writer.model_dump(mode="json")
        events = EVENTS.validate_python(records)
        frozen_json = "[" + ",".join(event.model_dump_json() for event in events) + "]"
        return self.service.call("learn", namespace=self.namespace, records=frozen_json)

    def snapshot(self, **kwargs):
        return self.service.call("snapshot", namespace=self.namespace, **kwargs)

    def history(self, **kwargs):
        return self.service.call("history", namespace=self.namespace, **kwargs)

    def _agent_read(self, operation, query):
        if query is None:
            raise NotImplementedError("Supply a structured query")
        from paco import agent_models

        model = getattr(agent_models, operation.title() + "Query").model_validate(query)
        namespace = model.query.namespace if operation == "verify" else model.namespace
        if namespace != self.namespace:
            raise ValueError("Query differs from bound namespace")
        return self.service.call(
            operation, namespace=self.namespace, query=model.model_dump(mode="json")
        )

    def recall(self, query=None):
        return self._agent_read("recall", query)

    def resolve(self, query=None):
        return self._agent_read("resolve", query)

    def compute(self, query, *, reference=False):
        from paco.compute_models import ComputeQuery

        query = ComputeQuery.model_validate(query)
        if query.namespace != self.namespace:
            raise ValueError("Compute query differs from bound namespace")
        return self.service.call(
            "compute",
            namespace=self.namespace,
            query=query.model_dump(mode="json"),
            reference=reference,
        )

    def verify(self, query=None):
        return self._agent_read("verify", query)

    def trace(self, result, *, fact_id=None):
        from paco.compute_models import ComputeResult

        result = ComputeResult.model_validate(result)
        if result.query.namespace != self.namespace:
            raise ValueError("Trace result differs from bound namespace")
        return self.service.call(
            "trace",
            namespace=self.namespace,
            result=result.model_dump(mode="json"),
            fact_id=fact_id,
        )


def http_handler(service):
    """HTTP protocol boundary, separately testable without socket connections."""
    from http.server import BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/learn":
                self._reply(501, {"error": "Operation is not implemented"})
                return
            try:
                self.connection.settimeout(10)
                if (
                    self.headers.get("Origin")
                    or self.headers.get("Content-Type", "").split(";")[0] != "application/json"
                ):
                    raise ValueError(
                        "This local API accepts application/json from non-browser clients only"
                    )
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 2000000:
                    raise ValueError("Request body must be 1..2000000 bytes")
                data = json.loads(self.rfile.read(size), object_pairs_hook=unique_keys)
                if set(data) != {"namespace", "writer", "events"}:
                    raise ValueError("Request requires namespace, writer and events only")
                inserted = service.client(data["namespace"], data["writer"]).learn(data["events"])
                self._reply(200, {"namespace": data["namespace"], "inserted_events": inserted})
            except (ValueError, TypeError) as exc:
                self._reply(409, {"error": str(exc)})
            except Exception:
                self._reply(503, {"error": "Writer unavailable; retry the same event/key"})

        def _reply(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass  # No raw evidence or writer metadata in automatic HTTP logs.

    return Handler


def loopback_server(service, *, port=0):
    """Construct the local transport without starting a background server."""
    from http.server import ThreadingHTTPServer

    return ThreadingHTTPServer(("127.0.0.1", port), http_handler(service))


def serve(path, *, port=8765):
    """Explicit loopback learn adapter, no MCP server or authentication."""
    with KnowledgeService(path) as service:
        server = loopback_server(service, port=port)
        try:
            server.serve_forever()
        finally:
            server.server_close()
