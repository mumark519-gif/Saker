from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
# Saker Work lives in work/ of the Saker monorepo; its workflow is at the repo root.
WORKFLOW = ROOT.parent / ".github" / "workflows" / "work-ci.yml"


def _workflow() -> dict:
    with WORKFLOW.open(encoding="utf-8") as source:
        return yaml.safe_load(source)


def _run_steps(job: dict) -> str:
    return "\n".join(str(step.get("run") or "") for step in job["steps"])


def test_ci_has_read_only_permissions_and_all_release_jobs():
    workflow = _workflow()
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["jobs"]) == {"backend", "frontend", "browser-e2e", "container"}
    assert workflow["concurrency"]["cancel-in-progress"] is True
    for job in workflow["jobs"].values():
        assert job["timeout-minutes"] > 0


def test_backend_and_frontend_use_locked_manifests_and_real_gates():
    jobs = _workflow()["jobs"]
    backend_job = jobs["backend"]
    assert backend_job["env"]["FALCON_BOOKING_PROVIDER"] == "mock"
    backend = _run_steps(backend_job)
    assert "pip install -r requirements.txt" in backend
    assert "pip_audit --local --skip-editable" in backend
    assert "compileall" in backend and "ruff check" in backend
    assert "test_work_v1_1_acceptance.py" in backend
    assert "pytest tests --ignore=tests/e2e" in backend and "--junitxml" in backend
    frontend = _run_steps(jobs["frontend"])
    assert "npm ci" in frontend and "npm test" in frontend and "npm run build" in frontend
    assert "tsc --noEmit" in frontend
    assert "npm audit --audit-level=high --package-lock-only" in frontend
    assert any(step.get("uses") == "actions/upload-artifact@v4" for step in jobs["frontend"]["steps"])


def test_browser_job_consumes_built_assets_and_rejects_skips():
    browser = _workflow()["jobs"]["browser-e2e"]
    assert browser["needs"] == "frontend"
    assert any(step.get("uses") == "actions/download-artifact@v4" for step in browser["steps"])
    commands = _run_steps(browser)
    assert "playwright install --with-deps chromium" in commands
    assert "pytest tests/e2e --junitxml" in commands
    assert "tests == 0 or skipped or failures" in commands


def test_container_job_validates_compose_before_building_release_image():
    container = _workflow()["jobs"]["container"]
    commands = _run_steps(container)
    assert "docker compose -f infra/docker/docker-compose.yml config --quiet" in commands
    assert "docker build --file infra/docker/Dockerfile" in commands
    assert "docker build --file infra/docker/Dockerfile.frontend" in commands
    assert container["needs"] == ["backend", "frontend"]
