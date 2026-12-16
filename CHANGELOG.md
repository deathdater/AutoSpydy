# Changelog

## [2.0.0] - 2026-12-16 (`feature/agentic-automation-platform`)

### Added
- Modular `autospydy/` platform architecture preserving legacy `src/` prototype.
- `CapabilityRegistry` with lazy discovery (`importlib.util.find_spec`) and transparent install previews.
- Native DAG `WorkflowEngine` with cycle/secret validation, parallel independent branches, durable SQLite checkpoints, exponential backoff retry, and explicit compensation actions.
- Append-only SHA-256 hash-chained `EventJournal` with tamper verification and secret redaction.
- `PermissionEngine`, `PermissionProfile`, Autonomy Modes A–D, and `ApprovalManager` (timeouts never treated as consent).
- `PlaywrightBrowserProvider`, `HttpxApiClient` (with JSON Schema & JSONPath assertions), `OpenApiCatalog` (OpenAPI 3.x / Swagger import), and `McpClient` (JSON-RPC 2.0 tool discovery).
- `ModelProvider` abstraction (`RuleBasedLocalPlannerProvider`, `OllamaModelProvider`, `OpenAICompatibleProvider`), `ModelRouter`, strict `offline_mode`, `NaturalLanguagePlanner`, `NativeAgentRuntime`, `AgentMemoryStore`, and optional `AgentFrameworkAdapter` wrappers (LangGraph, PydanticAI, CrewAI, smolagents).
- Declarative `PluginManager` with explicit permission gating and `ReportGenerator` (HTML, JSON, CSV).
- 11-module Tkinter / ttk Desktop Studio (`autospydy/gui/main_window.py`) with Dark/Light themes.
- Full automated test suite covering unit, integration, Examples A–E, safety, OpenAPI/MCP, and desktop GUI.
