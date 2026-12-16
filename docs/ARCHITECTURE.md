# AutoSpydy — System Architecture

## 1. Architectural Rules

1. **AutoSpydy Owns the Orchestration Contract**: Workflow definitions, DAG validation, execution state, permissions, human approvals, checkpoints, event journal, recovery, and reporting live inside `autospydy/orchestration/` and `autospydy/observability/`. External agent frameworks are strictly pluggable adapters.
2. **All Integrations Are Adapters**: Browser engines, model providers, agent frameworks, API clients, MCP servers, scrapers, and report exporters implement contracts in `autospydy/core/contracts/`.
3. **Lazy Capability Loading**: Optional providers register metadata in `CapabilityRegistry` without importing missing packages at startup.
4. **Plan vs. Execute Separation**: Agents emit structured `WorkflowDefinition` proposals validated against Pydantic schemas; every execution passes through `PermissionEngine`, `ApprovalManager`, and `WorkflowEngine`.
5. **Non-Blocking Desktop UI**: Tkinter runs exclusively on the main thread. Async Playwright, HTTP, and agent coroutines run on a dedicated background `AsyncRuntime` thread, publishing events to `EventBus` drained via `root.after(50, ...)`.

## 2. Subsystem Boundaries

```text
autospydy/
├── main.py                    # Desktop application entry point
├── app/                       # AutoSpydyApplication container, AsyncRuntime, EventBus
├── core/
│   ├── contracts/             # Stable ABCs & Pydantic contracts (Workflow, Tool, Model, Agent, Browser, Plugin)
│   ├── capabilities/          # CapabilityRegistry, lazy discovery, ProviderManager
│   ├── configuration/         # AppConfig, WorkspacePaths, OfflineMode
│   └── security/              # PermissionEngine, Redaction, DomainPolicy, CredentialManager
├── orchestration/
│   ├── graph/                 # Typed DAG models, cycle/schema/permission validator
│   ├── approvals/             # Autonomy modes, ApprovalPolicy, ApprovalManager
│   ├── checkpoints/           # Durable SQLite checkpoint store & safe resume
│   ├── recovery/              # Exponential backoff retry, side-effect classification, compensation
│   └── execution/             # Native DAG WorkflowEngine + parallel branch scheduler
├── observability/
│   └── journal/               # Append-only hash-chained EventJournal & timeline reconstruction
├── browser/                   # BrowserProvider contract + Playwright adapter, recorder, page objects
├── integrations/
│   ├── api/                   # HTTP/REST client, auth refs, chaining, assertions, evidence
│   ├── openapi/               # OpenAPI 3.x / Swagger parser & operation catalog
│   └── mcp/                   # MCP client (JSON-RPC stdio/HTTP + official SDK adapter)
├── models/                    # ModelProvider contract, Ollama, OpenAI-compatible, Mock/Rule, Router
├── agents/                    # Native AgentRuntime, Planner, Memory (untrusted-content isolation),
│                              # Optional framework adapters (LangGraph, PydanticAI, CrewAI, smolagents)
├── tools/                     # ToolRegistry + built-in browser/API/data/filesystem/python tools
├── scraping/                  # Discovery, table/card extraction, multi-format export
├── persistence/               # SQLite WAL DatabaseManager, migrations, repositories
├── reporting/                 # HTML, PDF, CSV, JSON, Excel evidence reports
├── plugins/                   # PluginManifest loader, permission gating, enable/disable lifecycle
├── gui/                       # Tkinter + ttk 11-module desktop IDE shell
└── tests/                     # Unit, integration, agent evaluation, safety, and GUI tests
```
