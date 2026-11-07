from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from app.intelligence.contracts import RiskLevel, TaskAnalysis, VerificationIssue, VerificationReport


@dataclass(frozen=True)
class ExecutionEvidence:
    """Server-side observation, never reconstructed from model/client dictionaries.

    Adapters construct this after verifying a tool's postcondition, not merely
    after receiving an HTTP 200 or completing a plan.
    """
    kind: str
    operation_id: str
    observed_at: datetime
    verified: bool
    reference: str


def _valid_evidence(item: Any) -> bool:
    if not isinstance(item, ExecutionEvidence) or not item.verified:
        return False
    if not item.operation_id or not item.reference or item.observed_at.tzinfo is None:
        return False
    age = (datetime.now(timezone.utc) - item.observed_at).total_seconds()
    return 0 <= age <= 3600


def _walk(value: Any):
    if isinstance(value, Mapping):
        for key, item in value.items():
            yield str(key)
            yield from _walk(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _walk(item)
    elif value is not None:
        yield str(value)


def _execution_error(execution: Any) -> str | None:
    if not isinstance(execution, Mapping):
        return None
    error = execution.get("error")
    if error:
        return str(error)
    status = str(execution.get("status", "")).lower()
    if status in {"error", "failed", "failure"}:
        return f"execution status is {status}"
    return None


def _execution_success(execution: Any) -> bool:
    if not isinstance(execution, Mapping) or _execution_error(execution):
        return False
    if execution.get("success") is True:
        return True
    return str(execution.get("status", "")).lower() in {"complete", "completed", "success", "succeeded"}


class FalconVerificationEngine:
    """Applies evidence gates before Falcon reports a result as complete."""

    def verify(
        self,
        *,
        analysis: TaskAnalysis,
        answer: str,
        execution: Any = None,
        tool_results: Any = None,
        citations: list[str] | tuple[str, ...] | None = None,
        evidence: tuple[ExecutionEvidence, ...] = (),
    ) -> VerificationReport:
        normalized_answer = str(answer or "").strip()
        observed = tuple(item for item in evidence if _valid_evidence(item))
        citation_values = tuple(str(item) for item in (citations or ())
                                if urlsplit(str(item)).scheme in {"http", "https"}
                                and urlsplit(str(item)).hostname)
        # A URL proves attribution, not freshness or truth. Only a source adapter
        # that checked dates can attest current data. Plans and raw strings cannot.
        source_evidence = any(item.kind == "current_source" for item in observed)
        calculation_evidence = any(item.kind == "calculation" for item in observed)
        execution_success = any(item.kind == "action_postcondition" for item in observed)
        error = _execution_error(execution)
        completion_claim = bool(
            re.search(r"\b(done|completed|deployed|published|sent|purchased|deleted|updated successfully)\b", normalized_answer, re.I)
        )

        checks = {
            "answer_present": bool(normalized_answer),
            "execution_has_no_error": error is None,
            "current_data_has_sources": not analysis.requires_current_data or source_evidence,
            "calculation_has_evidence": not analysis.requires_calculation or calculation_evidence,
            "external_completion_is_observed": not analysis.requires_external_action or execution_success,
            "completion_claim_is_supported": not (
                completion_claim and analysis.requires_external_action and not execution_success
            ),
        }
        issues: list[VerificationIssue] = []
        if not checks["answer_present"]:
            issues.append(VerificationIssue("empty_answer", "No usable answer was generated.", "error"))
        if error:
            issues.append(VerificationIssue("execution_error", error, "error"))
        if not checks["current_data_has_sources"]:
            issues.append(
                VerificationIssue(
                    "missing_current_sources",
                    "Time-sensitive claims do not have captured source evidence.",
                    "error" if analysis.risk is RiskLevel.HIGH else "warning",
                )
            )
        if not checks["calculation_has_evidence"]:
            issues.append(
                VerificationIssue(
                    "unverified_calculation",
                    "The task requires calculation, but no executable calculation evidence was captured.",
                    "warning",
                )
            )
        if not checks["external_completion_is_observed"]:
            issues.append(
                VerificationIssue(
                    "unobserved_action",
                    "The requested external action has no observed success state.",
                    "error",
                )
            )
        if not checks["completion_claim_is_supported"]:
            issues.append(
                VerificationIssue(
                    "unsupported_completion_claim",
                    "The answer claims completion without successful execution evidence.",
                    "error",
                )
            )

        # This is check coverage, not a calibrated probability of correctness.
        confidence = round(sum(checks.values()) / len(checks), 2)
        passed = all(checks.values())
        completion_confirmed = passed and (not analysis.requires_external_action or execution_success)

        evidence = list(citation_values)
        if execution_success:
            evidence.append("execution:success")
        if calculation_evidence:
            evidence.append("calculation:captured")
        return VerificationReport(
            passed=passed,
            completion_confirmed=completion_confirmed,
            confidence=confidence,
            checks=checks,
            issues=tuple(issues),
            evidence=tuple(dict.fromkeys(evidence)),
        )

    @staticmethod
    def gate_answer(analysis: TaskAnalysis, answer: str, report: VerificationReport) -> str:
        if analysis.requires_external_action and not report.completion_confirmed:
            return (
                "I have not confirmed completion of this action. "
                "Use the relevant Falcon workspace to review and approve the action; "
                "Falcon must inspect its result before reporting it as done."
            )
        if not report.passed:
            notes = " ".join(issue.message for issue in report.issues)
            return f"{answer}\n\nVerification limits: {notes}"
        return answer


verification_engine = FalconVerificationEngine()
