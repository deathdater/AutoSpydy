"""Central CapabilityRegistry with lazy dependency discovery and provider lifecycle."""

from __future__ import annotations

import importlib.util
import logging
import subprocess
import sys
from typing import Any

from autospydy.core.contracts import CapabilityType, ProviderDescriptor

LOGGER = logging.getLogger("autospydy.capabilities")


def _module_available(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except Exception:
        return False


def _builtin_provider_catalog() -> list[ProviderDescriptor]:
    """Declarative catalog of built-in and optional capability providers (lazy-loaded)."""
    return [
        ProviderDescriptor(
            provider_id="sqlite_storage",
            capability=CapabilityType.STORAGE,
            display_name="SQLite WAL Persistence",
            version="2.0.0",
            supported_interfaces=["DatabaseManager", "Repositories"],
            dependencies=[],
            required_modules=["sqlite3"],
            license_name="Public Domain",
            install_instructions="Included with Python standard library.",
        ),
        ProviderDescriptor(
            provider_id="httpx_api",
            capability=CapabilityType.API,
            display_name="HTTPX REST & GraphQL Client",
            version="2.0.0",
            supported_interfaces=["ApiProvider", "OpenAPICatalog"],
            dependencies=["httpx>=0.27.0", "PyYAML>=6.0.1", "jsonschema>=4.21.0"],
            required_modules=["httpx", "yaml", "jsonschema"],
            license_name="BSD-3-Clause",
            install_instructions="pip install httpx PyYAML jsonschema",
        ),
        ProviderDescriptor(
            provider_id="playwright_browser",
            capability=CapabilityType.BROWSER,
            display_name="Playwright Browser Automation",
            version="2.0.0",
            supported_interfaces=["BrowserProvider", "Recorder", "PageInspector"],
            dependencies=["playwright>=1.48.0"],
            required_modules=["playwright"],
            extra_group="browser-playwright",
            license_name="Apache-2.0",
            install_instructions="pip install 'autospydy[browser-playwright]' && playwright install chromium",
            limitations=["Requires Playwright Chromium browser binary download."],
        ),
        ProviderDescriptor(
            provider_id="selenium_browser",
            capability=CapabilityType.BROWSER,
            display_name="Selenium WebDriver (Optional Adapter)",
            version="2.0.0",
            supported_interfaces=["BrowserProvider"],
            dependencies=["selenium>=4.20.0"],
            required_modules=["selenium"],
            extra_group="browser-selenium",
            enabled=False,
            license_name="Apache-2.0",
            install_instructions="pip install 'autospydy[browser-selenium]'",
            limitations=["Secondary browser adapter; Playwright is preferred."],
        ),
        ProviderDescriptor(
            provider_id="rule_planner",
            capability=CapabilityType.MODEL,
            display_name="Deterministic Local Planner (No AI Required)",
            version="2.0.0",
            supported_interfaces=["ModelProvider"],
            dependencies=[],
            required_modules=[],
            license_name="GPL-3.0-or-later",
            install_instructions="Built-in; requires no external model or internet.",
        ),
        ProviderDescriptor(
            provider_id="ollama_local",
            capability=CapabilityType.MODEL,
            display_name="Ollama Local Inference",
            version="2.0.0",
            supported_interfaces=["ModelProvider"],
            dependencies=["httpx>=0.27.0"],
            required_modules=["httpx"],
            extra_group="model-local",
            license_name="MIT",
            install_instructions="Install Ollama from https://ollama.com and pull a local model (e.g. ollama pull llama3.2).",
            limitations=["Requires local Ollama daemon running on localhost:11434."],
        ),
        ProviderDescriptor(
            provider_id="openai_compat",
            capability=CapabilityType.MODEL,
            display_name="OpenAI-Compatible Inference (Local or Remote)",
            version="2.0.0",
            supported_interfaces=["ModelProvider"],
            dependencies=["httpx>=0.27.0"],
            required_modules=["httpx"],
            extra_group="model-local",
            is_local=False,
            enabled=False,
            license_name="MIT",
            install_instructions="Configure endpoint URL (e.g. LM Studio, vLLM, or remote API) and optional API key.",
            limitations=["Blocked when strict Offline Mode is enabled for non-localhost URLs."],
        ),
        ProviderDescriptor(
            provider_id="native_agent",
            capability=CapabilityType.AGENT_FRAMEWORK,
            display_name="AutoSpydy Native Agent Runtime",
            version="2.0.0",
            supported_interfaces=["AgentFrameworkAdapter"],
            dependencies=[],
            required_modules=[],
            license_name="GPL-3.0-or-later",
            install_instructions="Built-in zero-dependency agent runtime.",
        ),
        ProviderDescriptor(
            provider_id="langgraph_adapter",
            capability=CapabilityType.AGENT_FRAMEWORK,
            display_name="LangGraph Agent Adapter (Optional)",
            version="2.0.0",
            supported_interfaces=["AgentFrameworkAdapter"],
            dependencies=["langgraph>=0.2.0"],
            required_modules=["langgraph"],
            extra_group="agent-langgraph",
            enabled=False,
            license_name="MIT",
            install_instructions="pip install 'autospydy[agent-langgraph]'",
        ),
        ProviderDescriptor(
            provider_id="pydantic_ai_adapter",
            capability=CapabilityType.AGENT_FRAMEWORK,
            display_name="Pydantic AI Agent Adapter (Optional)",
            version="2.0.0",
            supported_interfaces=["AgentFrameworkAdapter"],
            dependencies=["pydantic-ai>=0.0.14"],
            required_modules=["pydantic_ai"],
            extra_group="agent-pydantic",
            enabled=False,
            license_name="MIT",
            install_instructions="pip install 'autospydy[agent-pydantic]'",
        ),
        ProviderDescriptor(
            provider_id="crewai_adapter",
            capability=CapabilityType.AGENT_FRAMEWORK,
            display_name="CrewAI Agent Adapter (Optional)",
            version="2.0.0",
            supported_interfaces=["AgentFrameworkAdapter"],
            dependencies=["crewai>=0.60.0"],
            required_modules=["crewai"],
            extra_group="agent-crewai",
            enabled=False,
            license_name="MIT",
            install_instructions="pip install 'autospydy[agent-crewai]'",
        ),
        ProviderDescriptor(
            provider_id="smolagents_adapter",
            capability=CapabilityType.AGENT_FRAMEWORK,
            display_name="smolagents Adapter (Optional)",
            version="2.0.0",
            supported_interfaces=["AgentFrameworkAdapter"],
            dependencies=["smolagents>=1.0.0"],
            required_modules=["smolagents"],
            extra_group="agent-smolagents",
            enabled=False,
            license_name="Apache-2.0",
            install_instructions="pip install 'autospydy[agent-smolagents]'",
        ),
        ProviderDescriptor(
            provider_id="mcp_client",
            capability=CapabilityType.MCP,
            display_name="Model Context Protocol (MCP) Tool Bridge",
            version="2.0.0",
            supported_interfaces=["MCPClient"],
            dependencies=["httpx>=0.27.0"],
            required_modules=["httpx"],
            extra_group="mcp",
            license_name="MIT",
            install_instructions="Built-in JSON-RPC 2.0 MCP client; optional official SDK via pip install 'autospydy[mcp]'.",
        ),
        ProviderDescriptor(
            provider_id="bs4_scraper",
            capability=CapabilityType.SCRAPING,
            display_name="BeautifulSoup4 + lxml Intelligent Scraper",
            version="2.0.0",
            supported_interfaces=["ScrapingEngine", "TableExtractor"],
            dependencies=["beautifulsoup4>=4.12.3", "lxml>=5.2.0"],
            required_modules=["bs4", "lxml"],
            extra_group="scraping-advanced",
            license_name="MIT",
            install_instructions="pip install 'autospydy[scraping-advanced]'",
        ),
        ProviderDescriptor(
            provider_id="rich_reporting",
            capability=CapabilityType.REPORTING,
            display_name="HTML (Jinja2), PDF (ReportLab) & Excel Reporter",
            version="2.0.0",
            supported_interfaces=["ReportManager"],
            dependencies=["Jinja2>=3.1.4", "reportlab>=4.2.0", "pandas>=2.2.0", "openpyxl>=3.1.2"],
            required_modules=["jinja2", "reportlab", "pandas", "openpyxl"],
            extra_group="reporting-advanced",
            license_name="BSD/MIT",
            install_instructions="pip install 'autospydy[reporting-advanced]'",
        ),
        ProviderDescriptor(
            provider_id="psutil_monitor",
            capability=CapabilityType.OBSERVABILITY,
            display_name="System Resource Monitor (psutil)",
            version="2.0.0",
            supported_interfaces=["ResourceMonitor"],
            dependencies=["psutil>=6.0.0"],
            required_modules=["psutil"],
            extra_group="observability-advanced",
            license_name="BSD-3-Clause",
            install_instructions="pip install 'autospydy[observability-advanced]'",
        ),
        ProviderDescriptor(
            provider_id="os_keyring",
            capability=CapabilityType.AUTHENTICATION,
            display_name="OS Keychain Credential Store (keyring)",
            version="2.0.0",
            supported_interfaces=["CredentialManager"],
            dependencies=["keyring>=25.2.0"],
            required_modules=["keyring"],
            extra_group="security-keyring",
            license_name="MIT",
            install_instructions="pip install 'autospydy[security-keyring]'",
        ),
    ]


class CapabilityRegistry:
    """Discovers, validates, enables/disables, and routes capability providers lazily."""

    def __init__(self) -> None:
        self._providers: dict[str, ProviderDescriptor] = {}
        self._preferred: dict[CapabilityType, str] = {}
        for descriptor in _builtin_provider_catalog():
            self.register(descriptor)
        self.refresh_availability()

    def register(self, descriptor: ProviderDescriptor) -> None:
        self._providers[descriptor.provider_id] = descriptor
        if descriptor.capability not in self._preferred and descriptor.enabled:
            self._preferred[descriptor.capability] = descriptor.provider_id

    def refresh_availability(self) -> None:
        """Check module availability via find_spec without importing optional libraries."""
        for desc in self._providers.values():
            missing = [m for m in desc.required_modules if not _module_available(m)]
            desc.available = len(missing) == 0
            if not desc.enabled:
                desc.health_status = "disabled"
                desc.health_message = "Disabled by user configuration."
            elif desc.available:
                desc.health_status = "healthy"
                desc.health_message = "All required modules available."
            else:
                desc.health_status = "unavailable"
                desc.health_message = f"Missing modules: {', '.join(missing)}"

    def get(self, provider_id: str) -> ProviderDescriptor | None:
        return self._providers.get(provider_id)

    def list_all(self, capability: CapabilityType | None = None) -> list[ProviderDescriptor]:
        items = list(self._providers.values())
        if capability is not None:
            items = [p for p in items if p.capability == capability]
        return items

    def set_enabled(self, provider_id: str, enabled: bool) -> ProviderDescriptor:
        desc = self._providers.get(provider_id)
        if not desc:
            raise KeyError(f"Unknown provider: {provider_id}")
        desc.enabled = enabled
        self.refresh_availability()
        return desc

    def set_preferred(self, capability: CapabilityType, provider_id: str) -> None:
        desc = self._providers.get(provider_id)
        if not desc or desc.capability != capability:
            raise ValueError(f"Provider '{provider_id}' does not provide '{capability.value}'.")
        self._preferred[capability] = provider_id

    def get_preferred(self, capability: CapabilityType) -> ProviderDescriptor | None:
        pid = self._preferred.get(capability)
        if pid and pid in self._providers:
            cand = self._providers[pid]
            if cand.enabled and cand.available:
                return cand
        for desc in self._providers.values():
            if desc.capability == capability and desc.enabled and desc.available:
                return desc
        return None

    def preview_install(self, provider_id: str) -> dict[str, Any]:
        """Return transparent installation preview prior to user confirmation."""
        desc = self._providers.get(provider_id)
        if not desc:
            raise KeyError(f"Unknown provider: {provider_id}")
        cmd = [sys.executable, "-m", "pip", "install", *desc.dependencies]
        return {
            "provider_id": desc.provider_id,
            "display_name": desc.display_name,
            "packages": desc.dependencies,
            "source": "PyPI (via pip)",
            "command": " ".join(cmd),
            "install_instructions": desc.install_instructions,
        }

    def install_provider(self, provider_id: str, confirmed: bool = False) -> dict[str, Any]:
        """Install optional provider dependencies only when explicitly confirmed."""
        if not confirmed:
            raise PermissionError("Provider installation requires explicit user confirmation.")
        preview = self.preview_install(provider_id)
        if not preview["packages"]:
            return {"ok": True, "stdout": "No external packages required.", "stderr": ""}
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", *preview["packages"]],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        self.refresh_availability()
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout[-2000:],
            "stderr": proc.stderr[-2000:],
        }
