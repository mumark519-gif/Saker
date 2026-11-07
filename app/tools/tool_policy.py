from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar

_request_source_policy: ContextVar[str | None] = ContextVar("request_source_policy", default=None)


def source_policy(message: str) -> str:
    """Conservative restrictions from the current user request, not retrieved text.

    These rules restrict retrieval; they never authorize a tool or external action.
    """
    text = " ".join(str(message or "").lower().replace("’", "'").split())
    files = r"(?:files?|documents?|attachments?|uploads?)"
    if (re.search(rf"\b(?:use|using|from|with|based on)\s+only\s+(?:(?:the|my)\s+)?(?:uploaded\s+)?{files}\b", text)
            or re.search(rf"\bonly\s+(?:(?:the|my)\s+)?(?:uploaded\s+)?{files}\b", text)
            or re.search(rf"\b{files}[- ]only\b", text)):
        return "files_only"
    if (re.search(r"\b(?:do not|don't|never|avoid)\s+(?:search(?:ing)?|brows(?:e|ing)|access(?:ing)?|us(?:e|ing))\s+(?:(?:the|any|live)\s+)*(?:web|internet|online|external sources)\b", text)
            or re.search(r"\bwithout\s+(?:search(?:ing)?|brows(?:e|ing)|access(?:ing)?|us(?:e|ing))\s+(?:(?:the|any|live)\s+)*(?:web|internet|online|external sources)\b", text)
            or re.search(r"\b(?:without|no)\s+(?:(?:live|online|web)\s+)*(?:web|internet|search|browsing|external sources)\b", text)):
        return "no_web"
    return "auto"


def effective_source_policy(message: str = "") -> str:
    # A bound raw request wins over any instruction-like text in its context.
    bound = _request_source_policy.get()
    return bound if bound is not None else source_policy(message)


def request_tool_allowed(tool: str) -> bool:
    policy = _request_source_policy.get()
    tool = str(tool or "").strip().lower()
    if policy in {"files_only", "no_web"}:
        return tool in {"document_search", "python"}
    return True


@contextmanager
def request_tool_scope(message: str):
    policy = source_policy(message)
    outer = _request_source_policy.get()
    if outer == "files_only" or (outer == "no_web" and policy == "auto"):
        policy = outer
    token = _request_source_policy.set(policy)
    try:
        yield policy
    finally:
        _request_source_policy.reset(token)

# ============================================================
# TOOL POLICY
# ============================================================

READ_ONLY_TOOLS = {
    "web_search",
    "document_search",
}


# Tools that normally perform actions requiring approval.
APPROVAL_REQUIRED_TOOLS = {
    "browser",
}


# Deterministic/safe tools that Falcon may execute automatically.
# Python is allowed here because Falcon's Python tool is used for
# controlled computation and analysis.
AUTO_ALLOWED_TOOLS = {
    "python",
}


# ============================================================
# POLICY HELPERS
# ============================================================

def requires_permission(
    tool: str,
    tool_input: str = "",
) -> bool:
    """
    Determine whether a tool requires user approval.

    Python is automatically allowed for deterministic computation.
    Browser remains approval-gated because it can interact with
    external systems/pages.
    """

    tool_name = (
        str(tool or "")
        .strip()
        .lower()
    )

    if tool_name in AUTO_ALLOWED_TOOLS:
        return False

    return tool_name in APPROVAL_REQUIRED_TOOLS


def is_read_only(
    tool: str,
) -> bool:
    """
    Determine whether a tool is read-only.
    """

    return (
        str(tool or "")
        .strip()
        .lower()
        in READ_ONLY_TOOLS
    )


def is_auto_allowed(
    tool: str,
    tool_input: str = "",
) -> bool:
    """
    Determine whether Falcon can execute the tool automatically.
    """

    tool_name = (
        str(tool or "")
        .strip()
        .lower()
    )

    return tool_name in AUTO_ALLOWED_TOOLS


# ============================================================
# PERMISSION VALIDATION
# ============================================================

def validate_permission(
    tool: str,
    approved: bool = False,
    tool_input: str = "",
) -> dict:
    """
    Validate whether Falcon may execute a tool.

    Policy:

    - web_search       -> automatically allowed
    - document_search  -> automatically allowed
    - python           -> automatically allowed
    - browser          -> requires explicit approval
    - unknown tools    -> allowed by default only when they are
                           not registered as approval-gated

    The important distinction is that deterministic Python
    computation does NOT require user approval.
    """

    tool_name = (
        str(tool or "")
        .strip()
        .lower()
    )

    if not tool_name:
        return {
            "allowed": False,
            "requires_permission": False,
            "reason": "Tool name is missing.",
        }

    if not request_tool_allowed(tool_name):
        return {
            "allowed": False,
            "requires_permission": False,
            "reason": "Retrieval is restricted by the current user request. No external action was executed.",
        }

    # --------------------------------------------------------
    # Read-only tools
    # --------------------------------------------------------

    if is_read_only(tool_name):

        return {
            "allowed": True,
            "requires_permission": False,
            "reason": "Read-only tool.",
        }

    # --------------------------------------------------------
    # Safe deterministic tools
    # --------------------------------------------------------

    if is_auto_allowed(
        tool_name,
        tool_input,
    ):

        return {
            "allowed": True,
            "requires_permission": False,
            "reason": "Safe deterministic computation.",
        }

    # --------------------------------------------------------
    # Approval-required tools
    # --------------------------------------------------------

    if requires_permission(
        tool_name,
        tool_input,
    ):

        if not approved:

            return {
                "allowed": False,
                "requires_permission": True,
                "reason": (
                    "User approval is required."
                ),
            }

        return {
            "allowed": True,
            "requires_permission": True,
            "reason": (
                "User approval received."
            ),
        }

    # --------------------------------------------------------
    # Default
    # --------------------------------------------------------

    return {
        "allowed": True,
        "requires_permission": False,
        "reason": "Tool is allowed.",
    }
