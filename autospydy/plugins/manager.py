"""Declarative PluginManifest loader with explicit enablement and permission gating."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from autospydy.core.contracts import PluginManifest


class PluginManager:
    """Discovers plugin manifests without executing untrusted plugin code automatically."""

    def __init__(self, plugins_dir: Path) -> None:
        self.plugins_dir = Path(plugins_dir)
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self._manifests: dict[str, PluginManifest] = {}
        self._enabled: set[str] = set()

    def discover(self) -> list[PluginManifest]:
        """Scan plugins_dir for manifest.json / manifest.yaml files (disabled by default)."""
        found: list[PluginManifest] = []
        for path in sorted(self.plugins_dir.glob("*/manifest.*")):
            if path.suffix.lower() not in (".json", ".yaml", ".yml"):
                continue
            raw = (
                json.loads(path.read_text(encoding="utf-8"))
                if path.suffix.lower() == ".json"
                else yaml.safe_load(path.read_text(encoding="utf-8"))
            )
            manifest = PluginManifest(**raw)
            self._manifests[manifest.plugin_id] = manifest
            found.append(manifest)
        return found

    def register_manifest(self, manifest: PluginManifest) -> None:
        self._manifests[manifest.plugin_id] = manifest

    def enable(self, plugin_id: str, permissions_approved: bool = False) -> PluginManifest:
        manifest = self._manifests.get(plugin_id)
        if not manifest:
            raise KeyError(f"Unknown plugin: {plugin_id}")
        if manifest.requested_permissions and not permissions_approved:
            raise PermissionError(
                f"Plugin '{manifest.name}' requests permissions {manifest.requested_permissions}; explicit approval required."
            )
        self._enabled.add(plugin_id)
        return manifest

    def disable(self, plugin_id: str) -> None:
        self._enabled.discard(plugin_id)

    def is_enabled(self, plugin_id: str) -> bool:
        return plugin_id in self._enabled

    def list_plugins(self) -> list[dict[str, object]]:
        return [
            {
                "plugin_id": m.plugin_id,
                "name": m.name,
                "version": m.version,
                "enabled": m.plugin_id in self._enabled,
                "permissions": m.requested_permissions,
                "capabilities": [c.value for c in m.capabilities],
            }
            for m in self._manifests.values()
        ]
