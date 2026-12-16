# AutoSpydy — Product Vision

**AutoSpydy** is an extensible, local-first, agentic automation studio for **browser, API, data, and application workflows**.

## Five Core Capabilities

1. **Discover** — Understand natural-language tasks, inspect live web pages, import OpenAPI specifications, and discover local/MCP tools.
2. **Design** — Construct deterministic DAG workflows visually, record browser interactions, chain REST API calls, or let an optional AI planner propose typed workflow graphs.
3. **Execute** — Run deterministic workflows and permission-bounded autonomous agents in parallel with explicit autonomy modes (`SUGGEST_ONLY`, `APPROVE_EACH`, `APPROVE_WORKFLOW`, `TRUSTED_AUTONOMOUS`).
4. **Observe** — Record every decision, approval, tool invocation, browser action, sanitized API call, and state transition in an append-only tamper-evident event journal.
5. **Recover** — Persist durable checkpoints, resume interrupted workflows after restarts, retry transient failures with exponential backoff, and execute explicit compensating actions without blindly repeating non-idempotent side effects.

## Offline & Deterministic Guarantee

AutoSpydy remains fully functional with **no AI model**, **no internet connection**, and **no external agent framework**. AI is strictly an optional accelerator behind interchangeable provider contracts.
