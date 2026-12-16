"""Interchangeable ModelProvider adapters (Deterministic Local, Ollama, OpenAI-Compatible) & Router."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from autospydy.core.configuration import AppConfig
from autospydy.core.contracts import (
    ModelCapabilities,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    RiskLevel,
    SideEffectType,
)
from autospydy.core.security import CredentialManager

LOGGER = logging.getLogger("autospydy.models")


class RuleBasedLocalPlannerProvider(ModelProvider):
    """Built-in deterministic local planner requiring zero AI model and zero internet."""

    provider_id = "rule_planner"
    display_name = "Deterministic Local Planner (Offline)"
    capabilities = ModelCapabilities(
        streaming=False,
        tool_calling=True,
        structured_output=True,
        multimodal=False,
        local=True,
        context_window=32768,
        estimated_ram_gb=0.0,
    )

    async def generate(self, request: ModelRequest) -> ModelResponse:
        t0 = time.monotonic()
        user_text = " ".join(
            m.get("content", "") for m in request.messages if m.get("role") == "user"
        )
        lower = user_text.lower()

        url_match = re.search(r"https?://[^\s\"']+", user_text)
        base_url = url_match.group(0).rstrip(".,)") if url_match else "{{base_url}}"

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []

        if "delete" in lower:
            nodes = [
                {
                    "node_id": "delete_resource",
                    "node_type": "api",
                    "name": "Delete Target Resource",
                    "description": f"Execute DELETE request for objective: {user_text[:120]}",
                    "tool_id": "api.request",
                    "inputs": {"method": "DELETE", "url": base_url},
                    "risk_level": RiskLevel.HIGH.value,
                    "side_effect": SideEffectType.IRREVERSIBLE.value,
                }
            ]
        elif ("failed" in lower or "portal" in lower) and ("api" in lower or "report" in lower or "csv" in lower):
            portal_url = f"{base_url}/qa-portal" if base_url == "{{base_url}}" else base_url
            api_base = "{{api_base_url}}"
            nodes = [
                {
                    "node_id": "extract_failed",
                    "node_type": "browser",
                    "name": "Extract Failed Test IDs from QA Portal",
                    "description": "Open the QA portal and extract all failed test case IDs.",
                    "tool_id": "browser.extract",
                    "inputs": {"url": portal_url, "selector": ".test-case.failed .test-id"},
                    "output_key": "failed_extract",
                    "risk_level": RiskLevel.LOW.value,
                    "side_effect": SideEffectType.READ_ONLY.value,
                },
                {
                    "node_id": "fetch_api_details",
                    "node_type": "api",
                    "name": "Fetch API Details for Failed Tests",
                    "description": "Query the test details API for each extracted failed test ID.",
                    "tool_id": "api.batch_request",
                    "depends_on": ["extract_failed"],
                    "inputs": {
                        "items": "{{nodes.extract_failed.items}}",
                        "url_template": f"{api_base}/api/tests/{{item}}",
                        "method": "GET",
                        "expected_status": 200,
                    },
                    "output_key": "api_details",
                    "risk_level": RiskLevel.LOW.value,
                    "side_effect": SideEffectType.READ_ONLY.value,
                },
                {
                    "node_id": "export_report",
                    "node_type": "data",
                    "name": "Export Aggregated CSV Report",
                    "description": "Save combined failed test API responses to a CSV report.",
                    "tool_id": "data.export_csv",
                    "depends_on": ["fetch_api_details"],
                    "inputs": {
                        "rows": "{{nodes.fetch_api_details.results}}",
                        "filename": "failed_tests_report.csv",
                    },
                    "output_key": "csv_report",
                    "risk_level": RiskLevel.LOW.value,
                    "side_effect": SideEffectType.IDEMPOTENT.value,
                },
            ]
            edges = [
                {"source": "extract_failed", "target": "fetch_api_details"},
                {"source": "fetch_api_details", "target": "export_report"},
            ]
        else:
            nodes = [
                {
                    "node_id": "fetch_endpoint",
                    "node_type": "api",
                    "name": "Fetch Target Endpoint",
                    "description": f"Retrieve data for objective: {user_text[:120]}",
                    "tool_id": "api.request",
                    "inputs": {"method": "GET", "url": base_url, "expected_status": 200},
                    "output_key": "response",
                    "risk_level": RiskLevel.LOW.value,
                    "side_effect": SideEffectType.READ_ONLY.value,
                }
            ]

        plan = {
            "name": f"Planned Workflow: {user_text[:48]}",
            "description": user_text,
            "nodes": nodes,
            "edges": edges,
        }
        return ModelResponse(
            provider_id=self.provider_id,
            model_name="deterministic-planner",
            content=json.dumps(plan, indent=2),
            structured_data=plan,
            duration_ms=int((time.monotonic() - t0) * 1000),
        )

    async def health_check(self) -> tuple[bool, str]:
        return True, "Built-in deterministic planner ready (offline)."


class OllamaModelProvider(ModelProvider):
    """Local Ollama inference provider (http://127.0.0.1:11434)."""

    provider_id = "ollama_local"
    display_name = "Ollama Local Inference"
    capabilities = ModelCapabilities(
        streaming=True,
        tool_calling=True,
        structured_output=True,
        multimodal=False,
        local=True,
        context_window=8192,
        estimated_ram_gb=4.0,
    )

    def __init__(self, base_url: str = "http://127.0.0.1:11434", default_model: str = "llama3.2") -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model

    async def generate(self, request: ModelRequest) -> ModelResponse:
        t0 = time.monotonic()
        model = request.model_name or self.default_model
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.extend(request.messages)
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": request.temperature},
        }
        if request.response_schema is not None:
            payload["format"] = "json"

        async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

        content = str((data.get("message") or {}).get("content", ""))
        structured = None
        if request.response_schema is not None:
            try:
                structured = json.loads(content)
            except Exception:
                structured = None
        return ModelResponse(
            provider_id=self.provider_id,
            model_name=model,
            content=content,
            structured_data=structured,
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
            duration_ms=int((time.monotonic() - t0) * 1000),
        )

    async def health_check(self) -> tuple[bool, str]:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                models = [m.get("name") for m in resp.json().get("models", [])]
            return True, f"Ollama online ({len(models)} local model(s))"
        except Exception as exc:
            return False, f"Ollama unreachable at {self.base_url}: {exc}"


class OpenAICompatibleProvider(ModelProvider):
    """OpenAI-compatible inference adapter (LM Studio, vLLM, or remote API) with offline guard."""

    provider_id = "openai_compat"
    display_name = "OpenAI-Compatible Inference"
    capabilities = ModelCapabilities(
        streaming=True,
        tool_calling=True,
        structured_output=True,
        multimodal=False,
        local=False,
        context_window=32768,
    )

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:1234/v1",
        default_model: str = "local-model",
        api_key_ref: str = "",
        credentials: CredentialManager | None = None,
        config: AppConfig | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.api_key_ref = api_key_ref
        self.credentials = credentials
        self.config = config

    def _enforce_offline_mode(self) -> None:
        if self.config and self.config.offline_mode:
            host = (urlparse(self.base_url).hostname or "").lower()
            if host not in ("127.0.0.1", "localhost", "::1"):
                LOGGER.warning("Offline Mode blocked remote model call to %s", self.base_url)
                raise PermissionError(
                    f"Offline Mode is enabled: external model endpoint '{self.base_url}' is blocked."
                )

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self._enforce_offline_mode()
        t0 = time.monotonic()
        model = request.model_name or self.default_model
        headers = {"Content-Type": "application/json"}
        if self.credentials and self.api_key_ref:
            key = self.credentials.get_secret(self.api_key_ref)
            if key:
                headers["Authorization"] = f"Bearer {key}"

        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.extend(request.messages)
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions", headers=headers, json=payload
            )
            resp.raise_for_status()
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        content = str((choice.get("message") or {}).get("content", ""))
        usage = data.get("usage") or {}
        structured = None
        try:
            structured = json.loads(content)
        except Exception:
            structured = None
        return ModelResponse(
            provider_id=self.provider_id,
            model_name=model,
            content=content,
            structured_data=structured,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            duration_ms=int((time.monotonic() - t0) * 1000),
        )

    async def health_check(self) -> tuple[bool, str]:
        try:
            self._enforce_offline_mode()
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.base_url}/models")
                resp.raise_for_status()
            return True, f"Endpoint reachable: {self.base_url}"
        except Exception as exc:
            return False, str(exc)


class ModelRouter:
    """Routes tasks to preferred model providers with capability-safe fallbacks."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._providers: dict[str, ModelProvider] = {}
        self._routes: dict[str, str] = {}
        self.register(RuleBasedLocalPlannerProvider())

    def register(self, provider: ModelProvider) -> None:
        self._providers[provider.provider_id] = provider

    def set_route(self, task_role: str, provider_id: str) -> None:
        if provider_id not in self._providers:
            raise KeyError(f"Unknown model provider: {provider_id}")
        self._routes[task_role] = provider_id

    def get_provider(self, task_role: str = "planning", preferred_id: str | None = None) -> ModelProvider:
        pid = preferred_id or self._routes.get(task_role, "rule_planner")
        provider = self._providers.get(pid)
        if provider is None:
            return self._providers["rule_planner"]
        if self.config.offline_mode and not provider.capabilities.local:
            LOGGER.warning(
                "Offline Mode active: falling back from remote provider '%s' to 'rule_planner'",
                pid,
            )
            return self._providers["rule_planner"]
        return provider

    def list_catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "provider_id": p.provider_id,
                "display_name": p.display_name,
                "local": p.capabilities.local,
                "tool_calling": p.capabilities.tool_calling,
                "structured_output": p.capabilities.structured_output,
                "streaming": p.capabilities.streaming,
                "context_window": p.capabilities.context_window,
            }
            for p in self._providers.values()
        ]
