"""Shared contracts for deterministic, auditable finance calculations.

The finance engines deliberately return plain, JSON-safe dictionaries.  This
keeps the calculation layer independent from FastAPI and lets API, agent, and
artifact layers persist the exact inputs and intermediate steps that produced
an answer.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

CALCULATION_CONTRACT_VERSION = "1.0"


def finite_number(value: Any, name: str) -> float:
    """Return *value* as a finite float or raise a useful validation error."""

    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not a boolean")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    return number


def require_non_negative(value: Any, name: str) -> float:
    number = finite_number(value, name)
    if number < 0:
        raise ValueError(f"{name} must be greater than or equal to zero")
    return number


def require_positive(value: Any, name: str) -> float:
    number = finite_number(value, name)
    if number <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return number


def require_rate(value: Any, name: str, *, greater_than_negative_one: bool = True) -> float:
    number = finite_number(value, name)
    if greater_than_negative_one and number <= -1:
        raise ValueError(f"{name} must be greater than -1.0")
    return number


def calculation_step(
    step: str,
    description: str,
    *,
    formula: str,
    inputs: Mapping[str, Any],
    result: Any,
) -> dict[str, Any]:
    """Create one machine-readable step in a calculation audit trail."""

    return {
        "step": step,
        "description": description,
        "formula": formula,
        "inputs": json_safe(inputs),
        "result": json_safe(result),
    }


def build_audit_result(
    *,
    analysis_type: str,
    inputs: Mapping[str, Any],
    outputs: Mapping[str, Any],
    formulas: Sequence[Mapping[str, str]],
    methodology: Sequence[str],
    warnings: Sequence[str] | None = None,
    calculation_trace: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return the stable result envelope used by all Falcon finance engines."""

    warning_list = list(dict.fromkeys(str(item) for item in (warnings or []) if item))
    return {
        "analysis_type": analysis_type,
        "contract_version": CALCULATION_CONTRACT_VERSION,
        "inputs": json_safe(inputs),
        "formulas": json_safe(formulas),
        "methodology": [str(item) for item in methodology],
        "warnings": warning_list,
        "calculation_trace": json_safe(calculation_trace or []),
        "outputs": json_safe(outputs),
    }


def json_safe(value: Any) -> Any:
    """Recursively convert calculation values to JSON-safe primitives."""

    if isinstance(value, Decimal):
        # Route Decimal values back through the float branch so Decimal NaN
        # and infinities cannot leak into JSON payloads.
        return json_safe(float(value))
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, set):
        return [json_safe(item) for item in sorted(value, key=str)]
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        # Avoid values such as 0.30000000000000004 in persisted audit records
        # without reducing finance outputs to display-level precision.
        return round(value, 12)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)
