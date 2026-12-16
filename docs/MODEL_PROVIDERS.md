# Model Providers & Routing

All inference runs behind `ModelProvider` (`autospydy/core/contracts/base.py`):

- **`rule_planner` (Built-In, Offline)**: Deterministic local planner requiring zero AI model and zero network.
- **`ollama_local` (Local)**: Connects to `http://127.0.0.1:11434/api/chat` with structured JSON output and health checks via `/api/tags`.
- **`openai_compat` (Local or Remote)**: Connects to LM Studio, vLLM, or remote OpenAI-compatible `/v1/chat/completions` endpoints using credential references (`CredentialManager`).

## Strict Offline Mode
When `offline_mode = True`:
1. `OpenAICompatibleProvider` blocks any non-localhost endpoint and raises `PermissionError`.
2. `ModelRouter` automatically falls back from remote providers to local `rule_planner`.
3. `PermissionEngine.check_url()` blocks all non-localhost HTTP/HTTPS requests.
