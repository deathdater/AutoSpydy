"""Stable core contracts, enums, Pydantic schemas, and provider interfaces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "id") -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class CapabilityType(str, Enum):
    BROWSER = "browser"
    MODEL = "model"
    AGENT_FRAMEWORK = "agent_framework"
    WORKFLOW = "workflow"
    API = "api"
    SCRAPING = "scraping"
    STORAGE = "storage"
    REPORTING = "reporting"
    OBSERVABILITY = "observability"
    AUTHENTICATION = "authentication"
    MCP = "mcp"
    DATA = "data"


class SideEffectType(str, Enum):
    READ_ONLY = "read_only"
    IDEMPOTENT = "idempotent"
    NON_IDEMPOTENT = "non_idempotent"
    COMPENSATABLE = "compensatable"
    IRREVERSIBLE = "irreversible"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AutonomyMode(str, Enum):
    SUGGEST_ONLY = "suggest_only"          # Mode A
    APPROVE_EACH = "approve_each"          # Mode B
    APPROVE_WORKFLOW = "approve_workflow"  # Mode C
    TRUSTED_AUTONOMOUS = "trusted_autonomous"  # Mode D


class WorkflowStatus(str, Enum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    VALIDATING = "VALIDATING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    RECOVERING = "RECOVERING"
    COMPLETED = "COMPLETED"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class NodeStatus(str, Enum):
    PENDING = "PENDING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    RUNNING = "RUNNING"
    RETRYING = "RETRYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"
    COMPENSATED = "COMPENSATED"


class ProviderDescriptor(BaseModel):
    """Metadata describing an installed or optional capability provider."""

    provider_id: str
    capability: CapabilityType
    display_name: str
    version: str = "2.0.0"
    supported_interfaces: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    required_modules: list[str] = Field(default_factory=list)
    extra_group: str = ""
    config_schema: dict[str, Any] = Field(default_factory=dict)
    available: bool = False
    enabled: bool = True
    health_status: str = "unknown"  # healthy, unavailable, degraded, disabled
    health_message: str = ""
    limitations: list[str] = Field(default_factory=list)
    license_name: str = ""
    install_instructions: str = ""
    python_compat: str = ">=3.11"
    is_local: bool = True


class ToolDefinition(BaseModel):
    """Contract for any tool registered in AutoSpydy's ToolRegistry."""

    tool_id: str
    name: str
    description: str
    provider: str = "builtin"
    category: str = "general"
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    required_permissions: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    side_effect: SideEffectType = SideEffectType.READ_ONLY
    timeout_seconds: float = 30.0
    enabled: bool = True
    available: bool = True
    max_calls_per_run: int = 50


class ToolResult(BaseModel):
    """Structured outcome of invoking a registered tool."""

    tool_id: str
    invocation_id: str = Field(default_factory=lambda: new_id("inv"))
    success: bool
    output: Any = None
    error: str = ""
    duration_ms: int = 0
    evidence: dict[str, Any] = Field(default_factory=dict)


class ModelCapabilities(BaseModel):
    """Explicit capabilities supported by a model or provider."""

    streaming: bool = False
    tool_calling: bool = False
    structured_output: bool = False
    multimodal: bool = False
    local: bool = True
    context_window: int | None = None
    estimated_ram_gb: float | None = None


class ModelRequest(BaseModel):
    """Provider-agnostic LLM inference request."""

    system_prompt: str = ""
    messages: list[dict[str, str]] = Field(default_factory=list)
    model_name: str = ""
    temperature: float = 0.1
    max_tokens: int = 1024
    response_schema: dict[str, Any] | None = None
    tools: list[dict[str, Any]] = Field(default_factory=list)
    timeout_seconds: float = 30.0


class ModelResponse(BaseModel):
    """Provider-agnostic LLM inference response."""

    provider_id: str
    model_name: str
    content: str = ""
    structured_data: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    duration_ms: int = 0
    error: str = ""


class AgentDefinition(BaseModel):
    """AutoSpydy-owned agent contract independent of external frameworks."""

    agent_id: str = Field(default_factory=lambda: new_id("agt"))
    name: str
    role: str = "general"  # planner, browser, api_discovery, api_exec, scraper, validator, reviewer, reporter
    purpose: str = ""
    instructions: str = ""
    model_provider_id: str = "rule_planner"
    model_name: str = "deterministic-planner"
    framework_id: str = "native_agent"
    allowed_tools: list[str] = Field(default_factory=list)
    autonomy_mode: AutonomyMode = AutonomyMode.APPROVE_WORKFLOW
    max_steps: int = 12
    max_handoffs: int = 4
    timeout_seconds: float = 120.0
    memory_enabled: bool = True
    output_schema: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequest(BaseModel):
    """Human approval request generated before gated actions or workflows."""

    approval_id: str = Field(default_factory=lambda: new_id("apr"))
    execution_id: str
    node_id: str = ""
    agent_id: str = ""
    proposed_action: str
    reason: str
    target: str
    input_summary: dict[str, Any] = Field(default_factory=dict)
    expected_outcome: str = ""
    potential_side_effects: str = ""
    risk_level: RiskLevel = RiskLevel.MEDIUM
    side_effect: SideEffectType = SideEffectType.NON_IDEMPOTENT
    data_exposure: str = "none"
    created_at: str = Field(default_factory=utc_now_iso)


class ApprovalDecision(BaseModel):
    """Recorded human approval decision."""

    approval_id: str
    approved: bool
    scope: str = "once"  # once, workflow, reject, pause
    decided_by: str = "user"
    comment: str = ""
    edited_inputs: dict[str, Any] | None = None
    decided_at: str = Field(default_factory=utc_now_iso)


class PluginManifest(BaseModel):
    """Declarative manifest for an AutoSpydy extension plugin."""

    plugin_id: str
    name: str
    version: str
    description: str = ""
    entry_point: str
    capabilities: list[CapabilityType] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    requested_permissions: list[str] = Field(default_factory=list)
    config_schema: dict[str, Any] = Field(default_factory=dict)
    license_name: str = "MIT"
    python_compat: str = ">=3.11"


class ModelProvider(ABC):
    """Adapter interface for local or remote model inference."""

    provider_id: str
    display_name: str
    capabilities: ModelCapabilities

    @abstractmethod
    async def generate(self, request: ModelRequest) -> ModelResponse:
        """Execute a generation request."""

    @abstractmethod
    async def health_check(self) -> tuple[bool, str]:
        """Return (healthy, diagnostic_message)."""


class BrowserProvider(ABC):
    """Adapter interface for browser automation engines (Playwright, Selenium, etc.)."""

    provider_id: str
    display_name: str

    @abstractmethod
    async def create_session(self, headless: bool = True, timeout_ms: int = 15000) -> Any:
        """Create an isolated browser context/session."""

    @abstractmethod
    async def navigate(self, session: Any, url: str, timeout_ms: int = 30000) -> dict[str, Any]:
        """Navigate to a URL."""

    @abstractmethod
    async def execute_action(self, session: Any, action: str, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a deterministic browser action."""

    @abstractmethod
    async def close_session(self, session: Any) -> None:
        """Close an isolated browser session."""

    @abstractmethod
    async def close_all(self) -> None:
        """Release all browser resources."""


class AgentFrameworkAdapter(ABC):
    """Optional adapter interface for external agent frameworks."""

    framework_id: str
    display_name: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if optional framework library is installed."""

    @abstractmethod
    async def run_agent(
        self,
        agent: AgentDefinition,
        objective: str,
        tools: list[ToolDefinition],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Run an agent step/plan using this framework adapter."""
