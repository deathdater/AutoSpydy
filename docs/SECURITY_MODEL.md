# Security Model

1. **Plan vs. Execute Separation**: Models only emit structured `WorkflowDefinition` JSON; raw generated Python/shell code is never executed.
2. **Permission Profiles (`PermissionEngine`)**: Enforce `allowed_tools`, `denied_tools` (`shell.exec`, `python.exec_raw` disabled by default), `allowed_domains`, `allowed_http_methods`, destructive-action guards, and `offline_mode`.
3. **Human Approval (`ApprovalManager`)**: Supports `SUGGEST_ONLY`, `APPROVE_EACH`, `APPROVE_WORKFLOW`, and `TRUSTED_AUTONOMOUS`. Timeouts and missing decisions are **never** treated as consent.
4. **Secret Protection**: `CredentialManager` stores secrets in OS `keyring` (or `0600` local fallback). `sanitize_mapping()` and `RedactingLogFilter` scrub tokens/passwords/keys from logs, API evidence, checkpoints, event journals, and agent memory.
5. **Path & Plugin Safety**: `PermissionEngine.validate_safe_path()` prevents directory traversal. `PluginManager` requires explicit user permission approval before enabling any plugin manifest.
