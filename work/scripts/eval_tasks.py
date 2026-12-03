"""Measure how often Saker Work really finishes real tasks, against a live API and real models.

Unit tests prove the checking logic; this measures the product. Run it before launch and after
every change to prompts, models or planning, and compare the numbers.

Usage, from work/ with a running API that has at least one model key:

  python -m scripts.eval_tasks --base-url http://127.0.0.1:8000 --out eval-report.json
  python -m scripts.eval_tasks --only research,writing --repeat 2

The account is upgraded to Pro through the shared database (local use only), the same way
scripts.local_e2e does. Tasks that need Google or tool-server connections are skipped unless
--include-connected is passed and the account is connected.

For each task it records: final status, whether proof is available, the outcome review
(passed / gaps / unavailable), whether a self-repair ran, model calls, cost and time. The
headline number is "done right": proven AND the independent review passed.
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from collections import Counter
from typing import Any

from scripts.local_e2e import _grant_paid, _request

# Everyday tasks people hand to an assistant. Keep them concrete so success is judgeable.
TASKS: list[dict[str, Any]] = [
    {"id": "research-tools", "group": "research",
     "goal": "Compare three popular invoicing tools for a small business on price, free plan and main limits, with sources."},
    {"id": "research-facts", "group": "research",
     "goal": "Find the current minimum wage in three countries of your choice and cite an official source for each."},
    {"id": "research-summary", "group": "research",
     "goal": "Summarize the main arguments for and against a four-day work week, citing at least three sources."},
    {"id": "research-howto", "group": "research",
     "goal": "Research how to register a small online business and list the usual steps with sources."},
    {"id": "write-email", "group": "writing",
     "goal": "Write a polite email asking a client to pay an invoice that is two weeks late. Keep it under 120 words."},
    {"id": "write-plan", "group": "writing",
     "goal": "Write a one-page project plan for launching a simple website in four weeks, with weekly milestones."},
    {"id": "write-report", "group": "writing",
     "goal": "Create a short report explaining what a password manager is and why a small team should use one."},
    {"id": "write-letter", "group": "writing",
     "goal": "Write a cover letter for a junior data analyst role highlighting Excel, SQL and attention to detail."},
    {"id": "sheet-budget", "group": "files",
     "goal": "Create a spreadsheet with a monthly budget for a small cafe: rent, salaries, supplies, utilities and totals."},
    {"id": "sheet-tracker", "group": "files",
     "goal": "Create a spreadsheet to track job applications with columns for company, role, date applied, status and next step."},
    {"id": "deck-pitch", "group": "files",
     "goal": "Create a 6-slide presentation introducing a food delivery app for university students."},
    {"id": "deck-training", "group": "files",
     "goal": "Create a 5-slide presentation teaching new staff the basics of good customer service."},
    {"id": "calendar-read", "group": "connected", "needs": "google",
     "goal": "Check my calendar for next week and list any days with more than three meetings."},
    {"id": "gmail-draft", "group": "connected", "needs": "google",
     "goal": "Send an email to myself with a reminder to renew my domain next month."},
]

TERMINAL = {"completed", "needs_attention", "blocked", "waiting_approval", "awaiting_approval", "failed", "cancelled"}


def _run_task(base: str, token: str, project_id: str, task: dict[str, Any], timeout: int) -> dict[str, Any]:
    started = time.monotonic()
    status, job = _request(base, "POST", "/work/jobs", token=token,
                           body={"project_id": project_id, "goal": task["goal"]})
    if status not in {200, 201} or not job:
        return {"id": task["id"], "group": task["group"], "status": "create_failed", "detail": job}
    job_id = job["id"]
    _request(base, "POST", f"/work/jobs/{job_id}/run", token=token, timeout=300)
    run: dict[str, Any] = {}
    while time.monotonic() - started < timeout:
        _, run = _request(base, "GET", f"/work/jobs/{job_id}", token=token)
        if (run or {}).get("status") in TERMINAL:
            break
        time.sleep(2)
    criterion = (run or {}).get("criterion") or {}
    review = criterion.get("outcome_review") or {}
    consumed = (run or {}).get("consumed") or {}
    proven = bool((run or {}).get("proof_available"))
    return {
        "id": task["id"],
        "group": task["group"],
        "job_id": job_id,
        "status": (run or {}).get("status", "timeout"),
        "proven": proven,
        "review": review.get("status"),
        "missing": review.get("missing") or [],
        "self_repaired": any((s.get("input") or {}).get("repair") for s in (run or {}).get("steps") or []),
        "done_right": proven and review.get("status") == "passed",
        "model_calls": consumed.get("model_calls"),
        "cost_usd": consumed.get("total_cost_usd"),
        "seconds": round(time.monotonic() - started, 1),
        "error": (run or {}).get("error"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--only", default="", help="comma-separated groups: research,writing,files,connected")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per task")
    parser.add_argument("--include-connected", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    base = args.base_url

    username, password = f"eval_{uuid.uuid4().hex[:10]}", f"Eval-{uuid.uuid4().hex[:12]}!"
    _request(base, "POST", "/register", body={"username": username, "password": password})
    _, login = _request(base, "POST", "/login", form={"username": username, "password": password})
    token = (login or {}).get("access_token")
    if not token:
        raise SystemExit("Couldn't sign in to the API.")
    _grant_paid(username)
    _, project = _request(base, "POST", "/projects", token=token, body={"name": "Eval", "description": "Task evaluation"})
    project_id = (project or {}).get("id")

    groups = {g.strip() for g in args.only.split(",") if g.strip()}
    tasks = [t for t in TASKS if (not groups or t["group"] in groups) and (args.include_connected or not t.get("needs"))]
    results = []
    for _ in range(max(1, args.repeat)):
        for task in tasks:
            result = _run_task(base, token, project_id, task, args.timeout)
            results.append(result)
            mark = "PASS" if result["done_right"] else "----"
            print(f"{mark} {result['id']:<18} status={result['status']:<16} review={result['review']} "
                  f"repair={result['self_repaired']} calls={result['model_calls']} cost={result['cost_usd']} "
                  f"{result['seconds']}s", flush=True)

    total = len(results)
    done_right = sum(r["done_right"] for r in results)
    by_group: dict[str, list[dict]] = {}
    for r in results:
        by_group.setdefault(r["group"], []).append(r)
    summary = {
        "tasks": total,
        "done_right": done_right,
        "done_right_rate": round(done_right / total, 3) if total else 0,
        "proven_rate": round(sum(r["proven"] for r in results) / total, 3) if total else 0,
        "self_repairs": sum(r["self_repaired"] for r in results),
        "statuses": dict(Counter(r["status"] for r in results)),
        "by_group": {g: f"{sum(r['done_right'] for r in rs)}/{len(rs)}" for g, rs in by_group.items()},
        "avg_cost_usd": round(sum(float(r["cost_usd"] or 0) for r in results) / total, 4) if total else 0,
        "common_gaps": Counter(m for r in results for m in r["missing"]).most_common(10),
    }
    print("\n" + json.dumps(summary, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"summary": summary, "results": results}, fh, indent=2, default=str)


if __name__ == "__main__":
    main()
