# AutoSpydy User Guide

1. **Launch**: `python -m autospydy.main`
2. **Agent Studio**: Enter a natural-language objective, choose Autonomy Mode (`suggest_only`, `approve_each`, `approve_workflow`, `trusted_autonomous`) and Model Provider (`rule_planner`, `ollama_local`, `openai_compat`), click **Plan Workflow**, review the validated DAG JSON, and click **Execute Plan**.
3. **Workflow Designer**: Author or paste `WorkflowDefinition` JSON, click **Validate DAG**, and click **Run Workflow**.
4. **API Studio**: Send live HTTP requests or click **Import OpenAPI File** to catalog operations.
5. **Browser Studio**: Enter a URL and CSS selector to inspect and extract page items in an isolated Playwright context.
6. **Tool & Plugin Manager**: Inspect installed vs. optional capabilities, toggle providers, and preview installation commands before installing.
7. **Execution Monitor**: Review pending human approvals and click **Approve Once**, **Approve Workflow**, or **Reject**.
8. **Event Timeline & Reports**: Inspect the chronological audit trail, click **Verify Hash Chain Integrity**, and export HTML, JSON, or CSV evidence reports.
9. **Settings**: Toggle Dark/Light theme and strict **Offline Mode**.
