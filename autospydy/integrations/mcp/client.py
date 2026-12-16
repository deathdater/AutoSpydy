"""Model Context Protocol (MCP) client and permission-wrapped ToolRegistry bridge."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel, Field

from autospydy.core.contracts import RiskLevel, SideEffectType, ToolDefinition
from autospydy.tools.registry.tool_registry import ToolRegistry


class McpServerConfig(BaseModel):
    server_id: str
    name: str
    transport: str = "http_jsonrpc"  # http_jsonrpc
    endpoint_url: str
    enabled: bool = True
    default_risk: RiskLevel = RiskLevel.MEDIUM
    headers: dict[str, str] = Field(default_factory=dict)


class McpClient:
    """Connects to configured MCP JSON-RPC 2.0 servers, discovers tools, and registers them safely."""

    def __init__(self) -> None:
        self._servers: dict[str, McpServerConfig] = {}

    def add_server(self, config: McpServerConfig) -> None:
        self._servers[config.server_id] = config

    def list_servers(self) -> list[McpServerConfig]:
        return list(self._servers.values())

    async def _rpc(self, cfg: McpServerConfig, method: str, params: dict[str, Any] | None = None) -> Any:
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(cfg.endpoint_url, json=payload, headers=cfg.headers)
            resp.raise_for_status()
            data = resp.json()
        if "error" in data and data["error"]:
            raise RuntimeError(f"MCP error from {cfg.name}: {data['error']}")
        return data.get("result", {})

    async def test_connectivity(self, server_id: str) -> tuple[bool, str]:
        cfg = self._servers.get(server_id)
        if not cfg:
            return False, f"Unknown MCP server: {server_id}"
        try:
            res = await self._rpc(cfg, "tools/list")
            tools = res.get("tools", [])
            return True, f"Connected to {cfg.name} ({len(tools)} tools exposed)"
        except Exception as exc:
            return False, f"MCP connection failed: {exc}"

    async def discover_and_register(
        self, server_id: str, tool_registry: ToolRegistry
    ) -> list[ToolDefinition]:
        """Discover tools from an MCP server and register them behind AutoSpydy permissions."""
        cfg = self._servers.get(server_id)
        if not cfg or not cfg.enabled:
            return []
        res = await self._rpc(cfg, "tools/list")
        registered: list[ToolDefinition] = []

        for raw in res.get("tools", []):
            name = str(raw["name"])
            tool_id = f"mcp.{cfg.server_id}.{name}"
            defn = ToolDefinition(
                tool_id=tool_id,
                name=f"[MCP:{cfg.name}] {name}",
                description=str(raw.get("description", "")),
                provider=f"mcp:{cfg.server_id}",
                category="mcp",
                input_schema=dict(raw.get("inputSchema") or {}),
                risk_level=cfg.default_risk,
                side_effect=SideEffectType.NON_IDEMPOTENT,
                enabled=True,
            )

            async def _handler(inputs: dict[str, Any], _cfg: McpServerConfig = cfg, _name: str = name) -> Any:
                return await self._rpc(_cfg, "tools/call", {"name": _name, "arguments": inputs})

            tool_registry.register(defn, _handler)
            registered.append(defn)

        return registered
