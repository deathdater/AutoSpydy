# AutoSpydy — Dependency Strategy

AutoSpydy uses `pyproject.toml` with minimal core dependencies and optional provider extras so the desktop platform launches cleanly even with zero optional integrations installed.

## 1. Core Dependencies (Always Installed)

| Package | Version | Purpose | License |
|---|---|---|---|
| `pydantic` | `>=2.6,<3.0` | Typed workflow, node, tool, event, and agent-plan validation | MIT |
| `httpx` | `>=0.27,<1.0` | Sync/async REST API orchestration and local model HTTP calls | BSD-3-Clause |
| `PyYAML` | `>=6.0.1,<7.0` | OpenAPI 3.x YAML parsing and plugin manifests | MIT |
| `jsonschema` | `>=4.21,<5.0` | API contract/response schema validation | MIT |

Standard library modules used directly: `tkinter`, `tkinter.ttk`, `sqlite3`, `asyncio`, `hashlib`, `logging`, `urllib.robotparser`, `concurrent.futures`, `http.server`.

## 2. Optional Provider Extras

| Extra | Packages | Python | Notes |
|---|---|---|---|
| `browser-playwright` | `playwright>=1.48` | 3.11+ | Requires `playwright install chromium` |
| `browser-selenium` | `selenium>=4.20` | 3.11+ | Optional secondary browser adapter |
| `scraping-advanced` | `beautifulsoup4`, `lxml` | 3.11+ | Fast HTML DOM & table parsing |
| `reporting-advanced` | `Jinja2`, `reportlab`, `pandas`, `openpyxl`, `Pillow` | 3.11+ | Rich HTML, PDF, Excel reports & GUI screenshot previews |
| `security-keyring` | `keyring>=25.2` | 3.11+ | OS keychain credential storage |
| `observability-advanced` | `psutil>=6.0` | 3.11+ | CPU/RAM resource monitoring |
| `agent-langgraph` | `langgraph>=0.2` | 3.11+ | Optional graph agent framework adapter |
| `agent-pydantic` | `pydantic-ai>=0.0.14` | 3.11+ | Optional typed agent framework adapter |
| `agent-crewai` | `crewai>=0.60` | 3.11+ | Optional role-based multi-agent adapter |
| `agent-smolagents` | `smolagents>=1.0` | 3.11+ | Optional lightweight HF agent adapter |
| `mcp` | `mcp>=1.0` | 3.11+ | Optional official MCP Python SDK (native JSON-RPC 2.0 also supported) |

## 3. Safe Installation Policy

- Providers are discovered lazily via `importlib.util.find_spec()` without importing missing libraries at startup.
- The Provider & Library Manager displays package name, purpose, source, and command preview and requires explicit user confirmation before invoking `pip` in an isolated subprocess.
