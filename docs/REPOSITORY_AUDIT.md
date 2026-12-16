# AutoSpydy Repository Audit

**Audit Date:** 2026-12-16  
**Repository:** `https://github.com/deathdater/AutoSpydy.git`  
**Default Branch:** `main` (`a41f163`)  
**Feature Branch:** `feature/agentic-automation-platform`

## 1. Existing Repository State

| Path | Role | Status |
|---|---|---|
| `src/app.py` | CustomTkinter launcher opening entity windows (`Projects`, `Parameters`, `Scripts`, `Pages`, `Elements`) | Legacy v0.1 prototype (preserved untouched) |
| `src/menu.py`, `src/tabbed_view.py` | Basic Tkinter menu bar & notebook stubs | Legacy prototype |
| `src/models/*.py` | SQLAlchemy 2.0 ORM models (`Project`, `Page`, `Element`, `Script`, `Param`) + `dbSession.py` | Legacy prototype using relative `sqlite:///data/projectdb/` |
| `src/views/*.py` | CRUD forms (`new_project_view.py`, `new_page_view.py`, `new_element_view.py`, `new_script_view.py`, `new_parameter_view.py`, `loginview.py`) | Legacy prototype |
| `src/Requirements.txt` | `customtkinter==5.2.2`, `darkdetect==0.8.0`, `packaging==24.1`, `SQLAlchemy==2.0.30`, `typing_extensions==4.12.2` | Minimal prototype deps |
| `README.md` | High-level roadmap checklist (had uncommitted formatting updates preserved on feature branch) | Updated for v2.0 platform |

## 2. Gaps Identified

- No browser automation engine (Playwright/Selenium) or recorder.
- No API orchestration, OpenAPI import, GraphQL, or MCP integration.
- No workflow graph engine, state machine, checkpoints, or recovery.
- No capability registry or optional provider/plugin architecture.
- No model provider abstraction or agent runtime / autonomy / approval system.
- No append-only observability event journal or execution timeline.
- No automated unit, integration, GUI, or safety tests.
- No packaging (`pyproject.toml`, PyInstaller spec) or CI configuration.

## 3. Preservation & Migration Strategy

1. Preserve `src/` intact so legacy SQLAlchemy prototypes remain accessible for reference.
2. Introduce the new modular platform under `autospydy/` with `pyproject.toml` and `autospydy/main.py` as the primary entry point.
3. Keep core runtime dependencies minimal (`pydantic`, `httpx`, `PyYAML`, `jsonschema` + Python 3.11+ stdlib `tkinter`/`sqlite3`) so AutoSpydy launches cleanly even with zero optional providers installed.
