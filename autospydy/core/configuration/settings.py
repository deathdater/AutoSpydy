"""Workspace paths, configuration, and offline-mode enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class WorkspacePaths:
    root: Path
    workspace_dir: Path
    db_path: Path
    screenshots_dir: Path
    reports_dir: Path
    exports_dir: Path
    logs_dir: Path
    plugins_dir: Path

    def ensure_all(self) -> None:
        for d in (
            self.workspace_dir,
            self.screenshots_dir,
            self.reports_dir,
            self.exports_dir,
            self.logs_dir,
            self.plugins_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


class AppConfig:
    """Centralized AutoSpydy configuration with strict offline-mode toggle."""

    DEFAULTS: dict[str, Any] = {
        "app_name": "AutoSpydy",
        "version": "2.0.0",
        "theme": "dark",
        "offline_mode": False,
        "default_browser": "chromium",
        "headless": False,
        "default_timeout_ms": 15000,
        "max_parallel_workers": 4,
        "default_autonomy_mode": "approve_workflow",
        "shell_tools_enabled": False,
        "arbitrary_python_enabled": False,
        "respect_robots_txt": True,
        "max_api_body_log_bytes": 4096,
        "log_level": "INFO",
        "window_geometry": "1460x920",
    }

    def __init__(
        self, root_dir: Path | None = None, workspace_dir: Path | None = None
    ) -> None:
        self.root_dir = (root_dir or Path(__file__).resolve().parent.parent.parent).resolve()
        ws = (workspace_dir or (self.root_dir / "workspace")).resolve()
        self.paths = WorkspacePaths(
            root=self.root_dir,
            workspace_dir=ws,
            db_path=ws / "autospydy.db",
            screenshots_dir=ws / "screenshots",
            reports_dir=ws / "reports",
            exports_dir=ws / "exports",
            logs_dir=ws / "logs",
            plugins_dir=ws / "plugins",
        )
        self.paths.ensure_all()
        self._values: dict[str, Any] = dict(self.DEFAULTS)

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._values[key] = value

    def update(self, values: dict[str, Any]) -> None:
        self._values.update(values)

    @property
    def offline_mode(self) -> bool:
        return bool(self._values.get("offline_mode", False))

    def as_dict(self) -> dict[str, Any]:
        return dict(self._values)
