"""Standard Script Library contracts, manifests, compatibility statuses, and results."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from autospydy.core.contracts import RiskLevel, SideEffectType, new_id, utc_now_iso


class ScriptCategory(str, Enum):
    BROWSER = "Browser Automation"
    API = "API Testing & Orchestration"
    SCRAPING = "Web Scraping & Extraction"
    QUALITY = "Website Quality & Smoke Testing"
    DATA = "File & Data Automation"
    EMAIL = "Email & Notifications"
    WHATSAPP = "WhatsApp & Messaging"
    AI = "AI-Assisted Automation"
    ADVANCED = "Advanced Workflow Examples"
    CUSTOM = "Custom Scripts"


class ScriptCompatibilityStatus(str, Enum):
    READY = "ready_to_run"
    MISSING_DEPENDENCY = "missing_dependency"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    DISABLED = "disabled"
    NEEDS_CONFIGURATION = "needs_configuration"


class ScriptInputField(BaseModel):
    name: str
    label: str
    field_type: str = "string"  # string, url, integer, boolean, json, select
    required: bool = True
    default: Any = ""
    description: str = ""
    options: list[str] = Field(default_factory=list)


class ScriptManifest(BaseModel):
    """Complete catalogue entry for a Standard or Custom Executable Script."""

    script_id: str
    name: str
    short_description: str
    category: ScriptCategory
    use_case: str = ""
    difficulty: str = "Beginner"  # Beginner, Intermediate, Advanced
    version: str = "1.0.0"
    script_type: str = "declarative"  # declarative, native
    tags: list[str] = Field(default_factory=list)
    required_providers: list[str] = Field(default_factory=list)
    required_dependencies: list[str] = Field(default_factory=list)
    input_fields: list[ScriptInputField] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    side_effect: SideEffectType = SideEffectType.READ_ONLY
    estimated_duration: str = "< 5s"
    example_config: dict[str, Any] = Field(default_factory=dict)
    sample_output: dict[str, Any] = Field(default_factory=dict)
    documentation: str = ""
    workflow_template: dict[str, Any] = Field(default_factory=dict)
    is_builtin: bool = True
    enabled: bool = True


class ScriptRunRecord(BaseModel):
    run_id: str = Field(default_factory=lambda: new_id("srn"))
    script_id: str
    script_version: str
    execution_id: str
    status: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    output_summary: str = ""
    error_message: str = ""
    recommended_action: str = ""
    duration_ms: int = 0
    started_at: str = Field(default_factory=utc_now_iso)
    finished_at: str | None = None


class ScriptResult(BaseModel):
    run_id: str
    script_id: str
    script_version: str
    execution_id: str
    success: bool
    status: str
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str = ""
    recommended_action: str = ""
    duration_ms: int = 0
