"""Dark and Light ttk theme engine for AutoSpydy desktop studio."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

DARK = {
    "name": "dark",
    "bg": "#0F141C",
    "surface": "#161D28",
    "surface_alt": "#1F2937",
    "sidebar": "#0B0F15",
    "border": "#2B3648",
    "fg": "#E6EDF3",
    "muted": "#8B949E",
    "accent": "#2F81F7",
    "pass": "#2EA043",
    "fail": "#F85149",
    "warn": "#D29922",
    "input_bg": "#0B0F15",
}

LIGHT = {
    "name": "light",
    "bg": "#F3F5F8",
    "surface": "#FFFFFF",
    "surface_alt": "#E5EBF3",
    "sidebar": "#E2E8F0",
    "border": "#CBD5E1",
    "fg": "#0F172A",
    "muted": "#475569",
    "accent": "#2563EB",
    "pass": "#15803D",
    "fail": "#DC2626",
    "warn": "#B45309",
    "input_bg": "#FFFFFF",
}


class ThemeManager:
    def __init__(self, root: tk.Tk, theme_name: str = "dark") -> None:
        self.root = root
        self.style = ttk.Style(root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
        self.palette = DARK if theme_name == "dark" else LIGHT
        self.apply(theme_name)

    def apply(self, theme_name: str) -> dict[str, str]:
        self.palette = DARK if theme_name == "dark" else LIGHT
        p = self.palette
        self.root.configure(bg=p["bg"])
        self.style.configure(".", background=p["bg"], foreground=p["fg"], font=("Helvetica", 11))
        self.style.configure("TFrame", background=p["bg"])
        self.style.configure("Surface.TFrame", background=p["surface"])
        self.style.configure("Sidebar.TFrame", background=p["sidebar"])
        self.style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        self.style.configure("Surface.TLabel", background=p["surface"], foreground=p["fg"])
        self.style.configure("Muted.TLabel", background=p["bg"], foreground=p["muted"], font=("Helvetica", 10))
        self.style.configure("Title.TLabel", background=p["bg"], foreground=p["fg"], font=("Helvetica", 15, "bold"))
        self.style.configure("Brand.TLabel", background=p["surface"], foreground=p["accent"], font=("Helvetica", 14, "bold"))
        self.style.configure("TButton", background=p["surface_alt"], foreground=p["fg"], padding=(10, 5))
        self.style.configure("Accent.TButton", background=p["accent"], foreground="#FFFFFF", font=("Helvetica", 11, "bold"), padding=(12, 5))
        self.style.configure("Success.TButton", background=p["pass"], foreground="#FFFFFF", font=("Helvetica", 11, "bold"), padding=(10, 5))
        self.style.configure("Danger.TButton", background=p["fail"], foreground="#FFFFFF", font=("Helvetica", 11, "bold"), padding=(10, 5))
        self.style.configure("Nav.TButton", background=p["sidebar"], foreground=p["fg"], anchor="w", borderwidth=0, padding=(12, 8))
        self.style.configure("NavActive.TButton", background=p["accent"], foreground="#FFFFFF", anchor="w", borderwidth=0, padding=(12, 8), font=("Helvetica", 11, "bold"))
        self.style.configure("TEntry", fieldbackground=p["input_bg"], foreground=p["fg"], padding=4)
        self.style.configure("TCombobox", fieldbackground=p["input_bg"], foreground=p["fg"], background=p["surface_alt"])
        self.style.configure("Treeview", background=p["surface"], fieldbackground=p["surface"], foreground=p["fg"], rowheight=25)
        self.style.configure("Treeview.Heading", background=p["surface_alt"], foreground=p["fg"], font=("Helvetica", 10, "bold"))
        self.style.configure("TLabelframe", background=p["surface"], foreground=p["fg"], bordercolor=p["border"])
        self.style.configure("TLabelframe.Label", background=p["surface"], foreground=p["fg"], font=("Helvetica", 11, "bold"))
        return p
