"""Central ToolRegistry enforcing permissions, limits, timeouts, and observability."""

from __future__ import annotations

import asyncio
import inspect
import time
from typing import Any, Callable

from autospydy.core.contracts import ToolDefinition, ToolResult, new_id
from autospydy.core.security import PermissionEngine, PermissionProfile, sanitize_mapping
from autospydy.observability import EventJournal

ToolHandler = Callable[[dict[str, Any]], Any]


class ToolPermissionError(PermissionError):
    """Raised when a tool invocation is blocked by PermissionEngine."""


class ToolRegistry:
    """Manages all built-in, browser, API, data, Python, and MCP tools."""

    def __init__(
        self,
        permission_engine: PermissionEngine,
        journal: EventJournal | None = None,
    ) -> None:
        self.permission_engine = permission_engine
        self.journal = journal
        self._tools: dict[str, tuple[ToolDefinition, ToolHandler]] = {}

    def register(self, definition: ToolDefinition, handler: ToolHandler) -> None:
        self._tools[definition.tool_id] = (definition, handler)

    def set_enabled(self, tool_id: str, enabled: bool) -> None:
        if tool_id in self._tools:
            self._tools[tool_id][0].enabled = enabled

    def get_definition(self, tool_id: str) -> ToolDefinition | None:
        entry = self._tools.get(tool_id)
        return entry[0] if entry else None

    def list_tools(
        self,
        profile: PermissionProfile | None = None,
        only_enabled: bool = True,
    ) -> list[ToolDefinition]:
        """Return tools visible to a caller, strictly filtered by PermissionProfile."""
        result: list[ToolDefinition] = []
        for defn, _ in self._tools.values():
            if only_enabled and (not defn.enabled or not defn.available):
                continue
            if profile is not None:
                if defn.tool_id in profile.denied_tools:
                    continue
                if profile.allowed_tools and defn.tool_id not in profile.allowed_tools:
                    continue
            result.append(defn)
        return result

    async def invoke(
        self,
        tool_id: str,
        inputs: dict[str, Any],
        profile: PermissionProfile,
        execution_id: str = "direct",
        task_id: str = "",
        agent_id: str = "",
        trace_id: str = "",
        approval_granted: bool = False,
    ) -> ToolResult:
        """Validate policy, execute handler with timeout, and journal sanitized evidence."""
        entry = self._tools.get(tool_id)
        if not entry:
            raise KeyError(f"Unknown tool: {tool_id}")
        defn, handler = entry

        target = str(inputs.get("url") or inputs.get("path") or inputs.get("target") or "")
        http_method = str(inputs.get("method", ""))
        decision = self.permission_engine.check_tool_invocation(
            defn, profile, target=target, http_method=http_method
        )
        if not decision.allowed:
            if self.journal:
                self.journal.append(
                    execution_id=execution_id,
                    task_id=task_id,
                    agent_id=agent_id,
                    trace_id=trace_id,
                    event_type="permission_denied",
                    provider=defn.provider,
                    tool=tool_id,
                    input_metadata=inputs,
                    error_info=decision.reason,
                )
            raise ToolPermissionError(decision.reason)

        if decision.requires_approval and not approval_granted:
            raise ToolPermissionError(
                f"Tool '{tool_id}' requires explicit human approval ({decision.reason})."
            )

        inv_id = new_id("inv")
        t0 = time.monotonic()
        if self.journal:
            self.journal.append(
                execution_id=execution_id,
                task_id=task_id,
                agent_id=agent_id,
                trace_id=trace_id,
                event_type="tool_invoked",
                provider=defn.provider,
                tool=tool_id,
                input_metadata=inputs,
            )

        try:
            maybe_coro = handler(inputs)
            if inspect.isawaitable(maybe_coro):
                output = await asyncio.wait_for(maybe_coro, timeout=defn.timeout_seconds)
            else:
                output = maybe_coro
            dur_ms = int((time.monotonic() - t0) * 1000)
            res = ToolResult(
                tool_id=tool_id,
                invocation_id=inv_id,
                success=True,
                output=output,
                duration_ms=dur_ms,
                evidence={"sanitized_inputs": sanitize_mapping(inputs)},
            )
            if self.journal:
                self.journal.append(
                    execution_id=execution_id,
                    task_id=task_id,
                    agent_id=agent_id,
                    trace_id=trace_id,
                    event_type="tool_output_captured",
                    provider=defn.provider,
                    tool=tool_id,
                    output_summary=str(sanitize_mapping(output))[:500],
                    duration_ms=dur_ms,
                )
            return res
        except Exception as exc:
            dur_ms = int((time.monotonic() - t0) * 1000)
            if self.journal:
                self.journal.append(
                    execution_id=execution_id,
                    task_id=task_id,
                    agent_id=agent_id,
                    trace_id=trace_id,
                    event_type="tool_failed",
                    provider=defn.provider,
                    tool=tool_id,
                    error_info=str(exc),
                    duration_ms=dur_ms,
                )
            return ToolResult(
                tool_id=tool_id,
                invocation_id=inv_id,
                success=False,
                error=str(exc),
                duration_ms=dur_ms,
            )
