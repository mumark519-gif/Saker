from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.falcon_orchestrator import orchestrator
from app.auth import get_current_user
from app.core.logger import logger
from app.database import get_db
from app.intelligence.engine import FalconIntelligence
from app.intelligence.model_router import model_router
from app.intelligence.own_module import falcon_own_module
from app.services.ai.providers import ProviderError

router = APIRouter(
    prefix="/intelligence",
    tags=["intelligence"],
)


class RunRequest(BaseModel):
    goal: str = Field(
        ...,
        min_length=1,
        description="The user's objective or task.",
    )

    context: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional contextual information.",
    )

    mode: str = Field(
        default="own",
        description=(
            "Execution mode. "
            "'own' uses Falcon's proprietary intelligence control plane. "
            "'orchestrated' uses Falcon's top-level control plane. "
            "'engine' directly invokes FalconIntelligence."
        ),
    )

    provider: str | None = None
    model: str | None = None
    project_id: str | None = None
    incognito: bool = False


@router.get("/status")
def status(current_user: str = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "module": "falcon-own-module",
        "architecture_version": "1.0",
        "active_for": ["chat", "streaming-chat", "intelligence-api"],
        "systems": [
            "classification",
            "complexity-and-risk",
            "context-selection",
            "dynamic-planning",
            "profile-routing",
            "provider-routing",
            "tools-and-agents",
            "permissions-and-approvals",
            "verification",
            "evaluation-and-training-data",
        ],
        "profiles": ["falcon-k3", "falcon-fable-5", "falcon-finance", "falcon-code"],
        "foundation_model_checkpoint": "external-or-configured-local-backend",
        "note": "Profiles are intelligence policies until separately trained checkpoints are configured.",
        "username": current_user,
    }


@router.post("/run")
def run(request: RunRequest, background_tasks: BackgroundTasks, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """
    Run Falcon Intelligence.

    Default flow:

        API
          ↓
        FalconOrchestrator
          ↓
        reasoning
          ↓
        planning
          ↓
        execution
          ↓
        verification
          ↓
        reflection
          ↓
        model response

    The underlying FalconIntelligence engine remains available through
    mode='engine' so existing functionality is not discarded.
    """

    goal = request.goal.strip()

    if not goal:
        return {
            "status": "error",
            "error": "empty_goal",
            "response": (
                "Please provide a question or task."
            ),
        }

    mode = request.mode.strip().lower()

    logger.info(
        "Intelligence request received: mode=%s",
        mode,
    )

    if mode in {"own", "falcon-own", "default"}:
        intent = falcon_own_module.finance_intent(goal)
        if intent is not None:
            from app.finance.dispatch import dispatch_finance_intent
            return dispatch_finance_intent(db, current_user, goal, intent, project_id=request.project_id,
                                           incognito=request.incognito, background_tasks=background_tasks)
        context = request.context
        prepared = falcon_own_module.prepare(
            goal,
            username=current_user,
            mode="intelligence",
            requested_provider=request.provider,
            requested_model=request.model,
            conversation=context.get("conversation"),
            memories=context.get("memories"),
            documents=context.get("documents"),
            project=context.get("project"),
            repository=context.get("repository"),
            finance=context.get("finance"),
            tool_results=context.get("tool_results"),
            extra={
                key: value
                for key, value in context.items()
                if key
                not in {
                    "conversation",
                    "memories",
                    "documents",
                    "project",
                    "repository",
                    "finance",
                    "tool_results",
                }
            },
        )
        try:
            answer, decision = model_router.generate_with_meta(
                goal,
                prepared.prompt,
                **falcon_own_module.generation_options(prepared),
            )
        except ProviderError as exc:
            return {
                "status": "error",
                "mode": "own",
                "goal": goal,
                "error": "provider_unavailable",
                "message": str(exc),
                "intelligence": prepared.metadata(),
            }
        verification = falcon_own_module.verify(prepared, answer=answer)
        answer = falcon_own_module.verification.gate_answer(prepared.analysis, answer, verification)
        return {
            "status": "complete" if verification.passed else "needs_verification",
            "mode": "own",
            "goal": goal,
            "response": answer,
            "routing": {
                "provider": decision.provider,
                "model": decision.model,
                "reason": decision.reason,
            },
            "intelligence": prepared.metadata(),
            "verification": verification.to_dict(),
        }

    # ============================================================
    # DIRECT INTELLIGENCE ENGINE
    # ============================================================

    if mode == "engine":
        try:
            result = FalconIntelligence().run(
                goal,
                request.context,
            )

            return {
                "status": "complete",
                "mode": "engine",
                "goal": goal,
                "result": result,
            }

        except Exception:
            logger.exception(
                "FalconIntelligence engine failed."
            )

            return {
                "status": "error",
                "mode": "engine",
                "goal": goal,
                "response": (
                    "Falcon's intelligence engine encountered "
                    "an internal error."
                ),
                "error": "intelligence_engine_error",
            }

    # ============================================================
    # TOP-LEVEL FALCON ORCHESTRATOR
    # ============================================================

    if mode in {
        "orchestrated",
        "orchestrator",
        "falcon",
    }:
        try:
            result = orchestrator.answer(
                goal=goal,
                context=request.context,
            )

            return {
                "status": result.get(
                    "status",
                    "complete",
                ),
                "mode": "orchestrated",
                "goal": goal,
                "result": result,
            }

        except Exception:
            logger.exception(
                "Falcon top-level orchestrator failed."
            )

            return {
                "status": "error",
                "mode": "orchestrated",
                "goal": goal,
                "response": (
                    "Falcon encountered an internal error "
                    "while processing your request."
                ),
                "error": "orchestration_error",
            }

    # ============================================================
    # INVALID MODE
    # ============================================================

    return {
        "status": "error",
        "error": "invalid_mode",
        "message": (
            "Invalid intelligence mode. "
            "Use 'own', 'orchestrated', or 'engine'."
        ),
    }
