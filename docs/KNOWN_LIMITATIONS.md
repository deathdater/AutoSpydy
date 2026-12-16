# Known Limitations & Unsupported Features

- **Visual Node Drag-and-Drop Canvas**: The Workflow Designer currently edits and validates typed `WorkflowDefinition` JSON with DAG topological/risk feedback; a full Tkinter Canvas drag-and-drop node editor is planned for v2.1.
- **External Agent Framework Live Runs**: `LangGraphAdapter`, `PydanticAIAdapter`, `CrewAIAdapter`, and `SmolagentsAdapter` are implemented as optional lazy-checked adapters; their third-party packages are intentionally not installed by default to keep core startup lightweight.
- **MCP Stdio Transport**: `McpClient` currently implements HTTP JSON-RPC 2.0 transport; stdio subprocess transport is planned for v2.1.
- **Audit Hash Chain Guarantee**: SHA-256 hash chaining provides tamper-evidence for SQLite journal rows, not cryptographic immutability against an administrator with direct filesystem access.
- **OS Sandboxing**: Arbitrary Python and shell execution tools are disabled by default; subprocess execution alone is not presented as a kernel-level security sandbox.
