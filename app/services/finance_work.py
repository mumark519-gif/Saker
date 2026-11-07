"""Finance domain plans and evidence gates for canonical Work; no task runner."""
from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime
from uuid import uuid4

from app.finance.valuation import comparable_company_valuation, discounted_cash_flow
from app.finance.workflow import FINANCE_WORKFLOW, FINANCE_WORKFLOW_CONTRACT_VERSION
from app.intelligence.planning import ExecutionPlan, PlanStep


class FinanceQuotaDeferred(RuntimeError):
    """Safe provider retry signal; never carries provider messages or URLs."""

    def __init__(self, retry_after_seconds: object):
        self.delay_seconds = min(max(retry_after_seconds, 300), 86_400) if type(retry_after_seconds) is int else 300
        super().__init__("Finance provider quota reached.")


def company_plan(goal: str, *, required_artifacts: list[str] | None = None) -> ExecutionPlan:
    outputs = ["spreadsheet", "memo"] if required_artifacts is None else list(dict.fromkeys(required_artifacts))
    if any(kind not in {"spreadsheet", "memo", "report", "document"} for kind in outputs):
        raise ValueError("This Finance workflow supports spreadsheet, memo, report and document outputs; no unsupported output was substituted.")
    steps = [
        PlanStep(id="context", action="Preserve relevant owned source context", kind="context"),
        PlanStep(id="finance", action="Retrieve company evidence and calculate valuation", kind="tool",
                 tool="finance", depends_on=["context"], success_criteria=["Company identity, sources and DCF arithmetic agree"]),
        PlanStep(id="verify_data", action="Verify persisted Finance evidence", kind="verification",
                 depends_on=["finance"]),
    ]
    for index, kind in enumerate(outputs):
        steps.append(PlanStep(id=f"output_{index}", action=f"Create sourced Finance {kind}", kind="artifact",
            tool="finance_workbook" if kind == "spreadsheet" else "finance_memo", artifact_kind=kind,
            depends_on=[steps[-1].id]))
    steps.extend([
        PlanStep(id="verify_outputs", action="Verify generated files and memo provenance", kind="verification",
                 depends_on=[steps[-1].id]),
        PlanStep(id="result", action="Report verified Finance outputs", kind="synthesis",
                 depends_on=["verify_outputs"]),
    ])
    return ExecutionPlan(id=uuid4().hex, goal=goal, domain="finance", steps=steps,
        success_criteria=["Source-attributed analysis and independently verified requested outputs"])


def enqueue_company_work(db, username: str, body, *, original=None, lineage: str = "revision"):
    """Admit a Finance request on Work, committing lineage and checkpoint together."""
    from uuid import NAMESPACE_URL, uuid5

    from fastapi import HTTPException
    from sqlalchemy.exc import IntegrityError

    from app.enterprise.billing.service import require_feature_http
    from app.enterprise.commercial import enforce_plan_limit, get_membership
    from app.finance.workflow import _normalize_comparisons, _normalize_symbol
    from app.models import AgentTask, AuditLogRecord, Project, UsageRecord, WorkJobEvent
    from app.services.task_service import event
    from app.services.work_core import checkpoint, create_job

    if lineage not in {"revision", "retry"}:
        raise ValueError("Unsupported Finance lineage")
    project_id = body.project_id or (original.project_id if original is not None else None)
    if project_id and db.query(Project).filter_by(id=project_id, username=username).first() is None:
        raise HTTPException(404, "Project not found")
    require_feature_http(db, username, "work")
    try:
        enforce_plan_limit(db, username)
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    try:
        primary = _normalize_symbol(body.primary_symbol, "primary_symbol")
        peers = _normalize_comparisons(body.comparison_symbols, primary)
        goal = (body.goal or "").strip() or (
            f"Analyze {primary}, build a valuation model"
            + (f", compare it with {', '.join(peers)}" if peers else "")
            + ", identify risks, and prepare an investment memo."
        )
        if project_id is None:
            project_id = uuid5(NAMESPACE_URL, f"falcon:personal-finance-hub:{username}").hex
            hub = db.get(Project, project_id)
            if hub is None:
                try:
                    with db.begin_nested():
                        hub = Project(id=project_id, username=username, name="Finance",
                                      description="Personal durable financial analyses",
                                      context_json={"purpose": "personal_finance"})
                        db.add(hub)
                        db.flush()
                        db.add(AuditLogRecord(username=username, event="finance.hub.created",
                                              details={"project_id": project_id}))
                except IntegrityError:
                    hub = db.get(Project, project_id)
            if hub is None or hub.username != username:
                raise HTTPException(409, "Personal Finance project is unavailable")
        spec = {"primary_symbol": primary, "comparison_symbols": peers,
                "assumptions": body.assumptions.model_dump(exclude_none=True),
                "artifacts": body.artifacts.model_dump()}
        job = create_job(db, username, project_id, goal, persist=False, finance=spec)
        if original is not None:
            job.plan_json = {**job.plan_json, f"{lineage}_of": original.id}
            payload = {f"{lineage}_run_id": job.id}
            if isinstance(original, AgentTask):
                event(db, original, f"{lineage}_created", "A linked Finance Work run was created.", payload)
            else:
                db.add(WorkJobEvent(job_id=original.id, username=username, event_type=f"{lineage}_created",
                                    message="A linked Finance Work run was created.", payload_json=payload))
        db.flush()
        checkpoint(db, job, persist=False)
        membership = get_membership(db, username)
        db.add(UsageRecord(username=username, organization_id=membership.organization_id if membership else None,
                           provider="falcon", model="falcon-finance", kind="finance_run"))
        db.commit()
        db.refresh(job)
        return job
    except Exception:
        db.rollback()
        raise


def _dated(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


def _finite(value: object, depth: int = 0) -> bool:
    if depth > 40:
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, Mapping):
        return all(_finite(item, depth + 1) for item in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite(item, depth + 1) for item in value)
    return True


def _matches(left: object, right: object) -> bool:
    # Finance audit JSON rounds both inputs and outputs to 12 decimals.
    # Replaying rounded growth rates can introduce tiny accumulated error.
    if type(left) in {int, float} and type(right) in {int, float}:
        return math.isclose(left, right, rel_tol=1e-10, abs_tol=1e-8)
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return left.keys() == right.keys() and all(_matches(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_matches(a, b) for a, b in zip(left, right))
    return type(left) is type(right) and left == right


def verify_company_result(result: object, *, symbol: str | None = None, run_id: str | None = None,
                          request: Mapping | None = None) -> dict:
    """Check observed provenance/arithmetic, not investment merits or licensing."""
    checks = []

    def require(name: str, condition: bool) -> None:
        checks.append({"name": name, "passed": bool(condition)})

    data = result if isinstance(result, Mapping) else {}
    require("Finance workflow contract recorded", data.get("workflow") == FINANCE_WORKFLOW
            and data.get("contract_version") == FINANCE_WORKFLOW_CONTRACT_VERSION
            and data.get("status") == "completed")
    primary = data.get("primary_symbol")
    company = data.get("company") if isinstance(data.get("company"), Mapping) else {}
    overview = company.get("overview") if isinstance(company.get("overview"), Mapping) else {}
    require("Requested company identity matches observed overview", isinstance(primary, str) and bool(primary)
            and company.get("symbol") == primary and overview.get("symbol") == primary
            and (symbol is None or primary == symbol))
    require("Finance generation timestamp recorded", _dated(data.get("generated_at")))
    require("Finance result belongs to this Run", isinstance(data.get("run_id"), str)
            and bool(data["run_id"]) and (run_id is None or data["run_id"] == run_id))
    sources = data.get("sources")
    valid_sources = isinstance(sources, list) and bool(sources) and all(
        isinstance(source, Mapping) and isinstance(source.get("citation_id"), str)
        and bool(source["citation_id"]) and bool(source.get("provider")) and bool(source.get("dataset"))
        and _dated(source.get("retrieved_at")) for source in sources
    )
    require("Source identities and retrieval timestamps recorded", valid_sources)
    require("Source identities are unique", valid_sources
            and len({source["citation_id"] for source in sources}) == len(sources))
    require("Observed financial numbers are finite", _finite(data))
    assumptions = data.get("assumptions") if isinstance(data.get("assumptions"), Mapping) else {}
    if request is not None:
        supplied = request.get("assumptions") or {}
        require("Requested comparison companies and goal are retained",
                _matches(data.get("comparison_symbols"), request.get("comparison_symbols", []))
                and data.get("goal") == request.get("goal"))
        require("Requested scalar and forecast assumptions are retained", isinstance(supplied, Mapping)
                and all(_matches(value, assumptions.get(key)) for key, value in supplied.items()
                        if key != "fcff_components" and value is not None))
        if isinstance(supplied, Mapping) and supplied.get("fcff_components") is not None:
            from app.finance.workflow import _calculate_analyst_fcff

            replayed_fcff = None
            try:
                value, replayed_fcff = _calculate_analyst_fcff(
                    supplied["fcff_components"], assumptions.get("currency"),
                    datetime.fromisoformat(data["generated_at"].replace("Z", "+00:00")),
                )
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
            require("Requested analyst FCFF components reproduce with recorded provenance",
                    replayed_fcff is not None and _matches(replayed_fcff, assumptions.get("fcff_calculation"))
                    and _matches(value, assumptions.get("base_free_cash_flow")))
    analysis = data.get("analysis") if isinstance(data.get("analysis"), Mapping) else {}
    dcf = analysis.get("dcf")
    if isinstance(dcf, Mapping) and dcf.get("analysis_type") == "discounted_cash_flow":
        inputs = dcf.get("inputs")
        input_map = {"base_free_cash_flow": "base_free_cash_flow", "growth_rates": "forecast_growth_rates",
                     "discount_rate": "discount_rate", "terminal_growth_rate": "terminal_growth_rate",
                     "net_debt": "net_debt", "shares_outstanding": "shares_outstanding",
                     "cash_flow_basis": "base_free_cash_flow_basis"}
        require("DCF uses the recorded resolved assumptions", isinstance(inputs, Mapping)
                and all(_matches(inputs.get(key), assumptions.get(value)) for key, value in input_map.items()))
        replayed = None
        if isinstance(inputs, Mapping):
            try:
                replayed = discounted_cash_flow(**{key: value for key, value in inputs.items()
                                                  if key != "rate_convention"})
            except (TypeError, ValueError, OverflowError):
                pass
        require("DCF scenarios and sensitivity reproduce from recorded inputs",
                replayed is not None and _matches(replayed["outputs"], dcf.get("outputs")))
    else:
        require("Unavailable DCF is explicitly disclosed", isinstance(dcf, Mapping)
                and dcf.get("status") == "unavailable" and bool(dcf.get("reason")))
    comps = analysis.get("comparables")
    if isinstance(comps, Mapping) and comps.get("analysis_type") == "comparable_company_valuation":
        replayed = None
        if isinstance(comps.get("inputs"), Mapping):
            try:
                replayed = comparable_company_valuation(**comps["inputs"])
            except (TypeError, ValueError, OverflowError):
                pass
        require("Comparable valuation reproduces from recorded inputs", replayed is not None
                and _matches(replayed["outputs"], comps.get("outputs")))
    else:
        require("Unavailable comparable valuation is explicitly disclosed", isinstance(comps, Mapping)
                and comps.get("status") == "unavailable" and bool(comps.get("reason")))
    memo = data.get("memo")
    require("Investment memo has attributable sections", isinstance(memo, Mapping)
            and isinstance(memo.get("sections"), list) and bool(memo["sections"]))
    return {"verified": all(item["passed"] for item in checks), "checks": checks}


def memo_markdown(result: Mapping) -> str:
    """Render the existing Finance memo, preserving limitations and sources."""
    memo = result["memo"]
    lines = [f"# {memo.get('title') or 'Falcon investment memo'}",
             str(memo.get("summary") or ""), f"Generated: {result['generated_at']}",
             f"Source date context: {result.get('as_of') or 'unavailable'}"]
    for section in memo["sections"]:
        lines.append(f"\n## {section.get('heading') or 'Analysis'}")
        lines.extend(str(item) for item in section.get("content") or [])
    lines.append("\n## Sources")
    for source in result["sources"]:
        lines.append(f"- {source['citation_id']}: {source.get('title') or source['dataset']} "
                     f"({source['provider']}); retrieved {source['retrieved_at']}; "
                     f"as of {source.get('as_of') or 'unavailable'}; {source.get('url') or 'provider API response'}")
    lines.append("\n## Limitations")
    lines.extend(f"- {warning}" for warning in result.get("warnings") or [])
    lines.append("Verification confirms recorded provenance and reproducible calculations, not investment advice, "
                 "independently verified unlevered cash flow, or real-time market-data coverage.")
    return "\n\n".join(lines)
