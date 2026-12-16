"""First-class REST/GraphQL API orchestration client with auth refs, assertions, and evidence."""

from __future__ import annotations

import base64
import time
from typing import Any

import httpx
import jsonschema

from autospydy.core.contracts import new_id
from autospydy.core.security import CredentialManager, sanitize_mapping


def _extract_json_path(data: Any, path: str) -> Any:
    """Resolve simple dot-path expressions (e.g. 'data.items.0.status')."""
    curr = data
    for part in path.lstrip("$.").split("."):
        if not part:
            continue
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        elif isinstance(curr, list) and part.isdigit() and int(part) < len(curr):
            curr = curr[int(part)]
        else:
            return None
    return curr


class HttpxApiClient:
    """Executes HTTP/REST/GraphQL requests with credential resolution, assertions, and evidence."""

    def __init__(
        self,
        credentials: CredentialManager | None = None,
        max_body_bytes: int = 4096,
    ) -> None:
        self.credentials = credentials
        self.max_body_bytes = max_body_bytes

    def _apply_auth(
        self, headers: dict[str, str], auth: dict[str, Any] | None
    ) -> dict[str, str]:
        if not auth:
            return headers
        auth_type = str(auth.get("type", "")).lower()
        secret_ref = str(auth.get("credential_ref", ""))
        secret = self.credentials.get_secret(secret_ref) if (self.credentials and secret_ref) else auth.get("value", "")

        if auth_type == "bearer" and secret:
            headers["Authorization"] = f"Bearer {secret}"
        elif auth_type == "api_key" and secret:
            header_name = str(auth.get("header_name", "X-API-Key"))
            headers[header_name] = str(secret)
        elif auth_type == "basic":
            user = str(auth.get("username", ""))
            token = base64.b64encode(f"{user}:{secret or ''}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        return headers

    async def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        data: Any = None,
        auth: dict[str, Any] | None = None,
        timeout_seconds: float = 15.0,
        expected_status: int | list[int] | None = None,
        json_schema: dict[str, Any] | None = None,
        assertions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Execute an HTTP request, validate assertions/schema, and return sanitized evidence."""
        correlation_id = new_id("cor")
        req_headers = dict(headers or {})
        req_headers.setdefault("X-Correlation-ID", correlation_id)
        req_headers = self._apply_auth(req_headers, auth)

        t0 = time.monotonic()
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=True) as client:
            resp = await client.request(
                method=method.upper(),
                url=url,
                headers=req_headers,
                params=params,
                json=json_body,
                data=data,
            )
        duration_ms = int((time.monotonic() - t0) * 1000)

        try:
            body_parsed: Any = resp.json()
        except Exception:
            body_parsed = resp.text[: self.max_body_bytes]

        # Run built-in validations
        validation_results: list[dict[str, Any]] = []
        if expected_status is not None:
            allowed = [expected_status] if isinstance(expected_status, int) else list(expected_status)
            if resp.status_code not in allowed:
                raise AssertionError(
                    f"API status assertion failed: expected {allowed}, got {resp.status_code} ({url})"
                )
            validation_results.append({"type": "status", "passed": True, "actual": resp.status_code})

        if json_schema is not None:
            jsonschema.validate(instance=body_parsed, schema=json_schema)
            validation_results.append({"type": "json_schema", "passed": True})

        for rule in assertions or []:
            kind = str(rule.get("type", "json_path"))
            if kind == "json_path":
                actual = _extract_json_path(body_parsed, str(rule.get("path", "")))
                expected = rule.get("equals")
                if actual != expected:
                    raise AssertionError(
                        f"API JSONPath assertion failed for '{rule.get('path')}': expected {expected!r}, got {actual!r}"
                    )
                validation_results.append({"type": "json_path", "path": rule.get("path"), "passed": True})
            elif kind == "max_duration_ms":
                limit_ms = int(rule.get("value", 5000))
                if duration_ms > limit_ms:
                    raise AssertionError(f"API response time {duration_ms}ms exceeded {limit_ms}ms")
                validation_results.append({"type": "max_duration_ms", "passed": True, "actual_ms": duration_ms})

        return {
            "correlation_id": correlation_id,
            "method": method.upper(),
            "url": str(resp.url),
            "status_code": resp.status_code,
            "duration_ms": duration_ms,
            "headers": sanitize_mapping(dict(resp.headers)),
            "body": body_parsed,
            "validations": validation_results,
            "evidence": {
                "request_headers": sanitize_mapping(req_headers),
                "request_body": sanitize_mapping(json_body if json_body is not None else data),
                "response_status": resp.status_code,
                "duration_ms": duration_ms,
            },
        }
