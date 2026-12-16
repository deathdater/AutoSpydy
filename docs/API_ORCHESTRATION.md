# API Orchestration, OpenAPI & MCP

- **`HttpxApiClient`** (`autospydy/integrations/api/client.py`): Supports GET/POST/PUT/PATCH/DELETE, credential-ref auth (`bearer`, `api_key`, `basic`), status assertions, JSONPath assertions, response-time thresholds, JSON Schema validation (`jsonschema`), and sanitized evidence capture.
- **Workflow Chaining**: `api.batch_request` iterates over outputs from upstream browser or API nodes (`{{nodes.extract_portal.items}}`) and aggregates responses for downstream filtering/CSV export.
- **`OpenApiCatalog`** (`autospydy/integrations/openapi/catalog.py`): Imports OpenAPI 3.x / Swagger 2.0 JSON or YAML specs from local files or URLs, persists them in SQLite `api_specs`, and exposes discovered operations.
- **`McpClient`** (`autospydy/integrations/mcp/client.py`): Connects to JSON-RPC 2.0 MCP servers (`tools/list`, `tools/call`) and registers discovered tools into `ToolRegistry` wrapped inside `PermissionEngine`.
