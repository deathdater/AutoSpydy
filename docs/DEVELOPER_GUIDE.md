# AutoSpydy Developer Guide

## Adding a New Capability Provider
1. Implement the corresponding contract in `autospydy/core/contracts/base.py` (`ModelProvider`, `BrowserProvider`, or `AgentFrameworkAdapter`).
2. Register a `ProviderDescriptor` in `CapabilityRegistry` with `required_modules` so missing optional dependencies are discovered lazily via `find_spec()`.
3. Register any exposed tools into `ToolRegistry` with explicit `RiskLevel` and `SideEffectType`.

## Adding a Plugin
Create `workspace/plugins/<plugin_name>/manifest.json` conforming to `PluginManifest` (`plugin_id`, `name`, `version`, `entry_point`, `capabilities`, `requested_permissions`). Plugins remain disabled until explicitly approved by the user.
