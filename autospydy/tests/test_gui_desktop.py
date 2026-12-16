"""Desktop Tkinter GUI smoke test navigating all 11 AutoSpydy platform views."""

from __future__ import annotations

import tkinter as tk

import pytest

from autospydy.app.application import AutoSpydyApplication
from autospydy.gui.main_window import MainWindow


def test_desktop_gui_all_11_modules_and_offline_toggle(
    platform_app: AutoSpydyApplication,
) -> None:
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk display unavailable: {exc}")

    root.withdraw()
    win = MainWindow(platform_app, root=root)
    try:
        assert len(MainWindow.NAV_ITEMS) == 11
        for key, _label in MainWindow.NAV_ITEMS:
            win.navigate(key)
            root.update_idletasks()
            assert key in win._views

        win.navigate("settings")
        win.offline_var.set(True)
        win._apply_offline()
        assert platform_app.config.offline_mode is True
        assert platform_app.db.get_setting("offline_mode") is True
    finally:
        win.on_close()
