"""Permission profiles, domain allowlists, offline-mode enforcement, and risk gating."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from pydantic import BaseModel, Field

from autospydy.core.contracts import AutonomyMode, RiskLevel, SideEffectType, ToolDefinition

DESTRUCTIVE_HTTP_METHODS = {"DELETE"}
MUTATING_HTTP_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
DESTRUCTIVE_KEYWORDS = (
    "delete",
    "remove",
    "drop",
    "purge",
    "destroy",
    "transfer",
    "payment",
    "charge",
    "send_email",
    "shutdown",
)


class PermissionProfile(BaseModel):
    """Explicit permission boundary controlling tools, domains, HTTP methods, and risk."""

    profile_id: str = "default"
    name: str = "Standard Safe Profile"
    autonomy_mode: AutonomyMode = AutonomyMode.APPROVE_WORKFLOW
    allowed_tools: list[str] = Field(default_factory=list)  # empty => all enabled non-shell tools
    denied_tools: list[str] = Field(default_factory=lambda: ["shell.exec", "python.exec_raw"])
    allowed_domains: list[str] = Field(default_factory=list)  # empty => allow http/https when not offline
    allowed_http_methods: list[str] = Field(default_factory=lambda: ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"])
    require_approval_for_methods: list[str] = Field(default_factory=lambda: ["DELETE"])
    require_approval_risk_levels: list[RiskLevel] = Field(
        default_factory=lambda: [RiskLevel.HIGH, RiskLevel.CRITICAL]
    )
    environment: str = "qa"  # dev, qa, staging, production
    block_destructive: bool = False
    offline_mode: bool = False


@dataclass
class PermissionDecision:
    """Result of evaluating a proposed operation against a PermissionProfile."""

    allowed: bool
    requires_approval: bool
    reason: str
    risk_level: RiskLevel = RiskLevel.LOW
    blocked_by: str = ""


class PermissionEngine:
    """Evaluates every tool, HTTP call, browser navigation, and agent action against policy.

    External content (web pages, API responses, scraped text) never holds a
    reference to PermissionEngine and cannot mutate active PermissionProfiles.
    """

    def __init__(self) -> None:
        self._robots_cache: dict[str, RobotFileParser | None] = {}

    @staticmethod
    def is_localhost(url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def check_url(
        self, url: str, profile: PermissionProfile, respect_robots: bool = False
    ) -> PermissionDecision:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https", "file", "about"):
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"Unsupported URL scheme: {parsed.scheme}",
                risk_level=RiskLevel.HIGH,
                blocked_by="scheme_policy",
            )
        if profile.offline_mode and parsed.scheme in ("http", "https") and not self.is_localhost(url):
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"Offline Mode blocked external network access to '{url}'.",
                risk_level=RiskLevel.HIGH,
                blocked_by="offline_mode",
            )
        host = (parsed.hostname or "").lower()
        if profile.allowed_domains:
            ok = False
            for entry in profile.allowed_domains:
                norm = (urlparse(entry if "://" in entry else f"http://{entry}").hostname or "").lower()
                if norm and (host == norm or host.endswith(f".{norm}")):
                    ok = True
                    break
            if not ok:
                return PermissionDecision(
                    allowed=False,
                    requires_approval=False,
                    reason=f"Domain '{host}' is not in allowed_domains.",
                    risk_level=RiskLevel.HIGH,
                    blocked_by="domain_allowlist",
                )
        if respect_robots and parsed.scheme in ("http", "https"):
            if not self._robots_allows(url):
                return PermissionDecision(
                    allowed=False,
                    requires_approval=False,
                    reason=f"Target '{url}' is disallowed by robots.txt.",
                    risk_level=RiskLevel.MEDIUM,
                    blocked_by="robots_txt",
                )
        return PermissionDecision(allowed=True, requires_approval=False, reason="URL permitted.")

    def check_tool_invocation(
        self,
        tool: ToolDefinition,
        profile: PermissionProfile,
        target: str = "",
        http_method: str = "",
    ) -> PermissionDecision:
        if not tool.enabled or not tool.available:
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"Tool '{tool.tool_id}' is disabled or unavailable.",
                risk_level=tool.risk_level,
                blocked_by="tool_disabled",
            )
        if tool.tool_id in profile.denied_tools:
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"Tool '{tool.tool_id}' is explicitly denied by permission profile.",
                risk_level=RiskLevel.CRITICAL,
                blocked_by="denied_tools",
            )
        if profile.allowed_tools and tool.tool_id not in profile.allowed_tools:
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"Tool '{tool.tool_id}' is not in the agent's allowed_tools list.",
                risk_level=RiskLevel.HIGH,
                blocked_by="allowed_tools",
            )

        if target and (target.startswith("http://") or target.startswith("https://")):
            url_dec = self.check_url(target, profile)
            if not url_dec.allowed:
                return url_dec

        method_u = http_method.upper().strip()
        if method_u and method_u not in [m.upper() for m in profile.allowed_http_methods]:
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"HTTP method '{method_u}' is disallowed by permission profile.",
                risk_level=RiskLevel.HIGH,
                blocked_by="http_method_policy",
            )

        is_destructive = (
            method_u in DESTRUCTIVE_HTTP_METHODS
            or tool.side_effect == SideEffectType.IRREVERSIBLE
            or tool.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
            or any(k in f"{tool.tool_id} {target}".lower() for k in DESTRUCTIVE_KEYWORDS)
        )
        effective_risk = RiskLevel.HIGH if is_destructive and tool.risk_level == RiskLevel.LOW else tool.risk_level

        if profile.block_destructive and is_destructive:
            return PermissionDecision(
                allowed=False,
                requires_approval=False,
                reason=f"Destructive action '{tool.tool_id}' blocked in {profile.environment} environment.",
                risk_level=effective_risk,
                blocked_by="destructive_guard",
            )

        if profile.autonomy_mode == AutonomyMode.SUGGEST_ONLY:
            return PermissionDecision(
                allowed=False,
                requires_approval=True,
                reason="Autonomy mode SUGGEST_ONLY prohibits direct execution.",
                risk_level=effective_risk,
                blocked_by="suggest_only",
            )

        needs_approval = (
            profile.autonomy_mode == AutonomyMode.APPROVE_EACH
            or effective_risk in profile.require_approval_risk_levels
            or (method_u and method_u in [m.upper() for m in profile.require_approval_for_methods])
            or (profile.environment.lower() in ("prod", "production") and is_destructive)
        )
        return PermissionDecision(
            allowed=True,
            requires_approval=needs_approval,
            reason="Approval required by policy." if needs_approval else "Permitted by policy.",
            risk_level=effective_risk,
        )

    @staticmethod
    def validate_safe_path(base_dir: Path, target_path: Path) -> Path:
        base_r = base_dir.resolve()
        target_r = target_path.resolve()
        target_r.relative_to(base_r)  # raises ValueError if outside base_dir
        return target_r

    def _robots_allows(self, url: str) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            rp = RobotFileParser()
            rp.set_url(f"{origin}/robots.txt")
            try:
                rp.read()
                self._robots_cache[origin] = rp
            except Exception:
                self._robots_cache[origin] = None
        cached = self._robots_cache[origin]
        return True if cached is None else cached.can_fetch("AutoSpydy/2.0", url)
