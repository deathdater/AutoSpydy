# Observability, Event Journal & Reporting

- **Append-Only Event Journal (`EventJournal`)**: Records every task, plan, validation, approval request/decision, agent selection, tool invocation/output/failure, retry, checkpoint, compensation, and workflow completion in SQLite `event_journal`.
- **Tamper-Evident Hash Chaining**: Each event computes `SHA-256(prev_hash | canonical_json)` linked to the previous event in the execution. `verify_integrity(execution_id)` detects accidental or unauthorized modifications. (Note: database-level administrators with raw SQLite file access could still rewrite an entire chain; this is tamper-evidence, not hardware immutability.)
- **Evidence Reports (`ReportGenerator`)**: Generates HTML, JSON, and CSV reports directly from persisted SQLite executions and journal events, including hash-chain verification status.
