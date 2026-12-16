"""Central design system: reusable cards, badges, empty states, Guided Script Runner, and Command Palette."""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Any, Callable

from autospydy.scripts_library.models import ScriptManifest


class MetricCard(ttk.Frame):
    """Elevated KPI summary card with accent bar, label, and bold value."""

    def __init__(
        self,
        parent: tk.Widget,
        title: str,
        value: str = "0",
        accent: str = "#2F81F7",
    ) -> None:
        super().__init__(parent, style="Surface.TFrame", padding=(12, 10))
        tk.Frame(self, width=4, bg=accent).pack(side="left", fill="y", padx=(0, 10))
        col = ttk.Frame(self, style="Surface.TFrame")
        col.pack(side="left", fill="both", expand=True)
        ttk.Label(col, text=title, style="Surface.TLabel", font=("Helvetica", 10)).pack(anchor="w")
        self._val = tk.StringVar(value=value)
        ttk.Label(col, textvariable=self._val, style="Surface.TLabel", font=("Helvetica", 20, "bold")).pack(anchor="w")

    def set_value(self, value: str) -> None:
        self._val.set(value)


class EmptyState(ttk.Frame):
    """Helpful empty state with title, explanation, and optional primary CTA."""

    def __init__(
        self,
        parent: tk.Widget,
        title: str,
        message: str,
        cta_label: str = "",
        cta_command: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent, style="Surface.TFrame", padding=24)
        ttk.Label(self, text=title, style="Surface.TLabel", font=("Helvetica", 13, "bold")).pack(pady=(0, 6))
        ttk.Label(self, text=message, style="Surface.TLabel", wraplength=420, justify="center").pack(pady=(0, 12))
        if cta_label and cta_command:
            ttk.Button(self, text=cta_label, style="Accent.TButton", command=cta_command).pack()


class GuidedScriptRunDialog(tk.Toplevel):
    """Guided configuration, validation, permission review, and execution dialog for Standard Scripts."""

    def __init__(
        self,
        parent: tk.Widget,
        manifest: ScriptManifest,
        saved_configs: list[dict[str, Any]],
        on_validate: Callable[[dict[str, Any]], tuple[bool, list[str]]],
        on_save_config: Callable[[str, dict[str, Any]], None],
        on_run: Callable[[dict[str, Any]], None],
    ) -> None:
        super().__init__(parent)
        self.title(f"Run Script — {manifest.name}")
        self.geometry("620x540")
        self.transient(parent)
        self.manifest = manifest
        self.on_validate = on_validate
        self.on_save_config = on_save_config
        self.on_run = on_run
        self._vars: dict[str, tk.Variable] = {}

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text=manifest.name, style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            body,
            text=f"{manifest.category.value}  •  v{manifest.version}  •  Difficulty: {manifest.difficulty}  •  Risk: {manifest.risk_level.value.upper()}",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 8))
        ttk.Label(body, text=manifest.short_description, wraplength=570).pack(anchor="w", pady=(0, 10))

        # Saved config picker
        if saved_configs:
            cfg_bar = ttk.Frame(body)
            cfg_bar.pack(fill="x", pady=(0, 8))
            ttk.Label(cfg_bar, text="Load Saved Config:").pack(side="left", padx=(0, 6))
            self._saved_map = {c["config_name"]: c["inputs"] for c in saved_configs}
            self._cfg_var = tk.StringVar()
            combo = ttk.Combobox(cfg_bar, textvariable=self._cfg_var, values=list(self._saved_map.keys()), state="readonly", width=28)
            combo.pack(side="left")
            combo.bind("<<ComboboxSelected>>", self._apply_saved)

        # Dynamic input fields
        form = ttk.LabelFrame(body, text="Step 1: Configuration", padding=10)
        form.pack(fill="x", pady=(0, 10))
        for idx, field in enumerate(manifest.input_fields):
            req_mark = " *" if field.required else ""
            ttk.Label(form, text=f"{field.label}{req_mark}:", style="Surface.TLabel").grid(
                row=idx, column=0, sticky="w", pady=4, padx=(0, 8)
            )
            default_val = field.default
            if isinstance(default_val, (dict, list)):
                default_val = json.dumps(default_val)
            var = tk.StringVar(value=str(default_val))
            self._vars[field.name] = var
            ttk.Entry(form, textvariable=var, width=44).grid(row=idx, column=1, sticky="ew", pady=4)
        form.columnconfigure(1, weight=1)

        # Permissions & side-effects summary
        perm_box = ttk.LabelFrame(body, text="Step 2: Permissions & Expected Impact", padding=10)
        perm_box.pack(fill="x", pady=(0, 10))
        perms = ", ".join(manifest.required_permissions) or "None (read-only local)"
        ttk.Label(
            perm_box,
            text=f"Permissions: {perms}\nSide Effect: {manifest.side_effect.value}  |  Expected Outputs: {', '.join(manifest.expected_outputs)}",
            style="Surface.TLabel",
            wraplength=560,
        ).pack(anchor="w")

        self.status_var = tk.StringVar(value="Review configuration and click Run Now.")
        ttk.Label(body, textvariable=self.status_var, style="Muted.TLabel").pack(anchor="w", pady=(0, 8))

        btns = ttk.Frame(body)
        btns.pack(fill="x")
        ttk.Button(btns, text="✓ Validate", command=self._validate_only).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Save Config", command=self._save_cfg).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="▶ Run Now", style="Success.TButton", command=self._submit).pack(side="right")

    def _collect_inputs(self) -> dict[str, Any]:
        return {k: v.get() for k, v in self._vars.items()}

    def _apply_saved(self, _e: Any = None) -> None:
        data = self._saved_map.get(self._cfg_var.get(), {})
        for k, val in data.items():
            if k in self._vars:
                self._vars[k].set(json.dumps(val) if isinstance(val, (dict, list)) else str(val))

    def _validate_only(self) -> bool:
        ok, errs = self.on_validate(self._collect_inputs())
        if ok:
            self.status_var.set("✓ Configuration valid and ready to run.")
        else:
            self.status_var.set("✗ " + "; ".join(errs))
        return ok

    def _save_cfg(self) -> None:
        name = simpledialog.askstring("Save Configuration", "Configuration preset name:", parent=self)
        if name:
            self.on_save_config(name.strip(), self._collect_inputs())
            self.status_var.set(f"Saved configuration preset '{name.strip()}'.")

    def _submit(self) -> None:
        if not self._validate_only():
            return
        inputs = self._collect_inputs()
        self.destroy()
        self.on_run(inputs)


class CommandPaletteDialog(tk.Toplevel):
    """Global Search & Command Palette (Ctrl+K / Cmd+K) across scripts, views, and providers."""

    def __init__(
        self,
        parent: tk.Widget,
        items: list[dict[str, Any]],
        on_select: Callable[[dict[str, Any]], None],
    ) -> None:
        super().__init__(parent)
        self.title("AutoSpydy Command Palette")
        self.geometry("580x400")
        self.transient(parent)
        self._all_items = items
        self._filtered: list[dict[str, Any]] = list(items)
        self.on_select = on_select

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)

        self.query_var = tk.StringVar()
        entry = ttk.Entry(body, textvariable=self.query_var, font=("Helvetica", 12))
        entry.pack(fill="x", pady=(0, 8))
        entry.focus_set()
        self.query_var.trace_add("write", lambda *_: self._refresh())

        self.listbox = tk.Listbox(body, height=14, font=("Helvetica", 11))
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<Double-Button-1>", lambda _e: self._activate())
        entry.bind("<Return>", lambda _e: self._activate())
        self.bind("<Escape>", lambda _e: self.destroy())
        self._refresh()

    def _refresh(self) -> None:
        q = self.query_var.get().strip().lower()
        self._filtered = [
            it
            for it in self._all_items
            if not q or q in f"{it['kind']} {it['title']} {it.get('subtitle', '')}".lower()
        ]
        self.listbox.delete(0, "end")
        for it in self._filtered[:60]:
            self.listbox.insert("end", f"[{it['kind']}]  {it['title']}  —  {it.get('subtitle', '')}")
        if self._filtered:
            self.listbox.selection_set(0)

    def _activate(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        chosen = self._filtered[sel[0]]
        self.destroy()
        self.on_select(chosen)
