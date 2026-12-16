# AutoSpydy — Extensible Agentic Automation & API Orchestration Platform

**AutoSpydy** is a modular, local-first Python desktop automation studio for **browser, REST API, data, and agentic workflows**, built with **Tkinter / ttk**, **SQLite WAL**, **Pydantic**, **HTTPX**, and optional **Playwright**, **Ollama / OpenAI-compatible**, **MCP**, and **Agent Framework** adapters.

> **Discover → Design → Execute → Observe → Recover** — with or without AI, online or in strict Offline Mode.

## Feature Status Matrix

| Capability | Status | Notes |
|---|---|---|
| 6-Destination Premium Desktop Studio + Command Palette (`Ctrl+K`) | **Implemented** | Home, Script Library, Workflow Studio, AI Studio, API & Browser Studio, Activity & Reports (Simple + Technical views) |
| Standard Executable Script Library (Zero-Config Stdlib + 25+ Built-in Activities) | **Implemented** | `website.verify_availability` (pure stdlib), Email (SMTP), Official WhatsApp Cloud API, Composite Monitors, `ScriptRegistry`/`Runner` unified on `WorkflowEngine` |
| Communications, Connections & Persistent Scheduler | **Implemented** | SMTP email with attachments, Official WhatsApp Business Cloud API, webhooks, deduplication, rate limits, `PARTIAL_SUCCESS` failure isolation, restart-persistent schedules |
| Capability Registry & Lazy Provider Discovery | **Implemented** | Zero eager optional imports; previewed install confirmation |
| Native DAG Workflow Engine + Parallel Branches | **Implemented** | Topological sort, cycle & secret-leak validation, `asyncio.gather` |
| Durable Checkpoints, Exponential Backoff Retry & Compensation | **Implemented** | Safe resume without duplicating completed non-idempotent nodes |
| Append-Only Hash-Chained Event Journal & Timeline | **Implemented** | SHA-256 chain + tamper verification + secret redaction |
| Browser Automation Adapter (Playwright) | **Implemented (Optional Extra)** | Isolated `BrowserContext`s, extraction, screenshots |
| First-Class REST API Orchestration & OpenAPI 3.x Catalog | **Implemented** | Auth refs, JSONPath & JSON Schema assertions, batch chaining |
| Model Provider Abstraction (Offline Planner, Ollama, OpenAI-Compat) | **Implemented** | Capability-aware `ModelRouter` + strict Offline Mode |
| Native Agent Runtime, NL-to-Workflow Planner & Specialist Handoffs | **Implemented** | Bounded handoffs, cycle detection, untrusted memory isolation |
| Autonomy Modes A–D & Human Approval Manager | **Implemented** | Timeout never treated as consent; workflow-scoped grants |
| MCP JSON-RPC 2.0 Tool Bridge | **Implemented** | Discovers & wraps external MCP tools in `PermissionEngine` |
| Optional Agent Framework Adapters (LangGraph, PydanticAI, CrewAI, smolagents) | **Optional** | Lazy-checked adapters behind `AgentFrameworkAdapter` |
| Plugin Manifest Ecosystem | **Implemented** | Declarative JSON/YAML manifests, explicit permission approval |
| Legacy `src/` CustomTkinter + SQLAlchemy Prototype | **Preserved** | Untouched for historical reference |

## Quick Start

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[full,development]"
playwright install chromium
python -m autospydy.main
```

Or launch with **minimal core dependencies only** (no AI, no browser required):

```bash
pip install -e .
python -m autospydy.main
```

## Running Tests

```bash
pytest -v autospydy/tests
```

## Documentation

- [Product Vision](docs/PRODUCT_VISION.md) | [Repository Audit](docs/REPOSITORY_AUDIT.md) | [Architecture](docs/ARCHITECTURE.md)
- [Dependency Strategy](docs/DEPENDENCY_STRATEGY.md) | [Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Workflow Engine](docs/WORKFLOW_ENGINE.md) | [API Orchestration](docs/API_ORCHESTRATION.md)
- [Agent Architecture](docs/AGENT_ARCHITECTURE.md) | [Model Providers](docs/MODEL_PROVIDERS.md)
- [Security Model](docs/SECURITY_MODEL.md) | [Observability](docs/OBSERVABILITY.md)
- [User Guide](docs/USER_GUIDE.md) | [Developer Guide](docs/DEVELOPER_GUIDE.md)
- [Test Strategy](docs/TEST_STRATEGY.md) | [Known Limitations](docs/KNOWN_LIMITATIONS.md)
- [Changelog](CHANGELOG.md)
