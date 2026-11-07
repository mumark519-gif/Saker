from __future__ import annotations

from app.intelligence.contracts import Complexity, ModelProfileDecision, TaskAnalysis, TaskDomain


class FalconProfileRouter:
    """Chooses a Falcon intelligence profile independently of the model provider."""

    def choose(self, analysis: TaskAnalysis, requested_model: str | None = None) -> ModelProfileDecision:
        requested = (requested_model or "").strip().lower()
        if requested in {"falcon-fable-5", "fable-5", "fable"}:
            return ModelProfileDecision(
                profile_id="falcon-fable-5",
                profile_name="Falcon Fable 5",
                runtime_model="falcon-fable-5",
                reason="explicit creative and communication profile",
                confidence=0.99,
                verifier_profile="falcon-k3",
            )
        if requested in {"falcon-k3", "k3"}:
            return ModelProfileDecision(
                profile_id="falcon-k3",
                profile_name="Falcon K3",
                runtime_model="falcon-k3",
                reason="explicit general intelligence profile",
                confidence=0.99,
                use_multiple_models=analysis.complexity is Complexity.ADVANCED,
                verifier_profile="falcon-k3",
            )
        if requested == "falcon-finance":
            return ModelProfileDecision(
                profile_id="falcon-finance", profile_name="Falcon Finance",
                runtime_model="falcon-finance", reason="explicit financial analysis profile",
                confidence=0.99, verifier_profile="falcon-k3",
            )
        if requested == "falcon-code":
            return ModelProfileDecision(
                profile_id="falcon-code",
                profile_name="Falcon Code",
                runtime_model="falcon-code",
                reason="explicit software engineering profile",
                confidence=0.99,
                verifier_profile="falcon-k3",
            )

        if analysis.domain is TaskDomain.CREATIVE:
            profile_id = "falcon-fable-5"
            profile_name = "Falcon Fable 5"
            reason = "creative, document, and communication workload"
        elif analysis.domain is TaskDomain.CODING:
            profile_id = "falcon-code"
            profile_name = "Falcon Code"
            reason = "software engineering workload"
        elif analysis.domain is TaskDomain.FINANCE:
            profile_id = "falcon-finance"
            profile_name = "Falcon Finance"
            reason = "financial analysis and calculation verification"
        else:
            profile_id = "falcon-k3"
            profile_name = "Falcon K3"
            reason = f"{analysis.domain.value} reasoning and tool orchestration"

        return ModelProfileDecision(
            profile_id=profile_id,
            profile_name=profile_name,
            runtime_model=profile_id,
            reason=reason,
            confidence=max(0.65, analysis.confidence),
            use_multiple_models=analysis.complexity is Complexity.ADVANCED,
            verifier_profile="falcon-k3" if analysis.requires_verification else None,
        )


profile_router = FalconProfileRouter()
