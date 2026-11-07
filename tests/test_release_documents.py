from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _read(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def test_required_release_documents_exist_and_deny_false_completion():
    required = [
        "FALCON_PRODUCTION_RUNBOOK.md",
        "FALCON_SECURITY_REVIEW.md",
        "FALCON_EXTERNAL_ACCEPTANCE_BLOCKERS.md",
        "FALCON_FINAL_TEST_REPORT.md",
        "FALCON_RELEASE_CHECKLIST.md",
    ]
    for name in required:
        content = _read(name)
        assert len(content) > 500, name
        assert "not complete" in content.casefold() or "not a production" in content.casefold(), name


def test_runbook_has_release_restore_rollback_and_evidence_gates():
    content = _read("FALCON_PRODUCTION_RUNBOOK.md")
    prose = " ".join(content.split())
    for required in (
        "scripts.postgres_recovery", "scripts.local_storage_recovery",
        "/system/ready", "scripts.check_runtime_health", "Rollback",
        "Incident response", "immutable image", "Replace one API pod and download the same artifact again",
    ):
        assert required in prose
    assert "Never restore over the source database" in prose
    assert "A manifest, plan or local test is not a production pass" in prose


def test_security_review_tracks_resolved_and_open_findings():
    content = _read("FALCON_SECURITY_REVIEW.md")
    assert "SR-2026-01" in content
    assert "Real sandbox isolation (Critical)" in content
    assert "Unresolved Critical or High findings block production approval" in content
    for control in ("Authentication", "Authorization", "Rate limiting", "External retrieval", "Recovery"):
        assert f"| {control} |" in content


def test_environment_template_exposes_required_production_boundaries_without_values():
    values = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    for key in (
        "SECRET_KEY", "DATABASE_URL", "CORS_ORIGINS", "RATE_LIMIT_REDIS_URL",
        "TRUSTED_PROXY_HOPS", "FILE_STORAGE_BACKEND", "FILE_STORAGE_PATH", "MAX_UPLOAD_BYTES",
    ):
        assert key in values
    assert values["SECRET_KEY"] == ""
    assert values["RATE_LIMIT_REDIS_URL"] == ""
