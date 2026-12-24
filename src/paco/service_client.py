"""Optional native loopback MCP client helpers, without database access."""

import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from time import monotonic
from urllib.parse import urlparse

from paco.mcp_example import call


@asynccontextmanager
async def session(url, token):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Persistent client supports loopback HTTP only")
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token}, trust_env=False, timeout=30
    ) as http:
        async with streamable_http_client(url.rstrip("/") + "/mcp", http_client=http) as (
            r,
            w,
            sid,
        ):
            async with ClientSession(r, w, read_timeout_seconds=timedelta(seconds=300)) as client:
                await client.initialize()
                yield client, sid()


async def submit(client, operation, arguments, *, namespace="default", identifier=None):
    from paco.service_jobs import JobRequest

    request = JobRequest(
        operation=operation,
        arguments=arguments,
        namespace=namespace,
        **({"id": identifier} if identifier else {}),
    )
    return await call(client, "request_submit", {"request": request.model_dump(mode="json")})


async def wait(client, receipt, *, timeout=240):
    deadline = monotonic() + timeout
    while receipt["state"] in ("queued", "running"):
        if monotonic() >= deadline:
            raise TimeoutError(
                "Client stopped waiting; admitted work may still complete. Retry the same ID."
            )
        await asyncio.sleep(0.05)
        receipt = await call(
            client, "request_status", dict(namespace=receipt["namespace"], identifier=receipt["id"])
        )
    return receipt


async def execute(client, operation, arguments, *, namespace="default", identifier=None):
    receipt = await wait(
        client,
        await submit(client, operation, arguments, namespace=namespace, identifier=identifier),
    )
    if receipt["state"] != "completed":
        raise ValueError(str(receipt))
    return receipt
