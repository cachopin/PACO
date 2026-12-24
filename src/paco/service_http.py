"""Optional authenticated loopback MCP service; the ledger has exactly one owner."""

import asyncio
import json
import os
import secrets
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from paco.service_jobs import JobRequest, JobStatus


def access_token(path):
    path = Path(path)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        token = path.read_text().strip()
        if len(token) < 32 or len(token) > 256 or not token.isascii():
            raise ValueError(
                "Invalid local token file; use a 32..256 character ASCII secret"
            ) from None
        return token
    token = secrets.token_urlsafe(32)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(token)
    return token


class LocalBoundary:
    """Reject browser origins, nonlocal hosts, excess sessions, bodies and requests."""

    def __init__(self, app, manager, token, port, *, max_sessions=16, max_requests=32):
        self.app, self.manager, self.token = app, manager, token
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.max_sessions, self.max_requests = max_sessions, max_requests
        self.active = 0
        self.creation = asyncio.Lock()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from starlette.responses import JSONResponse

        async def reject(code, detail):
            await JSONResponse({"error": detail}, status_code=code)(scope, receive, send)

        headers = {}
        for key, value in scope["headers"]:
            if key in headers and key in (b"host", b"authorization", b"content-length"):
                return await reject(400, "Duplicate security header")
            headers[key] = value
        if headers.get(b"host", b"").decode("latin1") not in self.hosts or b"origin" in headers:
            return await reject(403, "Only trusted local native clients are supported")
        expected = ("Bearer " + self.token).encode()
        if not secrets.compare_digest(headers.get(b"authorization", b""), expected):
            return await reject(401, "Local bearer token required")
        if self.active >= self.max_requests:
            return await reject(429, "HTTP admission capacity exhausted")
        self.active += 1
        try:
            body = bytearray()
            while True:
                message = await asyncio.wait_for(receive(), 10)
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > 2_000_000:
                    return await reject(413, "Request exceeds 2 MB")
                if not message.get("more_body", False):
                    break
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            new_session = scope["path"] == "/mcp" and b"mcp-session-id" not in headers
            if new_session:
                async with self.creation:
                    # SDK 1.27 lifecycle owns transports; cap creation before allocation.
                    sessions = self.manager._server_instances
                    for key, transport in list(sessions.items()):
                        if transport.is_terminated:
                            sessions.pop(key, None)
                    if len(sessions) >= self.max_sessions:
                        return await reject(429, "MCP session capacity exhausted")
                    await self.app(scope, replay, send)
            else:
                await self.app(scope, replay, send)
        except TimeoutError:
            await reject(408, "Request body timeout")
        finally:
            self.active -= 1


def create_app(runtime, token, port, *, stop=lambda: None, max_sessions=16):
    import anyio
    from mcp.server.fastmcp.server import StreamableHTTPASGIApp
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from mcp.server.transport_security import TransportSecuritySettings
    from mcp.types import ToolAnnotations
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from paco.mcp_server import create_server

    server = create_server(runtime.knowledge, concurrent=True)
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    @server.tool(annotations=write)
    async def request_submit(request: JobRequest) -> JobStatus:
        """Admit bounded asynchronous work. Semantic compilation never commits knowledge."""
        return await anyio.to_thread.run_sync(runtime.submit, request)

    @server.tool(annotations=read)
    async def request_status(namespace: str, identifier: str) -> JobStatus:
        """Poll a retained request. Unknown/expired does not mean a commit failed."""
        return runtime.jobs.status(namespace, identifier)

    @server.tool(annotations=write)
    async def request_cancel(namespace: str, identifier: str) -> JobStatus:
        """Cancel queued work only; running native inference and commits are not interrupted."""
        return runtime.jobs.cancel(namespace, identifier)

    @server.tool(annotations=read)
    async def service_diagnostics() -> dict[str, Any]:
        """Read local process, queue and model diagnostics; no source content is executed."""
        return runtime.diagnostics()

    manager = StreamableHTTPSessionManager(
        server._mcp_server,
        json_response=True,
        session_idle_timeout=120,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}"],
            allowed_origins=[],
        ),
    )

    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield

    async def health(request):
        return JSONResponse(runtime.diagnostics(), status_code=200 if not runtime.closed else 503)

    async def shutdown(request):
        stop()
        return JSONResponse({"stopping": True})

    async def reset(request):
        await anyio.to_thread.run_sync(runtime.worker.reset)
        return JSONResponse({"worker_reset": True, "ledger_unchanged": True})

    app = Starlette(
        lifespan=lifespan,
        routes=[
            Route("/mcp", StreamableHTTPASGIApp(manager), methods=["GET", "POST", "DELETE"]),
            Route("/health", health),
            Route("/ready", health),
            Route("/shutdown", shutdown, methods=["POST"]),
            Route("/worker/reset", reset, methods=["POST"]),
        ],
    )
    return LocalBoundary(app, manager, token, port, max_sessions=max_sessions)


def run_service(
    database, *, port=8766, token_file=None, ready_file=None, worker_config=None, worker_target=None
):
    import numpy  # noqa: F401
    import scipy.linalg  # noqa: F401
    import scipy.sparse  # noqa: F401
    import sparse  # noqa: F401
    import uvicorn

    from paco.persistent import PersistentRuntime

    database = Path(database).resolve()
    token_file = Path(token_file or str(database) + ".service-token").resolve()
    token = access_token(token_file)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", port))
        listener.listen(64)
        actual_port = listener.getsockname()[1]
        with PersistentRuntime(
            database, worker_config=worker_config, worker_target=worker_target
        ) as runtime:
            server = None

            def stop():
                server.should_exit = True

            app = create_app(runtime, token, actual_port, stop=stop)
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host="127.0.0.1",
                    port=actual_port,
                    log_level="warning",
                    access_log=False,
                    timeout_graceful_shutdown=10,
                )
            )
            info = dict(
                url=f"http://127.0.0.1:{actual_port}",
                pid=os.getpid(),
                token_file=str(token_file),
                database=str(database),
            )
            if ready_file:
                Path(ready_file).write_text(json.dumps(info), encoding="utf-8")
            print(json.dumps(info), flush=True)
            server.run(sockets=[listener])
    finally:
        listener.close()
