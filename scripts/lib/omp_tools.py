"""Session-only, authenticated OpenBeast retrieval service for OMP."""

import asyncio
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import sys
import threading


def private_app(app, token):
    async def authenticated(scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if "origin" in {
                k.decode("latin1") for k in headers
            } or not secrets.compare_digest(
                headers.get(b"authorization", b""), b"Bearer " + token.encode()
            ):
                await send(
                    {"type": "http.response.start", "status": 403, "headers": []}
                )
                await send({"type": "http.response.body", "body": b""})
                return
        await app(scope, receive, send)

    return authenticated


def main():
    logging.disable(logging.INFO)
    import uvicorn

    settings = json.loads(sys.stdin.readline())
    tools = {"skill", "language_reference", "platform_docs"}
    if settings["search"]:
        tools.update({"web_search", "fetch"})
        os.environ["SEARXNG_URL"] = settings["search"]
    os.environ["OPENBEAST_MCP_TOOLS"] = ",".join(sorted(tools))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agents"))
    from mcp_server import mcp

    if {tool.name for tool in asyncio.run(mcp.list_tools())} != tools:
        raise RuntimeError("Unexpected tools registered")
    app = mcp.streamable_http_app(
        json_response=True, stateless_http=True, max_request_body_size=128 * 1024
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(16)
        server = uvicorn.Server(
            uvicorn.Config(
                private_app(app, settings["token"]),
                access_log=False,
                log_level="error",
                ws="none",
                limit_concurrency=12,
                timeout_graceful_shutdown=1,
            )
        )

        def watch():
            sys.stdin.buffer.read()
            server.should_exit = True

        threading.Thread(target=watch, daemon=True).start()
        print(sock.getsockname()[1], flush=True)
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
