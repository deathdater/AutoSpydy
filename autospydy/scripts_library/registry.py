"""ScriptRegistry, ScriptValidator, ScriptRunner, and ScriptHistoryRepository."""

from __future__ import annotations

import json
from typing import Any

from autospydy.core.capabilities import CapabilityRegistry
from autospydy.core.contracts import WorkflowStatus, new_id, utc_now_iso
from autospydy.core.security import PermissionProfile, is_sensitive_key, sanitize_mapping
from autospydy.orchestration import WorkflowDefinition, WorkflowEdge, WorkflowEngine, WorkflowNode
from autospydy.persistence import DatabaseManager
from autospydy.scripts_library.catalogue import build_standard_catalogue
from autospydy.scripts_library.models import (
    ScriptCategory,
    ScriptCompatibilityStatus,
    ScriptManifest,
    ScriptResult,
    ScriptRunRecord,
)


class ScriptRegistry:
    """Discovers, searches, filters, and manages built-in and custom executable scripts."""

    def __init__(self, db: DatabaseManager, capabilities: CapabilityRegistry) -> None:
        self.db = db
        self.capabilities = capabilities
        self._scripts: dict[str, ScriptManifest] = {}
        for manifest in build_standard_catalogue():
            self._scripts[manifest.script_id] = manifest
        self._load_custom_scripts()

    def _load_custom_scripts(self) -> None:
        rows = self.db.conn().execute("SELECT manifest_json, enabled FROM custom_scripts").fetchall()
        for r in rows:
            m = ScriptManifest(**json.loads(r["manifest_json"]))
            m.enabled = bool(r["enabled"])
            m.is_builtin = False
            self._scripts[m.script_id] = m

    def get(self, script_id: str) -> ScriptManifest | None:
        return self._scripts.get(script_id)

    def list_all(
        self,
        category: ScriptCategory | None = None,
        query: str = "",
        only_favourites: bool = False,
    ) -> list[ScriptManifest]:
        favs = self.list_favourites() if only_favourites else set()
        q = query.strip().lower()
        items: list[ScriptManifest] = []
        for s in self._scripts.values():
            if category is not None and s.category != category:
                continue
            if only_favourites and s.script_id not in favs:
                continue
            if q:
                hay = f"{s.script_id} {s.name} {s.short_description} {s.category.value} {' '.join(s.tags)}".lower()
                if q not in hay:
                    continue
            items.append(s)
        return items

    def compatibility_status(self, script_id: str) -> tuple[ScriptCompatibilityStatus, str]:
        """Check whether a script's required providers and dependencies are available."""
        s = self._scripts.get(script_id)
        if not s:
            return ScriptCompatibilityStatus.DISABLED, "Unknown script."
        if not s.enabled:
            return ScriptCompatibilityStatus.DISABLED, "Script is disabled."
        missing: list[str] = []
        for pid in s.required_providers:
            prov = self.capabilities.get(pid)
            if prov is None:
                missing.append(pid)
            elif not prov.available:
                missing.append(f"{prov.display_name} ({prov.health_message})")
            elif not prov.enabled:
                return ScriptCompatibilityStatus.PROVIDER_NOT_CONFIGURED, f"Provider '{prov.display_name}' is disabled."
        if missing:
            return ScriptCompatibilityStatus.MISSING_DEPENDENCY, f"Missing: {', '.join(missing)}"
        return ScriptCompatibilityStatus.READY, "Ready to run"

    def duplicate_script(self, script_id: str, new_name: str | None = None) -> ScriptManifest:
        orig = self._scripts.get(script_id)
        if not orig:
            raise KeyError(f"Unknown script: {script_id}")
        copy = orig.model_copy(deep=True)
        copy.script_id = f"custom.{new_id('scr')}"
        copy.name = new_name or f"{orig.name} (Copy)"
        copy.category = ScriptCategory.CUSTOM
        copy.is_builtin = False
        self.register_custom(copy)
        return copy

    def register_custom(self, manifest: ScriptManifest) -> ScriptManifest:
        """Import and persist a user-owned custom declarative script (validated, never unrestricted)."""
        manifest.is_builtin = False
        now = utc_now_iso()
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO custom_scripts (script_id, manifest_json, workflow_json, enabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(script_id) DO UPDATE SET
                    manifest_json=excluded.manifest_json,
                    workflow_json=excluded.workflow_json,
                    enabled=excluded.enabled,
                    updated_at=excluded.updated_at
                """,
                (
                    manifest.script_id,
                    manifest.model_dump_json(),
                    json.dumps(manifest.workflow_template),
                    1 if manifest.enabled else 0,
                    now,
                    now,
                ),
            )
        self._scripts[manifest.script_id] = manifest
        return manifest

    def set_favourite(self, script_id: str, is_fav: bool) -> None:
        with self.db.transaction() as c:
            if is_fav:
                c.execute(
                    "INSERT OR REPLACE INTO script_favourites (script_id, pinned, created_at) VALUES (?, 1, ?)",
                    (script_id, utc_now_iso()),
                )
            else:
                c.execute("DELETE FROM script_favourites WHERE script_id=?", (script_id,))

    def list_favourites(self) -> set[str]:
        rows = self.db.conn().execute("SELECT script_id FROM script_favourites").fetchall()
        return {str(r["script_id"]) for r in rows}

    def save_config(self, script_id: str, config_name: str, inputs: dict[str, Any]) -> str:
        cid = new_id("cfg")
        now = utc_now_iso()
        safe = sanitize_mapping(inputs)
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO script_saved_configs (id, script_id, config_name, inputs_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cid, script_id, config_name, json.dumps(safe, ensure_ascii=False), now, now),
            )
        return cid

    def list_saved_configs(self, script_id: str) -> list[dict[str, Any]]:
        rows = self.db.conn().execute(
            "SELECT id, config_name, inputs_json, updated_at FROM script_saved_configs WHERE script_id=? ORDER BY updated_at DESC",
            (script_id,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "config_name": r["config_name"],
                "inputs": json.loads(r["inputs_json"]),
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def to_workflow_definition(
        self, script_id: str, inputs: dict[str, Any] | None = None, project_id: str = "default"
    ) -> WorkflowDefinition:
        """Materialize a Standard Script into a full AutoSpydy WorkflowDefinition for execution or editing."""
        manifest = self._scripts.get(script_id)
        if not manifest:
            raise KeyError(f"Unknown script: {script_id}")
        merged: dict[str, Any] = {f.name: f.default for f in manifest.input_fields}
        if inputs:
            merged.update(inputs)
        tpl = manifest.workflow_template or {}
        nodes = [WorkflowNode(**n) for n in tpl.get("nodes", [])]
        edges = [WorkflowEdge(**e) for e in tpl.get("edges", [])]
        return WorkflowDefinition(
            project_id=project_id,
            name=f"{manifest.name} (v{manifest.version})",
            description=manifest.short_description,
            nodes=nodes,
            edges=edges,
            variables=merged,
            required_permissions=list(manifest.required_permissions),
        )


class ScriptValidator:
    """Validates script input configuration, compatibility, and secret hygiene before execution."""

    def __init__(self, registry: ScriptRegistry) -> None:
        self.registry = registry

    def validate(self, script_id: str, inputs: dict[str, Any]) -> tuple[bool, list[str]]:
        manifest = self.registry.get(script_id)
        if not manifest:
            return False, [f"Script '{script_id}' does not exist."]
        status, msg = self.registry.compatibility_status(script_id)
        if status != ScriptCompatibilityStatus.READY:
            return False, [f"Script unavailable ({status.value}): {msg}"]

        errors: list[str] = []
        for field in manifest.input_fields:
            val = inputs.get(field.name, field.default)
            if field.required and (val is None or str(val).strip() == ""):
                errors.append(f"Required field '{field.label}' ({field.name}) is missing.")
            if field.field_type == "url" and val:
                if not str(val).startswith(("http://", "https://", "{{")):
                    errors.append(f"Field '{field.label}' must be an http:// or https:// URL.")
            if field.field_type == "integer" and val not in (None, ""):
                try:
                    int(val)
                except ValueError:
                    errors.append(f"Field '{field.label}' must be an integer.")
        for k, v in inputs.items():
            if is_sensitive_key(k) and isinstance(v, str) and v and not v.startswith("{{secret:"):
                errors.append(f"Plaintext secret not allowed in '{k}'; use a credential reference.")
        return len(errors) == 0, errors


class ScriptRunner:
    """Executes Standard & Custom Scripts through AutoSpydy's unified WorkflowEngine."""

    def __init__(
        self,
        db: DatabaseManager,
        registry: ScriptRegistry,
        workflow_engine: WorkflowEngine,
    ) -> None:
        self.db = db
        self.registry = registry
        self.validator = ScriptValidator(registry)
        self.workflow_engine = workflow_engine

    async def run(
        self,
        script_id: str,
        inputs: dict[str, Any] | None = None,
        profile: PermissionProfile | None = None,
        project_id: str = "default",
    ) -> ScriptResult:
        """Validate inputs, execute via WorkflowEngine, persist ScriptRunRecord, and return ScriptResult."""
        manifest = self.registry.get(script_id)
        if not manifest:
            raise KeyError(f"Unknown script: {script_id}")

        merged_inputs = {f.name: f.default for f in manifest.input_fields}
        if inputs:
            merged_inputs.update(inputs)
        # Parse JSON-typed string inputs from GUI forms cleanly
        for field in manifest.input_fields:
            if field.field_type == "json" and isinstance(merged_inputs.get(field.name), str):
                raw_s = merged_inputs[field.name].strip()
                if raw_s:
                    merged_inputs[field.name] = json.loads(raw_s)
            elif field.field_type == "integer" and isinstance(merged_inputs.get(field.name), str):
                if merged_inputs[field.name].strip():
                    merged_inputs[field.name] = int(merged_inputs[field.name])

        ok, errs = self.validator.validate(script_id, merged_inputs)
        if not ok:
            raise ValueError("; ".join(errs))

        wf = self.registry.to_workflow_definition(script_id, merged_inputs, project_id=project_id)
        run_res = await self.workflow_engine.execute(wf, profile=profile)

        recommended = ""
        if run_res.status != WorkflowStatus.COMPLETED and run_res.error:
            recommended = self._recommend_next_step(run_res.error)

        run_id = new_id("srn")
        summary = f"Nodes completed: {sum(1 for s in run_res.node_statuses.values() if s.value == 'COMPLETED')}/{len(run_res.node_statuses)}"
        with self.db.transaction() as c:
            c.execute(
                """
                INSERT INTO script_runs (
                    run_id, script_id, script_version, execution_id, status,
                    inputs_json, output_summary, error_message, recommended_action,
                    duration_ms, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    manifest.script_id,
                    manifest.version,
                    run_res.execution_id,
                    run_res.status.value,
                    json.dumps(sanitize_mapping(merged_inputs), ensure_ascii=False),
                    summary,
                    run_res.error,
                    recommended,
                    run_res.duration_ms,
                    utc_now_iso(),
                    utc_now_iso(),
                ),
            )

        return ScriptResult(
            run_id=run_id,
            script_id=manifest.script_id,
            script_version=manifest.version,
            execution_id=run_res.execution_id,
            success=run_res.status == WorkflowStatus.COMPLETED,
            status=run_res.status.value,
            outputs=run_res.node_results,
            error=run_res.error,
            recommended_action=recommended,
            duration_ms=run_res.duration_ms,
        )

    def list_history(self, script_id: str | None = None, limit: int = 40) -> list[ScriptRunRecord]:
        if script_id:
            rows = self.db.conn().execute(
                "SELECT * FROM script_runs WHERE script_id=? ORDER BY started_at DESC LIMIT ?",
                (script_id, limit),
            ).fetchall()
        else:
            rows = self.db.conn().execute(
                "SELECT * FROM script_runs ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            ScriptRunRecord(
                run_id=r["run_id"],
                script_id=r["script_id"],
                script_version=r["script_version"],
                execution_id=r["execution_id"],
                status=r["status"],
                inputs=json.loads(r["inputs_json"] or "{}"),
                output_summary=r["output_summary"],
                error_message=r["error_message"],
                recommended_action=r["recommended_action"],
                duration_ms=int(r["duration_ms"]),
                started_at=r["started_at"],
                finished_at=r["finished_at"],
            )
            for r in rows
        ]

    @staticmethod
    def _recommend_next_step(error: str) -> str:
        low = error.lower()
        if "approval" in low or "rejected" in low:
            return "Approve the pending action in Activity & Reports → Pending Approvals, then rerun."
        if "timeout" in low or "connection" in low:
            return "Verify the target URL is reachable and retry with a higher timeout."
        if "offline mode" in low:
            return "Disable Strict Offline Mode in Settings or target a local endpoint."
        if "status" in low:
            return "Inspect the HTTP status and response payload in Activity & Reports → Technical View."
        if "title" in low or "element" in low:
            return "Open the page in API & Browser Studio to verify the updated title or CSS selector."
        return "Open Activity & Reports → Technical View to inspect step inputs and event journal details."
