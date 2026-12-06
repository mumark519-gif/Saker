"""Who may run which MCP servers, and from where.

Two risks drive this module:

* A local (stdio) server is a process started on the Saker API host. Letting any user pick the
  command means letting any user run code next to the database credentials. In production stdio
  is off unless the operator lists the exact commands people may use (``MCP_STDIO_ALLOWLIST``).
* A remote (HTTP/SSE) server is a URL the API fetches. Without a check, a user could point it at
  internal services (Postgres, Redis, Saker Work, cloud metadata). Private, loopback and
  link-local addresses are refused in production unless ``MCP_ALLOW_PRIVATE_URLS=true``.
"""

from __future__ import annotations

import ipaddress
import re
import shlex
import socket
from urllib.parse import urlparse

from app.config import get_settings
from app.models import PlanTier

STDIO_MODES = {"off", "allowlist", "open"}

# Plans that include MCP connectors (see the pricing table in services/plans.py).
MCP_PLANS = {PlanTier.key, PlanTier.pro, PlanTier.max, PlanTier.ultra, PlanTier.team, PlanTier.enterprise}

# Server names become part of tool names sent to model providers (mcp__<server>__<tool>),
# which only accept letters, digits, "_" and "-".
SERVER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")

# Environment variables a user may not set for a stdio server: they change which binary or
# library runs, so they would bypass the allowlist.
_BLOCKED_ENV = {
    "PATH",
    "HOME",
    "TMPDIR",
    "SHELL",
    "PYTHONPATH",
    "PYTHONHOME",
    "PYTHONSTARTUP",
    "NODE_OPTIONS",
    "NODE_PATH",
    "BASH_ENV",
    "ENV",
    "PERL5OPT",
    "RUBYOPT",
    "JAVA_TOOL_OPTIONS",
    "NPM_CONFIG_PREFIX",
    "NPM_CONFIG_REGISTRY",
    "UV_INDEX_URL",
    "PIP_INDEX_URL",
}
_BLOCKED_ENV_PREFIXES = ("LD_", "DYLD_")
_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")

# Headers a user may not set for a remote server: the client manages them.
_BLOCKED_HEADERS = {
    "host",
    "content-length",
    "content-type",
    "transfer-encoding",
    "connection",
    "accept",
    "mcp-session-id",
    "mcp-protocol-version",
}
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}$")


class McpPolicyError(ValueError):
    """A server configuration the policy refuses. The message is safe to show to the user."""


def plan_allows_mcp(who) -> bool:
    """Paid plans, and accounts still in their trial (so people can judge Saker with their own apps).

    Pass the user; a bare plan is accepted for callers that only have one, and then the
    trial (PlanTier.free) never qualifies.
    """
    plan = getattr(who, "plan", who)
    if plan == PlanTier.free and hasattr(who, "plan"):
        from app.services.plans import trial_active

        return trial_active(who)
    return plan in MCP_PLANS


def stdio_mode() -> str:
    s = get_settings()
    mode = (s.mcp_stdio_mode or "").strip().lower()
    if mode in STDIO_MODES:
        return mode
    return "off" if s.is_production else "open"


def _normalize_command(command: str) -> list[str]:
    try:
        return shlex.split((command or "").strip(), posix=True)
    except ValueError as exc:
        raise McpPolicyError(f"That command can't be read: {exc}") from exc


def stdio_allowlist() -> list[str]:
    raw = get_settings().mcp_stdio_allowlist or ""
    out: list[str] = []
    for entry in re.split(r"[;\n]", raw):
        entry = entry.strip()
        if not entry:
            continue
        try:
            out.append(shlex.join(shlex.split(entry, posix=True)))
        except ValueError:
            continue
    return out


def check_stdio_command(command: str) -> list[str]:
    """Return the argv to run, or raise McpPolicyError."""
    argv = _normalize_command(command)
    if not argv:
        raise McpPolicyError("Enter a command to start the server.")
    mode = stdio_mode()
    if mode == "off":
        raise McpPolicyError("Servers that run as a command are turned off on this Saker. Use a URL instead.")
    if mode == "allowlist":
        # Exact match only: extra arguments could change what an approved tool does.
        if shlex.join(argv) not in stdio_allowlist():
            raise McpPolicyError("That command isn't on this Saker's approved list. Pick one of the approved servers.")
    return argv


def clean_env(secrets: dict[str, str] | None) -> dict[str, str]:
    """User-supplied environment variables for a stdio server, minus the dangerous ones."""
    out: dict[str, str] = {}
    for k, v in (secrets or {}).items():
        key = str(k).strip()
        if not _ENV_NAME_RE.match(key):
            raise McpPolicyError(f"“{key}” isn't a valid variable name.")
        if key.upper() in _BLOCKED_ENV or key.upper().startswith(_BLOCKED_ENV_PREFIXES):
            raise McpPolicyError(f"{key} can't be set for a tool server.")
        out[key] = str(v)
    return out


def clean_headers(secrets: dict[str, str] | None) -> dict[str, str]:
    """User-supplied request headers for a remote server (for example Authorization)."""
    out: dict[str, str] = {}
    for k, v in (secrets or {}).items():
        key = str(k).strip()
        if not _HEADER_NAME_RE.match(key):
            raise McpPolicyError(f"“{key}” isn't a valid header name.")
        if key.lower() in _BLOCKED_HEADERS:
            raise McpPolicyError(f"The {key} header is set by Saker and can't be changed.")
        value = str(v)
        if "\r" in value or "\n" in value:
            raise McpPolicyError(f"The {key} header can't contain line breaks.")
        out[key] = value
    return out


def private_urls_allowed() -> bool:
    s = get_settings()
    return bool(s.mcp_allow_private_urls) or not s.is_production


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def check_url(url: str) -> str:
    """Return the cleaned URL, or raise McpPolicyError."""
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise McpPolicyError("Enter a full address that starts with https://")
    if parsed.username or parsed.password:
        raise McpPolicyError("Put sign-in details in the headers, not in the address.")
    if private_urls_allowed():
        return url
    if parsed.scheme != "https":
        raise McpPolicyError("Tool server addresses must start with https://")
    host = parsed.hostname
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise McpPolicyError(f"Couldn't find {host}.") from exc
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        except ValueError:
            continue
        if not _is_public(ip):
            raise McpPolicyError("That address points to a private network, which tool servers can't use.")
    return url


_READ_VERBS = re.compile(r"^(get|list|search|read|fetch|find|query|lookup|describe|show|view|retrieve|count)([_\-.]|[A-Z]|$)", re.I)


def is_read_only(tool: dict) -> bool:
    """A tool Saker may run without the person approving the exact call.

    Trusts the server's own ``readOnlyHint`` when present; otherwise only tools named like reads
    (get_, list_, search_ ...) count, and anything marked destructive never does."""
    annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    if annotations.get("destructiveHint") is True:
        return False
    if "readOnlyHint" in annotations:
        return annotations.get("readOnlyHint") is True
    return bool(_READ_VERBS.match(str(tool.get("name") or "")))


def check_server_name(name: str) -> str:
    name = (name or "").strip()
    if not SERVER_NAME_RE.match(name):
        raise McpPolicyError("Use up to 40 letters, numbers, dashes or underscores for the name, with no spaces.")
    return name


def policy_summary() -> dict:
    mode = stdio_mode()
    return {
        "stdio": mode,
        "approved_commands": stdio_allowlist() if mode == "allowlist" else [],
        "private_urls": private_urls_allowed(),
        "max_servers": get_settings().mcp_max_servers_per_user,
    }
