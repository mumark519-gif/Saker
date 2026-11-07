"""Run a local end-to-end HTTP acceptance slice against a live Falcon API.

Usage (PowerShell), from repository root with a reachable API:

  $env:PYTHONPATH = "."
  $env:DATABASE_URL = "sqlite:///./.test-tmp/falcon-smoke.db"
  python -m scripts.local_e2e --base-url http://127.0.0.1:8000

This script upgrades the smoke account to a paid plan through the shared
database so Work/Code admission can be exercised locally. That is a local
verification aid, not a production entitlement bypass.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def _request(
    base: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict[str, Any] | None = None,
    form: dict[str, str] | None = None,
    timeout: float = 120,
) -> tuple[int, Any]:
    headers: dict[str, str] = {}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        data = urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as response:
            raw = response.read().decode()
            payload: Any = json.loads(raw) if raw else None
            return response.status, payload
    except HTTPError as exc:
        raw = exc.read().decode()
        try:
            payload = json.loads(raw) if raw else {"detail": raw}
        except json.JSONDecodeError:
            payload = {"detail": raw}
        return exc.code, payload
    except URLError as exc:
        raise SystemExit(f"API unreachable at {base}: {exc}") from exc


def _ok(name: str, condition: bool, detail: str = "") -> None:
    mark = "PASS" if condition else "FAIL"
    suffix = f" — {detail}" if detail else ""
    print(f"[{mark}] {name}{suffix}")
    if not condition:
        raise SystemExit(1)


def _grant_paid(username: str) -> None:
    from app.database import SessionLocal
    from app.models import Membership, Organization, Subscription

    with SessionLocal() as db:
        membership = (
            db.query(Membership)
            .filter(Membership.username == username)
            .order_by(Membership.id.asc())
            .first()
        )
        if membership is None:
            raise SystemExit(f"No membership for {username}")
        organization = db.get(Organization, membership.organization_id)
        if organization is None:
            raise SystemExit(f"No organization for {username}")
        subscription = (
            db.query(Subscription)
            .filter_by(organization_id=organization.id)
            .order_by(Subscription.id.desc())
            .first()
        )
        organization.plan = "pro"
        if subscription is None:
            raise SystemExit("No subscription row to upgrade")
        subscription.plan = "pro"
        subscription.status = "active"
        db.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base = args.base_url
    username = f"e2e_{uuid.uuid4().hex[:10]}"
    password = "FalconE2E-9xQ2!"

    status, health = _request(base, "GET", "/system/health")
    _ok("health", status == 200 and health.get("status") == "ok", str(health))

    status, ready = _request(base, "GET", "/system/ready")
    _ok("ready", status == 200 and ready.get("status") == "ready", str(ready))

    status, providers = _request(base, "GET", "/system/providers")
    _ok("providers", status == 200 and bool(providers.get("providers")), str(providers))

    status, _ = _request(base, "POST", "/register", body={"username": username, "password": password})
    _ok("register", status == 200, f"user={username}")

    status, login = _request(
        base,
        "POST",
        "/login",
        form={"username": username, "password": password},
    )
    token = (login or {}).get("access_token")
    _ok("login", status == 200 and bool(token))

    status, prefs = _request(base, "GET", "/preferences", token=token)
    _ok("preferences_read", status == 200 and prefs.get("custom_instructions") == "")

    status, prefs = _request(
        base,
        "PUT",
        "/preferences",
        token=token,
        body={"custom_instructions": "Keep answers under two sentences."},
    )
    _ok(
        "preferences_write",
        status == 200 and prefs.get("custom_instructions") == "Keep answers under two sentences.",
    )

    status, maps = _request(base, "GET", "/maps/status", token=token)
    _ok("maps_status", status == 200 and "configured" in maps, str(maps))

    status, news = _request(base, "GET", "/news/sources", token=token)
    _ok("news_sources", status == 200 and "configured" in news, str(news))

    status, connectors = _request(base, "GET", "/v1/connectors", token=token)
    if isinstance(connectors, dict):
        connectors = connectors.get("connectors") or connectors.get("items") or []
    github = next((item for item in connectors if item.get("id") == "github"), None)
    catalog_only = [item for item in connectors if item.get("implementation_status") == "catalog_only"]
    _ok(
        "connectors_honesty",
        bool(github)
        and github.get("implementation_status") == "live_pat"
        and bool(catalog_only),
        f"github={github.get('implementation_status') if github else None} catalog={len(catalog_only)}",
    )

    status, chat = _request(base, "POST", "/create_chat", token=token, body={"title": "E2E"})
    chat_id = (chat or {}).get("chat_id")
    _ok("create_chat", status == 200 and chat_id is not None)

    status, chat_result = _request(
        base,
        "POST",
        "/chat",
        token=token,
        body={"chat_id": chat_id, "message": "Reply with exactly the word PONG."},
        timeout=180,
    )
    response_text = str((chat_result or {}).get("response") or "")
    routing = (chat_result or {}).get("routing") or {}
    honest_failure = "rate-limited" in response_text.lower() or "not currently available" in response_text.lower()
    live_answer = "PONG" in response_text.upper() and routing.get("provider") not in {None, "falcon"}
    template_leak = "Here is a direct Falcon Core answer" in response_text
    _ok(
        "chat_pipeline",
        status == 200 and not template_leak and (live_answer or honest_failure),
        f"provider={routing.get('provider')} live={live_answer} honest_failure={honest_failure}",
    )

    _grant_paid(username)
    status, org = _request(base, "GET", "/commercial/organization", token=token)
    _ok("paid_grant", status == 200 and org.get("plan") == "pro", str(org.get("plan")))

    status, project = _request(
        base,
        "POST",
        "/projects",
        token=token,
        body={"name": "E2E Hub", "description": "Local acceptance"},
    )
    project_id = (project or {}).get("id")
    _ok("create_project", status in {200, 201} and bool(project_id))

    status, job = _request(
        base,
        "POST",
        "/work/jobs",
        token=token,
        body={"project_id": project_id, "goal": "Summarize the project goals in one paragraph."},
    )
    job_id = (job or {}).get("id")
    _ok("create_work_job", status in {200, 201} and bool(job_id), str(job.get("status") if job else None))

    status, run = _request(base, "POST", f"/work/jobs/{job_id}/run", token=token, timeout=180)
    _ok("queue_work_job", status == 200 and bool(run), f"status={(run or {}).get('status')}")
    terminal = {"completed", "needs_attention", "blocked", "awaiting_approval", "failed", "cancelled"}
    run_status = (run or {}).get("status")
    for _ in range(60):
        if run_status in terminal:
            break
        import time

        time.sleep(1)
        status, run = _request(base, "GET", f"/work/jobs/{job_id}", token=token)
        run_status = (run or {}).get("status")
    _ok(
        "run_work_job",
        status == 200 and run_status in terminal,
        f"status={run_status} proof={run.get('proof_available') if run else None}",
    )

    status, code = _request(base, "GET", f"/code/projects/{project_id}/workspace", token=token)
    _ok(
        "code_workspace",
        status == 200 and isinstance(code, dict),
        f"http={status} keys={sorted(code.keys()) if isinstance(code, dict) else None}",
    )

    print("E2E_SLICE_PASSED")


if __name__ == "__main__":
    main()
