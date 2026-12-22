"""Finite, persisted budgets checked before Work worker, model and tool calls."""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone

from app.core.settings import settings
from app.model.runtime import runtime

DEFAULT_BUDGET = {
    "max_runtime_seconds": 600,
    "max_model_calls": 8,
    # A task may use up to $0.75; work_usage counts it as 1 to 5 tasks by what it used,
    # and the whole pool is bounded by the plan's 5-hour and weekly limits (see work_usage).
    "max_model_cost_usd": 0.6,
    "max_total_cost_usd": 0.75,
    "max_retries": 3,
    "max_repair_cycles": 2,
    "max_tool_calls": 12,
}


# Upper-bound list prices (USD per million tokens) so the default models work out of
# the box. FALCON_WORK_MODEL_COST_CEILINGS_JSON adds models or overrides these.
DEFAULT_MODEL_COST_CEILINGS = {
    "anthropic:claude-fable-5-2": {"input_usd_per_million": 8, "output_usd_per_million": 40},
    "anthropic:claude-opus-5-6": {"input_usd_per_million": 4, "output_usd_per_million": 20},
    "anthropic:claude-sonnet-5-6": {"input_usd_per_million": 2, "output_usd_per_million": 10},
    # Haiku's long-prompt rate, so the ceiling holds for any prompt length.
    "anthropic:claude-haiku-5-5": {"input_usd_per_million": 0.5, "output_usd_per_million": 2.5},
    # Google list prices (Gemini API, December 2026).
    "gemini:gemini-4-carbon": {"input_usd_per_million": 4, "output_usd_per_million": 20},
    "gemini:gemini-4-neon": {"input_usd_per_million": 3, "output_usd_per_million": 15},
    "gemini:gemini-4-hydrogen": {"input_usd_per_million": 1.5, "output_usd_per_million": 7.5},
    # xAI list price (docs.grok.com, Grok 4.7, December 2026).
    "xai:grok-4.7": {"input_usd_per_million": 2, "output_usd_per_million": 6},
    # OpenAI list prices (developers.openai.com: GPT-6.3 Astra and GPT-6.2 Sol, December 2026).
    "openai:gpt-6.3-astra": {"input_usd_per_million": 8, "output_usd_per_million": 40},
    "openai:gpt-6.2-sol": {"input_usd_per_million": 2, "output_usd_per_million": 10},
    # GPT-6 Luna's long-prompt rate (over 272K tokens), so the ceiling holds for any prompt length.
    "openai:gpt-6-luna": {"input_usd_per_million": 0.2, "output_usd_per_million": 0.75},
}


class BudgetExceeded(RuntimeError):
    def __init__(self, limit: str, value: float, maximum: float):
        self.limit = limit
        self.value = value
        self.maximum = maximum
        super().__init__(f"Work budget exhausted: {limit} ({value:g}/{maximum:g}).")


class BudgetIntegrityError(BudgetExceeded, ValueError):
    """Malformed persisted evidence uses the existing fail-closed budget path."""

    def __init__(self, field: str):
        self.limit = "budget_integrity"
        self.value = 0
        self.maximum = 0
        RuntimeError.__init__(self, f"Work budget evidence is invalid: {field}.")


def validated_budget(overrides: dict | None = None) -> dict:
    value = dict(DEFAULT_BUDGET)
    for key, proposed in (overrides or {}).items():
        if key not in value or isinstance(proposed, bool) or not isinstance(proposed, (int, float)):
            raise ValueError(f"Unsupported Work budget field: {key}.")
        if (isinstance(proposed, float) and not math.isfinite(proposed)) or proposed <= 0 or proposed > DEFAULT_BUDGET[key]:
            raise ValueError(f"{key} must be positive and at most the V1 development limit.")
        value[key] = proposed
    return value


def runtime_seconds(started_at: datetime | None) -> float:
    if started_at is None:
        return 0.0
    aware = started_at if started_at.tzinfo else started_at.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - aware).total_seconds())


def remaining_invocation_seconds(budget: dict, started_at: datetime | None,
                                 requested_seconds: float, *, minimum_seconds: float) -> float:
    """Never grant an invocation more time than remains in the Job budget."""
    try:
        budget = validated_budget(budget)
    except (ValueError, TypeError, AttributeError) as exc:
        raise BudgetIntegrityError("limits") from exc
    for field, value in (("requested_seconds", requested_seconds), ("minimum_seconds", minimum_seconds)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise BudgetIntegrityError(field)
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise BudgetIntegrityError(field)
    if requested_seconds < minimum_seconds:
        raise BudgetIntegrityError("invocation_time_range")
    maximum = float(budget["max_runtime_seconds"])
    consumed = runtime_seconds(started_at)
    remaining = maximum - consumed
    if remaining < minimum_seconds:
        raise BudgetExceeded("max_runtime_seconds", consumed, maximum)
    return min(float(requested_seconds), remaining)


def preflight(budget: dict, consumed: dict, started_at: datetime | None, *,
              model_calls: int = 0, tool_calls: int = 0, retries: int = 0,
              repair_cycles: int = 0, model_cost_usd: float = 0.0) -> list[str]:
    try:
        budget = validated_budget(budget)
    except (ValueError, TypeError, AttributeError) as exc:
        raise BudgetIntegrityError("limits") from exc
    counters = {
        "model_calls": model_calls, "tool_calls": tool_calls,
        "retries": retries, "repair_cycles": repair_cycles,
    }
    for key, increment in counters.items():
        for value in (consumed.get(key, 0), increment):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise BudgetIntegrityError(key)
    for key, value in (
        ("model_cost_usd", consumed.get("model_cost_usd", 0)),
        ("total_cost_usd", consumed.get("total_cost_usd", 0)),
        ("model_cost_reservation", model_cost_usd),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise BudgetIntegrityError(key)
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise BudgetIntegrityError(key)
    projected = {
        "max_runtime_seconds": runtime_seconds(started_at),
        "max_model_calls": int(consumed.get("model_calls", 0)) + model_calls,
        "max_model_cost_usd": float(consumed.get("model_cost_usd", 0)) + model_cost_usd,
        "max_total_cost_usd": float(consumed.get("total_cost_usd", 0)) + model_cost_usd,
        "max_retries": int(consumed.get("retries", 0)) + retries,
        "max_repair_cycles": int(consumed.get("repair_cycles", 0)) + repair_cycles,
        "max_tool_calls": int(consumed.get("tool_calls", 0)) + tool_calls,
    }
    warnings: list[str] = []
    for key, amount in projected.items():
        maximum = float(budget[key])
        if amount > maximum or (key == "max_runtime_seconds" and amount >= maximum):
            raise BudgetExceeded(key, amount, maximum)
        if amount >= maximum * 0.8:
            warnings.append(key)
    return warnings


def model_call_reservation(provider: str, model: str, prompt: str, max_output_tokens: int) -> tuple[float, str]:
    """Reserve an operator-certified spend ceiling before one non-fallback model call.

    External models without a configured upper-bound rate fail closed. The
    reservation is not a claim that the provider's actual bill was measured.
    """
    if provider == "falcon":
        backend = runtime.active_backend_name()
        if backend in {"core", "huggingface"} or (
            backend == "ollama" and settings.falcon_ollama_host.startswith((
                "http://127.0.0.1:", "http://localhost:",
            ))
        ):
            return 0.0, "local_zero_provider_bill"
        raise ValueError("Saker's configured inference backend has no enforceable model cost ceiling.")
    if provider not in {"openai", "anthropic", "openai-compatible", "kimi", "gemini", "xai"}:
        raise ValueError(f"Model cost ceiling is not available for provider {provider}.")
    try:
        ceilings = {**DEFAULT_MODEL_COST_CEILINGS,
                    **json.loads(os.getenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON", "{}") or "{}")}
        rates = ceilings[f"{provider}:{model}"]
        input_rate = float(rates["input_usd_per_million"])
        output_rate = float(rates["output_usd_per_million"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"No certified cost ceiling configured for {provider}:{model}.") from exc
    if not all(math.isfinite(rate) and rate > 0 for rate in (input_rate, output_rate)):
        raise ValueError("Model cost ceilings must be positive finite values.")
    if not isinstance(max_output_tokens, int) or not 1 <= max_output_tokens <= 4096:
        raise ValueError("Model output token cap is invalid.")
    input_bound = len(prompt.encode("utf-8")) * 2
    if input_bound > 200_000:
        raise ValueError("Coding context exceeds the V1 model input ceiling.")
    amount = (input_bound * input_rate + max_output_tokens * output_rate) / 1_000_000
    return math.ceil(amount * 1_000_000) / 1_000_000, "configured_upper_bound_reserved"
