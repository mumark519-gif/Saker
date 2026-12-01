from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.models import AuditLogRecord, Project, ResearchRunRecord
from app.services.research_operation import (
    normalise_search_response,
    perform_research,
    search_queries,
    validate_search_plan,
)
from app.services.research_work import (
    enqueue_research,
    linked_job,
    personal_research_hub,
    project_run,
    revise_search_plan,
)
from app.services.work_core import cancel_job

router = APIRouter(prefix="/research", tags=["research"])

ResearchMode = Literal["deep", "quick", "market", "academic"]


class ResearchPlanRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    search_queries: list[str]
    expected_version: int = Field(ge=1)

    @field_validator("search_queries")
    @classmethod
    def bounded_plan(cls, value: list[str]) -> list[str]:
        return validate_search_plan(value)


class ResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=2_000)
    mode: ResearchMode = "deep"
    project_id: str | None = None
    search_queries: list[str] | None = None

    @field_validator("search_queries")
    @classmethod
    def bounded_search_plan(cls, value: list[str] | None) -> list[str] | None:
        return validate_search_plan(value) if value is not None else None

    @field_validator("query")
    @classmethod
    def nonblank_query(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Research question must not be blank")
        return value


def _search_queries(query: str, mode: ResearchMode) -> list[str]:
    return search_queries(query, mode)


def _normalise_search_response(raw: Any) -> tuple[list[dict[str, Any]], str | None]:
    return normalise_search_response(raw)




@router.post("/plan")
def plan(req: ResearchRequest, current_user: str = Depends(get_current_user)):
    del current_user
    return {
        "query": req.query.strip(),
        "mode": req.mode,
        "strategy": [
            "decompose",
            "search within Run budgets",
            "rank sources",
            "cross-check claims",
            "cite sources",
            "synthesize report",
        ],
        "search_queries": req.search_queries if req.search_queries is not None else _search_queries(req.query, req.mode),
    }


def _perform_research(req: ResearchRequest) -> dict[str, Any]:
    return perform_research(req.query, req.mode, queries=req.search_queries)


def _serialize(row: ResearchRunRecord, db: Session) -> dict[str, Any]:
    data = {
        "id": row.id,
        "work_job_id": None,
        "project_id": row.project_id,
        "query": row.query,
        "mode": row.mode,
        "status": row.status,
        "progress": row.progress,
        "search_queries": row.search_queries_json or [],
        "sources": row.sources_json or [],
        "evidence": row.evidence_json or [],
        "citations": [item.get("url") for item in (row.sources_json or []) if item.get("url")],
        "contradictions": row.contradictions_json or [],
        "report_markdown": row.report_markdown,
        "warnings": row.warnings_json or [],
        "error": row.error,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "completed_at": row.completed_at,
    }
    data.update(project_run(db, row))
    return data


def _owned(db: Session, username: str, run_id: str) -> ResearchRunRecord:
    row = (
        db.query(ResearchRunRecord)
        .filter(ResearchRunRecord.id == run_id, ResearchRunRecord.username == username)
        .first()
    )
    if not row:
        raise HTTPException(404, "Research run not found")
    return row


@router.post("/run")
def run_research(req: ResearchRequest, current_user: str = Depends(get_current_user)):
    del current_user
    return _perform_research(req)


@router.post("/runs", status_code=201)
def create_research_run(
    req: ResearchRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if req.project_id and not (
        db.query(Project).filter(Project.id == req.project_id, Project.username == current_user).first()
    ):
        raise HTTPException(404, "Project not found")
    require_feature_http(db, current_user, "work")
    project_id = req.project_id or personal_research_hub(db, current_user).id
    row = enqueue_research(db, current_user, project_id, req.query.strip(), req.mode, queries=req.search_queries)
    db.add(AuditLogRecord(username=current_user, event="research.run.created",
                          details={"research_run_id": row.id, "work_job_id": row.id, "project_id": row.project_id}))
    db.commit()
    return _serialize(row, db)

@router.get("/runs")
def list_research_runs(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ResearchRunRecord)
        .filter(ResearchRunRecord.username == current_user)
        .order_by(ResearchRunRecord.created_at.desc())
        .limit(100)
        .all()
    )
    return {"runs": [_serialize(row, db) for row in rows]}


@router.get("/runs/{run_id}")
def get_research_run(
    run_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize(_owned(db, current_user, run_id), db)


@router.put("/runs/{run_id}/plan")
def update_research_plan(run_id: str, req: ResearchPlanRevision,
                         current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    row = _owned(db, current_user, run_id)
    revise_search_plan(db, row, req.search_queries, req.expected_version)
    return _serialize(row, db)


@router.get("/runs/{run_id}/report.md")
def download_research_report(
    run_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, current_user, run_id)
    report = _serialize(row, db)["report_markdown"]
    if not report:
        raise HTTPException(409, "Research report is not available")
    return Response(
        content=report,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="falcon-research-{row.id}.md"'},
    )


@router.delete("/runs/{run_id}", status_code=204)
def delete_research_run(
    run_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _owned(db, current_user, run_id)
    job = linked_job(db, row)
    if job:
        cancel_job(db, job)
    db.add(
        AuditLogRecord(
            username=current_user,
            event="research.run.deleted",
            details={"research_run_id": row.id},
        )
    )
    db.delete(row)
    db.commit()
    return Response(status_code=204)
