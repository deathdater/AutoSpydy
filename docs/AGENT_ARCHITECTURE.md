# Agent Architecture & Framework Comparison

## 1. AutoSpydy-Owned Agent Contract
`AgentDefinition` (`autospydy/core/contracts/base.py`) defines identity, role, instructions, model provider, framework adapter, allowed tools, autonomy mode, max steps, max handoffs, and timeout. AutoSpydy owns all orchestration, permissions, approvals, memory, and audit events regardless of which framework runs an agent.

## 2. Agent Framework Evaluation

| Framework | Python | License | Offline | State / Pause | Install Weight | Recommendation |
|---|---|---|---|---|---|---|
| **AutoSpydy Native Runtime** | 3.11+ | GPL-3.0 | Full | Built-in SQLite checkpoints | Zero extra deps | **Default** |
| **LangGraph** | 3.11+ | MIT | Local models | Built-in graph checkpoints | Medium | Best optional extra for stateful multi-step agent graphs |
| **Pydantic AI** | 3.11+ | MIT | Local models | Structured outputs | Light | Best optional extra for strict typed tool agents |
| **CrewAI** | 3.11+ | MIT | Local models | Role-based crews | Heavy | Optional for collaborative role teams |
| **smolagents** | 3.11+ | Apache-2.0 | Local models | Lightweight loops | Light | Optional for Hugging Face local workflows |

## 3. Multi-Agent Coordination & Safety
- `NativeAgentRuntime.run_specialist_handoff()` enforces `max_handoffs` and cycle detection so specialist agents cannot loop infinitely.
- `AgentMemoryStore` isolates records per project, redacts secrets, and marks external web/API data `trusted=False` to block prompt-injection privilege escalation.
