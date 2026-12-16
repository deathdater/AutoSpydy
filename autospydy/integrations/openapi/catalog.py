"""OpenAPI 3.x / Swagger specification importer and API operation catalog."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import yaml
from pydantic import BaseModel, Field

from autospydy.core.contracts import new_id, utc_now_iso
from autospydy.persistence import DatabaseManager


class ApiOperation(BaseModel):
    operation_id: str
    method: str
    path: str
    summary: str = ""
    parameters: list[dict[str, Any]] = Field(default_factory=list)
    request_schema: dict[str, Any] = Field(default_factory=dict)
    response_schema: dict[str, Any] = Field(default_factory=dict)


class ApiServiceSpec(BaseModel):
    spec_id: str = Field(default_factory=lambda: new_id("api"))
    project_id: str = "default"
    name: str
    version: str = "1.0.0"
    base_url: str = ""
    spec_format: str = "openapi3"
    operations: list[ApiOperation] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


class OpenApiCatalog:
    """Parses, validates, persists, and lists OpenAPI 3.x / Swagger 2.0 specifications."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def parse_spec(
        self, raw_spec: dict[str, Any], project_id: str = "default", fallback_base_url: str = ""
    ) -> ApiServiceSpec:
        if not isinstance(raw_spec, dict) or "paths" not in raw_spec:
            raise ValueError("Invalid OpenAPI specification: missing 'paths' section.")

        info = raw_spec.get("info") or {}
        name = str(info.get("title", "Imported API"))
        version = str(info.get("version", "1.0.0"))
        servers = raw_spec.get("servers") or []
        base_url = str(servers[0].get("url", "")) if servers else fallback_base_url
        spec_format = "openapi3" if "openapi" in raw_spec else "swagger2"

        operations: list[ApiOperation] = []
        for path, methods in (raw_spec.get("paths") or {}).items():
            if not isinstance(methods, dict):
                continue
            for method, details in methods.items():
                if method.lower() not in ("get", "post", "put", "patch", "delete", "head", "options"):
                    continue
                if not isinstance(details, dict):
                    continue
                op_id = str(details.get("operationId") or f"{method.lower()}_{path.strip('/').replace('/', '_')}")
                req_schema: dict[str, Any] = {}
                req_body = details.get("requestBody") or {}
                if isinstance(req_body, dict):
                    content = req_body.get("content") or {}
                    json_ct = content.get("application/json") or {}
                    if isinstance(json_ct, dict):
                        req_schema = dict(json_ct.get("schema") or {})

                resp_schema: dict[str, Any] = {}
                responses = details.get("responses") or {}
                ok_resp = responses.get("200") or responses.get("201") or {}
                if isinstance(ok_resp, dict):
                    content = ok_resp.get("content") or {}
                    json_ct = content.get("application/json") or {}
                    if isinstance(json_ct, dict):
                        resp_schema = dict(json_ct.get("schema") or {})

                operations.append(
                    ApiOperation(
                        operation_id=op_id,
                        method=method.upper(),
                        path=path,
                        summary=str(details.get("summary") or details.get("description") or ""),
                        parameters=list(details.get("parameters") or []),
                        request_schema=req_schema,
                        response_schema=resp_schema,
                    )
                )

        spec = ApiServiceSpec(
            project_id=project_id,
            name=name,
            version=version,
            base_url=base_url,
            spec_format=spec_format,
            operations=operations,
        )
        self._save(spec)
        return spec

    def import_from_file(self, path: Path, project_id: str = "default") -> ApiServiceSpec:
        text = path.read_text(encoding="utf-8")
        raw = yaml.safe_load(text)
        return self.parse_spec(raw, project_id=project_id)

    async def import_from_url(self, url: str, project_id: str = "default") -> ApiServiceSpec:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            raw = yaml.safe_load(resp.text)
        base = url.rsplit("/", 1)[0]
        return self.parse_spec(raw, project_id=project_id, fallback_base_url=base)

    def _save(self, spec: ApiServiceSpec) -> None:
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO api_specs (
                    id, project_id, name, base_url, spec_format, spec_json, operations_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    spec.spec_id,
                    spec.project_id,
                    spec.name,
                    spec.base_url,
                    spec.spec_format,
                    spec.model_dump_json(),
                    len(spec.operations),
                    spec.created_at,
                ),
            )

    def list_specs(self, project_id: str | None = None) -> list[ApiServiceSpec]:
        if project_id:
            rows = self.db.conn().execute(
                "SELECT spec_json FROM api_specs WHERE project_id=? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
        else:
            rows = self.db.conn().execute(
                "SELECT spec_json FROM api_specs ORDER BY created_at DESC"
            ).fetchall()
        return [ApiServiceSpec(**json.loads(r["spec_json"])) for r in rows]
