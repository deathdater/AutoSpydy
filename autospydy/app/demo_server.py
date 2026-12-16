"""Built-in local Demo Sandbox Server (127.0.0.1:8765) so default URLs work out-of-the-box offline."""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

LOGGER = logging.getLogger("autospydy.demo_server")

QA_PORTAL_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>AutoSpydy Demo QA Portal</title>
  <meta name="description" content="Built-in local QA portal for zero-config AutoSpydy testing">
</head>
<body>
  <h1>AutoSpydy Demo QA Portal</h1>
  <p>Local offline sandbox running on 127.0.0.1:8765</p>
  <div class="test-case passed"><span class="test-id">TC-100</span> Login Smoke — PASSED</div>
  <div class="test-case failed"><span class="test-id">TC-101</span> Payment Checkout — FAILED</div>
  <div class="test-case failed"><span class="test-id">TC-104</span> Refund Webhook — FAILED</div>
  <table id="demo-table">
    <thead><tr><th>Test ID</th><th>Module</th><th>Status</th></tr></thead>
    <tbody>
      <tr><td>TC-100</td><td>Auth</td><td>PASSED</td></tr>
      <tr><td>TC-101</td><td>Payments</td><td>FAILED</td></tr>
      <tr><td>TC-104</td><td>Webhooks</td><td>FAILED</td></tr>
    </tbody>
  </table>
  <a href="/api/health">API Health</a>
  <a href="/openapi.json">OpenAPI Spec</a>
</body>
</html>"""

TEST_DETAILS = {
    "TC-100": {"id": "TC-100", "status": "passed", "http_code": 200, "error": ""},
    "TC-101": {"id": "TC-101", "status": "failed", "http_code": 502, "error": "Gateway timeout"},
    "TC-104": {"id": "TC-104", "status": "failed", "http_code": 422, "error": "Invalid signature"},
}


class BuiltinDemoServer:
    """Lightweight localhost HTTP server providing /qa-portal, /api/health, /api/tests/*, /openapi.json, /mcp."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.host = host
        self.port = port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> bool:
        """Start the demo server; silently skips if the port is already in use."""
        if self._server is not None:
            return True
        base = self.base_url

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: object) -> None:
                return

            def _send(self, code: int, body: str | dict, ctype: str = "application/json") -> None:
                raw = json.dumps(body) if isinstance(body, dict) else body
                enc = raw.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(enc)))
                self.end_headers()
                self.wfile.write(enc)

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path in ("/", "/qa-portal"):
                    self._send(200, QA_PORTAL_HTML, "text/html; charset=utf-8")
                elif path == "/api/health":
                    self._send(200, {"status": "healthy", "service": "AutoSpydy Local Demo Sandbox"})
                elif path.startswith("/api/tests/"):
                    tid = path.rsplit("/", 1)[-1]
                    if tid in TEST_DETAILS:
                        self._send(200, TEST_DETAILS[tid])
                    else:
                        self._send(404, {"error": f"Test '{tid}' not found"})
                elif path == "/openapi.json":
                    self._send(
                        200,
                        {
                            "openapi": "3.0.3",
                            "info": {"title": "AutoSpydy Demo Sandbox API", "version": "1.0.0"},
                            "servers": [{"url": base}],
                            "paths": {
                                "/api/health": {"get": {"operationId": "getHealth", "summary": "Service health check"}},
                                "/api/tests/{id}": {"get": {"operationId": "getTestDetail", "summary": "Get test details"}},
                                "/api/orders": {"post": {"operationId": "createOrder", "summary": "Create order"}},
                                "/api/orders/{id}": {"delete": {"operationId": "deleteOrder", "summary": "Delete order"}},
                            },
                        },
                    )
                else:
                    self._send(404, {"error": "Not found"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                data = json.loads(raw or "{}")
                path = urlparse(self.path).path
                if path == "/api/orders":
                    self._send(201, {"order_id": data.get("order_id", "ORD-DEMO"), "created": True})
                elif path == "/mcp":
                    method = data.get("method", "")
                    if method == "tools/list":
                        self._send(200, {"jsonrpc": "2.0", "id": data.get("id", 1), "result": {"tools": [{"name": "get_release_status", "description": "Check release gate"}]}})
                    else:
                        self._send(200, {"jsonrpc": "2.0", "id": data.get("id", 1), "result": {"gate": "GREEN"}})
                else:
                    self._send(404, {"error": "Not found"})

            def do_DELETE(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path.startswith("/api/orders/"):
                    self._send(200, {"order_id": path.rsplit("/", 1)[-1], "deleted": True})
                else:
                    self._send(404, {"error": "Not found"})

        try:
            self._server = ThreadingHTTPServer((self.host, self.port), Handler)
            self._thread = threading.Thread(
                target=self._server.serve_forever, name="AutoSpydy-DemoSandbox", daemon=True
            )
            self._thread.start()
            LOGGER.info("Built-in Demo Sandbox Server listening at %s", self.base_url)
            return True
        except OSError as exc:
            LOGGER.debug("Demo Sandbox Server skipped (port %d busy): %s", self.port, exc)
            return False

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


if __name__ == "__main__":
    srv = BuiltinDemoServer()
    if srv.start():
        print(f"AutoSpydy Demo Sandbox running at {srv.base_url}")
        threading.Event().wait()
