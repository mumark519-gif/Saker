"""Spot an agent that is stuck repeating itself.

A model sometimes calls the same tool with the same arguments and gets the same failure again and again (the same
failing test, the same missing file, the same edit that doesn't match). Each round costs the person time and credits and
changes nothing. Successful repeats aren't counted: after old steps are shortened, reading a file again is normal. The
guard counts identical failing call-and-result pairs: at NUDGE_AT it tells the model to change approach, and at STOP_AT
the task stops with a clear reason instead of running on to the step limit.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

NUDGE_AT = 3
STOP_AT = 6

# Fields that can differ between two otherwise identical results.
_VOLATILE = {"duration", "duration_ms", "elapsed", "elapsed_ms", "took", "timestamp", "started_at", "finished_at", "id"}


def _stable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _stable(v) for k, v in value.items() if k not in _VOLATILE}
    if isinstance(value, list):
        return [_stable(v) for v in value]
    return value


def signature(name: str, args: Any, result: Any) -> str:
    raw = json.dumps({"n": name, "a": _stable(args), "r": _stable(result)}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()


class RepeatGuard:
    def __init__(self, nudge_at: int = NUDGE_AT, stop_at: int = STOP_AT) -> None:
        self.nudge_at = nudge_at
        self.stop_at = stop_at
        self.counts: dict[str, int] = {}
        self.stuck_on: str = ""

    def record(self, name: str, args: Any, result: Any) -> str:
        """Count one call. Returns "", "nudge" (once, at nudge_at) or "stop" (from stop_at on)."""
        if name in {"run_subagent"} or not (isinstance(result, dict) and result.get("ok") is False):
            return ""
        key = signature(name, args, result)
        n = self.counts.get(key, 0) + 1
        self.counts[key] = n
        if n >= self.stop_at:
            self.stuck_on = name
            return "stop"
        if n == self.nudge_at:
            return "nudge"
        return ""


def nudge_note(names: list[str]) -> str:
    tools = ", ".join(sorted(set(names)))
    return (f"You have now called {tools} with the same arguments {NUDGE_AT} times and it failed the same way each time. "
            "Doing it again will not change the result. Read the result, change your approach (different arguments, "
            "another tool, or fix the cause first), or finish with a summary that says what is blocking you.")


def stop_reason(name: str) -> str:
    return (f"Stopped because it kept repeating the same step ({name}) and failing the same way {STOP_AT} times. "
            "Nothing more was tried, so your credits aren't spent on it. Send a message with a hint to continue.")
