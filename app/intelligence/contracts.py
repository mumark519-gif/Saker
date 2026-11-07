from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class TaskDomain(str, Enum):
    GENERAL = "general"
    FINANCE = "finance"
    CODING = "coding"
    RESEARCH = "research"
    WORK = "work"
    DATA = "data"
    DOCUMENT = "document"
    CREATIVE = "creative"
    MULTIMODAL = "multimodal"


class TaskIntent(str, Enum):
    ANSWER = "answer"
    ANALYZE = "analyze"
    CREATE = "create"
    ACT = "act"


class Complexity(str, Enum):
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"
    ADVANCED = "advanced"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True)
class TaskAnalysis:
    domain: TaskDomain
    intent: TaskIntent
    complexity: Complexity
    risk: RiskLevel
    complexity_score: int
    confidence: float
    requires_current_data: bool = False
    requires_calculation: bool = False
    requires_repository: bool = False
    requires_artifact: bool = False
    requires_external_action: bool = False
    requires_verification: bool = True
    suggested_tools: tuple[str, ...] = ()
    suggested_agents: tuple[str, ...] = ()
    signals: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ModelProfileDecision:
    profile_id: str
    profile_name: str
    runtime_model: str
    reason: str
    confidence: float
    use_multiple_models: bool = False
    verifier_profile: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ContextItem:
    kind: str
    content: str
    source: str
    priority: float
    token_estimate: int
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContextBundle:
    items: list[ContextItem]
    token_budget: int
    token_estimate: int
    omitted_items: int
    redacted_fields: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [item.to_dict() for item in self.items],
            "token_budget": self.token_budget,
            "token_estimate": self.token_estimate,
            "omitted_items": self.omitted_items,
            "redacted_fields": self.redacted_fields,
        }


@dataclass(frozen=True)
class VerificationIssue:
    code: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class VerificationReport:
    passed: bool
    completion_confirmed: bool
    confidence: float
    checks: dict[str, bool]
    issues: tuple[VerificationIssue, ...] = ()
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "completion_confirmed": self.completion_confirmed,
            "confidence": self.confidence,
            "confidence_kind": "verification_check_coverage_not_accuracy_probability",
            "checks": dict(self.checks),
            "issues": [issue.to_dict() for issue in self.issues],
            "evidence": list(self.evidence),
        }
