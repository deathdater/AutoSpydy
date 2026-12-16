# AutoSpydy — Implementation Roadmap

| Phase | Scope | Status |
|---|---|---|
| **Phase 0** | Repository audit, branch setup, `pyproject.toml`, architecture & dependency docs | **Implemented** |
| **Phase 1** | Core contracts, `CapabilityRegistry`, lazy provider discovery, SQLite WAL persistence, security/redaction | **In Progress** |
| **Phase 2** | Native DAG `WorkflowEngine`, schema/cycle validator, checkpoints, retry, compensation | **Planned** |
| **Phase 3** | Browser (`PlaywrightBrowserProvider`) & API (`HttpxApiClient`) adapters, assertions, chaining | **Planned** |
| **Phase 4** | `ModelProvider` abstraction (Ollama, OpenAI-compatible local/remote, Router, Offline Mode), `ToolRegistry`, Native `AgentRuntime` & NL-to-Workflow Planner | **Planned** |
| **Phase 5** | Autonomy modes (A–D), `ApprovalPolicy`, `ApprovalManager`, destructive-action safeguards | **Planned** |
| **Phase 6** | Optional agent framework adapters (LangGraph, PydanticAI, CrewAI, smolagents) + documented evaluation | **Planned** |
| **Phase 7** | OpenAPI 3.x discovery, MCP server/tool integration, Plugin Manifest ecosystem | **Planned** |
| **Phase 8** | Append-only hash-chained `EventJournal`, Execution Timeline, safe backtracking & reporting | **Planned** |
| **Phase 9** | Scraping Studio, 11-module Tkinter Desktop IDE, Provider & Library Manager | **Planned** |
| **Phase 10** | Full unit/integration/safety/agent-eval/GUI tests, packaging, docs, GitHub PR delivery | **Planned** |
