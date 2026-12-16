"""Premium 6-destination Tkinter / ttk Desktop Studio + Global Command Palette for AutoSpydy."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

from autospydy.app.application import AutoSpydyApplication
from autospydy.core.contracts import ApprovalDecision, AutonomyMode
from autospydy.core.security import PermissionProfile
from autospydy.gui.design_system import (
    CommandPaletteDialog,
    GuidedScriptRunDialog,
    MetricCard,
)
from autospydy.gui.theme import ThemeManager
from autospydy.orchestration import WorkflowDefinition
from autospydy.scripts_library import ScriptCategory, ScriptCompatibilityStatus


class MainWindow:
    """Cohesive 6-destination desktop automation workspace with secondary Settings & Command Palette."""

    NAV_ITEMS = [
        ("home", "⌂  Home"),
        ("scripts", "▤  Script Library"),
        ("workflows", "⚡  Workflow Studio"),
        ("ai", "✦  AI Studio"),
        ("integrations", "⇄  API & Browser Studio"),
        ("activity", "▶  Activity & Reports"),
        ("settings", "⚙  Settings & Providers"),
    ]

    # Backwards-compatible route aliases for programmatic/test navigation
    ROUTE_ALIASES = {
        "dashboard": "home",
        "agents": "ai",
        "api": "integrations",
        "browser": "integrations",
        "scraping": "scripts",
        "providers": "settings",
        "execution": "activity",
        "timeline": "activity",
        "reports": "activity",
    }

    def __init__(self, app: AutoSpydyApplication, root: tk.Tk | None = None) -> None:
        self.app = app
        self.root = root or tk.Tk()
        self.root.title(
            f"AutoSpydy v{app.config.get('version', '2.0.0')} — Automation & Script Studio"
        )
        self.root.geometry(str(app.config.get("window_geometry", "1460x920")))
        self.root.minsize(1120, 720)

        self.theme = ThemeManager(self.root, theme_name=str(app.config.get("theme", "dark")))
        self._nav_buttons: dict[str, ttk.Button] = {}
        self._views: dict[str, ttk.Frame] = {}
        self._active_key = "home"
        self._polling = True
        self._last_planned_workflow: WorkflowDefinition | None = None
        self._selected_script_id: str | None = None

        self._build_shell()
        self._bind_shortcuts()
        self.navigate("home")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._pump_events()

    def _build_shell(self) -> None:
        # Top header bar with brand, global search/command palette trigger, status & theme
        topbar = ttk.Frame(self.root, style="Surface.TFrame", padding=(14, 9))
        topbar.pack(side="top", fill="x")

        ttk.Label(topbar, text="AutoSpydy", style="Brand.TLabel").pack(side="left", padx=(0, 14))
        self.mode_badge = tk.StringVar(
            value="● OFFLINE MODE" if self.app.config.offline_mode else "● LOCAL-FIRST READY"
        )
        ttk.Label(topbar, textvariable=self.mode_badge, style="Surface.TLabel").pack(side="left")

        ttk.Button(topbar, text="◐ Theme", command=self._toggle_theme).pack(side="right", padx=(6, 0))
        ttk.Button(
            topbar,
            text="⌕ Search / Commands (Ctrl+K)",
            style="Accent.TButton",
            command=self.open_command_palette,
        ).pack(side="right", padx=(6, 0))

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)

        # Left navigation sidebar (6 primary destinations + secondary Settings at bottom)
        sidebar = ttk.Frame(body, style="Sidebar.TFrame", width=220, padding=(8, 12))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        ttk.Label(
            sidebar,
            text="WORKSPACE",
            background=self.theme.palette["sidebar"],
            foreground=self.theme.palette["muted"],
            font=("Helvetica", 9, "bold"),
        ).pack(anchor="w", padx=10, pady=(0, 6))

        for key, label in self.NAV_ITEMS[:-1]:
            btn = ttk.Button(
                sidebar, text=label, style="Nav.TButton", command=lambda k=key: self.navigate(k)
            )
            btn.pack(fill="x", pady=2)
            self._nav_buttons[key] = btn

        ttk.Separator(sidebar, orient="horizontal").pack(fill="x", pady=12)
        s_key, s_label = self.NAV_ITEMS[-1]
        s_btn = ttk.Button(
            sidebar, text=s_label, style="Nav.TButton", command=lambda: self.navigate(s_key)
        )
        s_btn.pack(fill="x", pady=2)
        self._nav_buttons[s_key] = s_btn

        self.workspace = ttk.Frame(body, padding=16)
        self.workspace.pack(side="left", fill="both", expand=True)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-k>", lambda _e: self.open_command_palette())
        self.root.bind("<Command-k>", lambda _e: self.open_command_palette())
        for idx, (key, _) in enumerate(self.NAV_ITEMS, start=1):
            self.root.bind(f"<Control-Key-{idx}>", lambda _e, k=key: self.navigate(k))

    def _pump_events(self) -> None:
        if not self._polling:
            return
        self.app.event_bus.drain_gui_queue(100)
        self.root.after(50, self._pump_events)

    def navigate(self, key: str) -> None:
        resolved = self.ROUTE_ALIASES.get(key, key)
        for k, btn in self._nav_buttons.items():
            btn.configure(style="NavActive.TButton" if k == resolved else "Nav.TButton")
        for view in self._views.values():
            view.pack_forget()
        if resolved not in self._views:
            self._views[resolved] = self._build_view(resolved)
        self._views[resolved].pack(fill="both", expand=True)
        self._active_key = resolved
        self._refresh_view(resolved)

    def open_command_palette(self) -> None:
        items: list[dict[str, Any]] = [
            {"kind": "Navigate", "title": lbl.strip(), "subtitle": f"Open {k}", "action": ("nav", k)}
            for k, lbl in self.NAV_ITEMS
        ]
        for s in self.app.script_registry.list_all():
            items.append(
                {
                    "kind": "Script",
                    "title": s.name,
                    "subtitle": f"{s.category.value} — {s.short_description[:55]}",
                    "action": ("script", s.script_id),
                }
            )
        for p in self.app.capabilities.list_all():
            items.append(
                {
                    "kind": "Provider",
                    "title": p.display_name,
                    "subtitle": f"{p.capability.value} ({p.health_status})",
                    "action": ("nav", "settings"),
                }
            )

        def _on_pick(item: dict[str, Any]) -> None:
            kind, target = item["action"]
            if kind == "nav":
                self.navigate(target)
            elif kind == "script":
                self.navigate("scripts")
                self._selected_script_id = target
                self._open_guided_run(target)

        CommandPaletteDialog(self.root, items, _on_pick)

    def _build_view(self, key: str) -> ttk.Frame:
        return {
            "home": self._build_home,
            "scripts": self._build_script_library,
            "workflows": self._build_workflow_studio,
            "ai": self._build_ai_studio,
            "integrations": self._build_integrations_studio,
            "activity": self._build_activity_reports,
            "settings": self._build_settings_providers,
        }[key]()

    # =========================================================================
    # 1. HOME — Automation Workspace
    # =========================================================================
    def _build_home(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)

        hero = ttk.Frame(f, style="Surface.TFrame", padding=16)
        hero.pack(fill="x", pady=(0, 12))
        ttk.Label(hero, text="Welcome to AutoSpydy", style="Surface.TLabel", font=("Helvetica", 18, "bold")).pack(anchor="w")
        ttk.Label(
            hero,
            text="Run ready-made scripts, compose deterministic workflows, or describe tasks in plain English — with full observability and zero mandatory AI setup.",
            style="Surface.TLabel",
            wraplength=900,
        ).pack(anchor="w", pady=(4, 12))

        qa = ttk.Frame(hero, style="Surface.TFrame")
        qa.pack(fill="x")
        ttk.Button(qa, text="▶ Run a Standard Script", style="Success.TButton", command=lambda: self.navigate("scripts")).pack(side="left", padx=(0, 8))
        ttk.Button(qa, text="⇄ Create an API Test", style="Accent.TButton", command=lambda: self.navigate("integrations")).pack(side="left", padx=(0, 8))
        ttk.Button(qa, text="✦ Describe a Task to AI", command=lambda: self.navigate("ai")).pack(side="left", padx=(0, 8))
        ttk.Button(qa, text="⚡ Open Workflow Studio", command=lambda: self.navigate("workflows")).pack(side="left", padx=(0, 8))

        # KPI Cards
        cards = ttk.Frame(f)
        cards.pack(fill="x", pady=(0, 12))
        p = self.theme.palette
        self.kpi_scripts = MetricCard(cards, "Standard Scripts Ready", "0", accent=p["accent"])
        self.kpi_runs = MetricCard(cards, "Recent Executions", "0", accent=p["pass"])
        self.kpi_approvals = MetricCard(cards, "Pending Approvals", "0", accent=p["warn"])
        self.kpi_providers = MetricCard(cards, "Healthy Providers", "0", accent=p["accent"])
        for idx, card in enumerate((self.kpi_scripts, self.kpi_runs, self.kpi_approvals, self.kpi_providers)):
            card.grid(row=0, column=idx, sticky="nsew", padx=5)
            cards.columnconfigure(idx, weight=1)

        # Lower split: Favourites & Recent Runs
        lower = ttk.Panedwindow(f, orient="horizontal")
        lower.pack(fill="both", expand=True)

        fav_box = ttk.LabelFrame(lower, text="Pinned & Suggested First Automations", padding=8)
        self.home_fav_tree = ttk.Treeview(fav_box, columns=("name", "cat"), show="headings", height=10)
        self.home_fav_tree.heading("name", text="Script")
        self.home_fav_tree.heading("cat", text="Category")
        self.home_fav_tree.column("name", width=220)
        self.home_fav_tree.column("cat", width=150)
        self.home_fav_tree.pack(fill="both", expand=True)
        ttk.Button(fav_box, text="▶ Run Selected", style="Success.TButton", command=self._run_home_selected).pack(anchor="e", pady=(6, 0))
        lower.add(fav_box, weight=2)

        rec_box = ttk.LabelFrame(lower, text="Recent Activity & Failures Requiring Attention", padding=8)
        self.home_rec_tree = ttk.Treeview(rec_box, columns=("script", "status", "duration", "note"), show="headings", height=10)
        for col, lbl, w in (("script", "Automation", 180), ("status", "Status", 100), ("duration", "Time", 70), ("note", "Summary / Next Step", 240)):
            self.home_rec_tree.heading(col, text=lbl)
            self.home_rec_tree.column(col, width=w)
        self.home_rec_tree.pack(fill="both", expand=True)
        lower.add(rec_box, weight=3)
        return f

    def _run_home_selected(self) -> None:
        sel = self.home_fav_tree.selection()
        if sel:
            self._open_guided_run(sel[0])

    # =========================================================================
    # 2. SCRIPT LIBRARY — Ready-to-Run Catalogue
    # =========================================================================
    def _build_script_library(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        hdr = ttk.Frame(f)
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Standard Executable Script Library", style="Title.TLabel").pack(side="left")

        # Search & category filters
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Search:").pack(side="left")
        self.script_search_var = tk.StringVar()
        self.script_search_var.trace_add("write", lambda *_: self._refresh_script_list())
        ttk.Entry(bar, textvariable=self.script_search_var, width=28).pack(side="left", padx=(4, 12))

        ttk.Label(bar, text="Category:").pack(side="left")
        self.script_cat_var = tk.StringVar(value="All")
        cat_vals = ["All", "Favourites"] + [c.value for c in ScriptCategory]
        cat_cb = ttk.Combobox(bar, textvariable=self.script_cat_var, values=cat_vals, state="readonly", width=28)
        cat_cb.pack(side="left", padx=4)
        cat_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_script_list())

        paned = ttk.Panedwindow(f, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left: Catalogue list
        left = ttk.LabelFrame(paned, text="Available Scripts", padding=8)
        self.script_tree = ttk.Treeview(
            left, columns=("name", "category", "difficulty", "status"), show="headings", height=16
        )
        for col, lbl, w in (("name", "Script Name", 220), ("category", "Category", 160), ("difficulty", "Level", 85), ("status", "Compatibility", 115)):
            self.script_tree.heading(col, text=lbl)
            self.script_tree.column(col, width=w)
        self.script_tree.pack(fill="both", expand=True)
        self.script_tree.bind("<<TreeviewSelect>>", self._on_select_script)
        self.script_tree.bind("<Double-Button-1>", lambda _e: self._run_selected_script())
        paned.add(left, weight=3)

        # Right: Detailed Preview, Docs & Actions
        right = ttk.LabelFrame(paned, text="Script Preview & Documentation", padding=10)
        self.script_doc_text = tk.Text(right, height=16, wrap="word", font=("Helvetica", 11))
        self.script_doc_text.pack(fill="both", expand=True, pady=(0, 8))

        act = ttk.Frame(right, style="Surface.TFrame")
        act.pack(fill="x")
        ttk.Button(act, text="▶ Run", style="Success.TButton", command=self._run_selected_script).pack(side="left", padx=(0, 5))
        ttk.Button(act, text="★ Favourite", command=self._toggle_favourite_script).pack(side="left", padx=(0, 5))
        ttk.Button(act, text="Duplicate", command=self._duplicate_selected_script).pack(side="left", padx=(0, 5))
        ttk.Button(act, text="⚡ Open in Workflow Studio", style="Accent.TButton", command=self._open_script_in_studio).pack(side="right")
        paned.add(right, weight=2)
        return f

    def _refresh_script_list(self) -> None:
        if not hasattr(self, "script_tree"):
            return
        for i in self.script_tree.get_children():
            self.script_tree.delete(i)
        cat_str = self.script_cat_var.get()
        only_fav = cat_str == "Favourites"
        cat_enum = None
        if cat_str not in ("All", "Favourites"):
            cat_enum = next((c for c in ScriptCategory if c.value == cat_str), None)
        favs = self.app.script_registry.list_favourites()
        for s in self.app.script_registry.list_all(
            category=cat_enum, query=self.script_search_var.get(), only_favourites=only_fav
        ):
            st, _ = self.app.script_registry.compatibility_status(s.script_id)
            badge = "✓ Ready" if st == ScriptCompatibilityStatus.READY else f"⚠ {st.value}"
            star = "★ " if s.script_id in favs else ""
            self.script_tree.insert(
                "",
                "end",
                iid=s.script_id,
                values=(f"{star}{s.name}", s.category.value, s.difficulty, badge),
            )

    def _on_select_script(self, _e: Any = None) -> None:
        sel = self.script_tree.selection()
        if not sel:
            return
        self._selected_script_id = sel[0]
        s = self.app.script_registry.get(sel[0])
        if not s:
            return
        st, msg = self.app.script_registry.compatibility_status(s.script_id)
        doc = (
            f"{s.name}  (v{s.version})\n"
            f"ID: {s.script_id}  |  Category: {s.category.value}  |  Difficulty: {s.difficulty}\n"
            f"Status: {st.value} ({msg})\n"
            f"Risk: {s.risk_level.value.upper()}  |  Side Effect: {s.side_effect.value}\n\n"
            f"Description:\n{s.short_description}\n\n"
            f"Use Case:\n{s.use_case}\n\n"
            f"Required Providers: {', '.join(s.required_providers) or 'Built-in'}\n"
            f"Required Permissions: {', '.join(s.required_permissions) or 'None'}\n"
            f"Expected Outputs: {', '.join(s.expected_outputs)}\n\n"
            f"Documentation:\n{s.documentation}\n\n"
            f"Example Config:\n{json.dumps(s.example_config, indent=2)}"
        )
        self.script_doc_text.delete("1.0", "end")
        self.script_doc_text.insert("1.0", doc)

    def _open_guided_run(self, script_id: str) -> None:
        manifest = self.app.script_registry.get(script_id)
        if not manifest:
            return
        saved = self.app.script_registry.list_saved_configs(script_id)

        def _do_run(inputs: dict[str, Any]) -> None:
            profile = PermissionProfile(offline_mode=self.app.config.offline_mode)

            async def _go() -> None:
                res = await self.app.script_runner.run(script_id, inputs=inputs, profile=profile)
                self.root.after(0, lambda: self._on_script_finished(res))

            self.app.runtime.submit(_go())
            self.navigate("activity")

        GuidedScriptRunDialog(
            self.root,
            manifest=manifest,
            saved_configs=saved,
            on_validate=lambda inp: self.app.script_runner.validator.validate(script_id, inp),
            on_save_config=lambda name, inp: self.app.script_registry.save_config(script_id, name, inp),
            on_run=_do_run,
        )

    def _on_script_finished(self, res: Any) -> None:
        self._refresh_view("activity")
        if not res.success and res.recommended_action:
            messagebox.showwarning(
                f"Execution {res.status}",
                f"Script '{res.script_id}' did not complete:\n\n{res.error}\n\nRecommended Next Step:\n{res.recommended_action}",
            )

    def _run_selected_script(self) -> None:
        if self._selected_script_id:
            self._open_guided_run(self._selected_script_id)

    def _toggle_favourite_script(self) -> None:
        if not self._selected_script_id:
            return
        favs = self.app.script_registry.list_favourites()
        self.app.script_registry.set_favourite(
            self._selected_script_id, self._selected_script_id not in favs
        )
        self._refresh_script_list()

    def _duplicate_selected_script(self) -> None:
        if not self._selected_script_id:
            return
        copy = self.app.script_registry.duplicate_script(self._selected_script_id)
        self._refresh_script_list()
        messagebox.showinfo("Duplicated", f"Created user-owned copy:\n{copy.name} ({copy.script_id})")

    def _open_script_in_studio(self) -> None:
        if not self._selected_script_id:
            return
        wf = self.app.script_registry.to_workflow_definition(self._selected_script_id)
        self.navigate("workflows")
        self.wf_editor.delete("1.0", "end")
        self.wf_editor.insert("1.0", wf.model_dump_json(indent=2))

    # =========================================================================
    # 3. WORKFLOW STUDIO
    # =========================================================================
    def _build_workflow_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Workflow Studio — Visual & Declarative DAG Designer", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="✓ Validate DAG", style="Accent.TButton", command=self._validate_wf_json).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="▶ Run Workflow", style="Success.TButton", command=self._run_wf_json).pack(side="left")
        self.wf_editor = tk.Text(f, height=22, font=("Menlo", 10))
        self.wf_editor.insert(
            "1.0",
            self.app.script_registry.to_workflow_definition("api.get_request").model_dump_json(indent=2),
        )
        self.wf_editor.pack(fill="both", expand=True)
        return f

    def _validate_wf_json(self) -> None:
        try:
            wf = WorkflowDefinition(**json.loads(self.wf_editor.get("1.0", "end")))
            rep = self.app.workflow_engine.validator.validate(wf)
            messagebox.showinfo(
                "DAG Validation",
                f"Valid: {rep.valid}\nRisk: {rep.estimated_risk.value}\nExecution Order: {rep.topological_order}\nIssues: {[i.message for i in rep.issues]}",
            )
        except Exception as exc:
            messagebox.showerror("Invalid Workflow JSON", str(exc))

    def _run_wf_json(self) -> None:
        try:
            wf = WorkflowDefinition(**json.loads(self.wf_editor.get("1.0", "end")))
            self.app.workflow_engine.save_workflow(wf)
            profile = PermissionProfile(offline_mode=self.app.config.offline_mode)
            self.app.runtime.submit(self.app.workflow_engine.execute(wf, profile=profile))
            self.navigate("activity")
        except Exception as exc:
            messagebox.showerror("Execution Error", str(exc))

    # =========================================================================
    # 4. AI STUDIO
    # =========================================================================
    def _build_ai_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="AI Studio — Describe a Task in Natural Language", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Autonomy:").pack(side="left")
        self.autonomy_var = tk.StringVar(value=AutonomyMode.APPROVE_WORKFLOW.value)
        ttk.Combobox(bar, textvariable=self.autonomy_var, values=[m.value for m in AutonomyMode], state="readonly", width=20).pack(side="left", padx=6)
        ttk.Label(bar, text="Model Provider:").pack(side="left", padx=(8, 0))
        self.model_var = tk.StringVar(value="rule_planner")
        ttk.Combobox(bar, textvariable=self.model_var, values=[m["provider_id"] for m in self.app.model_router.list_catalog()], state="readonly", width=18).pack(side="left", padx=6)
        ttk.Button(bar, text="✦ Discover Scripts & Plan", style="Accent.TButton", command=self._plan_nl).pack(side="left", padx=6)
        ttk.Button(bar, text="▶ Execute Plan", style="Success.TButton", command=self._execute_planned).pack(side="left")

        self.nl_input = tk.Text(f, height=3, font=("Helvetica", 11))
        self.nl_input.insert("1.0", "Check whether my website http://127.0.0.1:8765/qa-portal is healthy and generate a report.")
        self.nl_input.pack(fill="x", pady=(4, 8))

        self.plan_output = tk.Text(f, height=18, font=("Menlo", 10))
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
            txt = f"# Valid={rep.valid} | Risk={rep.estimated_risk.value}\n{wf.model_dump_json(indent=2)}"
            self.root.after(0, lambda: (self.plan_output.delete("1.0", "end"), self.plan_output.insert("1.0", txt)))

        self.app.runtime.submit(_go())

    def _execute_planned(self) -> None:
        if not self._last_planned_workflow:
            messagebox.showinfo("No Plan", "Generate a workflow plan first.")
            return
        profile = PermissionProfile(
            autonomy_mode=AutonomyMode(self.autonomy_var.get()),
            offline_mode=self.app.config.offline_mode,
        )
        self.app.runtime.submit(self.app.workflow_engine.execute(self._last_planned_workflow, profile=profile))
        self.navigate("activity")

    # =========================================================================
    # 5. API & BROWSER STUDIO
    # =========================================================================
    def _build_integrations_studio(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="API & Browser Integration Studio", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True)

        # Tab 1: API Studio
        api_tab = ttk.Frame(nb, padding=10)
        bar = ttk.Frame(api_tab)
        bar.pack(fill="x", pady=(0, 8))
        self.api_method = tk.StringVar(value="GET")
        self.api_url = tk.StringVar(value="http://127.0.0.1:8765/api/health")
        ttk.Combobox(bar, textvariable=self.api_method, values=["GET", "POST", "PUT", "PATCH", "DELETE"], state="readonly", width=8).pack(side="left")
        ttk.Entry(bar, textvariable=self.api_url, width=50).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(bar, text="▶ Send", style="Success.TButton", command=self._send_api).pack(side="left", padx=4)
        ttk.Button(bar, text="Import OpenAPI", style="Accent.TButton", command=self._import_openapi).pack(side="left")
        self.api_output = tk.Text(api_tab, height=18, font=("Menlo", 10))
        self.api_output.pack(fill="both", expand=True)
        nb.add(api_tab, text="REST API & OpenAPI")

        # Tab 2: Browser Studio
        br_tab = ttk.Frame(nb, padding=10)
        bbar = ttk.Frame(br_tab)
        bbar.pack(fill="x", pady=(0, 8))
        self.br_url = tk.StringVar(value="http://127.0.0.1:8765/qa-portal")
        self.br_sel = tk.StringVar(value=".test-case.failed .test-id")
        ttk.Entry(bbar, textvariable=self.br_url, width=42).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Entry(bbar, textvariable=self.br_sel, width=22).pack(side="left", padx=(0, 6))
        ttk.Button(bbar, text="▶ Inspect & Extract", style="Accent.TButton", command=self._run_browser_extract).pack(side="left")
        self.br_out = tk.Text(br_tab, height=18, font=("Menlo", 10))
        self.br_out.pack(fill="both", expand=True)
        nb.add(br_tab, text="Browser Inspector & Extractor")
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

    # =========================================================================
    # 6. ACTIVITY & REPORTS (Simple View, Technical View, Approvals)
    # =========================================================================
    def _build_activity_reports(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        hdr = ttk.Frame(f)
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Activity, Monitoring & Evidence Reports", style="Title.TLabel").pack(side="left")
        ttk.Button(hdr, text="Refresh", command=lambda: self._refresh_view("activity")).pack(side="right")

        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True)

        # Tab 1: Simple View + Report Export
        simple_tab = ttk.Frame(nb, padding=10)
        self.simple_tree = ttk.Treeview(
            simple_tab, columns=("exec", "status", "duration", "summary"), show="headings", height=13
        )
        for col, lbl, w in (("exec", "Execution ID", 145), ("status", "Outcome", 110), ("duration", "Duration", 85), ("summary", "Plain-English Summary / Next Step", 380)):
            self.simple_tree.heading(col, text=lbl)
            self.simple_tree.column(col, width=w)
        self.simple_tree.pack(fill="both", expand=True)
        rbar = ttk.Frame(simple_tab)
        rbar.pack(fill="x", pady=(8, 0))
        for fmt in ("HTML", "JSON", "CSV"):
            ttk.Button(rbar, text=f"Export {fmt} Report", command=lambda x=fmt.lower(): self._gen_report(x)).pack(side="left", padx=4)
        nb.add(simple_tab, text="Simple View & Reports")

        # Tab 2: Technical View (EventJournal + Hash Chain Verify)
        tech_tab = ttk.Frame(nb, padding=10)
        ttk.Button(tech_tab, text="✓ Verify Audit Hash Chain Integrity", style="Accent.TButton", command=self._verify_chain).pack(anchor="w", pady=(0, 6))
        self.tl_tree = ttk.Treeview(tech_tab, columns=("time", "exec", "type", "tool", "summary"), show="headings", height=14)
        for col, lbl, w in (("time", "Timestamp", 145), ("exec", "Execution ID", 130), ("type", "Event", 145), ("tool", "Tool", 125), ("summary", "Details", 300)):
            self.tl_tree.heading(col, text=lbl)
            self.tl_tree.column(col, width=w)
        self.tl_tree.pack(fill="both", expand=True)
        nb.add(tech_tab, text="Technical View (Event Timeline)")

        # Tab 3: Pending Approvals
        apr_tab = ttk.Frame(nb, padding=10)
        self.apr_tree = ttk.Treeview(apr_tab, columns=("id", "action", "target", "risk", "reason"), show="headings", height=12)
        for col, lbl, w in (("id", "Approval ID", 130), ("action", "Proposed Action", 150), ("target", "Target", 220), ("risk", "Risk", 80), ("reason", "Reason", 240)):
            self.apr_tree.heading(col, text=lbl)
            self.apr_tree.column(col, width=w)
        self.apr_tree.pack(fill="both", expand=True)
        ab = ttk.Frame(apr_tab)
        ab.pack(fill="x", pady=(8, 0))
        ttk.Button(ab, text="✓ Approve Once", style="Success.TButton", command=lambda: self._decide_approval(True, "once")).pack(side="left", padx=4)
        ttk.Button(ab, text="✓ Approve Workflow", style="Accent.TButton", command=lambda: self._decide_approval(True, "workflow")).pack(side="left", padx=4)
        ttk.Button(ab, text="✗ Reject", style="Danger.TButton", command=lambda: self._decide_approval(False, "reject")).pack(side="left", padx=4)
        nb.add(apr_tab, text="Pending Approvals")

        # Tab 4: Communication History
        comm_tab = ttk.Frame(nb, padding=10)
        self.comm_tree = ttk.Treeview(
            comm_tab,
            columns=("time", "channel", "recipient", "subject", "submission", "delivery", "error"),
            show="headings",
            height=13,
        )
        for col, lbl, w in (
            ("time", "Time", 130),
            ("channel", "Channel", 80),
            ("recipient", "Recipient", 150),
            ("subject", "Subject / Template", 160),
            ("submission", "Submission", 95),
            ("delivery", "Delivery", 115),
            ("error", "Error", 180),
        ):
            self.comm_tree.heading(col, text=lbl)
            self.comm_tree.column(col, width=w)
        self.comm_tree.pack(fill="both", expand=True)
        nb.add(comm_tab, text="Communication History")
        return f

    def _gen_report(self, fmt: str) -> None:
        sel = self.simple_tree.selection()
        if not sel:
            messagebox.showinfo("Select Execution", "Select an execution row first.")
            return
        path = self.app.reports.generate(sel[0], fmt=fmt)
        messagebox.showinfo("Report Generated", f"Saved {fmt.upper()} report:\n{path}")

    def _verify_chain(self) -> None:
        sel = self.tl_tree.selection()
        if not sel:
            messagebox.showinfo("Select Event", "Select an event row to verify its execution's hash chain.")
            return
        exec_id = self.tl_tree.item(sel[0])["values"][1]
        ok, msg = self.app.journal.verify_integrity(str(exec_id))
        messagebox.showinfo("Audit Integrity", f"Valid: {ok}\n{msg}")

    def _decide_approval(self, approved: bool, scope: str) -> None:
        sel = self.apr_tree.selection()
        if not sel:
            return
        self.app.approvals.submit_decision(
            ApprovalDecision(approval_id=sel[0], approved=approved, scope=scope)
        )
        self._refresh_view("activity")

    # =========================================================================
    # 7. SETTINGS, PROVIDERS, CONNECTIONS & SCHEDULES (Secondary Navigation)
    # =========================================================================
    def _build_settings_providers(self) -> ttk.Frame:
        f = ttk.Frame(self.workspace)
        ttk.Label(f, text="Settings, Connections, Schedules & Providers", style="Title.TLabel").pack(anchor="w", pady=(0, 8))

        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True)

        # Tab 1: Providers & Offline Mode
        prov_tab = ttk.Frame(nb, padding=10)
        self.offline_var = tk.BooleanVar(value=self.app.config.offline_mode)
        ttk.Checkbutton(
            prov_tab,
            text="Strict Offline Mode (block all external network & remote model calls)",
            variable=self.offline_var,
            command=self._apply_offline,
        ).pack(anchor="w", pady=(0, 10))

        self.prov_tree = ttk.Treeview(
            prov_tab, columns=("id", "cap", "status", "available", "deps"), show="headings", height=13
        )
        for col, lbl, w in (("id", "Provider ID", 150), ("cap", "Capability", 115), ("status", "Health", 100), ("available", "Installed", 80), ("deps", "Install Instructions", 300)):
            self.prov_tree.heading(col, text=lbl)
            self.prov_tree.column(col, width=w)
        self.prov_tree.pack(fill="both", expand=True)

        btns = ttk.Frame(prov_tab)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Toggle Enable", command=self._toggle_provider).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Preview Install Command", command=self._preview_provider_install).pack(side="left")
        nb.add(prov_tab, text="Providers & Offline Mode")

        # Tab 2: Connections (SMTP Email, Official WhatsApp Cloud API, Webhooks)
        conn_tab = ttk.Frame(nb, padding=10)
        self.conn_tree = ttk.Treeview(
            conn_tab, columns=("id", "type", "name", "status", "checked"), show="headings", height=12
        )
        for col, lbl, w in (("id", "ID", 120), ("type", "Provider", 115), ("name", "Name", 190), ("status", "Status", 90), ("checked", "Last Health Check", 160)):
            self.conn_tree.heading(col, text=lbl)
            self.conn_tree.column(col, width=w)
        self.conn_tree.pack(fill="both", expand=True)
        cb = ttk.Frame(conn_tab)
        cb.pack(fill="x", pady=(8, 0))
        ttk.Button(cb, text="✓ Test Selected Connection", style="Accent.TButton", command=self._test_selected_conn).pack(side="left")
        nb.add(conn_tab, text="Connections (Email / WhatsApp)")

        # Tab 3: Schedule Manager
        sch_tab = ttk.Frame(nb, padding=10)
        self.sch_tree = ttk.Treeview(
            sch_tab, columns=("name", "script", "type", "next", "last", "status"), show="headings", height=12
        )
        for col, lbl, w in (("name", "Schedule", 170), ("script", "Activity", 170), ("type", "Recurrence", 90), ("next", "Next Run", 145), ("last", "Last Run", 145), ("status", "Status", 95)):
            self.sch_tree.heading(col, text=lbl)
            self.sch_tree.column(col, width=w)
        self.sch_tree.pack(fill="both", expand=True)
        nb.add(sch_tab, text="Schedule Manager")
        return f

    def _test_selected_conn(self) -> None:
        sel = self.conn_tree.selection()
        if not sel:
            return
        ok, msg = self.app.connections.test_connection(sel[0])
        self._refresh_view("settings")
        messagebox.showinfo("Connection Health Check", f"Healthy: {ok}\n{msg}")

    def _apply_offline(self) -> None:
        val = bool(self.offline_var.get())
        self.app.set_offline_mode(val)
        self.mode_badge.set("● OFFLINE MODE" if val else "● LOCAL-FIRST READY")

    def _toggle_provider(self) -> None:
        sel = self.prov_tree.selection()
        if not sel:
            return
        p = self.app.capabilities.get(sel[0])
        if p:
            self.app.capabilities.set_enabled(p.provider_id, not p.enabled)
            self._refresh_view("settings")

    def _preview_provider_install(self) -> None:
        sel = self.prov_tree.selection()
        if not sel:
            return
        prev = self.app.capabilities.preview_install(sel[0])
        messagebox.showinfo(
            "Install Preview (No Action Taken)",
            f"Provider: {prev['display_name']}\nPackages: {prev['packages']}\nCommand:\n{prev['command']}",
        )

    # =========================================================================
    # Refreshers & Theme
    # =========================================================================
    def _refresh_view(self, key: str) -> None:
        if key == "home":
            scripts = self.app.script_registry.list_all()
            ready_cnt = sum(
                1 for s in scripts if self.app.script_registry.compatibility_status(s.script_id)[0] == ScriptCompatibilityStatus.READY
            )
            exec_rows = self.app.db.conn().execute("SELECT id, status, duration_ms, error_message FROM executions ORDER BY started_at DESC LIMIT 20").fetchall()
            pending = self.app.approvals.list_pending()
            provs = self.app.capabilities.list_all()
            healthy = sum(1 for p in provs if p.available and p.enabled)

            self.kpi_scripts.set_value(f"{ready_cnt}/{len(scripts)}")
            self.kpi_runs.set_value(str(len(exec_rows)))
            self.kpi_approvals.set_value(str(len(pending)))
            self.kpi_providers.set_value(f"{healthy}/{len(provs)}")

            for i in self.home_fav_tree.get_children():
                self.home_fav_tree.delete(i)
            favs = self.app.script_registry.list_favourites()
            featured = [s for s in scripts if s.script_id in favs] or scripts[:6]
            for s in featured:
                self.home_fav_tree.insert("", "end", iid=s.script_id, values=(s.name, s.category.value))

            for i in self.home_rec_tree.get_children():
                self.home_rec_tree.delete(i)
            for r in self.app.script_runner.list_history(limit=15):
                self.home_rec_tree.insert(
                    "",
                    "end",
                    values=(r.script_id, r.status, f"{r.duration_ms}ms", r.recommended_action or r.output_summary),
                )
        elif key == "scripts":
            self._refresh_script_list()
        elif key == "activity":
            for i in self.simple_tree.get_children():
                self.simple_tree.delete(i)
            for r in self.app.db.conn().execute("SELECT id, status, duration_ms, error_message FROM executions ORDER BY started_at DESC LIMIT 30").fetchall():
                note = r["error_message"] or "Completed successfully"
                self.simple_tree.insert("", "end", iid=r["id"], values=(r["id"], r["status"], f"{r['duration_ms']}ms", note[:100]))
            for i in self.tl_tree.get_children():
                self.tl_tree.delete(i)
            for ev in reversed(self.app.journal.list_events(limit=150)):
                self.tl_tree.insert("", "end", values=(ev.timestamp[:19], ev.execution_id, ev.event_type, ev.tool or "-", ev.output_summary or ev.error_info))
            for i in self.apr_tree.get_children():
                self.apr_tree.delete(i)
            for req in self.app.approvals.list_pending():
                self.apr_tree.insert("", "end", iid=req.approval_id, values=(req.approval_id, req.proposed_action, req.target, req.risk_level.value, req.reason))
            for i in self.comm_tree.get_children():
                self.comm_tree.delete(i)
            for m in self.app.notifications.list_history(limit=50):
                self.comm_tree.insert(
                    "",
                    "end",
                    values=(
                        str(m["created_at"])[:19],
                        m["channel"],
                        m["recipient"],
                        m["subject_or_template"],
                        m["submission_status"],
                        m["delivery_status"],
                        m["error_details"],
                    ),
                )
        elif key == "settings":
            for i in self.prov_tree.get_children():
                self.prov_tree.delete(i)
            for p in self.app.capabilities.list_all():
                self.prov_tree.insert("", "end", iid=p.provider_id, values=(p.provider_id, p.capability.value, p.health_status, "Yes" if p.available else "No", p.install_instructions))
            for i in self.conn_tree.get_children():
                self.conn_tree.delete(i)
            for c in self.app.connections.list_all():
                self.conn_tree.insert("", "end", iid=c.connection_id, values=(c.connection_id, c.provider_type, c.name, c.status, (c.last_health_check or "-")[:19]))
            for i in self.sch_tree.get_children():
                self.sch_tree.delete(i)
            for s in self.app.scheduler.list_all():
                self.sch_tree.insert("", "end", iid=s.schedule_id, values=(s.name, s.script_id, s.schedule_type, (s.next_run_at or "-")[:19], (s.last_run_at or "-")[:19], s.last_status))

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
