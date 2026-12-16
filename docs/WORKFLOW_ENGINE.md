# Workflow Engine, Checkpoints & Recovery

`WorkflowEngine` (`autospydy/orchestration/execution/workflow_engine.py`) executes versioned `WorkflowDefinition` DAGs:

1. **Validation (`WorkflowValidator`)**: Detects cycles via Kahn's algorithm, checks duplicate node IDs, verifies dependencies and registered tools, rejects plaintext secrets in inputs, and estimates aggregate risk.
2. **Parallel Wave Scheduling**: Independent ready nodes execute concurrently via `asyncio.gather` bounded by `max_parallel_nodes`.
3. **Durable Checkpoints (`CheckpointStore`)**: Persisted to SQLite after every execution wave, storing completed nodes, pending nodes, sanitized node outputs, variables, and retry counts.
4. **Safe Resume**: `execute(..., resume_checkpoint=chk)` skips already-completed nodes so non-idempotent operations (e.g., `POST /api/orders`) are never duplicated.
5. **Retry & Compensation**: Retryable transient errors (`503`, `429`, `timeout`) retry with exponential backoff; downstream failures trigger configured `compensation_tool_id` handlers in reverse execution order and journal each outcome honestly.
