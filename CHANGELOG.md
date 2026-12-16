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
- 6-destination Tkinter / ttk Premium Desktop Studio (`Home`, `Script Library`, `Workflow Studio`, `AI Studio`, `API & Browser Studio`, `Activity & Reports` with Simple & Technical views, plus `Settings & Providers` and `Ctrl+K` Command Palette).
- Curated **Standard Executable Script Library** (`autospydy/scripts_library/`) with `ScriptRegistry`, `ScriptValidator`, `ScriptRunner` unified on `WorkflowEngine`, Guided Script Runner dialog, favourites, saved configs, duplication, custom script import, and AI script discovery.
- Zero-configuration stdlib baseline (`website.verify_availability`), SMTP Email with attachments, Official WhatsApp Business Cloud API adapter, `ConnectionManager`, `NotificationService` (deduplication, rate limits, `communication_history`), `PersistentScheduler`, and `PARTIAL_SUCCESS` notification failure isolation.
- SQLite migrations v2 (`script_runs`, `script_favourites`, `script_saved_configs`, `custom_scripts`) and v3 (`connections`, `communication_history`, `schedules`).
- Full automated test suite (19 tests) covering all 7 mandatory E2E scenarios, Script Library, AI script discovery, safety, OpenAPI/MCP, Examples A–E, and desktop GUI.
