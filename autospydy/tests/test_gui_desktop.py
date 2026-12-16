"""Desktop Tkinter GUI acceptance tests for 6-destination workspace, theme, and Script Library."""

from __future__ import annotations

import tkinter as tk

import pytest

from autospydy.app.application import AutoSpydyApplication
from autospydy.gui.main_window import MainWindow


def test_desktop_gui_six_destinations_search_theme_and_offline(
    platform_app: AutoSpydyApplication,
) -> None:
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk display unavailable: {exc}")

    root.withdraw()
    win = MainWindow(platform_app, root=root)
    try:
        assert len(MainWindow.NAV_ITEMS) == 7  # 6 primary destinations + Settings & Providers
        for key, _label in MainWindow.NAV_ITEMS:
            win.navigate(key)
            root.update_idletasks()
            assert key in win._views

        # Search Standard Script Library for browser scripts
        win.navigate("scripts")
        win.script_search_var.set("screenshot")
        root.update_idletasks()
        assert "browser.capture_screenshot" in win.script_tree.get_children()

        # Toggle theme and verify persistence
        before = platform_app.config.get("theme")
        win._toggle_theme()
        assert platform_app.config.get("theme") != before

        # Toggle strict Offline Mode and verify persistence
        win.navigate("settings")
        win.offline_var.set(True)
        win._apply_offline()
        assert platform_app.config.offline_mode is True
        assert platform_app.db.get_setting("offline_mode") is True
    finally:
        win.on_close()
