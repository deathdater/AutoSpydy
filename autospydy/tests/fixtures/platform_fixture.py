"""Local controlled HTTP fixture server for QA Portal, REST API, OpenAPI 3.0, and MCP JSON-RPC."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

QA_PORTAL_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>QA Portal</title></head>
<body>
  <h1>Latest Test Run</h1>
  <div class="test-case passed"><span class="test-id">TC-100</span> Login Smoke</div>
  <div class="test-case failed"><span class="test-id">TC-101</span> Payment Checkout</div>
  <div class="test-case failed"><span class="test-id">TC-104</span> Refund Webhook</div>
</body></html>"""

TEST_DETAILS = {
    "TC-101": {"id": "TC-101", "status": "failed", "http_code": 502, "error": "Gateway timeout"},
    "TC-104": {"id": "TC-104", "status": "failed", "http_code": 422, "error": "Invalid signature"},
}

OPENAPI_SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "AutoSpydy Fixture API", "version": "1.0.0"},
    "paths": {
        "/api/tests/{id}": {
            "get": {
                "operationId": "getTestDetail",
                "summary": "Retrieve failure details for a test case ID",
                "responses": {"200": {"description": "OK"}},
            }
        },
        "/api/orders": {
            "post": {"operationId": "createOrder", "summary": "Create order"},
        },
        "/api/orders/{id}": {
            "delete": {"operationId": "deleteOrder", "summary": "Delete order"},
        },
    },
}


class PlatformFixtureServer:
    """In-process threaded HTTP server providing deterministic QA portal, REST, OpenAPI, and MCP."""

    def __init__(self) -> None:
        self.flaky_calls = 0
        self.created_orders: list[str] = []
        self.deleted_orders: list[str] = []
        self.whatsapp_messages: list[dict] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def start(self) -> None:
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: object) -> None:
                return

            def _send(self, code: int, body: str | dict, content_type: str = "application/json") -> None:
                raw = json.dumps(body) if isinstance(body, dict) else body
                encoded = raw.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path == "/qa-portal":
                    self._send(200, QA_PORTAL_HTML, "text/html; charset=utf-8")
                elif path == "/openapi.json":
                    spec = dict(OPENAPI_SPEC)
                    spec["servers"] = [{"url": fixture.base_url}]
                    self._send(200, spec)
                elif path.startswith("/api/tests/"):
                    tid = path.rsplit("/", 1)[-1]
                    if tid in TEST_DETAILS:
                        self._send(200, TEST_DETAILS[tid])
                    else:
                        self._send(404, {"error": "not found"})
                elif path == "/api/flaky":
                    fixture.flaky_calls += 1
                    if fixture.flaky_calls == 1:
                        self._send(503, {"error": "transient 503 failure"})
                    else:
                        self._send(200, {"ok": True, "attempt": fixture.flaky_calls})
                elif path == "/api/health":
                    self._send(200, {"status": "healthy"})
                else:
                    self._send(404, {"error": "unknown path"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                data = json.loads(raw or "{}")
                path = urlparse(self.path).path

                if path == "/api/orders":
                    oid = str(data.get("order_id", f"ord-{len(fixture.created_orders) + 1}"))
                    fixture.created_orders.append(oid)
                    self._send(201, {"order_id": oid, "created": True})
                elif path.endswith("/messages"):
                    fixture.whatsapp_messages.append(
                        {"auth": self.headers.get("Authorization", ""), "payload": data}
                    )
                    self._send(
                        200,
                        {"messaging_product": "whatsapp", "messages": [{"id": f"wamid.test_{len(fixture.whatsapp_messages)}"}]},
                    )
                elif path == "/mcp":
                    method = data.get("method", "")
                    req_id = data.get("id", 1)
                    if method == "tools/list":
                        self._send(
                            200,
                            {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "result": {
                                    "tools": [
                                        {
                                            "name": "get_release_status",
                                            "description": "Return current release gate status.",
                                            "inputSchema": {"type": "object", "properties": {"env": {"type": "string"}}},
                                        }
                                    ]
                                },
                            },
                        )
                    elif method == "tools/call":
                        args = (data.get("params") or {}).get("arguments") or {}
                        self._send(
                            200,
                            {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "result": {"env": args.get("env", "qa"), "gate": "GREEN"},
                            },
                        )
                    else:
                        self._send(200, {"jsonrpc": "2.0", "id": req_id, "error": "unknown method"})
                else:
                    self._send(404, {"error": "not found"})

            def do_DELETE(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path.startswith("/api/orders/"):
                    oid = path.rsplit("/", 1)[-1]
                    fixture.deleted_orders.append(oid)
                    self._send(200, {"order_id": oid, "deleted": True})
                else:
                    self._send(404, {"error": "not found"})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
