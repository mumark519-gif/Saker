from __future__ import annotations

import hashlib
import hmac
import json
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import literal, select, union_all
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.auth import get_current_user
from app.core.settings import settings
from app.database import get_db
from app.finance.business import analyze_budget, analyze_unit_economics, forecast_cash_flow
from app.finance.contracts import CompanyAnalysisRequest
from app.finance.contracts import FcffComponents as FcffComponents
from app.finance.contracts import FinanceArtifactRequest as FinanceArtifactRequest
from app.finance.contracts import FinanceAssumptions as FinanceAssumptions
from app.finance.data import (
    AssetType,
    FinanceDataAuthenticationError,
    FinanceDataError,
    FinanceDataNotFoundError,
    FinanceDataRateLimitError,
    FinanceDataUnavailableError,
    FinanceDataValidationError,
    create_finance_data_provider,
)
from app.finance.data.sec_edgar import DEFAULT_SEC_FACT_CONCEPTS, company_facts, recent_filings
from app.finance.fixed_income import analyze_fixed_rate_bond
from app.finance.portfolio import analyze_portfolio
from app.finance.portfolio_market import analyze_market_portfolio, render_market_portfolio_report
from app.finance.portfolio_workbook import create_portfolio_workbook
from app.finance.real_estate import analyze_income_property
from app.finance.workflow import FINANCE_WORKFLOW
from app.models import (
    AgentTask,
    AgentTaskEvent,
    AuditLogRecord,
    FinanceCalculationRecord,
    FinanceCompanyEntity,
    NewsStory,
    NewsStoryCompanyMention,
    Project,
)
from app.services.artifact_storage import artifact_metadata, fetch_generated_artifact, user_artifact_root
from app.services.company_entities import mentions_for_stories, register_company
from app.services.finance_projection import finance_jobs, project_finance_run
from app.services.news_service import serialize_story
from app.services.task_service import event

router = APIRouter(prefix="/finance", tags=["finance"])
FINANCE_RUN_STALE_AFTER = timedelta(hours=1)


class PortfolioHolding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    weight: float
    returns: list[float] = Field(min_length=1, max_length=5000)


class PortfolioAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holdings: list[PortfolioHolding] = Field(min_length=1, max_length=500)
    periods_per_year: int = Field(default=252, ge=1, le=366)
    risk_free_rate: float = Field(default=0.0, ge=-1, le=1)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    normalize_weights: bool = False
    scenarios: list["PortfolioScenario"] = Field(default_factory=list, max_length=12)


class PortfolioScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    shocks: dict[str, float] = Field(min_length=1, max_length=500)


class MarketPortfolioHolding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=32)
    weight: float = Field(ge=-10, le=10)


class MarketPortfolioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holdings: list[MarketPortfolioHolding] = Field(min_length=1, max_length=20)
    weeks: int = Field(default=52, ge=8, le=260)
    risk_free_rate: float = Field(default=0, ge=-1, le=1)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    normalize_weights: bool = False
    scenarios: list[PortfolioScenario] = Field(default_factory=list, max_length=12)


class CashFlowPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: str = Field(min_length=1, max_length=100)
    revenue: float = Field(default=0, ge=0)
    other_inflows: float = Field(default=0, ge=0)
    cost_of_goods_sold: float = Field(default=0, ge=0)
    operating_expenses: float = Field(default=0, ge=0)
    capital_expenditures: float = Field(default=0, ge=0)
    debt_service: float = Field(default=0, ge=0)
    taxes: float = Field(default=0, ge=0)
    other_outflows: float = Field(default=0, ge=0)


class CashFlowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opening_cash: float
    periods: list[CashFlowPeriod] = Field(min_length=1, max_length=240)
    periods_per_year: int = Field(default=12, ge=1, le=366)


class BudgetCategory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    category_type: str = Field(pattern="^(revenue|expense|other)$")
    budget: float
    actual: float
    favorable_when: str | None = Field(default=None, pattern="^(higher|lower)$")


class BudgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: list[BudgetCategory] = Field(min_length=1, max_length=500)
    materiality_threshold: float = Field(default=0.10, ge=0, le=10)


class UnitEconomicsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selling_price_per_unit: float = Field(ge=0)
    variable_cost_per_unit: float = Field(ge=0)
    fixed_costs: float = Field(ge=0)
    expected_units: float = Field(ge=0)
    customer_acquisition_cost: float | None = Field(default=None, ge=0)
    customer_lifetime_units: float = Field(default=1, gt=0)


class RealEstateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purchase_price: float = Field(gt=0)
    monthly_rent: float = Field(ge=0)
    vacancy_rate: float = Field(default=0.05, ge=0, le=1)
    annual_operating_expenses: float = Field(ge=0)
    annual_capex_reserve: float = Field(default=0, ge=0)
    loan_amount: float = Field(default=0, ge=0)
    annual_interest_rate: float = Field(default=0, ge=0, le=1)
    loan_term_years: int = Field(default=30, ge=1, le=100)


class FixedRateBondRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    face_value: float = Field(gt=0)
    annual_coupon_rate: float = Field(ge=0, le=5)
    years_to_maturity: float = Field(gt=0, le=100)
    annual_yield: float = Field(gt=-1, le=5)
    payments_per_year: int = Field(default=2)


class CalculationSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_type: str = Field(max_length=80)
    inputs: dict[str, Any]


def _calculation_metadata(row: FinanceCalculationRecord, *, report: bool = False) -> dict[str, Any]:
    name = f"portfolio-report-{row.id}.md" if report else f"calculation-{row.id}.json"
    try:
        payload = row.report_markdown if report else json.dumps(row.record_json, allow_nan=False, ensure_ascii=False)
    except (TypeError, ValueError):
        # Keep the library entry visible so its integrity failure can be shown.
        payload = ""
    return {
        "artifact_id": f"portfolio-report-{row.id}" if report else f"calculation-{row.id}",
        "name": name,
        "type": "document" if report else "file",
        "size_bytes": len(payload.encode("utf-8")),
        "created_at": row.created_at.replace(tzinfo=row.created_at.tzinfo or timezone.utc).timestamp(),
        "download": f"/api/v1/finance/calculations/{row.id}/{'report' if report else 'download'}",
    }


def _portfolio_workbook_metadata(row: FinanceCalculationRecord) -> dict[str, Any] | None:
    if row.analysis_type not in {"portfolio_analysis", "market_portfolio_analysis"}:
        return None
    record = row.record_json
    holdings = record.get("inputs", {}).get("holdings", [])
    observations = record.get("outputs", {}).get("observation_count", 0)
    if not 1 <= len(holdings) <= 100 or not 1 <= observations <= 500:
        return None
    return {
        "artifact_id": f"portfolio-workbook-{row.id}",
        "name": f"portfolio-model-{row.id}.xlsx",
        "type": "spreadsheet",
        "download": f"/api/v1/finance/calculations/{row.id}/workbook",
    }


def _persist_calculation(
    db: Session, username: str, result: dict[str, Any], content: str,
    report: str | None = None,
) -> FinanceCalculationRecord:
    row = FinanceCalculationRecord(
        id=uuid.uuid4().hex, username=username, analysis_type=result["analysis_type"],
        record_json=json.loads(content), report_markdown=report,
    )
    db.add(row)
    canonical_record = json.dumps(row.record_json, sort_keys=True, separators=(",", ":"),
                                  allow_nan=False, ensure_ascii=False).encode("utf-8")
    details = {"calculation_id": row.id, "analysis_type": row.analysis_type,
               "record_sha256": hashlib.sha256(canonical_record).hexdigest(),
               "record_size_bytes": len(canonical_record)}
    if report is not None:
        details["report_sha256"] = hashlib.sha256(report.encode("utf-8")).hexdigest()
    db.add(AuditLogRecord(
        username=username,
        event="finance.calculation.created",
        details=details,
    ))
    try:
        db.commit()
        db.refresh(row)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "Calculation storage is temporarily unavailable") from exc
    return row


def _calculation_audit(db: Session, row: FinanceCalculationRecord) -> AuditLogRecord | None:
    return (db.query(AuditLogRecord).filter(
        AuditLogRecord.username == row.username,
        AuditLogRecord.event == "finance.calculation.created",
        AuditLogRecord.details["calculation_id"].as_string() == row.id,
    ).order_by(AuditLogRecord.id.desc()).first())


def _calculation_audits(db: Session, username: str, ids: list[str]) -> dict[str, AuditLogRecord]:
    if not ids:
        return {}
    events = (db.query(AuditLogRecord).filter(
        AuditLogRecord.username == username,
        AuditLogRecord.event == "finance.calculation.created",
        AuditLogRecord.details["calculation_id"].as_string().in_(ids),
    ).order_by(AuditLogRecord.id.desc()).all())
    audits: dict[str, AuditLogRecord] = {}
    for audit in events:
        calculation_id = (audit.details or {}).get("calculation_id")
        if calculation_id in ids and calculation_id not in audits:
            audits[calculation_id] = audit
    return audits


def _calculation_integrity(row: FinanceCalculationRecord, audit: AuditLogRecord | None) -> str:
    if audit is None:
        return "legacy_unverified"
    try:
        canonical = json.dumps(row.record_json, sort_keys=True, separators=(",", ":"),
                               allow_nan=False, ensure_ascii=False).encode("utf-8")
        details = audit.details or {}
        if (details.get("record_sha256") != hashlib.sha256(canonical).hexdigest()
                or details.get("record_size_bytes") != len(canonical)
                or details.get("analysis_type") != row.analysis_type):
            return "integrity_failed"
        if (row.report_markdown is None) != ("report_sha256" not in details):
            return "integrity_failed"
        if row.report_markdown is not None and details.get("report_sha256") != hashlib.sha256(
            row.report_markdown.encode("utf-8")
        ).hexdigest():
            return "integrity_failed"
    except (TypeError, ValueError, AttributeError):
        return "integrity_failed"
    return "verified"


def _durable_analysis(db: Session, username: str, result: dict[str, Any]) -> dict[str, Any]:
    """Save an executed Finance calculation before returning it to the user."""
    content = json.dumps(result, allow_nan=False, ensure_ascii=False, indent=2)
    if len(content.encode("utf-8")) > 8 * 1024 * 1024:
        raise HTTPException(413, "Calculation record exceeds 8 MB")
    row = _persist_calculation(db, username, result, content)
    return {**result, "artifact": _calculation_metadata(row),
            **({"workbook_artifact": _portfolio_workbook_metadata(row)} if _portfolio_workbook_metadata(row) else {})}


@router.get("/calculations/{calculation_id}/download")
def download_calculation(
    calculation_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    row = db.query(FinanceCalculationRecord).filter_by(id=calculation_id, username=current_user).first()
    if row is None:
        raise HTTPException(404, "Calculation not found")
    integrity = _calculation_integrity(row, _calculation_audit(db, row))
    if integrity == "integrity_failed":
        raise HTTPException(409, "Saved calculation integrity check failed")
    return Response(
        json.dumps(row.record_json, allow_nan=False, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="calculation-{row.id}.json"',
                 "X-Calculation-Integrity": integrity},
    )


@router.get("/calculations/{calculation_id}/report")
def download_calculation_report(
    calculation_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    row = db.query(FinanceCalculationRecord).filter_by(id=calculation_id, username=current_user).first()
    if row is None or row.report_markdown is None:
        raise HTTPException(404, "Portfolio report not found")
    integrity = _calculation_integrity(row, _calculation_audit(db, row))
    if integrity == "integrity_failed":
        raise HTTPException(409, "Saved calculation integrity check failed")
    return Response(
        row.report_markdown, media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="portfolio-report-{row.id}.md"',
                 "X-Calculation-Integrity": integrity},
    )


@router.get("/calculations/{calculation_id}/workbook")
def download_calculation_workbook(
    calculation_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db),
):
    row = db.query(FinanceCalculationRecord).filter_by(id=calculation_id, username=current_user).first()
    if row is None or _portfolio_workbook_metadata(row) is None:
        raise HTTPException(404, "Portfolio workbook not found")
    integrity = _calculation_integrity(row, _calculation_audit(db, row))
    if integrity == "integrity_failed":
        raise HTTPException(409, "Saved calculation integrity check failed")
    try:
        workbook = create_portfolio_workbook(row.record_json)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, "Saved portfolio calculation cannot be exported as a workbook") from exc
    return Response(
        workbook,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="portfolio-model-{row.id}.xlsx"',
                 "X-Calculation-Integrity": integrity},
    )


@router.get("/calculations")
def list_calculations(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    root = user_artifact_root(current_user)
    rows = (
        db.query(FinanceCalculationRecord)
        .filter(FinanceCalculationRecord.username == current_user)
        .order_by(FinanceCalculationRecord.created_at.desc(), FinanceCalculationRecord.id.desc())
        .limit(100)
        .all()
    )
    audits = _calculation_audits(db, current_user, [row.id for row in rows])
    calculations: list[dict[str, Any]] = []
    for row in rows:
        integrity = _calculation_integrity(row, audits.get(row.id))
        item = {**_calculation_metadata(row), "status": "ready" if integrity != "integrity_failed" else "integrity_failed",
                "integrity": integrity}
        if integrity == "integrity_failed":
            item["error"] = "This saved calculation failed its audit integrity check."
        else:
            item["record"] = row.record_json
            if row.report_markdown:
                item["report_artifact"] = _calculation_metadata(row, report=True)
            workbook = _portfolio_workbook_metadata(row)
            if workbook:
                item["workbook_artifact"] = workbook
        calculations.append(item)
    try:
        candidates = sorted(
            root.glob("calculation-*.json"),
            key=lambda candidate: candidate.stat().st_mtime,
            reverse=True,
        )[:100]
    except OSError as exc:
        raise HTTPException(503, "Calculation library is temporarily unavailable") from exc

    for path in candidates:
        try:
            resolved = path.resolve(strict=True)
            if root not in resolved.parents or not resolved.is_file():
                continue
            metadata = artifact_metadata(resolved)
            if metadata["size_bytes"] > 8 * 1024 * 1024:
                raise ValueError("record is too large")
            record = json.loads(resolved.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or not all(
                isinstance(record.get(field), expected)
                for field, expected in {
                    "analysis_type": str,
                    "inputs": dict,
                    "outputs": dict,
                    "formulas": list,
                    "warnings": list,
                    "calculation_trace": list,
                }.items()
            ):
                raise ValueError("record has an invalid schema")
            report_path = root / f"portfolio-report-{resolved.stem.removeprefix('calculation-')}.md"
            report_metadata = {"report_artifact": artifact_metadata(report_path)} if report_path.is_file() else {}
            calculations.append({**metadata, "status": "ready", "integrity": "legacy_unverified",
                                 "record": record, **report_metadata})
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            try:
                metadata = artifact_metadata(path)
            except OSError:
                continue
            calculations.append({
                **metadata,
                "status": "unreadable",
                "error": "This calculation record could not be read safely.",
            })
    calculations.sort(key=lambda item: (item["created_at"], item["artifact_id"]), reverse=True)
    return {"calculations": calculations[:100]}


@router.post("/calculations", status_code=201)
def save_calculation(body: CalculationSaveRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    engines = {
        "income_property_underwriting": (RealEstateRequest, analyze_income_property),
        "fixed_rate_bond": (FixedRateBondRequest, analyze_fixed_rate_bond),
        "portfolio_analysis": (PortfolioAnalysisRequest, analyze_portfolio),
        "cash_flow_forecast": (CashFlowRequest, forecast_cash_flow),
        "budget_variance": (BudgetRequest, analyze_budget),
        "unit_economics": (UnitEconomicsRequest, analyze_unit_economics),
    }
    if body.analysis_type not in engines:
        raise HTTPException(422, "Unsupported calculation type")
    schema, engine = engines[body.analysis_type]
    try:
        # Audit inputs may include derived metadata; recalculate only from model inputs.
        submitted_inputs = {key: value for key, value in body.inputs.items() if key in schema.model_fields}
        if body.analysis_type == "portfolio_analysis" and isinstance(submitted_inputs.get("holdings"), list):
            submitted_inputs["holdings"] = [
                {key: value for key, value in holding.items() if key in PortfolioHolding.model_fields}
                if isinstance(holding, dict) else holding
                for holding in submitted_inputs["holdings"]
            ]
        if body.analysis_type == "portfolio_analysis" and isinstance(submitted_inputs.get("scenarios"), list):
            submitted_inputs["scenarios"] = [
                {key: value for key, value in scenario.items() if key in PortfolioScenario.model_fields}
                if isinstance(scenario, dict) else scenario
                for scenario in submitted_inputs["scenarios"]
            ]
        values = schema.model_validate(submitted_inputs)
        result = engine(**values.model_dump(exclude_none=True))
        content = json.dumps(result, allow_nan=False, ensure_ascii=False, indent=2)
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, "Invalid calculation inputs") from exc
    if len(content.encode("utf-8")) > 8 * 1024 * 1024:
        raise HTTPException(413, "Calculation record exceeds 8 MB")
    row = _persist_calculation(db, current_user, result, content)
    return {**_calculation_metadata(row), **({"workbook_artifact": _portfolio_workbook_metadata(row)} if _portfolio_workbook_metadata(row) else {})}


def _serialize_task(task: AgentTask, events: list[AgentTaskEvent] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": task.id,
        "goal": task.goal,
        "status": task.status,
        "stalled": _is_stalled_finance_run(task),
        "project_id": task.project_id,
        "retry_of": (task.input_json or {}).get("retry_of"),
        "retry_after": task.retry_after,
        "retry_count": task.retry_count,
        "revision_of": (task.input_json or {}).get("revision_of"),
        "output": task.output_json,
        "error": task.error,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
        "events": [],
    }
    if events is not None:
        result["events"] = [
            {
                "type": item.event_type,
                "message": item.message,
                "payload": item.payload,
                "created_at": item.created_at,
            }
            for item in events
        ]
    return result


def _is_stalled_finance_run(task: AgentTask) -> bool:
    if task.status != "running":
        return False
    last_activity = task.updated_at or task.started_at
    if last_activity is None:
        return False
    if last_activity.tzinfo is None:
        last_activity = last_activity.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - last_activity >= FINANCE_RUN_STALE_AFTER


@router.post("/runs")
def create_company_analysis_run(
    body: CompanyAnalysisRequest,
    background_tasks: BackgroundTasks,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.project_id:
        project = (
            db.query(Project)
            .filter(Project.id == body.project_id, Project.username == current_user)
            .first()
        )
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
    primary = body.primary_symbol.strip().upper()
    from app.models import WorkJob
    from app.services.finance_work import enqueue_company_work

    original = None
    if body.revision_of:
        original = finance_jobs(db, current_user).filter(WorkJob.id == body.revision_of).with_for_update().first()
        if original is not None:
            previous = project_finance_run(db, original)
            previous_symbol = previous["primary_symbol"]
            previous_status = previous["status"]
        else:
            original = db.query(AgentTask).filter_by(id=body.revision_of, username=current_user).with_for_update().first()
            if not original or (original.input_json or {}).get("workflow") != FINANCE_WORKFLOW:
                raise HTTPException(status_code=404, detail="Finance run not found")
            previous_symbol = (original.input_json or {}).get("primary_symbol")
            previous_status = original.status
        if previous_status != "completed":
            raise HTTPException(status_code=409, detail="Only completed Finance runs can be revised")
        if previous_symbol != primary:
            raise HTTPException(status_code=422, detail="A Finance revision must retain its primary symbol")
    try:
        job = enqueue_company_work(db, current_user, body, original=original)
    except ValueError as exc:
        raise HTTPException(422, "Invalid Finance run inputs") from exc
    return project_finance_run(db, job)


@router.get("/runs")
def list_company_analysis_runs(
    offset: int = Query(0, ge=0, le=1_000_000),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    legacy = (
        select(AgentTask.id.label("id"), AgentTask.created_at.label("created_at"), literal("legacy").label("source"))
        .filter(
            AgentTask.username == current_user,
            AgentTask.input_json["workflow"].as_string() == FINANCE_WORKFLOW,
        )
    )
    from app.models import WorkJob

    canonical = finance_jobs(db, current_user).with_entities(
        WorkJob.id.label("id"), WorkJob.created_at.label("created_at"), literal("work").label("source"),
    ).statement
    combined = union_all(legacy, canonical).subquery()
    page = db.execute(select(combined).order_by(
        combined.c.created_at.desc(), combined.c.id.desc(), combined.c.source.desc(),
    ).offset(offset).limit(100)).all()
    legacy_ids = [row.id for row in page if row.source == "legacy"]
    work_ids = [row.id for row in page if row.source == "work"]
    tasks = {task.id: task for task in db.query(AgentTask).filter(
        AgentTask.username == current_user, AgentTask.id.in_(legacy_ids),
    ).all()} if legacy_ids else {}
    jobs = {job.id: job for job in finance_jobs(db, current_user).filter(WorkJob.id.in_(work_ids)).all()} if work_ids else {}
    return [_serialize_task(tasks[row.id]) if row.source == "legacy" else project_finance_run(db, jobs[row.id])
            for row in page if row.id in (tasks if row.source == "legacy" else jobs)]


@router.get("/runs/{run_id}")
def get_company_analysis_run(
    run_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.models import WorkJob

    job = finance_jobs(db, current_user).filter(WorkJob.id == run_id).first()
    if job is not None:
        return project_finance_run(db, job, detail=True)
    task = (
        db.query(AgentTask)
        .filter(AgentTask.id == run_id, AgentTask.username == current_user)
        .first()
    )
    if not task or (task.input_json or {}).get("workflow") != FINANCE_WORKFLOW:
        raise HTTPException(status_code=404, detail="Finance run not found")
    events = (
        db.query(AgentTaskEvent)
        .filter(AgentTaskEvent.task_id == run_id, AgentTaskEvent.username == current_user)
        .order_by(AgentTaskEvent.id)
        .all()
    )
    return _serialize_task(task, events)


@router.post("/runs/{run_id}/retry")
def retry_company_analysis_run(
    run_id: str,
    background_tasks: BackgroundTasks,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.enterprise.billing.service import require_feature_http
    from app.models import WorkJob
    from app.services.finance_work import enqueue_company_work
    from app.services.work_core import resume_job

    job = finance_jobs(db, current_user).filter(WorkJob.id == run_id).first()
    if job is not None:
        require_feature_http(db, current_user, "work")
        if job.status not in {"failed", "blocked"}:
            raise HTTPException(409, "Only failed or blocked Finance Work runs can be retried. Use Work controls for pause/resume.")
        return project_finance_run(db, resume_job(db, job, execute=False), detail=True)
    original = (
        db.query(AgentTask)
        .filter(AgentTask.id == run_id, AgentTask.username == current_user)
        .with_for_update()
        .first()
    )
    if not original or (original.input_json or {}).get("workflow") != FINANCE_WORKFLOW:
        raise HTTPException(status_code=404, detail="Finance run not found")
    require_feature_http(db, current_user, "work")
    if original.status not in {"failed", "running"} or (
        original.status == "running" and not _is_stalled_finance_run(original)
    ):
        raise HTTPException(status_code=409, detail="Only failed or stalled Finance runs can be retried")
    if original.project_id and not (
        db.query(Project)
        .filter(Project.id == original.project_id, Project.username == current_user)
        .first()
    ):
        raise HTTPException(status_code=409, detail="Finance run project is no longer available")
    existing = (
        db.query(AgentTask)
        .filter(
            AgentTask.username == current_user,
            AgentTask.input_json["workflow"].as_string() == FINANCE_WORKFLOW,
            AgentTask.input_json["retry_of"].as_string() == original.id,
        )
        .order_by(AgentTask.created_at.asc(), AgentTask.id.asc())
        .first()
    )
    if existing:
        return _serialize_task(existing)
    existing_work = finance_jobs(db, current_user).filter(
        WorkJob.plan_json["retry_of"].as_string() == original.id,
    ).order_by(WorkJob.created_at.asc(), WorkJob.id.asc()).first()
    if existing_work:
        return project_finance_run(db, existing_work)
    if original.status == "running":
        last_activity = original.updated_at or original.started_at
        changed = (
            db.query(AgentTask)
            .filter(
                AgentTask.id == original.id,
                AgentTask.username == current_user,
                AgentTask.status == "running",
                AgentTask.updated_at == original.updated_at,
            )
            .update(
                {
                    "status": "failed",
                    "error": "Finance run stopped reporting progress. A retry was requested after the stale-run window.",
                    "finished_at": datetime.now(timezone.utc),
                    "updated_at": datetime.now(timezone.utc),
                },
                synchronize_session=False,
            )
        )
        if not changed:
            db.rollback()
            raise HTTPException(status_code=409, detail="Finance run changed while recovering; refresh and retry")
        event(
            db, original, "stalled",
            "Finance run stopped reporting progress and was marked failed before retry.",
            {"last_activity_at": last_activity.isoformat() if last_activity else None},
        )
    try:
        inputs = original.input_json or {}
        request = CompanyAnalysisRequest(
            primary_symbol=inputs.get("primary_symbol"), comparison_symbols=inputs.get("comparison_symbols", []),
            goal=original.goal, project_id=original.project_id, assumptions=inputs.get("assumptions") or {},
            artifacts=inputs.get("artifacts") or {"spreadsheet": True, "memo": True},
        )
        retry = enqueue_company_work(db, current_user, request, original=original, lineage="retry")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, "Stored Finance inputs cannot be retried safely") from exc
    return project_finance_run(db, retry)


@router.get("/runs/{run_id}/artifacts/{filename}")
def download_finance_run_artifact(
    run_id: str,
    filename: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = (
        db.query(AgentTask)
        .filter(AgentTask.id == run_id, AgentTask.username == current_user)
        .first()
    )
    if not task or (task.input_json or {}).get("workflow") != FINANCE_WORKFLOW:
        raise HTTPException(status_code=404, detail="Finance artifact not found")
    if Path(filename).name != filename:
        raise HTTPException(status_code=404, detail="Finance artifact not found")
    output = task.output_json if isinstance(task.output_json, dict) else {}
    matching = [
        item for item in (output.get("artifacts") or [])
        if isinstance(item, dict) and item.get("name") == filename
    ]
    if len(matching) != 1:
        raise HTTPException(status_code=404, detail="Finance artifact not found")
    expected_hash = matching[0].get("sha256")
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise HTTPException(status_code=409, detail="Finance artifact integrity metadata is unavailable")
    storage_key = matching[0].get("storage_key")
    temporary = False
    if isinstance(storage_key, str):
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix) as downloaded:
            path = Path(downloaded.name)
        temporary = True
        try:
            fetch_generated_artifact(storage_key, path, current_user, filename)
        except ValueError as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(status_code=404, detail="Finance artifact not found") from exc
        except Exception as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail="Finance artifact storage is unavailable") from exc
    else:
        root = user_artifact_root(current_user)
        try:
            path = (root / filename).resolve(strict=True)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Finance artifact not found") from exc
        if root not in path.parents or not path.is_file():
            raise HTTPException(status_code=404, detail="Finance artifact not found")
    try:
        digest = hashlib.sha256()
        with path.open("rb") as artifact:
            for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
                digest.update(chunk)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Finance artifact not found") from exc
    except OSError as exc:
        if temporary:
            path.unlink(missing_ok=True)
        raise HTTPException(status_code=503, detail="Finance artifact storage is unavailable") from exc
    if not hmac.compare_digest(digest.hexdigest(), expected_hash):
        if temporary:
            path.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail="Finance artifact integrity check failed")
    return FileResponse(
        path, filename=filename, headers={"X-Artifact-SHA256": expected_hash},
        background=BackgroundTask(lambda: path.unlink(missing_ok=True)) if temporary else None,
    )


@router.post("/portfolio/analyze")
def analyze_portfolio_request(
    body: PortfolioAnalysisRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        result = analyze_portfolio(
            holdings=[holding.model_dump() for holding in body.holdings],
            periods_per_year=body.periods_per_year,
            risk_free_rate=body.risk_free_rate,
            confidence_level=body.confidence_level,
            normalize_weights=body.normalize_weights,
            scenarios=[scenario.model_dump() for scenario in body.scenarios],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _durable_analysis(db, current_user, result)


@router.post("/portfolio/analyze-market")
def analyze_market_portfolio_request(
    body: MarketPortfolioRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = _provider_call(lambda provider: analyze_market_portfolio(
        provider, holdings=[holding.model_dump() for holding in body.holdings],
        weeks=body.weeks, risk_free_rate=body.risk_free_rate,
        confidence_level=body.confidence_level, normalize_weights=body.normalize_weights,
        scenarios=[scenario.model_dump() for scenario in body.scenarios],
    ))
    content = json.dumps(result, allow_nan=False, ensure_ascii=False, indent=2)
    report = render_market_portfolio_report(result)
    if len(content.encode("utf-8")) > 8 * 1024 * 1024:
        raise HTTPException(413, "Calculation record exceeds 8 MB")
    row = _persist_calculation(db, current_user, result, content, report)
    return {**result, "artifact": _calculation_metadata(row), "report_artifact": _calculation_metadata(row, report=True),
            "workbook_artifact": _portfolio_workbook_metadata(row)}


@router.post("/cash-flow/forecast")
def cash_flow_forecast(body: CashFlowRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        result = forecast_cash_flow(opening_cash=body.opening_cash,
                                    periods=[period.model_dump() for period in body.periods],
                                    periods_per_year=body.periods_per_year)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _durable_analysis(db, current_user, result)


@router.post("/budget/analyze")
def budget_analysis(body: BudgetRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        result = analyze_budget(categories=[category.model_dump(exclude_none=True) for category in body.categories],
                                materiality_threshold=body.materiality_threshold)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _durable_analysis(db, current_user, result)


@router.post("/business/unit-economics")
def unit_economics(body: UnitEconomicsRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return _durable_analysis(db, current_user, analyze_unit_economics(**body.model_dump()))


@router.post("/real-estate/analyze")
def real_estate_analysis(body: RealEstateRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        result = analyze_income_property(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _durable_analysis(db, current_user, result)


@router.post("/fixed-income/bond/analyze")
def fixed_rate_bond_analysis(body: FixedRateBondRequest, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        result = analyze_fixed_rate_bond(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _durable_analysis(db, current_user, result)


@router.get("/market/quote")
def get_market_quote(
    symbol: str = Query(min_length=1, max_length=32),
    asset_type: AssetType = AssetType.STOCK,
    _current_user: str = Depends(get_current_user),
):
    return _provider_call(lambda provider: provider.get_quote(symbol, asset_type=asset_type).to_dict())


@router.get("/market/fx")
def get_fx_rate(
    base: str = Query(min_length=3, max_length=3),
    quote: str = Query(min_length=3, max_length=3),
    _current_user: str = Depends(get_current_user),
):
    return _provider_call(lambda provider: provider.get_fx_rate(base, quote).to_dict())


@router.get("/market/crypto")
def get_crypto_rate(
    symbol: str = Query(min_length=2, max_length=12),
    quote: str = Query(default="USD", min_length=3, max_length=3),
    _current_user: str = Depends(get_current_user),
):
    return _provider_call(lambda provider: provider.get_crypto_rate(symbol, quote).to_dict())


@router.get("/market/commodities/{symbol}")
def get_commodity_series(
    symbol: str,
    interval: str = Query(default="monthly", max_length=16),
    limit: int | None = Query(default=120, ge=1, le=5000),
    _current_user: str = Depends(get_current_user),
):
    return _provider_call(
        lambda provider: provider.get_commodity_series(
            symbol, interval=interval, limit=limit
        ).to_dict()
    )


@router.get("/companies/{symbol}")
def get_company_overview(
    symbol: str,
    _current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    overview = _provider_call(lambda provider: provider.get_company_overview(symbol).to_dict())
    register_company(db, overview)
    return overview


@router.get("/companies/{symbol}/news-stories")
def get_company_news_stories(symbol: str, limit: int = Query(default=30, ge=1, le=100),
                             _current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    entity = db.get(FinanceCompanyEntity, symbol.strip().upper())
    if entity is None:
        raise HTTPException(404, "Open the provider-backed company overview to verify this company first")
    stories = db.query(NewsStory).join(NewsStoryCompanyMention).filter(
        NewsStoryCompanyMention.symbol == entity.symbol,
    ).order_by(NewsStory.published_at.desc(), NewsStory.last_seen_at.desc()).limit(limit).all()
    mentions = mentions_for_stories(db, [story.id for story in stories])
    return {"company": {"symbol": entity.symbol, "name": entity.name, "identity_provider": entity.provider},
            "stories": [serialize_story(story, linked_companies=mentions.get(story.id, [])) for story in stories]}


@router.get("/sec/companies/{cik}/filings")
def get_sec_company_filings(
    cik: str,
    forms: str = Query(default="10-K,10-Q,8-K", max_length=200),
    limit: int = Query(default=40, ge=1, le=200),
    _current_user: str = Depends(get_current_user),
):
    try:
        return recent_filings(cik=cik, user_agent=settings.sec_edgar_user_agent,
                              base_url=settings.sec_edgar_base_url,
                              forms=tuple(value.strip() for value in forms.split(",") if value.strip()),
                              limit=limit, timeout=settings.finance_data_timeout)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/sec/companies/{cik}/facts")
def get_sec_company_facts(
    cik: str,
    concepts: str = Query(default=",".join(DEFAULT_SEC_FACT_CONCEPTS), max_length=800),
    limit_per_concept: int = Query(default=8, ge=1, le=20),
    _current_user: str = Depends(get_current_user),
):
    try:
        return company_facts(cik=cik, user_agent=settings.sec_edgar_user_agent,
                             base_url=settings.sec_edgar_base_url,
                             concepts=tuple(part.strip() for part in concepts.split(",") if part.strip()),
                             limit_per_concept=limit_per_concept, timeout=settings.finance_data_timeout)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/companies/{symbol}/earnings")
def get_company_earnings(
    symbol: str,
    _current_user: str = Depends(get_current_user),
):
    return _provider_call(lambda provider: provider.get_company_earnings(symbol).to_dict())


@router.get("/news")
def get_finance_news(
    symbols: str = Query(min_length=1, max_length=360),
    topics: str = Query(default="", max_length=500),
    limit: int = Query(default=50, ge=1, le=1000),
    _current_user: str = Depends(get_current_user),
):
    symbol_values = [value.strip() for value in symbols.split(",") if value.strip()]
    topic_values = [value.strip() for value in topics.split(",") if value.strip()]
    return _provider_call(
        lambda provider: provider.get_news(
            symbol_values, topics=topic_values, limit=limit
        ).to_dict()
    )


def _provider_call(operation):
    try:
        provider = create_finance_data_provider()
        return operation(provider)
    except FinanceDataValidationError as exc:
        raise HTTPException(status_code=422, detail=_finance_error(exc)) from exc
    except FinanceDataNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_finance_error(exc)) from exc
    except FinanceDataRateLimitError as exc:
        retry_after = exc.retry_after_seconds
        safe_retry_after = min(max(retry_after, 300), 86_400) if isinstance(retry_after, int) else 300
        raise HTTPException(
            status_code=429,
            detail=_finance_error(exc),
            headers={"Retry-After": str(safe_retry_after)},
        ) from exc
    except FinanceDataAuthenticationError as exc:
        raise HTTPException(status_code=503, detail=_finance_error(exc)) from exc
    except FinanceDataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=_finance_error(exc)) from exc
    except FinanceDataError as exc:
        raise HTTPException(status_code=502, detail=_finance_error(exc)) from exc


def _finance_error(error: FinanceDataError) -> dict[str, str | None]:
    return {
        "code": error.code,
        "message": str(error),
        "provider": error.provider,
    }
