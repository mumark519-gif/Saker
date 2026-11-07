from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.orm import Session

from app.agents.orchestrator import orchestrate
from app.agents.planner import create_plan
from app.agents.research_engine import build_research_context
from app.core.logger import logger
from app.enterprise.commercial import (
    enforce_plan_limit,
    ensure_personal_organization,
    record_usage,
)
from app.intelligence.classification import classify_task
from app.intelligence.model_router import model_router
from app.intelligence.own_module import PreparedFalconRequest, falcon_own_module
from app.models import Chat, Project
from app.services.ai.providers import ProviderError
from app.services.capability_selection import select_capabilities
from app.services.chat_history_manager import load_chat_history
from app.services.chat_manager import update_chat_title
from app.services.chat_work import contextual_work_decision
from app.services.connector_service import discover_connected_connectors
from app.services.conversation_manager import save_message
from app.services.finance_context import resolve_company_context
from app.services.map_context import resolve_map_context
from app.services.memory_manager import save_memories
from app.services.memory_service import search_memories
from app.services.news_context import resolve_news_query_context, resolve_story_context
from app.services.preference_service import get_preferences
from app.services.skill_service import discover_enabled_skills
from app.services.vector_service import search_documents
from app.tools.tool_policy import request_tool_scope, source_policy


def _finance_chat_response(request, current_user, db, background_tasks):
    if source_policy(request.message) != "auto":
        # Automatic Finance admission fetches external data even without a web tool.
        return None
    current_symbol = getattr(request, "finance_symbol", None)
    intent = (falcon_own_module.finance_intent(request.message, current_symbol=current_symbol)
              if current_symbol else falcon_own_module.finance_intent(request.message))
    if intent is None:
        return None
    from app.finance.dispatch import dispatch_finance_intent
    incognito = bool(getattr(request, "incognito", False))
    owned_chat = None
    if not incognito:
        owned_chat = db.query(Chat).filter_by(id=request.chat_id, username=current_user).first()
        if owned_chat is None:
            raise HTTPException(status_code=404, detail="Chat not found")
    response = dispatch_finance_intent(db, current_user, request.message, intent,
                                      project_id=owned_chat.project_id if owned_chat else None,
                                      incognito=incognito, background_tasks=background_tasks)
    if not incognito:
        save_message(db, current_user, request.chat_id, "user", request.message)
        save_message(db, current_user, request.chat_id, "assistant", response["response"])
    return response


def _provider_error_response(detail: str | None = None) -> dict[str, Any]:
    """Return Falcon's standard response when no AI provider is available."""
    base = (
        "Falcon could not complete this request because no configured "
        "AI provider is currently available. Configure a provider API "
        "key, wait out a rate limit, or restore provider credits and try again."
    )
    if detail and ("rate limit" in detail.lower() or "429" in detail):
        base = (
            "Falcon could not complete this request because the configured "
            "model provider is rate-limited. Wait a moment and try again, or "
            "switch to another configured provider."
        )
    return {
        "response": base,
        "routing": {
            "provider": None,
            "model": None,
        },
    }


def _captured_citations(orchestration: dict[str, Any]) -> list[str]:
    return [item["url"] for item in _captured_sources(orchestration)]


def _captured_sources(orchestration: dict[str, Any]) -> list[dict]:
    """Bounded source receipts from successful tool output, never model URLs."""
    context = orchestration.get("request_context") or {}
    if isinstance(context, dict) and context.get("source_policy", "auto") != "auto":
        return []
    execution = orchestration.get("execution")
    tools = execution.get("tool_results") if isinstance(execution, dict) else None
    if not isinstance(tools, dict):
        return []
    captured = tools.get("web", tools.get("web_search"))
    if (not isinstance(captured, dict) or not isinstance(captured.get("status"), str)
            or captured["status"] not in {"success", "complete", "completed"}):
        return []
    sources = []
    for item in build_research_context(captured)["search_results"]:
        candidate = {**item, "content": item["content"][:320]}
        if len(json.dumps([*sources, candidate])) > 7000:
            continue
        sources.append(candidate)
        if len(sources) == 8:
            break
    return sources


def _prepare_chat_context(
    request: Any,
    current_user: str,
    db: Session,
) -> tuple[list[Any], Any, Any, str, PreparedFalconRequest]:
    """
    Build the common context used by both normal and streaming chat.

    Returns:
        messages:
            Existing conversation history including the newly saved user
            message.

        memories:
            Relevant long-term memories.

        knowledge:
            Relevant uploaded-document knowledge.

        prompt:
            Final prompt passed into Falcon's orchestrator.
    """

    is_incognito = bool(getattr(request, "incognito", False))
    retrieval_policy = source_policy(request.message)

    if is_incognito:
        # Incognito requests use a non-persistent chat id from the client.
        # Nothing from the conversation is written to chat history and no
        # long-term memory is read.
        messages = []
        memories = []
        logger.info("User '%s' sent an incognito message.", current_user)
    else:
        # Save the user message before loading history so the current request
        # becomes part of the context used by the model.
        save_message(
            db=db,
            username=current_user,
            chat_id=request.chat_id,
            role="user",
            message=request.message,
        )

        logger.info(
            "User '%s' sent a message.",
            current_user,
        )

        # Load conversation history.
        messages = load_chat_history(
            db=db,
            username=current_user,
            chat_id=request.chat_id,
        )

        # Retrieve relevant long-term memories.
        memories = [] if retrieval_policy == "files_only" else search_memories(
            current_user,
            request.message,
        )

    # Create an execution plan for the request.
    plan_data = create_plan(request.message)

    logger.info("Execution plan created.")

    # Search the user's uploaded knowledge/documents for normal chats.
    # Incognito stays isolated from persistent personal context.
    if is_incognito:
        knowledge = []
    else:
        try:
            knowledge = search_documents(
                current_user,
                request.message,
            )
        except Exception:
            # Retrieval is useful context, not a reason to fail the entire
            # conversation. The Own Module records that no document evidence
            # was selected and its verifier can lower confidence accordingly.
            logger.exception("Document retrieval failed; continuing without document context.")
            knowledge = []

    project_context = None
    if not is_incognito:
        chat = (
            db.query(Chat)
            .filter(Chat.id == request.chat_id, Chat.username == current_user)
            .first()
        )
        if chat and chat.project_id:
            project = (
                db.query(Project)
                .filter(Project.id == chat.project_id, Project.username == current_user)
                .first()
            )
            if project:
                project_context = {
                    "id": project.id,
                    "name": project.name,
                    "description": project.description,
                    "instructions": project.instructions,
                    "context": project.context_json,
                }

    available_skills = [] if is_incognito else discover_enabled_skills(db, current_user)
    connected_connectors = [] if is_incognito else discover_connected_connectors(db, current_user)
    custom_instructions = ""
    if not is_incognito:
        try:
            custom_instructions = str(
                get_preferences(db, current_user).get("custom_instructions") or ""
            ).strip()
        except Exception:
            logger.exception(
                "Failed to load custom instructions for '%s'; continuing without them.",
                current_user,
            )
            custom_instructions = ""
    system_context = None
    if custom_instructions:
        system_context = {
            "kind": "user_custom_instructions",
            "instructions": custom_instructions,
        }
    routing_analysis = classify_task(request.message)
    capability_selection = select_capabilities(
        request.message,
        routing_analysis,
        enabled_skills=available_skills,
        connected_connectors=connected_connectors,
    )
    work_routing_decision = contextual_work_decision(
        request.message,
        project_context["id"] if project_context else None,
    )
    map_context = resolve_map_context(request.message) if retrieval_policy == "auto" else None
    prepared = falcon_own_module.prepare(
        request.message,
        username=current_user,
        mode=getattr(request, "mode", "chat"),
        requested_provider=getattr(request, "provider", None),
        requested_model=getattr(request, "model", None),
        system=system_context,
        conversation=messages,
        memories=memories,
        documents=knowledge,
        project=project_context,
        finance=resolve_company_context(db, request.finance_symbol) if retrieval_policy == "auto" and getattr(request, "finance_symbol", None) else None,
        news=(resolve_story_context(db, request.news_story_id)
              if retrieval_policy != "files_only" and getattr(request, "news_story_id", None)
              else resolve_news_query_context(db, request.message) if retrieval_policy == "auto" else None),
        extra={
            "legacy_plan": plan_data,
            "web_enabled": bool(getattr(request, "web_enabled", False)),
            "actions": list(getattr(request, "actions", None) or []),
            "incognito": is_incognito,
            "source_policy": retrieval_policy,
            "available_skills": available_skills,
            "connected_connectors": connected_connectors,
            "capability_selection": capability_selection,
            "work_routing_decision": work_routing_decision,
            "maps_context": map_context,
        },
    )

    if retrieval_policy != "auto":
        prepared = replace(prepared, prompt=prepared.prompt + (
            "\nCURRENT USER SOURCE RESTRICTION: " + retrieval_policy + ". "
            "No external retrieval was authorized. Do not imply that live data was checked. "
            "For files_only, ground factual claims only in the supplied document evidence; "
            "if relevant evidence is absent, say so rather than filling gaps from memory.\n"
        ))
    # Incomplete external actions stay in chat until essential fields exist. Ask
    # only for those fields; never invent a booking, application, or purchase.
    if (
        isinstance(work_routing_decision, dict)
        and work_routing_decision.get("reason") == "missing_information"
        and work_routing_decision.get("missing")
    ):
        needed = ", ".join(str(item) for item in work_routing_decision["missing"])
        prepared = replace(prepared, prompt=prepared.prompt + (
            "\nFALCON WORK ADMISSION GATE:\n"
            f"This request looks actionable, but Falcon still needs: {needed}. "
            "Ask only for those essential fields in one short reply. "
            "Do not invent a reservation, application, payment, confirmation number, "
            "or completed side effect. Do not ask for unrelated preferences yet.\n"
        ))
    return messages, memories, knowledge, prepared.prompt, prepared


def _run_orchestration(
    prompt: str,
    current_user: str,
    db: Session,
    request: Any,
) -> dict[str, Any]:
    """Run Falcon's orchestration layer."""

    logger.info("Running Falcon Orchestrator...")

    policy = source_policy(request.message)
    analysis = classify_task(request.message)
    automatic_web = policy == "auto" and "web_search" in analysis.suggested_tools

    # Bind only the raw current request. Context documents/history cannot lift
    # restrictions, nor can a model plan, retry or explicit UI search hint.
    with request_tool_scope(request.message):
        result = orchestrate(
            db=db,
            username=current_user,
            question=request.message,
            mode=getattr(request, "mode", "chat"),
            web_enabled=bool(getattr(request, "web_enabled", False)) or automatic_web,
            actions=list(getattr(request, "actions", None) or []),
        )
    # Classifiers and capability heuristics must not mistake instructions such as
    # "never invent live prices" or retrieved document text for the user's task.
    # Keep the selected Own Module context for final generation, alongside the
    # actual orchestration evidence, rather than feeding that wrapper to planning.
    synthesis = result.get("synthesis_prompt")
    if synthesis:
        result = {**result, "synthesis_prompt": (
            prompt + "\n\nFALCON ORCHESTRATION RESULTS:\n" + str(synthesis)
        )}
    return result


def _persist_completed_chat(
    *,
    request: Any,
    current_user: str,
    db: Session,
    answer: str,
    sources: list[dict] | None = None,
) -> None:
    """
    Persist the completed assistant response and related chat state.
    """

    if bool(getattr(request, "incognito", False)):
        logger.info("Skipping persistence for incognito request from '%s'.", current_user)
        return

    # Save memories generated from the user's message.
    save_memories(
        db=db,
        username=current_user,
        message=request.message,
    )

    # Update the chat title using the first user message.
    update_chat_title(
        db=db,
        username=current_user,
        chat_id=request.chat_id,
        first_message=request.message,
    )

    # Save the final assistant response.
    save_message(
        db=db,
        username=current_user,
        chat_id=request.chat_id,
        role="assistant",
        message=answer,
        sources=sources,
    )


def chat(
    request: Any,
    current_user: str,
    db: Session,
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, Any]:
    """
    Execute a complete Falcon chat request.

    Pipeline:

        commercial checks
        -> user message
        -> history
        -> memories
        -> planner
        -> knowledge
        -> prompt
        -> orchestrator
        -> model router
        -> persistence
        -> usage tracking
    """

    start_time = time.perf_counter()

    # ------------------------------------------------------------------
    # Commercial / account controls
    # ------------------------------------------------------------------

    ensure_personal_organization(
        db,
        current_user,
    )

    try:
        enforce_plan_limit(
            db,
            current_user,
        )
    except PermissionError as exc:
        return {
            "response": str(exc),
            "routing": None,
            "error": "plan_limit",
        }

    finance_response = _finance_chat_response(request, current_user, db, background_tasks)
    if finance_response is not None:
        return finance_response

    try:
        # ------------------------------------------------------------------
        # Build Falcon context
        # ------------------------------------------------------------------

        _, _, _, prompt, prepared = _prepare_chat_context(
            request=request,
            current_user=current_user,
            db=db,
        )

        # ------------------------------------------------------------------
        # Orchestration
        # ------------------------------------------------------------------

        orchestration = _run_orchestration(
            prompt=prompt,
            current_user=current_user,
            db=db,
            request=request,
        )

        routing: dict[str, str | None] | None = None

        # ------------------------------------------------------------------
        # Orchestration failure
        # ------------------------------------------------------------------

        if orchestration.get("error"):
            answer = orchestration.get(
                "message",
                "Falcon could not complete this request.",
            )

        # ------------------------------------------------------------------
        # AI generation
        # ------------------------------------------------------------------

        else:
            try:
                generation_options = falcon_own_module.generation_options(prepared)
                answer, decision = model_router.generate_with_meta(
                    request.message,
                    orchestration["synthesis_prompt"],
                    **generation_options,
                )

                routing = {
                    "provider": decision.provider,
                    "model": decision.model,
                }

            except ProviderError as exc:
                logger.warning(
                    "No AI provider could complete chat request: %s",
                    exc,
                )

                error_payload = _provider_error_response(str(exc))
                answer = error_payload["response"]

                routing = {
                    "provider": None,
                    "model": None,
                }

        verification = falcon_own_module.verify(
            prepared,
            answer=answer,
            execution=orchestration,
            citations=_captured_citations(orchestration),
        )
        answer = falcon_own_module.verification.gate_answer(prepared.analysis, answer, verification)

        logger.info("Falcon generated a response.")

        # ------------------------------------------------------------------
        # Persistence
        # ------------------------------------------------------------------

        _persist_completed_chat(
            request=request,
            current_user=current_user,
            db=db,
            answer=answer,
            sources=_captured_sources(orchestration),
        )

        # ------------------------------------------------------------------
        # Usage tracking
        # ------------------------------------------------------------------

        elapsed = time.perf_counter() - start_time

        record_usage(
            db,
            username=current_user,
            provider=(routing or {}).get("provider"),
            model=(routing or {}).get("model"),
            kind="chat",
            duration_ms=elapsed * 1000,
        )

        logger.info(
            "Request completed in %.2f seconds.",
            elapsed,
        )

        return {
            "response": answer,
            "routing": routing,
            "intelligence": prepared.metadata(),
            "verification": verification.to_dict(),
            "sources": _captured_sources(orchestration),
        }

    except Exception:
        logger.exception(
            "Unexpected error while processing chat request for user '%s'.",
            current_user,
        )

        # Do not expose internal stack traces or implementation details
        # through the API.
        return {
            "response": (
                "Falcon encountered an unexpected error while processing "
                "your request. Please try again."
            ),
            "routing": None,
            "error": "internal_error",
        }


def chat_stream(
    request: Any,
    current_user: str,
    db: Session,
    background_tasks: BackgroundTasks | None = None,
) -> Iterator[str]:
    """
    Streaming version of Falcon chat.

    The streaming path follows the same commercial and processing pipeline
    as normal chat, while yielding model output incrementally.

    A routing metadata frame is emitted before the answer:

        __ROUTE__{"provider":"...","model":"..."}\\n

    This frame is protocol metadata and must not be persisted as part of
    the assistant's answer.
    """

    start_time = time.perf_counter()

    # ------------------------------------------------------------------
    # Commercial / account controls
    # ------------------------------------------------------------------

    try:
        ensure_personal_organization(
            db,
            current_user,
        )

        enforce_plan_limit(
            db,
            current_user,
        )

    except PermissionError as exc:

        # Exception target variables are cleared when Python leaves an
        # ``except`` block.  Capture the user-facing value before returning
        # the lazy generator so it remains available during iteration.
        plan_limit_message = str(exc)

        def _plan_limit_generator() -> Iterator[str]:
            yield plan_limit_message

        return _plan_limit_generator()

    # ------------------------------------------------------------------
    # Prepare common chat context
    # ------------------------------------------------------------------

    finance_response = _finance_chat_response(request, current_user, db, background_tasks)
    if finance_response is not None:
        def _finance_generator():
            if finance_response.get("routing"):
                yield "__ROUTE__" + json.dumps(finance_response["routing"]) + "\n"
            if finance_response.get("workflow_run"):
                yield "__WORKFLOW__" + json.dumps(finance_response["workflow_run"]) + "\n"
            yield finance_response["response"]
        return _finance_generator()

    try:
        _, _, _, prompt, prepared = _prepare_chat_context(
            request=request,
            current_user=current_user,
            db=db,
        )

        # ------------------------------------------------------------------
        # Orchestration
        # ------------------------------------------------------------------

        orchestration = _run_orchestration(
            prompt=prompt,
            current_user=current_user,
            db=db,
            request=request,
        )

    except Exception:
        logger.exception(
            "Failed to prepare streaming chat request for user '%s'.",
            current_user,
        )

        def _preparation_error_generator() -> Iterator[str]:
            yield (
                "Falcon encountered an error while preparing your request. "
                "Please try again."
            )

        return _preparation_error_generator()

    # ------------------------------------------------------------------
    # Orchestration error
    # ------------------------------------------------------------------

    if orchestration.get("error"):

        answer = orchestration.get(
            "message",
            "Falcon could not complete this request.",
        )

        def _orchestration_error_generator() -> Iterator[str]:
            yield answer

            _persist_completed_chat(
                request=request,
                current_user=current_user,
                db=db,
                answer=answer,
            )

            elapsed = time.perf_counter() - start_time

            record_usage(
                db,
                username=current_user,
                provider=None,
                model=None,
                kind="chat",
                duration_ms=elapsed * 1000,
            )

        return _orchestration_error_generator()

    # ------------------------------------------------------------------
    # Model routing
    # ------------------------------------------------------------------

    try:
        generation_options = falcon_own_module.generation_options(prepared)
        decision = model_router.choose(
            request.message,
            preferred=generation_options["provider"],
            domain=generation_options["domain"],
            complexity=generation_options["complexity"],
            profile=generation_options["profile"],
        )

    except ProviderError as exc:
        logger.warning(
            "No AI provider available for streaming request: %s",
            exc,
        )

        answer = _provider_error_response()["response"]

        def _provider_error_generator() -> Iterator[str]:
            yield answer

            _persist_completed_chat(
                request=request,
                current_user=current_user,
                db=db,
                answer=answer,
            )

            elapsed = time.perf_counter() - start_time

            record_usage(
                db,
                username=current_user,
                provider=None,
                model=None,
                kind="chat",
                duration_ms=elapsed * 1000,
            )

        return _provider_error_generator()

    except Exception:
        logger.exception(
            "Unexpected model-routing error for user '%s'.",
            current_user,
        )

        answer = (
            "Falcon could not select an available AI provider. "
            "Please try again."
        )

        def _routing_error_generator() -> Iterator[str]:
            yield answer

            _persist_completed_chat(
                request=request,
                current_user=current_user,
                db=db,
                answer=answer,
            )

            elapsed = time.perf_counter() - start_time

            record_usage(
                db,
                username=current_user,
                provider=None,
                model=None,
                kind="chat",
                duration_ms=elapsed * 1000,
            )

        return _routing_error_generator()

    # ------------------------------------------------------------------
    # Actual streaming generator
    # ------------------------------------------------------------------

    def _generator() -> Iterator[str]:
        collected: list[str] = []
        sources = _captured_sources(orchestration)

        routing_provider: str | None = decision.provider
        routing_model: str | None = generation_options["model"] or decision.model

        # Send routing information to the frontend.
        yield (
            "__ROUTE__"
            + json.dumps(
                {
                    "provider": routing_provider,
                    "model": routing_model,
                }
            )
            + "\n"
        )

        # This final header terminates metadata parsing, even when empty. Model
        # output that resembles protocol markers must remain untrusted text.
        yield "__SOURCES__" + json.dumps(sources) + "\n"

        try:
            # ----------------------------------------------------------
            # Stream model response
            # ----------------------------------------------------------

            for chunk in model_router.stream(
                request.message,
                orchestration["synthesis_prompt"],
                provider=decision.provider,
                model=routing_model,
                domain=generation_options["domain"],
                complexity=generation_options["complexity"],
                profile=generation_options["profile"],
            ):
                if not chunk:
                    continue

                collected.append(chunk)

                if not prepared.analysis.requires_verification:
                    yield chunk

            # ----------------------------------------------------------
            # Streaming completed successfully
            # ----------------------------------------------------------

            full_answer = "".join(collected)

            verification = falcon_own_module.verify(
                prepared,
                answer=full_answer,
                execution=orchestration,
                citations=_captured_citations(orchestration),
            )
            if prepared.analysis.requires_verification:
                full_answer = falcon_own_module.verification.gate_answer(prepared.analysis, full_answer, verification)
                yield full_answer
            logger.info(
                "Falcon verification completed: passed=%s confidence=%.2f",
                verification.passed,
                verification.confidence,
            )

            _persist_completed_chat(
                request=request,
                current_user=current_user,
                db=db,
                answer=full_answer,
                sources=sources,
            )

            elapsed = time.perf_counter() - start_time

            record_usage(
                db,
                username=current_user,
                provider=routing_provider,
                model=routing_model,
                kind="chat",
                duration_ms=elapsed * 1000,
            )

            logger.info(
                "Streaming request completed in %.2f seconds.",
                elapsed,
            )

        except ProviderError as exc:
            logger.warning(
                "Streaming provider failed for user '%s': %s",
                current_user,
                exc,
            )

            # Preserve whatever content was successfully generated before
            # the provider failed.
            partial_answer = "".join(collected) if not prepared.analysis.requires_verification else ""

            if partial_answer:
                fallback_message = (
                    "\n\nFalcon's AI provider stopped responding before "
                    "the response was completed."
                )
                yield fallback_message
                full_answer = partial_answer + fallback_message
            else:
                full_answer = _provider_error_response()["response"]
                yield full_answer

            _persist_completed_chat(
                request=request,
                current_user=current_user,
                db=db,
                answer=full_answer,
                sources=sources,
            )

            elapsed = time.perf_counter() - start_time

            record_usage(
                db,
                username=current_user,
                provider=routing_provider,
                model=routing_model,
                kind="chat",
                duration_ms=elapsed * 1000,
            )

        except Exception:
            logger.exception(
                "Unexpected error during streaming for user '%s'.",
                current_user,
            )

            partial_answer = "".join(collected) if not prepared.analysis.requires_verification else ""

            if partial_answer:
                error_message = (
                    "\n\nFalcon encountered an error while completing "
                    "this response."
                )
                yield error_message
                full_answer = partial_answer + error_message
            else:
                full_answer = (
                    "Falcon encountered an error while generating "
                    "your response. Please try again."
                )
                yield full_answer

            _persist_completed_chat(
                request=request,
                current_user=current_user,
                db=db,
                answer=full_answer,
                sources=sources,
            )

            elapsed = time.perf_counter() - start_time

            record_usage(
                db,
                username=current_user,
                provider=routing_provider,
                model=routing_model,
                kind="chat",
                duration_ms=elapsed * 1000,
            )

    return _generator()
