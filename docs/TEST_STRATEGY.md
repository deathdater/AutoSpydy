# Test Strategy

Run the full test suite:

```bash
pytest -v autospydy/tests
```

- **`test_core_and_safety.py`**: CapabilityRegistry lazy discovery & install confirmation, DAG cycle & plaintext-secret validation, disabled `shell.exec` blocking, approval timeout rejection, strict Offline Mode enforcement, plugin permission gating, secret redaction, and EventJournal hash-chain tamper detection.
- **`test_workflows_and_examples.py`**: End-to-end local fixture verification of Examples A–E (Browser+API+CSV, NL agent planning, multi-agent specialist handoffs, transient 503 retry + durable checkpoint pause/resume without duplicate POST + compensation, approval-gated DELETE reject & approve), OpenAPI 3.0 import, MCP JSON-RPC 2.0 tool discovery/invocation, and parallel DAG branch execution.
- **`test_gui_desktop.py`**: Tkinter desktop shell startup, navigation across all 11 modules, and persisted Offline Mode toggle.
