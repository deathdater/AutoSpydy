"""11-module Tkinter / ttk Desktop Platform Studio for AutoSpydy."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from autospydy.app.application import AutoSpydyApplication
from autospydy.core.contracts import AgentDefinition, ApprovalDecision, AutonomyMode
from autospydy.core.security import PermissionProfile
from autospydy.gui.theme import ThemeManager
from autospydy.orchestration import WorkflowDefinition


class MainWindow:
    """Primary desktop IDE shell with 11 functional operational modules."""

    NAV_ITEMS = [
        ("dashboard", "⌂  Dashboard"),
        ("agents", "✦  Agent Studio"),
        ("workflows", "⚡  Workflow Designer"),
        ("api", "⇄  API Studio"),
        ("browser", "◫  Browser Studio"),
        ("scraping", "⊞  Scraping Studio"),
        ("providers", "⚙  Tool & Plugin Manager"),
        ("execution", "▶  Execution Monitor"),
        ("timeline", "☰  Event Timeline"),
        ("reports", "▤  Reports"),
        ("settings", "⚒  Settings"),
    ]

    def __init__(self, app: AutoSpydyApplication, root: tk.Tk | None = None) -> None:
        self.app = app
        self.root = root or tk.Tk()
        self.root.title(f"AutoSpydy v{app.config.get('version', '2.0.0')} — Agentic Automation & API Studio")
        self.root.geometry(str(app.config.get("window_geometry", "1460x920")))
        self.root.minsize(1100, 700)

        self.theme = ThemeManager(self.root, theme_name=str(app.config.get("theme", "dark")))
        self._nav_buttons: dict[str, ttk.Button] = {}
        self._views: dict[str, ttk.Frame] = {}
        self._active_key = "dashboard"
        self._polling = True
        self._last_planned_workflow: WorkflowDefinition | None = None

        self._build_shell()
        self.navigate("dashboard")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._pump_events()

    def _build_shell(self) -> None:
        topbar = ttk.Frame(self.root, style="Surface.TFrame", padding=(12, 8))
        topbar.pack(side="top", fill="x")
        ttk.Label(topbar, text="AutoSpydy", style="Brand.TLabel").pack(side="left", padx=(0, 14))
        self.mode_badge = tk.StringVar(
            value="OFFLINE MODE" if self.app.config.offline_mode else "LOCAL-FIRST"
        )
        ttk.Label(topbar, textvariable=self.mode_badge, style="Surface.TLabel").pack(side="left")
        ttk.Button(topbar, text="◐ Theme", command=self._toggle_theme).pack(side="right")

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)

        sidebar = ttk.Frame(body, style="Sidebar.TFrame", width=215, padding=(6, 10))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        for key, label in self.NAV_ITEMS:
            btn = ttk.Button(sidebar, text=label, style="Nav.TButton", command=lambda k=key: self.navigate(k))
            btn.pack(fill="x", pady=2)
            self._nav_buttons[key] = btn

        self.workspace = ttk.Frame(body, padding=14)
        self.workspace.pack(side="left", fill="both", expand=True)

    def _pump_events(self) -> None:
        if not self._polling:
            return
        self.app.event_bus.drain_gui_queue(100)
        self.root.after(50, self._pump_events)

    def navigate(self, key: str) -> None:
        for k, btn in self._nav_buttons.items():
            btn.configure(style="NavActive.TButton" if k == key else "Nav.TButton")
        for view in self._views.values():
            view.pack_forget()
        if key not in self._views:
            self._views[key] = self._build_view(key)
        self._views[key].pack(fill="both", expand=True)
        self._active_key = key
        self._refresh_view(key)

    def _build_view(self, key: str) -> ttk.Frame:
        builders = {
            "dashboard": self._build_dashboard,
            "agents": self._build_agent_studio,
            "workflows": self._build_workflow_designer,
            "api": self._build_api_studio,
            "browser": self._build_browser_studio,
            "scraping": self._build_scraping_studio,
            "providers": self._build_provider_manager,
            "execution": self._build_execution_monitor,
            "timeline": self._build_event_timeline,
            "reports": self._build_reports_view,
            "settings": self._build_settings_view,
        }
        return builders[key]()

    # --- 1. Dashboard ---
    def _build_dashboard(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Platform Dashboard", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        self.dash_summary = tk.StringVar(value="Loading metrics...")
        ttk.Label(f, textvariable=self.dash_summary).pack(anchor="w", pady=(0, 12))
        self.dash_tree = ttk.Treeview(f, columns=("id", "status", "duration", "started"), show="headings", height=14)
        for col, lbl, w in (("id", "Execution ID", 150), ("status", "Status", 130), ("duration", "Duration (ms)", 110), ("started", "Started", 180)):
            self.dash_tree.heading(col, text=lbl)
            self.dash_tree.column(col, width=w)
        self.dash_tree.pack(fill="both", expand=True)
        return f

    # --- 2. Agent Studio ---
    def _build_agent_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Agent Studio — Natural Language to Workflow", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Autonomy:").pack(side="left")
        self.autonomy_var = tk.StringVar(value=AutonomyMode.APPROVE_WORKFLOW.value)
        ttk.Combobox(bar, textvariable=self.autonomy_var, values=[m.value for m in AutonomyMode], state="readonly", width=20).pack(side="left", padx=6)
        ttk.Label(bar, text="Model Provider:").pack(side="left", padx=(8, 0))
        self.model_var = tk.StringVar(value="rule_planner")
        ttk.Combobox(bar, textvariable=self.model_var, values=[m["provider_id"] for m in self.app.model_router.list_catalog()], state="readonly", width=18).pack(side="left", padx=6)
        ttk.Button(bar, text="✦ Plan Workflow", style="Accent.TButton", command=self._plan_nl).pack(side="left", padx=6)
        ttk.Button(bar, text="▶ Execute Plan", style="Success.TButton", command=self._execute_planned).pack(side="left")

        ttk.Label(f, text="Describe your objective in natural language:").pack(anchor="w")
        self.nl_input = tk.Text(f, height=4, font=("Helvetica", 11))
        self.nl_input.insert("1.0", "Find all failed test cases from the QA portal, fetch API details, and prepare a CSV report.")
        self.nl_input.pack(fill="x", pady=(4, 8))

        ttk.Label(f, text="Proposed Typed Workflow Plan (JSON):").pack(anchor="w")
        self.plan_output = tk.Text(f, height=16, font=("Menlo", 10))
        self.plan_output.pack(fill="both", expand=True)
        return f

    def _plan_nl(self) -> None:
        objective = self.nl_input.get("1.0", "end").strip()
        profile = PermissionProfile(
            autonomy_mode=AutonomyMode(self.autonomy_var.get()),
            offline_mode=self.app.config.offline_mode,
        )

        async def _go() -> None:
            wf, rep = await self.app.planner.plan(
                objective=objective, profile=profile, preferred_provider_id=self.model_var.get()
            )
            self._last_planned_workflow = wf
            text = wf.model_dump_json(indent=2)
            self.root.after(0, lambda: self._show_plan(text, rep.valid, rep.estimated_risk.value))

        self.app.runtime.submit(_go())

    def _show_plan(self, text: str, valid: bool, risk: str) -> None:
        self.plan_output.delete("1.0", "end")
        self.plan_output.insert("1.0", f"# Valid={valid} | Estimated Risk={risk}\n{text}")

    def _execute_planned(self) -> None:
        if not self._last_planned_workflow:
            messagebox.showinfo("No Plan", "Generate a workflow plan first.")
            return
        wf = self._last_planned_workflow
        profile = PermissionProfile(
            autonomy_mode=AutonomyMode(self.autonomy_var.get()),
            offline_mode=self.app.config.offline_mode,
        )
        self.app.runtime.submit(self.app.workflow_engine.execute(wf, profile=profile))
        self.navigate("execution")

    # --- 3. Workflow Designer ---
    def _build_workflow_designer(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Workflow Graph Designer", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="✓ Validate DAG", style="Accent.TButton", command=self._validate_wf_json).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="▶ Run Workflow", style="Success.TButton", command=self._run_wf_json).pack(side="left")
        self.wf_editor = tk.Text(f, height=22, font=("Menlo", 10))
        sample = WorkflowDefinition(name="Sample Deterministic Workflow").model_dump_json(indent=2)
        self.wf_editor.insert("1.0", sample)
        self.wf_editor.pack(fill="both", expand=True)
        return f

    def _validate_wf_json(self) -> None:
        try:
            wf = WorkflowDefinition(**json.loads(self.wf_editor.get("1.0", "end")))
            rep = self.app.workflow_engine.validator.validate(wf)
            messagebox.showinfo(
                "DAG Validation",
                f"Valid: {rep.valid}\nRisk: {rep.estimated_risk.value}\nOrder: {rep.topological_order}\nIssues: {[i.message for i in rep.issues]}",
            )
        except Exception as exc:
            messagebox.showerror("Invalid Workflow JSON", str(exc))

    def _run_wf_json(self) -> None:
        try:
            wf = WorkflowDefinition(**json.loads(self.wf_editor.get("1.0", "end")))
            self.app.workflow_engine.save_workflow(wf)
            self.app.runtime.submit(self.app.workflow_engine.execute(wf))
            self.navigate("execution")
        except Exception as exc:
            messagebox.showerror("Execution Error", str(exc))

    # --- 4. API Studio ---
    def _build_api_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="API Discovery & Orchestration Studio", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        self.api_method = tk.StringVar(value="GET")
        self.api_url = tk.StringVar(value="http://127.0.0.1:8765/api/health")
        ttk.Combobox(bar, textvariable=self.api_method, values=["GET", "POST", "PUT", "PATCH", "DELETE"], state="readonly", width=8).pack(side="left")
        ttk.Entry(bar, textvariable=self.api_url, width=52).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(bar, text="▶ Send", style="Success.TButton", command=self._send_api).pack(side="left", padx=4)
        ttk.Button(bar, text="Import OpenAPI File", style="Accent.TButton", command=self._import_openapi).pack(side="left")
        self.api_output = tk.Text(f, height=20, font=("Menlo", 10))
        self.api_output.pack(fill="both", expand=True)
        return f

    def _send_api(self) -> None:
        async def _go() -> None:
            try:
                res = await self.app.api_client.request(self.api_method.get(), self.api_url.get().strip())
                txt = json.dumps(res, indent=2)
            except Exception as exc:
                txt = f"Error: {exc}"
            self.root.after(0, lambda: (self.api_output.delete("1.0", "end"), self.api_output.insert("1.0", txt)))

        self.app.runtime.submit(_go())

    def _import_openapi(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("OpenAPI YAML/JSON", "*.yaml *.yml *.json")])
        if not path:
            return
        spec = self.app.openapi_catalog.import_from_file(Path(path))
        self.api_output.delete("1.0", "end")
        self.api_output.insert("1.0", spec.model_dump_json(indent=2))

    # --- 5. Browser Studio ---
    def _build_browser_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Browser Automation Studio", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        self.br_url = tk.StringVar(value="https://example.com")
        self.br_sel = tk.StringVar(value="h1")
        ttk.Entry(bar, textvariable=self.br_url, width=42).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Entry(bar, textvariable=self.br_sel, width=18).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="▶ Inspect & Extract", style="Accent.TButton", command=self._run_browser_extract).pack(side="left")
        self.br_out = tk.Text(f, height=20, font=("Menlo", 10))
        self.br_out.pack(fill="both", expand=True)
        return f

    def _run_browser_extract(self) -> None:
        profile = PermissionProfile(offline_mode=self.app.config.offline_mode)

        async def _go() -> None:
            res = await self.app.tools.invoke(
                "browser.extract",
                {"url": self.br_url.get().strip(), "selector": self.br_sel.get().strip(), "headless": True},
                profile=profile,
            )
            txt = res.model_dump_json(indent=2)
            self.root.after(0, lambda: (self.br_out.delete("1.0", "end"), self.br_out.insert("1.0", txt)))

        self.app.runtime.submit(_go())

    # --- 6. Scraping Studio ---
    def _build_scraping_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Scraping Studio", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(f, text="Use Browser Extract + Data Export CSV nodes or run direct selector scraping via Browser Studio.", style="Muted.TLabel").pack(anchor="w")
        return f

    # --- 7. Tool & Plugin Manager ---
    def _build_provider_manager(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Provider, Tool & Plugin Manager", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        self.prov_tree = ttk.Treeview(
            f, columns=("id", "cap", "status", "available", "deps"), show="headings", height=14
        )
        for col, lbl, w in (("id", "Provider ID", 150), ("cap", "Capability", 115), ("status", "Health", 100), ("available", "Installed", 80), ("deps", "Install Instructions", 300)):
            self.prov_tree.heading(col, text=lbl)
            self.prov_tree.column(col, width=w)
        self.prov_tree.pack(fill="both", expand=True)
        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Toggle Enable", command=self._toggle_provider).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Preview Install", command=self._preview_provider_install).pack(side="left")
        return f

    def _toggle_provider(self) -> None:
        sel = self.prov_tree.selection()
        if not sel:
            return
        p = self.app.capabilities.get(sel[0])
        if p:
            self.app.capabilities.set_enabled(p.provider_id, not p.enabled)
            self._refresh_view("providers")

    def _preview_provider_install(self) -> None:
        sel = self.prov_tree.selection()
        if not sel:
            return
        prev = self.app.capabilities.preview_install(sel[0])
        messagebox.showinfo(
            "Install Preview (No Action Taken)",
            f"Provider: {prev['display_name']}\nPackages: {prev['packages']}\nCommand:\n{prev['command']}",
        )

    # --- 8. Execution Monitor & Approvals ---
    def _build_execution_monitor(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Execution Monitor & Pending Approvals", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        self.apr_tree = ttk.Treeview(f, columns=("id", "action", "target", "risk", "reason"), show="headings", height=8)
        for col, lbl, w in (("id", "Approval ID", 130), ("action", "Proposed Action", 150), ("target", "Target", 220), ("risk", "Risk", 80), ("reason", "Reason", 240)):
            self.apr_tree.heading(col, text=lbl)
            self.apr_tree.column(col, width=w)
        self.apr_tree.pack(fill="both", expand=True)
        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="✓ Approve Once", style="Success.TButton", command=lambda: self._decide_approval(True, "once")).pack(side="left", padx=4)
        ttk.Button(btns, text="✓ Approve Workflow", style="Accent.TButton", command=lambda: self._decide_approval(True, "workflow")).pack(side="left", padx=4)
        ttk.Button(btns, text="✗ Reject", style="Danger.TButton", command=lambda: self._decide_approval(False, "reject")).pack(side="left", padx=4)
        return f

    def _decide_approval(self, approved: bool, scope: str) -> None:
        sel = self.apr_tree.selection()
        if not sel:
            return
        self.app.approvals.submit_decision(
            ApprovalDecision(approval_id=sel[0], approved=approved, scope=scope)
        )
        self._refresh_view("execution")

    # --- 9. Event Timeline ---
    def _build_event_timeline(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Append-Only Event Timeline & Audit Trail", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self._refresh_view("timeline")).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="✓ Verify Hash Chain Integrity", style="Accent.TButton", command=self._verify_chain).pack(side="left")
        self.tl_tree = ttk.Treeview(f, columns=("time", "exec", "type", "tool", "summary"), show="headings", height=16)
        for col, lbl, w in (("time", "Timestamp", 150), ("exec", "Execution ID", 130), ("type", "Event Type", 150), ("tool", "Tool", 130), ("summary", "Summary", 300)):
            self.tl_tree.heading(col, text=lbl)
            self.tl_tree.column(col, width=w)
        self.tl_tree.pack(fill="both", expand=True)
        return f

    def _verify_chain(self) -> None:
        sel = self.tl_tree.selection()
        if not sel:
            messagebox.showinfo("Select Event", "Select an event row to verify its execution's hash chain.")
            return
        exec_id = self.tl_tree.item(sel[0])["values"][1]
        ok, msg = self.app.journal.verify_integrity(str(exec_id))
        messagebox.showinfo("Audit Integrity", f"Valid: {ok}\n{msg}")

    # --- 10. Reports ---
    def _build_reports_view(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Evidence Reports", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        for fmt in ("HTML", "JSON", "CSV"):
            ttk.Button(bar, text=f"Generate {fmt}", command=lambda x=fmt.lower(): self._gen_report(x)).pack(side="left", padx=4)
        self.rpt_exec_tree = ttk.Treeview(f, columns=("id", "status", "started"), show="headings", height=14)
        for col, lbl, w in (("id", "Execution ID", 160), ("status", "Status", 120), ("started", "Started", 180)):
            self.rpt_exec_tree.heading(col, text=lbl)
            self.rpt_exec_tree.column(col, width=w)
        self.rpt_exec_tree.pack(fill="both", expand=True)
        return f

    def _gen_report(self, fmt: str) -> None:
        sel = self.rpt_exec_tree.selection()
        if not sel:
            messagebox.showinfo("Select Execution", "Select a persisted execution first.")
            return
        path = self.app.reports.generate(sel[0], fmt=fmt)
        messagebox.showinfo("Report Generated", f"Saved to:\n{path}")

    # --- 11. Settings ---
    def _build_settings_view(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Platform Settings & Offline Mode", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        self.offline_var = tk.BooleanVar(value=self.app.config.offline_mode)
        ttk.Checkbutton(
            f,
            text="Strict Offline Mode (block all non-localhost network & remote model calls)",
            variable=self.offline_var,
            command=self._apply_offline,
        ).pack(anchor="w", pady=6)
        return f

    def _apply_offline(self) -> None:
        val = bool(self.offline_var.get())
        self.app.set_offline_mode(val)
        self.mode_badge.set("OFFLINE MODE" if val else "LOCAL-FIRST")

    def _refresh_view(self, key: str) -> None:
        if key == "dashboard":
            rows = self.app.db.conn().execute("SELECT id, status, duration_ms, started_at FROM executions ORDER BY started_at DESC LIMIT 25").fetchall()
            provs = self.app.capabilities.list_all()
            avail = sum(1 for p in provs if p.available)
            pending = len(self.app.approvals.list_pending())
            self.dash_summary.set(
                f"Executions: {len(rows)} | Pending Approvals: {pending} | Installed Providers: {avail}/{len(provs)} | Offline Mode: {self.app.config.offline_mode}"
            )
            for i in self.dash_tree.get_children():
                self.dash_tree.delete(i)
            for r in rows:
                self.dash_tree.insert("", "end", values=(r["id"], r["status"], r["duration_ms"], r["started_at"][:19]))
        elif key == "providers":
            for i in self.prov_tree.get_children():
                self.prov_tree.delete(i)
            for p in self.app.capabilities.list_all():
                self.prov_tree.insert("", "end", iid=p.provider_id, values=(p.provider_id, p.capability.value, p.health_status, "Yes" if p.available else "No", p.install_instructions))
        elif key == "execution":
            for i in self.apr_tree.get_children():
                self.apr_tree.delete(i)
            for req in self.app.approvals.list_pending():
                self.apr_tree.insert("", "end", iid=req.approval_id, values=(req.approval_id, req.proposed_action, req.target, req.risk_level.value, req.reason))
        elif key == "timeline":
            for i in self.tl_tree.get_children():
                self.tl_tree.delete(i)
            for ev in reversed(self.app.journal.list_events(limit=150)):
                self.tl_tree.insert("", "end", values=(ev.timestamp[:19], ev.execution_id, ev.event_type, ev.tool or "-", ev.output_summary or ev.error_info))
        elif key == "reports":
            for i in self.rpt_exec_tree.get_children():
                self.rpt_exec_tree.delete(i)
            rows = self.app.db.conn().execute("SELECT id, status, started_at FROM executions ORDER BY started_at DESC LIMIT 30").fetchall()
            for r in rows:
                self.rpt_exec_tree.insert("", "end", iid=r["id"], values=(r["id"], r["status"], r["started_at"][:19]))

    def _toggle_theme(self) -> None:
        nxt = "light" if self.theme.palette["name"] == "dark" else "dark"
        self.app.config.set("theme", nxt)
        self.app.db.set_setting("theme", nxt)
        self.theme.apply(nxt)

    def on_close(self) -> None:
        self._polling = False
        try:
            self.app.shutdown()
        finally:
            try:
                self.root.destroy()
            except tk.TclError:
                pass

    def run(self) -> None:
        self.root.mainloop()
