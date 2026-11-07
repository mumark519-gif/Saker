"""Read-side integrity gates for persisted Work completion evidence."""
import hashlib
import re
from pathlib import Path
from uuid import NAMESPACE_DNS, uuid5

from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import (
    EditableArtifact,
    EditableArtifactVersion,
    WorkExecutionAction,
    WorkJob,
    WorkObservation,
    WorkStep,
)


def deliverable_evidence_available(db: Session, job: WorkJob, claim: dict) -> bool:
    """Require an owned, observed Run output, not an arbitrary Proof listing."""
    attached = next((item for item in (job.artifacts_json or []) if isinstance(item, dict)
                     and item.get("id") == claim.get("id") and item.get("kind") == claim.get("kind")
                     and item.get("version") == claim.get("version")), None)
    if attached is None or not isinstance(claim.get("id"), str) or not claim["id"]:
        return False
    steps = db.query(WorkStep).filter_by(job_id=job.id, username=job.username, kind="artifact", status="completed").all()
    for step in steps:
        result = step.result_json
        if not isinstance(result, dict) or result.get("id") != claim["id"] or result.get("kind") != claim.get("kind"):
            continue
        observed = db.query(WorkObservation).filter_by(job_id=job.id, username=job.username, step_id=step.id, kind="artifact").all()
        if not any(item.evidence_json == result for item in observed):
            continue
        if type(claim.get("version")) is int and claim["version"] > 0:
            if claim["version"] != result.get("current_version", result.get("version")):
                continue
            artifact = db.query(EditableArtifact).filter_by(id=claim["id"], username=job.username,
                                                          project_id=job.project_id, kind=claim["kind"]).first()
            snapshot = db.query(EditableArtifactVersion).filter_by(artifact_id=claim["id"], username=job.username,
                                                                   version=claim["version"]).first()
            if artifact is not None and snapshot is not None and snapshot.content == result.get("content"):
                return True
        elif claim.get("version") is None:
            # Generated binary outputs have an owner-isolated local path. Do
            # not materialize remote storage or create directories on reads.
            title = attached.get("title")
            digest = claim.get("sha256")
            if (not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                    or attached.get("sha256") != digest or result.get("sha256") != digest):
                continue
            if not isinstance(title, str) or Path(title).name != title or Path(title).stem != claim["id"]:
                continue
            base = (Path(settings.file_storage_path).parent / "generated").resolve()
            root = (base / uuid5(NAMESPACE_DNS, job.username).hex).resolve()
            path = (root / title).resolve()
            if root.parent != base or path.parent != root or type(attached.get("size")) is not int:
                continue
            try:
                if path.is_file() and path.stat().st_size == attached["size"] and attached["size"] > 0:
                    with path.open("rb") as generated_file:
                        if hashlib.file_digest(generated_file, "sha256").hexdigest() == digest:
                            return True
            except OSError:
                continue
    return False


def completion_proof_available(db: Session, job: WorkJob) -> bool:
    return coding_completion_proof_available(db, job) if job.kind == "coding_v1" else general_proof_available(db, job)


def coding_completion_proof_available(db: Session, job: WorkJob) -> bool:
    """Distinguish successful Code evidence from terminal failure reports."""
    proof, criterion = job.proof_json, job.criterion_json
    if (job.kind != "coding_v1" or job.status != "completed" or not isinstance(proof, dict)
            or proof.get("job_id") != job.id or proof.get("project_id") != job.project_id
            or proof.get("status") != "completed" or not isinstance(criterion, dict)):
        return False
    verification = proof.get("verification")
    runs = criterion.get("runs")
    if (not isinstance(verification, dict) or verification.get("status") != "passed"
            or verification.get("final_test_performed") is not True or not isinstance(runs, list)
            or verification.get("runs") != runs):
        return False
    finals = [run for run in runs if isinstance(run, dict) and run.get("independent_final") is True]
    if not finals:
        return False
    final = finals[-1]
    evidence = final.get("evidence")
    if (final.get("status") != "passed" or type(final.get("exit_code")) is not int or final["exit_code"] != 0
            or not isinstance(evidence, dict) or evidence.get("source_revision_unchanged") is not True
            or type(evidence.get("source_revision")) is not int or not isinstance(final.get("stdout_ref"), str)):
        return False
    action = db.query(WorkExecutionAction).filter_by(
        id=final["stdout_ref"], job_id=job.id, username=job.username, action_type="test_suite",
        idempotency_key=final.get("action_key"),
    ).first()
    if (action is None or action.status not in {"committed", "verified"}
            or not isinstance(action.input_json, dict) or action.input_json.get("final") is not True):
        return False
    result = action.result_json
    return bool(isinstance(result, dict) and result.get("status") == "completed"
                and type(result.get("exit_code")) is int and result["exit_code"] == 0
                and action.input_json.get("command") == final.get("command") == criterion.get("command")
                and isinstance(result.get("command_sha256"), str) and bool(result["command_sha256"])
                and result["command_sha256"] == evidence.get("command_sha256")
                and re.search(r"\b[1-9]\d* passed\b", str(result.get("stdout") or "")))


def general_proof_available(db: Session, job: WorkJob, *, steps: list[WorkStep] | None = None) -> bool:
    """A nonempty JSON blob alone is not verified completion evidence."""
    proof = job.proof_json
    if (job.status != "completed" or not isinstance(proof, dict)
            or not isinstance(job.verification_json, dict) or job.verification_json.get("verified") is not True
            or proof.get("status") != "completed" or proof.get("job_id") != job.id
            or proof.get("project_id") != job.project_id or not isinstance(proof.get("verification"), dict)
            or proof["verification"].get("verified") is not True):
        return False
    rows = steps if steps is not None else db.query(WorkStep).filter_by(job_id=job.id, username=job.username).all()
    entries = proof.get("steps")
    if not rows or not isinstance(entries, list) or len(entries) != len(rows):
        return False
    if any(not isinstance(item, dict) or item.get("status") != "completed"
           or not isinstance(item.get("step_id"), str)
           or not isinstance(item.get("observation_ids"), list) or not item["observation_ids"]
           or any(not isinstance(value, str) or not value for value in item["observation_ids"])
           for item in entries):
        return False
    if {item["step_id"] for item in entries} != {row.id for row in rows}:
        return False
    if any(row.status != "completed" or row.job_id != job.id or row.username != job.username for row in rows):
        return False
    observations = db.query(WorkObservation).filter_by(job_id=job.id, username=job.username).all()
    by_step: dict[str, set[str]] = {}
    for observation in observations:
        by_step.setdefault(observation.step_id, set()).add(observation.id)
    entries_by_step = {item["step_id"]: item for item in entries}
    for row in rows:
        verification = row.verification_json
        if (not isinstance(verification, dict) or verification.get("verified") is not True
                or not isinstance(verification.get("observation_id"), str)
                or verification["observation_id"] not in by_step.get(row.id, set())
                or verification["observation_id"] not in entries_by_step[row.id]["observation_ids"]):
            return False
        if row.capability == "finance":
            from app.services.finance_work import verify_company_result

            request = (row.input_json or {}).get("finance_request")
            if not isinstance(request, dict):
                return False
            observed = [item for item in observations if item.step_id == row.id and item.kind == "finance_evidence"]
            if (not verify_company_result(row.result_json, symbol=request.get("primary_symbol"),
                                          run_id=job.id, request=request)["verified"]
                    or not observed or not all(item.evidence_json == row.result_json for item in observed)):
                return False
        if row.capability == "finance_memo":
            from app.services.finance_work import memo_markdown, verify_company_result

            source = next((item for item in rows if item.capability == "finance"), None)
            if source is None or not verify_company_result(source.result_json, run_id=job.id)["verified"]:
                return False
            snapshot = db.query(EditableArtifactVersion).filter_by(artifact_id=row.id, username=job.username, version=1).first()
            if (snapshot is None or snapshot.content != memo_markdown(source.result_json)
                    or not isinstance(row.result_json, dict) or row.result_json.get("content") != snapshot.content):
                return False
        if row.capability == "finance_workbook":
            result = row.result_json if isinstance(row.result_json, dict) else {}
            if not deliverable_evidence_available(db, job, {
                "id": result.get("id"), "kind": result.get("kind"), "version": None,
                "sha256": result.get("sha256"),
            }):
                return False
    return all(set(item["observation_ids"]).issubset(by_step.get(item["step_id"], set())) for item in entries)
