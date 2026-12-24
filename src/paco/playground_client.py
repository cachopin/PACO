"""Short-lived official MCP calls for a local UI; never opens a database."""

import asyncio
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from paco.mcp_example import call
from paco.service_client import session

MAX_IMPORT_BYTES = 1_000_000


def parse_import(name, content):
    if len(content) > MAX_IMPORT_BYTES:
        raise ValueError("Import exceeds 1 MB")
    text = content.decode("utf-8-sig")
    suffix = Path(name).suffix.lower()
    if suffix == ".txt":
        messages = [s.strip() for s in text.replace("\r\n", "\n").split("\n\n") if s.strip()]
        if not 1 <= len(messages) <= 16 or any(len(m) > 8000 for m in messages):
            raise ValueError(
                "Use 1..16 blank-line-separated messages, each at most 8000 characters"
            )
        return dict(kind="messages", items=messages)
    if suffix not in (".json", ".jsonl"):
        raise ValueError("Use TXT, JSON or JSONL")
    from paco.ledger import unique_keys

    if suffix == ".jsonl":
        items = [
            json.loads(line, object_pairs_hook=unique_keys)
            for line in text.splitlines()
            if line.strip()
        ]
    else:
        items = json.loads(text, object_pairs_hook=unique_keys)
        if isinstance(items, dict):
            items = items.get("events", [items])
    if (
        not isinstance(items, list)
        or not 1 <= len(items) <= 100
        or not all(isinstance(v, dict) for v in items)
    ):
        raise ValueError("Import must contain 1..100 structured event objects")
    return dict(kind="events", items=items)


def error_message(exc):
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(error_message(e) for e in exc.exceptions)[:2000]
    return str(exc)[:2000] or type(exc).__name__


class PlaygroundClient:
    def __init__(self, url, token_file):
        self.url = url
        self.token_file = str(token_file)
        self.last_seconds = 0.0

    def call(self, name, arguments):
        async def rpc():
            token = Path(self.token_file).read_text().strip()
            async with session(self.url, token) as (client, _):
                return await call(client, name, arguments)

        start = perf_counter()
        try:
            return asyncio.run(asyncio.wait_for(rpc(), timeout=20))
        except Exception as exc:
            raise ValueError(
                "Service request failed: "
                + error_message(exc)
                + ". Check the running service, loopback URL and local token file."
            ) from exc
        finally:
            self.last_seconds = perf_counter() - start

    def submit(self, namespace, operation, arguments, identifier=None):
        return self.call(
            "request_submit",
            dict(
                request=dict(
                    namespace=namespace,
                    operation=operation,
                    arguments=arguments,
                    id=identifier or uuid4().hex,
                )
            ),
        )

    def status(self, receipt):
        return self.call(
            "request_status", dict(namespace=receipt["namespace"], identifier=receipt["id"])
        )

    def recall(
        self,
        namespace,
        valid_at,
        kinds,
        *,
        checkpoint=None,
        offset=0,
        ids=(),
        as_of=None,
        active=True,
    ):
        return self.call(
            "recall",
            dict(
                query=dict(
                    namespace=namespace,
                    valid_at=valid_at,
                    kinds=list(kinds),
                    through_event_id=checkpoint,
                    as_of=as_of,
                    offset=offset,
                    ids=list(ids),
                    active_only=active,
                    limit=50,
                )
            ),
        )


def demo_batches(namespace, stage):
    """Existing fictional fixture with its explicit independent contributor attribution."""
    from paco.compute_example import fixture

    data = fixture()
    batches = []
    for event in data["batches"][stage]:
        writer = event.get("writer", data["writers"][stage])
        if not batches or batches[-1]["writer"] != writer:
            batches.append(dict(namespace=namespace, writer=writer, events=[]))
        batches[-1]["events"].append(dict(event, namespace=namespace))
    return batches
