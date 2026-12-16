"""Optional external Agent Framework adapters (LangGraph, PydanticAI, CrewAI, smolagents)."""

from __future__ import annotations

import importlib.util
from typing import Any

from autospydy.core.contracts import AgentDefinition, AgentFrameworkAdapter, ToolDefinition


class _OptionalFrameworkAdapter(AgentFrameworkAdapter):
    """Base adapter that lazily checks optional framework availability without eager imports."""

    module_name: str = ""

    def is_available(self) -> bool:
        try:
            return importlib.util.find_spec(self.module_name) is not None
        except Exception:
            return False

    async def run_agent(
        self,
        agent: AgentDefinition,
        objective: str,
        tools: list[ToolDefinition],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        if not self.is_available():
            raise RuntimeError(
                f"Optional framework '{self.display_name}' ({self.module_name}) is not installed. "
                f"Install it via the Provider & Library Manager or switch to 'native_agent'."
            )
        return {
            "framework": self.framework_id,
            "agent_id": agent.agent_id,
            "objective": objective,
            "authorized_tools": [t.tool_id for t in tools],
            "status": "delegated",
        }


class LangGraphAdapter(_OptionalFrameworkAdapter):
    framework_id = "langgraph_adapter"
    display_name = "LangGraph"
    module_name = "langgraph"


class PydanticAIAdapter(_OptionalFrameworkAdapter):
    framework_id = "pydantic_ai_adapter"
    display_name = "Pydantic AI"
    module_name = "pydantic_ai"


class CrewAIAdapter(_OptionalFrameworkAdapter):
    framework_id = "crewai_adapter"
    display_name = "CrewAI"
    module_name = "crewai"


class SmolagentsAdapter(_OptionalFrameworkAdapter):
    framework_id = "smolagents_adapter"
    display_name = "smolagents"
    module_name = "smolagents"


class NativeAgentAdapter(AgentFrameworkAdapter):
    """Always-available zero-dependency AutoSpydy native agent adapter."""

    framework_id = "native_agent"
    display_name = "AutoSpydy Native Agent Runtime"

    def is_available(self) -> bool:
        return True

    async def run_agent(
        self,
        agent: AgentDefinition,
        objective: str,
        tools: list[ToolDefinition],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "framework": self.framework_id,
            "agent_id": agent.agent_id,
            "objective": objective,
            "authorized_tools": [t.tool_id for t in tools],
            "status": "ready",
        }


def get_framework_adapters() -> dict[str, AgentFrameworkAdapter]:
    adapters: list[AgentFrameworkAdapter] = [
        NativeAgentAdapter(),
        LangGraphAdapter(),
        PydanticAIAdapter(),
        CrewAIAdapter(),
        SmolagentsAdapter(),
    ]
    return {a.framework_id: a for a in adapters}
