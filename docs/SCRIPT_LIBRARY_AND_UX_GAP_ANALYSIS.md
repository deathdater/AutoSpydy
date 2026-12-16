# AutoSpydy — Premium Experience & Standard Script Library Gap Analysis

## 1. Existing Capabilities (Preserved)

| Existing Module | Current Role | Mapping to New Architecture |
|---|---|---|
| `autospydy/orchestration/execution/workflow_engine.py` | Native DAG `WorkflowEngine` with parallel branches, retries, checkpoints, approvals, compensation | **Unified Execution Engine** for all Standard Scripts, Custom Scripts, Workflows, and AI Plans |
| `autospydy/core/capabilities/registry.py` | Lazy `CapabilityRegistry` with install previews | Powers Script Library compatibility badges & Provider Settings |
| `autospydy/core/security/` | `PermissionEngine`, `CredentialManager`, `Redaction` | Governs all Script Library runs and Custom Script imports |
| `autospydy/observability/journal/event_journal.py` | Hash-chained SQLite `EventJournal` | Powers Activity & Reports (Simple + Technical views) |
| `autospydy/integrations/api/`, `openapi/`, `mcp/` | HTTPX API client, OpenAPI 3.x catalog, MCP bridge | Powers API Testing scripts & API/Browser Studio |
| `autospydy/browser/adapters/playwright_adapter.py` | Playwright browser provider | Powers Browser Automation & Website Quality scripts |
| `autospydy/agents/runtime/planner_and_runtime.py` | `NaturalLanguagePlanner` + `NativeAgentRuntime` | Extended to discover & reuse Standard Scripts before generating custom nodes |
| `autospydy/gui/main_window.py` | 11-item Tkinter sidebar shell | Refactored into **6 primary destinations** + secondary Settings/Providers + Global Command Palette (`Ctrl+K`) |

## 2. Gaps Addressed

1. **Standard Executable Script Library (`autospydy/scripts_library/`)**: `ScriptManifest`, `ScriptRegistry`, `ScriptValidator`, `ScriptRunner` (running through `WorkflowEngine`), `ScriptHistoryRepository`, and a curated multi-category catalogue across Browser, API, Scraping, Website Quality, File & Data, AI-Assisted, and Advanced Examples.
2. **Additional Built-In Deterministic Tools (`autospydy/tools/extended_tools.py`)**: Website availability/title/links/table/metadata checks, SSL/SEO/sitemap checks, CSV/JSON validation/diff/dedupe/transform/summary tools, and AI failure explainer.
3. **Database Migration v2**: Adds `script_runs`, `script_favourites`, `script_saved_configs`, and `custom_scripts` tables in SQLite.
4. **Central Design System (`autospydy/gui/design_system.py`)**: Reusable tokens, `StatusBadge`, `MetricCard`, `EmptyState`, `SearchFilterBar`, `GuidedScriptRunDialog`, and `CommandPaletteDialog`.
5. **6-Destination Information Architecture**: Home, Script Library, Workflow Studio, AI Studio, API & Browser Studio, Activity & Reports (Simple + Technical views), plus Settings/Providers secondary nav.
