"""Central AutoSpydyApplication container wiring all platform subsystems."""

from __future__ import annotations

import logging
from pathlib import Path

from autospydy.agents.frameworks.adapters import get_framework_adapters
from autospydy.agents.memory.memory_store import AgentMemoryStore
from autospydy.agents.runtime.planner_and_runtime import (
    NativeAgentRuntime,
    NaturalLanguagePlanner,
)
from autospydy.browser.adapters.playwright_adapter import PlaywrightBrowserProvider
from autospydy.core.capabilities import CapabilityRegistry
from autospydy.core.configuration import AppConfig
from autospydy.core.events import AsyncRuntime, EventBus
from autospydy.core.security import (
    CredentialManager,
    PermissionEngine,
    RedactingLogFilter,
)
from autospydy.integrations.api.client import HttpxApiClient
from autospydy.integrations.communications.service import (
    ConnectionManager,
    NotificationService,
)
from autospydy.integrations.mcp.client import McpClient
from autospydy.integrations.openapi.catalog import OpenApiCatalog
from autospydy.models.providers.providers import (
    ModelRouter,
    OllamaModelProvider,
    OpenAICompatibleProvider,
)
from autospydy.observability import EventJournal
from autospydy.orchestration import ApprovalManager, CheckpointStore, WorkflowEngine
from autospydy.orchestration.scheduler.scheduler import PersistentScheduler
from autospydy.persistence import DatabaseManager
from autospydy.plugins.manager import PluginManager
from autospydy.reporting.report_generator import ReportGenerator
from autospydy.scripts_library import ScriptRegistry, ScriptRunner
from autospydy.tools.builtins import register_builtin_tools
from autospydy.tools.comm_and_stdlib_tools import register_comm_and_stdlib_tools
from autospydy.tools.extended_tools import register_extended_tools
from autospydy.tools.registry.tool_registry import ToolRegistry

LOGGER = logging.getLogger("autospydy.app")


class AutoSpydyApplication:
    """Platform service container owning all non-GUI subsystems of AutoSpydy."""

    def __init__(
        self,
        root_dir: Path | None = None,
        workspace_dir: Path | None = None,
        start_runtime: bool = True,
    ) -> None:
        self.config = AppConfig(root_dir=root_dir, workspace_dir=workspace_dir)
        self._setup_logging()

        self.event_bus = EventBus()
        self.runtime = AsyncRuntime()
        if start_runtime:
            self.runtime.start()

        # Core persistence, capabilities, security
        self.db = DatabaseManager(self.config.paths.db_path)
        saved_offline = self.db.get_setting("offline_mode")
        if saved_offline is not None:
            self.config.set("offline_mode", bool(saved_offline))
        saved_theme = self.db.get_setting("theme")
        if saved_theme is not None:
            self.config.set("theme", str(saved_theme))

        self.capabilities = CapabilityRegistry()
        self.credentials = CredentialManager(
            fallback_path=self.config.paths.workspace_dir / ".credentials.json"
        )
        self.permissions = PermissionEngine()
        self.journal = EventJournal(self.db, event_bus=self.event_bus)

        # Adapters & Tools
        self.api_client = HttpxApiClient(
            credentials=self.credentials,
            max_body_bytes=int(self.config.get("max_api_body_log_bytes", 4096)),
        )
        self.openapi_catalog = OpenApiCatalog(self.db)
        self.mcp_client = McpClient()
        self.browser_provider = PlaywrightBrowserProvider(
            screenshots_dir=self.config.paths.screenshots_dir
        )
        # Connections, Communications & Persistent Scheduler
        self.connections = ConnectionManager(self.db, self.credentials)
        self.notifications = NotificationService(
            db=self.db,
            connections=self.connections,
            credentials=self.credentials,
            journal=self.journal,
            workspace_dir=self.config.paths.workspace_dir,
        )
        self.scheduler = PersistentScheduler(self.db)

        self.tools = ToolRegistry(self.permissions, journal=self.journal)
        register_builtin_tools(
            self.tools,
            api_client=self.api_client,
            browser_provider=self.browser_provider,
            exports_dir=self.config.paths.exports_dir,
        )
        register_extended_tools(
            self.tools,
            api_client=self.api_client,
            browser_provider=self.browser_provider,
            exports_dir=self.config.paths.exports_dir,
            workspace_dir=self.config.paths.workspace_dir,
        )
        register_comm_and_stdlib_tools(
            self.tools,
            notifications=self.notifications,
            reports_dir=self.config.paths.reports_dir,
        )

        # Orchestration
        self.approvals = ApprovalManager(self.db, self.journal, event_bus=self.event_bus)
        self.checkpoints = CheckpointStore(self.db)
        self.workflow_engine = WorkflowEngine(
            db=self.db,
            tool_registry=self.tools,
            permission_engine=self.permissions,
            approval_manager=self.approvals,
            checkpoint_store=self.checkpoints,
            journal=self.journal,
            credentials=self.credentials,
            event_bus=self.event_bus,
            max_parallel_nodes=int(self.config.get("max_parallel_workers", 4)),
        )

        # Standard Executable Script Library (unified on WorkflowEngine)
        self.script_registry = ScriptRegistry(self.db, self.capabilities)
        self.script_runner = ScriptRunner(
            self.db, self.script_registry, self.workflow_engine
        )

        # Models, Agents, Frameworks & Plugins
        self.model_router = ModelRouter(self.config)
        self.model_router.register(OllamaModelProvider())
        self.model_router.register(
            OpenAICompatibleProvider(credentials=self.credentials, config=self.config)
        )
        self.memory = AgentMemoryStore(self.db)
        self.planner = NaturalLanguagePlanner(
            self.model_router,
            self.tools,
            self.journal,
            script_registry=self.script_registry,
        )
        self.agent_runtime = NativeAgentRuntime(
            self.planner, self.workflow_engine, self.journal
        )
        self.framework_adapters = get_framework_adapters()
        self.plugins = PluginManager(self.config.paths.plugins_dir)
        self.plugins.discover()
        self.reports = ReportGenerator(
            self.db, self.journal, self.config.paths.reports_dir
        )

        # Ensure default project exists
        self._ensure_default_project()

    def _setup_logging(self) -> None:
        logger = logging.getLogger("autospydy")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.addFilter(RedactingLogFilter())
            handler.setFormatter(
                logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
            )
            logger.addHandler(handler)

    def _ensure_default_project(self) -> None:
        row = self.db.conn().execute(
            "SELECT id FROM projects WHERE id='default'"
        ).fetchone()
        if not row:
            from autospydy.core.contracts import utc_now_iso

            now = utc_now_iso()
            with self.db.transaction() as c:
                c.execute(
                    "INSERT INTO projects (id, name, description, base_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    ("default", "Default Project", "AutoSpydy Workspace", "http://127.0.0.1:8765", now, now),
                )

    def set_offline_mode(self, enabled: bool) -> None:
        self.config.set("offline_mode", enabled)
        self.db.set_setting("offline_mode", enabled)
        self.event_bus.publish("config.offline_changed", {"offline_mode": enabled})

    def shutdown(self) -> None:
        try:
            if self.runtime._started:
                self.runtime.run_sync(self.browser_provider.close_all(), timeout=10.0)
        except Exception:
            pass
        self.runtime.stop()
        self.db.close_all()
