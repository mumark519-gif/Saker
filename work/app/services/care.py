"""Saker Care: Saker keeps looking after a person's project after the work is done.

On a schedule (or when asked), Saker researches what's new and what works for projects like theirs —
competitors, platform features, tools, trends — and brings back a few concrete ideas, each with
evidence and an example. The person approves, changes or dismisses each one; an approved idea becomes
a normal Saker task. Ideas Saker marks safe (reversible, nothing published, sent, deleted or paid
for) can be applied automatically, only if the person turned that on for the project. Anything that
publishes, posts, emails or spends still waits for their OK inside the task, as every Saker task does.
"""
from __future__ import annotations

import difflib
import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session, object_session
from sqlalchemy.orm.attributes import flag_modified

from app.models import CareIdea, CarePlan, Notification, Project, WorkJob
from app.services import guardian_checks

log = logging.getLogger(__name__)

CADENCE_DAYS = {"daily": 1, "weekly": 7, "monthly": 30}
MAX_IDEAS_PER_RUN = 5
IMPACT = {"high", "medium", "low"}
MIN_WHY = 40  # a real reason, not a slogan
MIN_EXAMPLE = 40  # a real draft, before/after or exact change, not "improve the copy"
SAME_IDEA = 0.8  # titles this close are the same idea said differently
LATER_DAYS = 30  # "maybe later": the idea may come back, freshly researched, after this long
CHECK_RETRY_HOURS = (1, 4)  # a look for ideas that broke off is tried again this many hours later, then on its usual day
# Why they said no, in one tap. Each one teaches the next check something different.
NOT_NOW = {
    "later": "Maybe later",
    "not_for_us": "Not right for us",
    "done_already": "Already done",
    "too_much": "Too much work",
}
_FILLER = {"a", "an", "the", "to", "of", "for", "on", "in", "and", "your", "their", "our", "with", "page", "pages"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _project(db: Session, username: str, project_id: str) -> Project:
    project = db.query(Project).filter(Project.id == project_id, Project.username == username).first()
    if not project:
        raise HTTPException(404, "Project not found")
    return project


# ------------------------------------------------------------------ plans

def _iso(value: datetime | None) -> str | None:
    return _utc(value).isoformat() if value else None


def plan_out(plan: CarePlan | None, project: Project) -> dict[str, Any]:
    if plan is None:
        return {"project_id": project.id, "enabled": False, "about": "", "goals": "", "cadence": "weekly",
                "auto_apply": False, "next_run_at": None, "last_run_at": None, "last_job_id": None, "exists": False,
                "id": None, "name": "Saker Care", "kind": "general", "assets": [], "last_check": None, "last_check_at": None}
    checks = plan.checks_json or []
    return {"id": plan.id, "project_id": plan.project_id, "name": plan.name or "Saker Care", "kind": plan.kind or "general",
            "enabled": plan.enabled, "about": plan.about, "goals": plan.goals, "assets": plan.assets_json or [],
            "cadence": plan.cadence, "auto_apply": plan.auto_apply, "exists": True, "last_job_id": plan.last_job_id,
            "next_run_at": _iso(plan.next_run_at), "last_run_at": _iso(plan.last_run_at),
            "last_check_at": _iso(plan.last_check_at), "last_check": checks[-1] if checks else None,
            "last_run": _last_run(plan),
            "checks": [{"at": c.get("at"), **guardian_checks.score(c)} for c in checks[-14:]],
            "competitor_moves": [{"at": c.get("at"), "who": r.get("label") or r.get("url"), "text": change}
                                 for c in checks[-30:] for r in c.get("competitors") or [] for change in r.get("changes") or []][-20:]}


def _last_run(plan: CarePlan) -> dict[str, Any] | None:
    """How the latest look for ideas ended, when it didn't finish: shown on the Guardian with when it runs again."""
    db = object_session(plan)
    job = db.get(WorkJob, plan.last_job_id) if db is not None and plan.last_job_id else None
    if job is None:
        return None
    flags = job.plan_json or {}
    upcoming = _utc(plan.next_run_at)
    if flags.get("care_limited") and job.status != "failed" and (upcoming is None or upcoming <= _now()):
        return None  # the limit has reset and it's about to run again
    if job.status == "failed":
        state = "gave_up" if flags.get("care_gave_up") else "retrying"
    elif flags.get("care_limited"):
        state = "limited"
    else:
        return None
    return {"state": state, "job_id": job.id, "ended_at": _iso(job.completed_at), "next_at": _iso(plan.next_run_at)}


def get_plan(db: Session, username: str, project_id: str) -> dict[str, Any]:
    project = _project(db, username, project_id)
    return plan_out(db.query(CarePlan).filter(CarePlan.project_id == project.id).order_by(CarePlan.created_at).first(), project)


def save_plan(db: Session, username: str, project_id: str, *, enabled: bool, about: str, goals: str,
              cadence: str, auto_apply: bool) -> dict[str, Any]:
    project = _project(db, username, project_id)
    if cadence not in CADENCE_DAYS:
        raise HTTPException(422, "Choose daily, weekly or monthly.")
    if enabled and len(about.strip()) < 10:
        raise HTTPException(422, "Tell Saker what this project is (a website, a page, a business…) so it knows what to look after.")
    plan = db.query(CarePlan).filter(CarePlan.project_id == project.id).order_by(CarePlan.created_at).first()
    now = _now()
    if plan is None:
        plan = CarePlan(id=uuid4().hex, username=username, project_id=project.id, created_at=now)
        db.add(plan)
    first_time = not plan.enabled or plan.next_run_at is None
    plan.enabled, plan.about, plan.goals = enabled, about.strip()[:4000], goals.strip()[:2000]
    plan.cadence, plan.auto_apply, plan.updated_at = cadence, auto_apply, now
    if enabled and first_time:
        plan.next_run_at = now + timedelta(minutes=2)  # first ideas soon after switching it on
    if not enabled:
        plan.next_run_at = None
    db.commit()
    db.refresh(plan)
    return plan_out(plan, project)


# ------------------------------------------------------------------ research runs

def _history_line(idea: CareIdea, now: datetime) -> str:
    if idea.status == "later":
        decided = _utc(idea.decided_at) or _utc(idea.created_at) or now
        state = ("they said maybe later; it's been a while, so bring it back only if it is still worth it, "
                 "freshly researched" if now - decided >= timedelta(days=LATER_DAYS)
                 else f"they said maybe later on {decided:%b %d}; don't bring it again yet")
    else:
        note = (idea.note or "").replace(EDITED_NOTE, "they rewrote your example before approving it.").strip()
        state = idea.status + (f": {note[:160]}" if note else "")
    return (f"- {idea.title} [{state}]"
            + (f" Result measured: {result_summary(idea.result_json)}" if result_summary(idea.result_json) else ""))


def _learned(past: list[CareIdea]) -> str:
    """What their answers say about the next ideas, in plain words for the check."""
    said = [i.note or "" for i in past if i.status in {"dismissed", "later"}]
    lines = []
    if sum(1 for n in said if n.startswith(NOT_NOW["too_much"])) >= 2:
        lines.append("They turned down several ideas as too much work: prefer small, quick changes Saker can finish for them.")
    if sum(1 for n in said if n.startswith(NOT_NOW["not_for_us"])) >= 2:
        lines.append("Several ideas weren't right for them: stick closely to what this project is and what better means to them.")
    if any(n.startswith(NOT_NOW["done_already"]) for n in said):
        lines.append("Some ideas were things they had already done: check their site and pages first, and don't suggest what "
                     "they already have.")
    edited = [i for i in past if (i.note or "").startswith(EDITED_NOTE) and i.example][:2]
    if edited:
        samples = "\n".join(f"  \"{i.title}\", their version: {' '.join(i.example.split())[:400]}" for i in edited)
        lines.append("They rewrote your drafts before approving them. Their versions show the voice, length and detail "
                     f"they want; write new examples like these, not like your first drafts:\n{samples}")
    return ("\n\nWhat their answers so far tell you:\n" + "\n".join(f"- {line}" for line in lines)) if lines else ""


def _apps_brief(db: Session, plan: CarePlan) -> str:
    """The person's connected apps Care may read in a check (Shopify, Stripe, analytics…): their own numbers are the
    best evidence an idea can have. Read only: a check never changes anything in an app."""
    try:
        from app.services import mcp_bridge

        servers = [s for s in mcp_bridge.servers(db, plan.username)
                   if any(isinstance(t, dict) and t.get("read_only") for t in s.get("tools") or [])]
    except Exception:  # noqa: BLE001 - apps are optional
        return ""
    if not servers:
        return ""
    names = ", ".join(f"{mcp_bridge.display_name(s['name'])} (app id \"{s['name']}\")" for s in servers[:12])
    return ("\n\nApps they connected that you can read in this check (read only, nothing is changed): " + names + ".\n"
            "Start with the ones that bear on this project: read their own recent numbers there (sales, orders, top and "
            "falling products, traffic, sign-ups, reviews, open issues) and build ideas on what you find. Cite a reading as "
            "evidence with {\"app\": \"<app id>\", \"title\": \"what you read, e.g. Orders, last 30 days\"}. Quote the "
            "real numbers in why and example; never invent them.")


def result_summary(result: dict | None) -> str:
    """One line for how an idea did: the site checks and/or the person's own app numbers."""
    result = result or {}
    parts = []
    if result.get("verdict"):
        parts.append(str(result["verdict"]).rstrip("."))
    app = result.get("app") or {}
    if app.get("verdict"):
        numbers = ", ".join(f"{c['what']} {c['before']} → {c['after']}" for c in app.get("changes") or [])
        parts.append(f"your {app.get('app_name') or 'app'}: {str(app['verdict']).lower()}" + (f" ({numbers})" if numbers else ""))
    return "; ".join(parts)


APP_RESULT_AFTER_DAYS = 7    # sales and sign-ups need time: measure a week after the change was done
APP_RESULT_UNTIL_DAYS = 45   # after this, stop asking: too much else has changed to tell
APP_OUTCOMES = {"better", "same", "worse", "too_early"}


def _app_backed(idea: CareIdea) -> list[dict]:
    return [e for e in idea.evidence_json or [] if isinstance(e, dict) and e.get("app")]


def _due_app_results(db: Session, plan: CarePlan, now: datetime | None = None) -> list[tuple[CareIdea, WorkJob]]:
    """Ideas backed by the person's app numbers, done at least a week ago and not measured yet with those numbers."""
    now = now or _now()
    due = []
    for idea in (db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.status.in_(("approved", "auto")),
                                           CareIdea.job_id.is_not(None)).all()):
        if not _app_backed(idea) or (idea.result_json or {}).get("app") or (idea.result_json or {}).get("undo_job_id"):
            continue
        job = db.get(WorkJob, idea.job_id)
        done_at = _utc(job.completed_at) if job is not None and job.status == "completed" else None
        if done_at and timedelta(days=APP_RESULT_AFTER_DAYS) <= now - done_at <= timedelta(days=APP_RESULT_UNTIL_DAYS):
            due.append((idea, job))
    return due[:5]


def _results_brief(db: Session, plan: CarePlan) -> str:
    due = _due_app_results(db, plan)
    if not due:
        return ""
    lines = []
    for idea, job in due:
        read = "; ".join(f"{e.get('app_name') or e['app']}: {e.get('title')}"
                         + (f" (then: {str(e.get('excerpt'))[:240]})" if e.get("excerpt") else "") for e in _app_backed(idea))
        lines.append(f"- idea id {idea.id}: \"{idea.title}\", done {(_utc(job.completed_at) or _now()).date().isoformat()}. "
                     f"Backed by {read}")
    return ("\n\nCheck how these went, with the same numbers in their apps (read only). For each, read the same figures "
            "for a comparable period before and after it was done, then call record_result once with what changed. Say "
            "too_early if it's too soon or too noisy to tell; never guess numbers:\n" + "\n".join(lines))


def record_result(db: Session, job: WorkJob, args: dict[str, Any]) -> CareIdea:
    """Called by the record_result tool in a Care check: how an idea did, measured with the person's app numbers."""
    from app.services import mcp_bridge

    plan = db.get(CarePlan, care_plan_id(job) or "")
    if plan is None:
        raise ValueError("record_result is only for Saker Care checks.")
    idea = db.get(CareIdea, str(args.get("idea_id") or ""))
    if idea is None or idea.plan_id != plan.id:
        raise ValueError("That idea isn't one of the ideas to check. Use an idea id from the list.")
    if idea.id not in {i.id for i, _ in _due_app_results(db, plan)}:
        raise ValueError("That idea isn't waiting for a result.")
    outcome = str(args.get("outcome") or "").lower()
    if outcome not in APP_OUTCOMES:
        raise ValueError("outcome must be better, same, worse or too_early.")
    apps = {e["app"] for e in _app_backed(idea)}
    read = _app_readings(job) & apps
    if not read:
        names = ", ".join(sorted(mcp_bridge.display_name(a) for a in apps))
        raise ValueError(f"Read the numbers in {names} in this check first, then record what changed.")
    if outcome == "too_early":
        return idea  # asked again at the next check, until it can be told
    changes = []
    for change in (args.get("changes") if isinstance(args.get("changes"), list) else [])[:4]:
        if not isinstance(change, dict) or not str(change.get("what") or "").strip():
            continue
        changes.append({"what": str(change["what"]).strip()[:80], "before": str(change.get("before") or "")[:40],
                        "after": str(change.get("after") or "")[:40], "better": bool(change.get("better"))})
    if not changes and outcome != "same":
        raise ValueError("Give the numbers you compared: what, before, after and whether that's better.")
    app = sorted(read)[0]
    verdict = {"better": "Better", "same": "No clear change", "worse": "Worse"}[outcome]
    idea.result_json = {**(idea.result_json or {}), "app": {
        "app": app, "app_name": mcp_bridge.display_name(app), "outcome": outcome, "verdict": verdict,
        "changes": changes, "note": str(args.get("note") or "").strip()[:300], "checked_at": _now().isoformat()}}
    flag_modified(idea, "result_json")
    idea.measured_at = _now()
    if outcome == "worse":
        _regressed(db, plan, idea)
    return idea


RECORD_RESULT_SPEC = {
    "name": "record_result",
    "description": ("Saker Care: record how an idea that was done went, measured with the person's own numbers in their "
                    "connected apps (read the same figures before and after first)."),
    "input_schema": {
        "type": "object",
        "properties": {
            "idea_id": {"type": "string"},
            "outcome": {"type": "string", "enum": sorted(APP_OUTCOMES)},
            "changes": {"type": "array", "items": {"type": "object", "properties": {
                "what": {"type": "string", "description": "e.g. 'Weekend orders per week'"},
                "before": {"type": "string"}, "after": {"type": "string"}, "better": {"type": "boolean"}},
                "required": ["what", "before", "after", "better"]}},
            "note": {"type": "string", "description": "One line on what else might explain it, if anything"},
        },
        "required": ["idea_id", "outcome"],
    },
}


def _research_goal(db: Session, plan: CarePlan, project: Project) -> str:
    past = (db.query(CareIdea).filter(CareIdea.plan_id == plan.id).order_by(CareIdea.created_at.desc()).limit(25).all())
    now = _now()
    history = "\n".join(_history_line(i, now) for i in past) or "- (none yet)"
    history += _learned(past)
    checks = plan.checks_json or []
    measured = ""
    if checks:
        latest = checks[-1]
        lines = []
        for site in latest.get("sites") or []:
            facts = f"{site.get('url')}: {'up' if site.get('up') else 'DOWN'}" + (f", {site.get('ms')} ms" if site.get("ms") else "")
            lines.append(facts + ("; " + " ".join(site.get("issues") or []) if site.get("issues") else "; no problems found"))
        measured = ("\n\nWhat Saker measured on their sites today (real checks, use them):\n" + "\n".join(f"- {line}" for line in lines))
    assets = ", ".join(a.get("url", "") for a in _own(plan)) or "(none given)"
    moves = []
    for check in checks[-14:]:
        for rival in check.get("competitors") or []:
            for change in rival.get("changes") or []:
                moves.append(f"{(check.get('at') or '')[:10]} {rival.get('label') or rival.get('url')}: {change}")
    rivals = ", ".join(f"{a.get('label') or a['url']} ({a['url']})" for a in _rivals(plan))
    if rivals:
        measured += f"\n\nCompetitors they asked Saker to watch: {rivals}"
        measured += ("\nWhat those competitors changed recently (measured, use it):\n" + "\n".join(f"- {m}" for m in moves[-10:])
                     if moves else "\nNo competitor changes measured recently.")
    measured += _apps_brief(db, plan)
    measured += _results_brief(db, plan)
    return f"""{plan.name or 'Saker Care'} check for "{project.name}".
Sites and pages it looks after: {assets}{measured}

What this project is: {plan.about}
What better means to them: {plan.goals or "(not said: grow it, make it work better, save them time)"}

Your job: find what would genuinely make this project better right now, the way a dedicated expert who follows this
field every day would. It can be anything: a website or app, a shop, social pages, a business, a channel, a job search,
studies, an event, a personal goal. Research what's new and what works: leaders and competitors in their space, new
features of the platforms and tools they use (AI tools included), changes in search and social algorithms, what is
performing well right now, and problems you can check yourself: open their site or public pages in the browser and look
(read only: don't change, post or submit anything in this check).

Then call propose_idea for at most {MAX_IDEAS_PER_RUN} ideas, best first. Only ideas that are:
- specific to them (not generic advice), and worth their time: clear benefit, evidence it works;
- backed by 1-3 sources you opened and read in this check (web_fetch or the browser; search snippets alone don't count),
  or readings you made from their connected apps in this check (their own numbers beat anyone else's);
- shown with a concrete example (a draft post, new copy, a before/after, the exact change);
- doable by Saker when approved: "action" is the full instruction for the task that does it, including which site or
  account to use. Saker can use a real browser (sign-ins typed by the person), their connected apps, documents and code.
Mark safe=true only if doing it changes nothing outside this Saker project, can be undone, and does not publish, post,
send, delete or spend anything. Anything else is safe=false.

Don't repeat these earlier ideas, and learn from the ones they dismissed:
{history}

If nothing is worth bringing this time, propose nothing and say so in one line. End with a two-line summary."""


def start_run(db: Session, plan: CarePlan) -> WorkJob | None:
    """Start one research run for a plan as a normal Saker task. Returns None if they're out of tasks."""
    from app.services import agent_loop, work_usage

    project = db.get(Project, plan.project_id)
    if project is None:
        return None
    try:
        work_usage.require_task_available(db, plan.username)
    except PermissionError:
        plan.next_run_at = _now() + timedelta(days=1)  # try again tomorrow
        db.commit()
        return None
    previous = db.get(WorkJob, plan.last_job_id) if plan.last_job_id else None
    earlier = (previous.plan_json or {}) if previous is not None else {}
    retry = (int(earlier.get("care_retry") or 0) + 1
             if previous is not None and previous.status == "failed" and not earlier.get("care_gave_up") else 0)
    job = agent_loop.create(db, plan.username, plan.project_id, _research_goal(db, plan, project),
                            title=f"Saker Care · {project.name}", persist=False)
    plan_json = dict(job.plan_json or {})
    plan_json["care_plan_id"] = plan.id
    if retry:
        plan_json["care_retry"] = retry
    job.plan_json = plan_json
    flag_modified(job, "plan_json")
    now = _now()
    plan.last_run_at, plan.last_job_id = now, job.id
    plan.next_run_at = now + timedelta(days=CADENCE_DAYS.get(plan.cadence, 7))
    db.commit()
    db.refresh(job)
    return job


def run_now(db: Session, username: str, project_id: str) -> dict[str, Any]:
    project = _project(db, username, project_id)
    plan = db.query(CarePlan).filter(CarePlan.project_id == project.id).order_by(CarePlan.created_at).first()
    if plan is None or not plan.enabled:
        raise HTTPException(409, "Turn on Saker Care for this project first.")
    return _run_or_explain(db, plan)


def _run_or_explain(db: Session, plan: CarePlan) -> dict[str, Any]:
    job = start_run(db, plan)
    if job is None:
        raise HTTPException(429, "You've reached your usage limit for now. It runs again on its own once the limit resets.")
    return {"job_id": job.id}


def run_due(db: Session, now: datetime | None = None) -> int:
    """Scheduler: daily checks of every Guardian's sites (no AI, no usage), then research runs that are due."""
    now = now or _now()
    try:
        uptime_due(db, now)
    except Exception as exc:  # noqa: BLE001 - uptime never stops the daily checks
        db.rollback()
        log.error("Guardian uptime check failed (%s)", type(exc).__name__)
    try:
        renewals_due(db, now)
    except Exception as exc:  # noqa: BLE001 - renewal look-ups never stop the daily checks
        db.rollback()
        log.error("Guardian renewal check failed (%s)", type(exc).__name__)
    stale = now - timedelta(hours=CHECK_EVERY_HOURS)
    for plan in (db.query(CarePlan).filter(CarePlan.enabled.is_(True), CarePlan.assets_json.is_not(None))
                 .filter((CarePlan.last_check_at.is_(None)) | (CarePlan.last_check_at <= stale)).limit(20).all()):
        if not plan.assets_json:
            continue
        try:
            run_checks(db, plan)
        except Exception as exc:  # noqa: BLE001 - one site never stops the others
            db.rollback()
            log.error("Guardian check failed (%s)", type(exc).__name__)
    started = 0
    due = (db.query(CarePlan).filter(CarePlan.enabled.is_(True), CarePlan.next_run_at.is_not(None),
                                     CarePlan.next_run_at <= now).limit(50).all())
    for plan in due:
        try:
            if start_run(db, plan) is not None:
                started += 1
        except Exception as exc:  # noqa: BLE001 - one plan never stops the others
            db.rollback()
            log.error("Saker Care run failed to start (%s)", type(exc).__name__)
    try:
        morning_briefs(db, now)
    except Exception as exc:  # noqa: BLE001 - the brief never stops Care
        db.rollback()
        log.error("Saker Care brief failed (%s)", type(exc).__name__)
    return started


# ------------------------------------------------------------------ uptime, every hour

PING_EVERY_MINUTES = 55
CONFIRM_AFTER_MINUTES = 4   # one failed look could be a blip: look again this soon before telling anyone
DOWN_EVERY_MINUTES = 10     # while a site is down, look this often so "it's back" arrives quickly
STILL_DOWN_HOURS = 24       # one reminder if it's still down after this long

# Why a site isn't answering, in plain words, and what the owner can do about it.
_CAUSES = {
    "dns": ("its web address doesn't lead anywhere (the domain doesn't resolve)",
            "Check the domain hasn't expired at your registrar and that its DNS records still point to your host."),
    "certificate": ("browsers would show a security warning: its HTTPS certificate isn't valid",
                    "Renew or reissue the certificate at your host (most hosts do this free with Let's Encrypt)."),
    "expired": ("its HTTPS certificate has expired, so browsers block it",
                "Renew the certificate at your host (most hosts do this free with Let's Encrypt)."),
    "timeout": ("it took more than 12 seconds without answering, so the server is overloaded or stuck",
                "Restart the site at your host, and check whether a traffic spike or a long task is holding it up."),
    "refused": ("the server refused the connection, so the hosting is stopped or the server is off",
                "Open your hosting dashboard and start the site, or check your plan and billing there."),
    "gateway": ("your host answered, but the app behind it isn't running",
                "Restart or redeploy the site at your host, then check its error log for why it stopped."),
    "server": ("the site's own code is failing on every visit",
               "Undo the most recent change, update or plugin, then check the site's error log."),
    "gone": ("the page isn't there any more (not found)",
             "Put the page back, or redirect its address to the right page."),
    "redirects": ("it sends visitors round in a loop of redirects",
                  "Check the redirect and HTTPS settings at your host or in your site's settings."),
    "other": ("it isn't answering", "Open it yourself to see what visitors see, and check your hosting dashboard."),
}


def _diagnose_exception(url: str, exc: Exception) -> str:
    import requests

    if isinstance(exc, HTTPException):
        detail = str(exc.detail).lower()
        return "dns" if "resolved" in detail else "redirects" if "redirect" in detail else "other"
    if isinstance(exc, requests.exceptions.SSLError):
        days = guardian_checks.certificate_days_left(url)
        return "expired" if days is not None and days < 0 else "certificate"
    if isinstance(exc, requests.exceptions.Timeout):
        return "timeout"
    if isinstance(exc, requests.exceptions.ConnectionError):
        text = str(exc).lower()
        if any(w in text for w in ("name or service not known", "nodename nor servname", "getaddrinfo", "name resolution")):
            return "dns"
        return "refused"
    return "other"


def _diagnose_status(status: int) -> str | None:
    if status in {502, 503, 504, 520, 521, 522, 523, 524}:
        return "gateway"
    if status >= 500:
        return "server"
    if status in {404, 410}:
        return "gone"
    return None


def _ping(url: str) -> tuple[bool, int | None, str | None]:
    """Is the site answering? (up, milliseconds, cause key from _CAUSES). A plain request: no AI, no usage."""
    import requests

    try:
        response, _, ms = guardian_checks._get(url, timeout=12)
        status = response.status_code
        response.close()
        cause = _diagnose_status(status)
        return (cause is None), round(ms), cause
    except (HTTPException, requests.RequestException) as exc:
        return False, None, _diagnose_exception(url, exc)


def _cause_words(cause: str | None) -> tuple[str, str]:
    return _CAUSES.get(cause or "other", _CAUSES["other"])


def _down_message(asset: dict, cause: str | None, since: datetime, now: datetime) -> str:
    why, todo = _cause_words(cause)
    minutes = max(1, round((now - since).total_seconds() / 60))
    return (f"{asset['url']} has been down for about {minutes} minutes: {why}. What to do: {todo} "
            f"Or tap Fix it with Saker on the Care page: Saker finds the cause and fixes it with you. "
            f"Saker keeps checking every {DOWN_EVERY_MINUTES} minutes and tells you the moment it's back.")


def _due(asset: dict, now: datetime) -> bool:
    last = _parse(asset.get("pinged_at"))
    if not last:
        return True
    if asset.get("suspect_since"):
        wait = CONFIRM_AFTER_MINUTES
    elif asset.get("up") is False:
        wait = DOWN_EVERY_MINUTES
    else:
        wait = PING_EVERY_MINUTES
    return now - last >= timedelta(minutes=wait)


def uptime_due(db: Session, now: datetime | None = None) -> int:
    """Check that each site a Guardian looks after is up, and tell the person when one goes down (confirmed by a
    second look a few minutes later, so a single blip never wakes anyone), why, what to do, and when it's back.
    Every hour while up, every few minutes while down. The full daily check stays in run_checks."""
    from app.services.notification_service import work_enabled

    now = now or _now()
    pinged = 0
    plans = (db.query(CarePlan).filter(CarePlan.enabled.is_(True), CarePlan.assets_json.is_not(None)).limit(200).all())
    for plan in plans:
        assets = [dict(a) for a in (plan.assets_json or [])]
        changed = False
        for asset in assets:
            if asset.get("role") == "competitor" or not asset.get("url") or not _due(asset, now):
                continue
            up, ms, cause = _ping(asset["url"])
            was_up = asset.get("up", True) is not False
            name = asset.get("label") or asset["url"]
            asset.update({"ms": ms, "pinged_at": now.isoformat()})
            if not up and was_up and not asset.get("suspect_since"):
                asset["suspect_since"] = now.isoformat()  # look again in a few minutes before saying anything
            elif not up and was_up:
                since = _parse(asset.pop("suspect_since")) or now
                why, todo = _cause_words(cause)
                asset.update({"up": False, "down_since": since.isoformat(), "cause": cause, "why": why, "todo": todo})
                if work_enabled(db, plan.username):
                    _notify(db, plan, f"{name} is down", _down_message(asset, cause, since, now), now)
            elif not up:
                why, todo = _cause_words(cause)
                asset.update({"cause": cause, "why": why, "todo": todo})
                since = _parse(asset.get("down_since")) or now
                if not asset.get("reminded") and now - since >= timedelta(hours=STILL_DOWN_HOURS):
                    asset["reminded"] = True
                    if work_enabled(db, plan.username):
                        _notify(db, plan, f"{name} is still down", _down_message(asset, cause, since, now), now)
            else:
                asset.pop("suspect_since", None)
                if not was_up:
                    since = _parse(asset.get("down_since"))
                    fixed = bool(asset.get("fix_job_id"))
                    for key in ("down_since", "cause", "why", "todo", "reminded", "fix_job_id", "fix_started_at"):
                        asset.pop(key, None)
                    gone = f" after about {max(1, round((now - since).total_seconds() / 60))} minutes" if since else ""
                    if work_enabled(db, plan.username):
                        _notify(db, plan, f"{name} is back up",
                                f"{asset['url']} is answering again{gone}" + (", after Saker's fix." if fixed else "."), now)
                asset["up"] = True
            changed = True
            pinged += 1
        if changed:
            plan.assets_json = assets
            flag_modified(plan, "assets_json")
            db.commit()
    return pinged


# ------------------------------------------------------------------ fixing a site that's down

# What to look at first for each cause, so the task starts in the right place instead of from scratch.
_FIRST_LOOK = {
    "dns": "Look up the domain's DNS records and its registration (RDAP/WHOIS): has it expired, or do the records no "
           "longer point to the host?",
    "certificate": "Look at the certificate the site serves (issuer, names, dates) and whether the host's automatic "
                   "renewal is set up for this domain.",
    "expired": "Look at the certificate's dates and why the host's automatic renewal stopped (often DNS no longer "
               "pointing to the host, or a lapsed plan).",
    "timeout": "Open the hosting dashboard: CPU, memory, recent deploys and logs. Look for a stuck process, a traffic "
               "spike or a long-running task.",
    "refused": "Open the hosting dashboard: is the service stopped, out of credit or paused? Check billing and the "
               "last deploy.",
    "gateway": "Open the hosting dashboard and the app's logs: the app behind the host crashed or isn't starting. Find "
               "the error in the latest deploy or start-up logs.",
    "server": "Read the app's error logs and the most recent change (deploy, update, plugin): every visit fails.",
    "gone": "Find what changed: a removed page, a changed route or a missing redirect.",
    "redirects": "Follow the redirects one by one (curl -I) and find the setting that loops: HTTPS, www or a plugin.",
    "other": "Open the site yourself, see what visitors see, then check the hosting dashboard.",
}


def fix_goal(asset: dict, plan: CarePlan, now: datetime) -> str:
    """The task that brings a down site back: it starts from what Care already knows."""
    cause = asset.get("cause") or "other"
    why, todo = _cause_words(cause)
    since = _parse(asset.get("down_since")) or now
    minutes = max(1, round((now - since).total_seconds() / 60))
    gone = f"about {minutes} minutes" if minutes < 120 else f"about {round(minutes / 60)} hours"
    return "\n\n".join([
        f"The site {asset['url']} is down and has been for {gone}. Saker Care found that {why}.",
        f"Bring it back up. Start here: {_FIRST_LOOK.get(cause, _FIRST_LOOK['other'])} The usual fix: {todo}",
        "Use what the person connected (their hosting, domain or code apps, e.g. Railway, Vercel, Netlify, "
        "Cloudflare, GitHub) to read logs and settings; if none is connected, use the browser with their sign-in, or "
        "tell them exactly where to look. Reading and checking needs no OK. Before anything that changes the live "
        "site or account (restart, redeploy, roll back, change DNS, renew, pay), say exactly what you'll do and why, "
        "and wait for their OK.",
        "When you've made a change, open the site again to check it answers, and say plainly: what was wrong, what "
        "you did, and anything they should do so it doesn't happen again. If you can't fix it from here, say the one "
        "next step they need to take, as simply as possible.",
    ]) + (f"\n\nAbout this project: {plan.about}" if getattr(plan, "about", None) else "")


def fix_down(db: Session, username: str, guardian_id: str, url: str) -> dict[str, Any]:
    """One tap on a down site: start a task that finds the cause and fixes it with the person. Never two at once."""
    from app.services import agent_loop, work_usage

    plan = _guardian(db, username, guardian_id)
    assets = [dict(a) for a in (plan.assets_json or [])]
    asset = next((a for a in assets if a.get("url") == url and a.get("role") != "competitor"), None)
    if asset is None:
        raise HTTPException(404, "That site isn't in this care plan.")
    if asset.get("up") is not False:
        raise HTTPException(409, "That site is answering now, so there's nothing to fix.")
    running = db.get(WorkJob, asset["fix_job_id"]) if asset.get("fix_job_id") else None
    if running is not None and running.status not in {"completed", "failed", "cancelled"}:
        return {"job_id": running.id, "started": False}
    try:
        work_usage.require_task_available(db, username)
    except PermissionError as exc:
        raise HTTPException(402, str(exc)) from exc
    now = _now()
    name = asset.get("label") or url.replace("https://", "").replace("http://", "").rstrip("/")
    job = agent_loop.create(db, username, plan.project_id, fix_goal(asset, plan, now), title=f"Fix {name}"[:200],
                            persist=False)
    asset.update({"fix_job_id": job.id, "fix_started_at": now.isoformat()})
    plan.assets_json = assets
    flag_modified(plan, "assets_json")
    db.commit()
    return {"job_id": job.id, "started": True}


def _fix_out(db: Session, asset: dict) -> dict[str, Any] | None:
    """Where Saker's fix for a down site is: running, or ended (the person opens the task to see what it found)."""
    job_id = asset.get("fix_job_id")
    if not job_id or asset.get("up") is not False:
        return None
    job = db.get(WorkJob, job_id)
    if job is None:
        return None
    state = "working" if job.status not in {"completed", "failed", "cancelled"} else (
        "stopped" if job.status == "cancelled" else "failed" if job.status == "failed" else "done")
    return {"job_id": job_id, "state": state, "started_at": asset.get("fix_started_at")}


# ------------------------------------------------------------------ renewals, once a day

# A lapsed domain takes the site AND its email down, and someone else can register the name; an expired certificate
# makes browsers block the site. Both are easy to fix days ahead and painful after, so Care warns early and again
# as the day gets closer (each step once), and says when it's been renewed.
RENEWALS_EVERY_HOURS = 20
DOMAIN_WARN_DAYS = (30, 14, 7, 3, 1, 0)
# Certificates normally renew themselves about 30 days ahead, so one under 14 days means renewal has stopped.
CERTIFICATE_WARN_DAYS = (14, 7, 3, 1, 0)


def _warn_level(days: int, steps: tuple[int, ...]) -> int | None:
    """The tightest warning step `days` has reached (0 = due or past), or None when it's still far off."""
    reached = [s for s in steps if days <= s]
    return min(reached) if reached else None


def _in_days(days: int) -> str:
    if days < 0:
        return f"expired {-days} day{'s' if days != -1 else ''} ago"
    return "expires today" if days == 0 else "expires tomorrow" if days == 1 else f"expires in {days} days"


def _domain_note(site: str, info: dict) -> tuple[str, str]:
    domain, days = info["domain"], int(info["days"])
    at = f" at {info['registrar']}" if info.get("registrar") else " where you bought it (your registrar)"
    try:
        date = datetime.fromisoformat(info["expires"]).strftime("%b %d, %Y").replace(" 0", " ")
    except (KeyError, ValueError):
        date = "soon"
    if days < 0:
        return (f"{domain} has expired",
                f"Your domain {domain} expired on {date}. Renew it right away{at}: most registrars allow a short grace "
                f"period, after which the name can be lost for good. Until then {site} and any email on {domain} may stop working.")
    return (f"{domain} {_in_days(days)}",
            f"Your domain {domain} is registered until {date}. Renew it{at} and turn on auto-renew. If it lapses, {site} "
            f"and any email on {domain} stop working, and someone else can register the name.")


def _certificate_note(site: str, info: dict) -> tuple[str, str]:
    host, days = info["host"], int(info["days"])
    if days < 0:
        return (f"{host}'s security certificate has expired",
                f"Browsers now block {site} with a security warning. Renew or reissue the certificate at your host "
                "(most do it free with Let's Encrypt); it usually takes a few minutes.")
    return (f"{host}'s security certificate {_in_days(days)}",
            f"Certificates usually renew themselves about a month ahead, so this one's automatic renewal seems to have "
            f"stopped. Renew or reissue it at your host (most do it free with Let's Encrypt), or visitors to {site} "
            "will see a security warning and most will leave.")


def _renewal_step(db: Session, plan: CarePlan, asset: dict, kind: str, info: dict | None, steps: tuple[int, ...],
                  note: Callable[[str, dict], tuple[str, str]], site: str, now: datetime, notify: bool) -> None:
    alerted = dict(asset.get("renew_alerted") or {})
    if not info:
        return
    level = _warn_level(int(info["days"]), steps)
    before = alerted.get(kind)
    if level is not None and (before is None or level < before):
        alerted[kind] = level
        if notify:
            title, message = note(site, info)
            _notify(db, plan, title, message, now)
    elif level is None and before is not None:
        alerted.pop(kind, None)  # renewed since the last warning: close the loop
        if notify:
            what = f"{info['domain']} is renewed" if kind == "domain" else f"{info['host']}'s certificate is renewed"
            _notify(db, plan, what, f"Thanks, nothing more to do. It's good for another {int(info['days'])} days, and "
                                    "Saker Care keeps an eye on it.", now)
    asset["renew_alerted"] = alerted


def renewals_due(db: Session, now: datetime | None = None, *, limit: int = 200) -> int:
    """Once a day per site: when its domain registration and HTTPS certificate run out, with heads-ups before either
    lapses. Plain lookups (RDAP for domains), no AI, no usage. Returns how many sites were checked."""
    from app.services.notification_service import work_enabled

    now = now or _now()
    checked = 0
    domains: dict[str, dict | None] = {}  # one lookup per domain per pass, however many sites share it
    plans = (db.query(CarePlan).filter(CarePlan.enabled.is_(True), CarePlan.assets_json.is_not(None)).limit(limit).all())
    for plan in plans:
        assets = [dict(a) for a in (plan.assets_json or [])]
        changed = False
        notify = work_enabled(db, plan.username)
        for asset in assets:
            url = asset.get("url")
            if asset.get("role") == "competitor" or not url:
                continue
            last = _parse((asset.get("renewals") or {}).get("checked_at"))
            if last and now - last < timedelta(hours=RENEWALS_EVERY_HOURS):
                continue
            host = (urlparse(url).hostname or "").lower()
            if host not in domains:
                domains[host] = guardian_checks.domain_expiry(url)
            domain = domains[host]
            certificate = guardian_checks.certificate_expiry(url)
            site = asset.get("label") or url.replace("https://", "").replace("http://", "").rstrip("/")
            _renewal_step(db, plan, asset, "domain", domain, DOMAIN_WARN_DAYS, _domain_note, site, now, notify)
            _renewal_step(db, plan, asset, "certificate", certificate, CERTIFICATE_WARN_DAYS, _certificate_note, site,
                          now, notify)
            asset["renewals"] = {
                "checked_at": now.isoformat(),
                "domain": ({k: domain.get(k) for k in ("domain", "expires", "registrar", "days")} if domain else None),
                "certificate_days": certificate["days"] if certificate else None,
            }
            changed = True
            checked += 1
        if changed:
            plan.assets_json = assets
            flag_modified(plan, "assets_json")
            db.commit()
    return checked


def _renewals_out(asset: dict, now: datetime) -> dict[str, Any] | None:
    """What the Care page shows under a site: days left now (not as of the last look), and whether it needs action."""
    seen = asset.get("renewals") or {}
    checked = _parse(seen.get("checked_at"))
    if not checked:
        return None
    gone = max(0, (now - checked).days)
    domain = seen.get("domain") or None
    out: dict[str, Any] = {}
    if domain and domain.get("days") is not None:
        days = int(domain["days"]) - gone
        out["domain"] = {"name": domain.get("domain"), "days": days, "expires": domain.get("expires"),
                         "registrar": domain.get("registrar"), "warn": _warn_level(days, DOMAIN_WARN_DAYS) is not None}
    if seen.get("certificate_days") is not None:
        days = int(seen["certificate_days"]) - gone
        out["certificate"] = {"days": days, "warn": _warn_level(days, CERTIFICATE_WARN_DAYS) is not None}
    return out or None


def _notify(db: Session, plan: CarePlan, title: str, message: str, now: datetime) -> None:
    key = f"guardian-uptime:{plan.id}:{title}:{now.isoformat()[:13]}"
    identity = hashlib.sha256(f"{plan.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=plan.username, event_key=key, kind="care_alert", work_job_id=None,
                            mission_id=None, title=title[:200], message=message[:1000], created_at=now))
        _email(db, plan.username, title[:200], message)


# ------------------------------------------------------------------ the Care dashboard

def overview(db: Session, username: str) -> dict[str, Any]:
    """Everything Care is doing for this person, across projects: what it looks after (up or down right now),
    ideas waiting for their OK, and what changed after ideas were applied."""
    now = _now()
    projects = {p.id: p for p in db.query(Project).filter(Project.username == username).all()}
    guardians = []
    for plan in db.query(CarePlan).filter(CarePlan.username == username).order_by(CarePlan.created_at).all():
        project = projects.get(plan.project_id)
        if project is None:
            continue
        waiting = db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.status == "new").count()
        guardians.append({**plan_out(plan, project), "ideas_waiting": waiting, "project_name": project.name,
                          "uptime": [{**{k: a.get(k) for k in ("url", "label", "up", "ms", "pinged_at", "down_since", "why", "todo")},
                                      "renewals": _renewals_out(a, now), "fix": _fix_out(db, a)}
                                     for a in (plan.assets_json or []) if a.get("role") != "competitor"]})
    ideas = (db.query(CareIdea).filter(CareIdea.username == username).order_by(CareIdea.created_at.desc()).limit(200).all())
    waiting = [{**idea_out(i), "project_name": projects[i.project_id].name if i.project_id in projects else ""}
               for i in ideas if i.status == "new"][:30]
    done = [{**idea_out(i), "project_name": projects[i.project_id].name if i.project_id in projects else ""}
            for i in ideas if i.status in {"approved", "auto", "undone", "rolled_back"}][:20]
    sites = [u for g in guardians if g.get("enabled") for u in g["uptime"]]
    return {
        "guardians": guardians,
        "waiting": waiting,
        "done": done,
        "summary": {"guardians": len(guardians), "sites": len(sites),
                    "down": sum(1 for u in sites if u.get("up") is False),
                    "renewals_due": sum(1 for u in sites for part in (u.get("renewals") or {}).values() if part.get("warn")),
                    "waiting": len(waiting)},
    }


def care_plan_id(job: WorkJob) -> str | None:
    return (job.plan_json or {}).get("care_plan_id")


# ------------------------------------------------------------------ ideas

def idea_out(idea: CareIdea) -> dict[str, Any]:
    return {"id": idea.id, "project_id": idea.project_id, "title": idea.title, "why": idea.why, "example": idea.example,
            "evidence": idea.evidence_json or [], "action": idea.action, "impact": idea.impact, "effort": idea.effort,
            "safe": idea.safe, "status": idea.status, "note": idea.note, "job_id": idea.job_id, "plan_id": idea.plan_id,
            "result": idea.result_json, "measured_at": _iso(idea.measured_at),
            "created_at": _utc(idea.created_at).isoformat() if idea.created_at else None}


def propose(db: Session, job: WorkJob, args: dict[str, Any]) -> CareIdea:
    """Called by the propose_idea tool during a Care run."""
    plan = db.get(CarePlan, care_plan_id(job) or "")
    if plan is None:
        raise ValueError("propose_idea is only for Saker Care runs.")
    made = db.query(CareIdea).filter(CareIdea.source_job_id == job.id).count()
    if made >= MAX_IDEAS_PER_RUN:
        raise ValueError(f"That's {MAX_IDEAS_PER_RUN} ideas already: bring only the best ones.")
    title = str(args.get("title") or "").strip()[:200]
    action = str(args.get("action") or "").strip()
    if not title or not action:
        raise ValueError("Each idea needs a title and the action Saker will take.")
    why = str(args.get("why") or "").strip()
    example = str(args.get("example") or "").strip()
    if len(why) < MIN_WHY:
        raise ValueError("Say why it's worth their time in 2-4 sentences: the benefit and the evidence it works.")
    if len(example) < MIN_EXAMPLE:
        raise ValueError("Show the actual example (the draft post, the new copy, the before/after or the exact change), "
                         "so they can judge it without imagining it.")
    if (earlier := _same_idea(db, plan, title)) is not None:
        raise ValueError(f"That idea was already brought before as \"{earlier.title}\" "
                         f"({_STATUS_WORDS.get(earlier.status, earlier.status)}). Bring something new.")
    evidence = _checked_evidence(job, plan, args.get("evidence"))
    impact = str(args.get("impact") or "medium").lower()
    idea = CareIdea(
        id=uuid4().hex, plan_id=plan.id, username=job.username, project_id=plan.project_id, title=title,
        why=why[:3000], example=example[:8000],
        evidence_json=evidence, action=action[:6000], impact=impact if impact in IMPACT else "medium",
        effort=str(args.get("effort") or "medium").lower()[:16], safe=bool(args.get("safe")), status="new",
        source_job_id=job.id, created_at=_now(),
    )
    db.add(idea)
    db.flush()
    if plan.auto_apply and idea.safe:
        if _usage_left(db, job.username):
            _apply(db, idea, note=None, status="auto")
        else:  # never start work past their limit: it waits for their OK like any other idea
            idea.note = "Saker would have done this on its own, but your usage limit was reached. Approve it once it resets."
    return idea


MAX_EXCERPT = 600


def _app_excerpt(job: WorkJob, app: str) -> str:
    """What Saker last read from this app in the check (kept on the step), so the idea can show it."""
    agent = dict((job.plan_json or {}).get("agent") or {})
    latest = ""
    for entry in agent.get("transcript") or []:
        if isinstance(entry, dict) and entry.get("type") == "tool" and entry.get("app") == app and entry.get("read"):
            latest = str(entry["read"]).strip()
    latest = re.sub(r"\n{3,}", "\n\n", latest)
    return latest if len(latest) <= MAX_EXCERPT else latest[:MAX_EXCERPT].rsplit(" ", 1)[0] + "…"


def _app_readings(job: WorkJob) -> set[str]:
    """Connected apps Saker read successfully in this check."""
    agent = dict((job.plan_json or {}).get("agent") or {})
    return {str(e["app"]) for e in agent.get("transcript") or []
            if isinstance(e, dict) and e.get("type") == "tool" and e.get("app") and e.get("status") == "done"}


def _checked_evidence(job: WorkJob, plan: CarePlan, items: Any) -> list[dict]:
    """The idea's sources, only if Saker opened each one in this check (or it's a site this Guardian measures), or
    read that connected app in this check. A source Saker never read can't back an idea: the model is told to open it
    or leave it out."""
    from app.services import citations, mcp_bridge

    links: list[dict] = []
    apps: list[dict] = []
    for item in (items if isinstance(items, list) else [])[:3]:
        if not isinstance(item, dict):
            continue
        if str(item.get("url") or "").startswith(("http://", "https://")):
            links.append({"title": str(item.get("title") or item["url"])[:160], "url": str(item["url"])[:500]})
        elif str(item.get("app") or "").strip():
            app = str(item["app"]).strip()[:120]
            apps.append({"title": str(item.get("title") or "Your data")[:160], "app": app, "app_name": mcp_bridge.display_name(app)})
    if not links and not apps:
        raise ValueError("Back the idea with 1-3 sources you opened in this check (web_fetch or the browser), or readings "
                         "from their connected apps, so they can see why it works.")
    opened = citations.opened_in_conversation(dict((job.plan_json or {}).get("agent") or {}))
    opened.add(a.get("url", "") for a in plan.assets_json or [])
    unread = [link["url"] for link in links if link["url"] not in opened]
    if unread:
        raise ValueError("You didn't open these in this check: " + ", ".join(unread[:3]) + ". Open each with web_fetch "
                         "and make sure it says what the idea claims, or leave it out. Bring only sources you read.")
    read = _app_readings(job)
    unread_apps = sorted({a["app_name"] for a in apps if a["app"] not in read})
    if unread_apps:
        raise ValueError("You didn't read " + ", ".join(unread_apps) + " in this check. Read the numbers with that app's "
                         "tools first, or leave it out. Bring only what you read.")
    for item in apps:
        if excerpt := _app_excerpt(job, item["app"]):
            item["excerpt"] = excerpt
    return links + apps


_STATUS_WORDS = {"new": "waiting for their OK", "dismissed": "they dismissed it", "later": "they said maybe later",
                 "approved": "already done",
                 "auto": "already done", "undone": "they undid it", "rolled_back": "undone because it made things worse"}


def _words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in _FILLER}


def _same_idea(db: Session, plan: CarePlan, title: str) -> CareIdea | None:
    """An earlier idea for this plan that is the same idea, even if it's worded a little differently."""
    mine = _words(title)
    flat = " ".join(sorted(mine))
    now = _now()
    for earlier in db.query(CareIdea).filter(CareIdea.plan_id == plan.id).order_by(CareIdea.created_at.desc()).limit(500):
        if earlier.status == "later" and now - (_utc(earlier.decided_at) or now) >= timedelta(days=LATER_DAYS):
            continue  # "maybe later", a month on: it may come back, freshly researched
        theirs = _words(earlier.title or "")
        if not mine or not theirs:
            if (earlier.title or "").strip().lower() == title.lower():
                return earlier
            continue
        overlap = len(mine & theirs) / len(mine | theirs)
        if overlap >= SAME_IDEA or difflib.SequenceMatcher(None, flat, " ".join(sorted(theirs))).ratio() >= 0.9:
            return earlier
    return None


def _usage_left(db: Session, username: str) -> bool:
    from app.services import work_usage

    try:
        work_usage.require_task_available(db, username)
        return True
    except PermissionError:
        return False


EDITED_NOTE = "You edited the example before approving it."


def apply_goal(idea: CareIdea, note: str | None, *, edited: bool = False) -> str:
    """The task that carries out an idea. What the person saw and approved (the example) goes in word for word, so
    the change made is the change they approved, not a fresh rewrite of it."""
    parts = [idea.action]
    if idea.example:
        whose = "the person's own edited version" if edited else "what the person saw and approved"
        parts.append(
            f"This is {whose}. Make the result match it: use its exact wording, numbers and design (for a before/after, "
            "the after). Don't rewrite, shorten or restyle it. Only change something that truly can't work (a broken "
            "link, a size the platform rejects), and then say exactly what you changed and why.\n"
            f"<approved>\n{idea.example}\n</approved>")
    parts.append(f"Why: {idea.why}")
    if note:
        parts.append(f"The person also asked for these changes, which come before the approved version: {note}")
    parts.append("When it's done, open the live result (the page, post, email or file) and compare it with what was "
                 f"approved. End with one line on its own: \"{MATCHES}\" or \"{DIFFERS} \" followed by what differs "
                 "and why.")
    return "\n\n".join(parts)


MATCHES = "Matches what you approved."
DIFFERS = "Differs from what you approved:"
_LINE_MARKS = "*_>`#-–— \t\"'“”"


def _done_line(answer: str) -> tuple[bool | None, str]:
    """The apply task's closing line: (True, "") when it matches, (False, what differs) when it doesn't, (None, "")
    when the task didn't say. Only the last few lines count, so a quote of the instruction earlier can't fool it."""
    lines = [ln.strip(_LINE_MARKS) for ln in (answer or "").splitlines() if ln.strip(_LINE_MARKS)]
    for line in reversed(lines[-4:]):
        low = line.lower()
        if low.startswith(DIFFERS.lower().rstrip(":")):
            rest = line[len(DIFFERS.rstrip(":")):].lstrip(" :–—-").strip()
            return False, rest[:400] or "Saker changed something. Open the task to see what and why."
        if low.startswith(MATCHES.lower().rstrip(".")):
            return True, ""
    return None, ""


def after_apply(db: Session, job: WorkJob, answer: str = "", *, failed: bool = False, stopped: bool = False) -> CareIdea | None:
    """An idea's task has ended. Keep how it went on the idea (shown on its card) and tell the person: done as they
    approved it, done with a difference (and what), or not finished. No commit; the caller saves."""
    idea = (db.query(CareIdea).filter(CareIdea.username == job.username, CareIdea.job_id == job.id)
            .order_by(CareIdea.decided_at.desc()).first())
    if idea is None or idea.status not in {"approved", "auto"}:
        return None
    if failed or stopped:
        done: dict[str, Any] = {"state": "failed", **({"stopped": True} if stopped else {})}
    else:
        matches, differs = _done_line(answer)
        done = {"state": "matches" if matches else "differs" if matches is False else "done"}
        if differs:
            done["differs"] = differs
    done["at"] = _now().isoformat()
    idea.result_json = {**(idea.result_json or {}), "done": done}
    flag_modified(idea, "result_json")

    from app.services.notification_service import work_enabled
    if stopped or not work_enabled(db, job.username):
        return idea  # they stopped it themselves: no need to tell them
    project = db.get(Project, idea.project_id)
    name = project.name if project else "your project"
    title, message, kind = {
        "matches": (f"Done for {name}: {idea.title}", "Done just as you approved it.", "care_done"),
        "done": (f"Done for {name}: {idea.title}", "Done. Open it to check the result.", "care_done"),
        "differs": (f"Done for {name}, with a difference", f"{idea.title}. {done.get('differs', '')}", "care_differs"),
        "failed": (f"Couldn't finish for {name}: {idea.title}",
                   "Saker stopped before it was done. Open the task and reply to try again.", "care_differs"),
    }[done["state"]]
    if done["state"] in {"matches", "done"} and (plan := db.get(CarePlan, idea.plan_id)) is not None and plan.assets_json:
        message += " Saker measures the result at its next check."
    key = f"{job.id}:care_done"
    identity = hashlib.sha256(f"{job.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=job.username, event_key=key, kind=kind, work_job_id=job.id,
                            mission_id=None, title=title[:200], message=message[:1000], created_at=_now()))
    return idea


def _apply(db: Session, idea: CareIdea, *, note: str | None, status: str, edited: bool = False) -> WorkJob:
    from app.services import agent_loop

    goal = apply_goal(idea, note, edited=edited)
    job = agent_loop.create(db, idea.username, idea.project_id, goal, title=idea.title, persist=False)
    idea.status, idea.job_id, idea.decided_at = status, job.id, _now()
    idea.note = " ".join(part for part in (EDITED_NOTE if edited else "", note or "") if part)[:2000] or None
    plan = db.get(CarePlan, idea.plan_id)
    if plan is not None and plan.checks_json and not idea.baseline_json:
        # What the project measured before this change, so its result is measured (and a bad automatic change
        # is undone) even when its task finishes before the next daily check.
        idea.baseline_json = plan.checks_json[-1]
    return job


MAX_FOLLOW_UPS = 3
FOLLOW_UPS = {"match", "retry", "keep"}


def match_goal(idea: CareIdea, differs: str) -> str:
    """The task that makes a finished change match what the person approved, after it came out different."""
    parts = [f"Saker already made this change for the person: {idea.action}",
             f"But the live result differs from what they approved: {differs or 'see the earlier task for what changed.'}",
             "Make the live result match the approved version now. Open the live result first and change only what "
             "differs. If something truly can't be done the approved way (the platform doesn't allow it), do the "
             "closest version and say exactly why."]
    if idea.example:
        parts.append(f"<approved>\n{idea.example}\n</approved>")
    parts.append("When it's done, open the live result again and compare it with what was approved. End with one line "
                 f"on its own: \"{MATCHES}\" or \"{DIFFERS} \" followed by what still differs and why.")
    return "\n\n".join(parts)


def follow_up(db: Session, username: str, idea_id: str, kind: str) -> dict[str, Any]:
    """One tap after an approved idea's task ended: make a different result match what was approved ("match"),
    try a stopped one again ("retry"), or keep the difference as it is ("keep")."""
    from app.services import agent_loop, work_usage

    if kind not in FOLLOW_UPS:
        raise HTTPException(422, "Choose match, retry or keep.")
    idea = _idea(db, username, idea_id)
    result = dict(idea.result_json or {})
    done = dict(result.get("done") or {})
    state = done.get("state")
    if idea.status not in {"approved", "auto"} or result.get("undo_job_id"):
        raise HTTPException(409, "This change was undone, so there's nothing to follow up.")
    job = db.get(WorkJob, idea.job_id) if idea.job_id else None
    running = job is not None and job.status not in {"completed", "failed", "cancelled"}
    if state == "working" and not running:
        # A follow-up that was stopped before it finished: offer the same choice again.
        state = "differs" if done.get("kind") == "match" else "failed"
        done["state"] = state
    wanted = {"match": "differs", "keep": "differs", "retry": "failed"}[kind]
    if state != wanted:
        raise HTTPException(409, "Saker is already on it." if state == "working" else
                            "That isn't needed: this change wasn't done differently." if wanted == "differs" else
                            "That isn't needed: this change wasn't stopped.")
    if kind == "keep":
        done["kept"] = True
        idea.result_json = {**result, "done": done}
        flag_modified(idea, "result_json")
        db.commit()
        return idea_out(idea)
    tries = int(result.get("follow_ups") or 0)
    if tries >= MAX_FOLLOW_UPS:
        raise HTTPException(409, f"Saker has tried {MAX_FOLLOW_UPS} times. Open the task and tell it what to do differently.")
    if running:
        raise HTTPException(409, "Its task is still running. Wait for it to finish.")
    try:
        work_usage.require_task_available(db, username)
    except PermissionError as exc:
        raise HTTPException(402, str(exc)) from exc
    goal = match_goal(idea, str(done.get("differs") or "")) if kind == "match" else apply_goal(idea, idea.note)
    title = f"Make it match: {idea.title}" if kind == "match" else idea.title
    new_job = agent_loop.create(db, username, idea.project_id, goal, title=title[:200], persist=False)
    idea.job_id = new_job.id
    idea.result_json = {**result, "follow_ups": tries + 1,
                        "done": {"state": "working", "kind": kind, "at": _now().isoformat(),
                                 **({"differs": done["differs"]} if done.get("differs") else {})}}
    flag_modified(idea, "result_json")
    db.commit()
    return {**idea_out(idea), "job_id": new_job.id}


def _idea(db: Session, username: str, idea_id: str) -> CareIdea:
    idea = db.get(CareIdea, idea_id)
    if not idea or idea.username != username:
        raise HTTPException(404, "Idea not found")
    return idea


def approve(db: Session, username: str, idea_id: str, note: str | None = None, example: str | None = None) -> dict[str, Any]:
    """Do the idea. ``example`` is the person's own edit of the draft Saker showed: that version is what gets done."""
    from app.services import work_usage

    idea = _idea(db, username, idea_id)
    if idea.status not in {"new", "dismissed", "later"}:
        raise HTTPException(409, "This idea is already being worked on.")
    edited_text = (example or "").strip()
    edited = bool(edited_text) and edited_text != (idea.example or "").strip()
    if example is not None and not edited_text:
        raise HTTPException(422, "The example can't be empty. Undo your edit, or write what Saker should use.")
    try:
        work_usage.require_task_available(db, username)
    except PermissionError as exc:
        raise HTTPException(402, str(exc)) from exc
    if edited:
        idea.example = edited_text[:8000]
    job = _apply(db, idea, note=(note or "").strip()[:2000] or None, status="approved", edited=edited)
    db.commit()
    return {**idea_out(idea), "job_id": job.id}


def dismiss(db: Session, username: str, idea_id: str, reason: str | None = None, why: str | None = None) -> dict[str, Any]:
    """Not now. `why` is the one-tap answer (NOT_NOW); "later" lets the idea come back after a month. `reason` is
    anything they wrote. Both go into the next check, so the ideas get better."""
    idea = _idea(db, username, idea_id)
    if idea.status != "new":
        raise HTTPException(409, "Only new ideas can be dismissed.")
    if why is not None and why not in NOT_NOW:
        raise HTTPException(422, "Pick one of the reasons offered.")
    written = (reason or "").strip()
    note = ": ".join(part for part in (NOT_NOW.get(why or ""), written) if part)[:500] or None
    idea.status, idea.note, idea.decided_at = ("later" if why == "later" else "dismissed"), note, _now()
    db.commit()
    return idea_out(idea)


def list_ideas(db: Session, username: str, project_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    q = db.query(CareIdea).filter(CareIdea.username == username)
    if project_id:
        q = q.filter(CareIdea.project_id == project_id)
    if status:
        q = q.filter(CareIdea.status == status)
    return [idea_out(i) for i in q.order_by(CareIdea.created_at.desc()).limit(100).all()]


def after_run(db: Session, job: WorkJob) -> None:
    """When a Care run finishes: tell the person how many ideas are waiting (no commit; the caller saves)."""
    plan = db.get(CarePlan, care_plan_id(job) or "")
    if plan is None:
        return
    new = db.query(CareIdea).filter(CareIdea.source_job_id == job.id).all()
    waiting = [i for i in new if i.status == "new"]
    applied = [i for i in new if i.status == "auto"]
    from app.services.notification_service import work_enabled

    if not new or not work_enabled(db, job.username):
        return
    project = db.get(Project, plan.project_id)
    name = project.name if project else "your project"
    parts = []
    if waiting:
        parts.append(f"{len(waiting)} idea{'s' if len(waiting) != 1 else ''} waiting for your OK")
    if applied:
        parts.append(f"{len(applied)} safe improvement{'s' if len(applied) != 1 else ''} started for you")
    if plan.auto_apply and any(i.safe for i in waiting):
        parts.append("the safe ones wait because your usage limit was reached")
    key = f"{job.id}:care_ideas"
    identity = hashlib.sha256(f"{job.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=job.username, event_key=key, kind="care_ideas", work_job_id=job.id,
                            mission_id=None, title=f"Saker has ideas for {name}"[:200],
                            message=(", ".join(parts) + ". Open the project to see them.")[:1000], created_at=_now()))


def after_check_ended(db: Session, job: WorkJob, *, failed: bool = False, resets_at: Any = None) -> None:
    """A look for ideas broke off: it failed, or the usage limit stopped it halfway. Ideas it already found are
    announced, and the check runs again soon (after the limit resets, or 1 and then 4 hours after a failure) instead of
    waiting for its next day. After 3 failed tries the person hears, and it waits for its usual day. No commit."""
    plan = db.get(CarePlan, care_plan_id(job) or "")
    if plan is None or plan.last_job_id != job.id:  # only the latest check moves the schedule
        return
    after_run(db, job)
    now = _now()
    usual = _utc(plan.next_run_at) or now + timedelta(days=CADENCE_DAYS.get(plan.cadence, 7))
    flags = dict(job.plan_json or {})
    if not failed:
        reset = _parse(resets_at) or now + timedelta(hours=5)
        flags["care_limited"] = True
        plan.next_run_at = min(usual, max(reset, now) + timedelta(minutes=10))
    else:
        tries = int(flags.get("care_retry") or 0)
        if plan.enabled and tries < len(CHECK_RETRY_HOURS):
            plan.next_run_at = min(usual, now + timedelta(hours=CHECK_RETRY_HOURS[tries]))
        else:
            flags["care_gave_up"] = True
            plan.next_run_at = usual
            _check_failed_notice(db, plan, job, usual, tries + 1)
    job.plan_json = flags
    flag_modified(job, "plan_json")


def _check_failed_notice(db: Session, plan: CarePlan, job: WorkJob, next_at: datetime, tries: int) -> None:
    from app.services.notification_service import work_enabled

    if not work_enabled(db, job.username):
        return
    project = db.get(Project, plan.project_id)
    name = project.name if project else "your project"
    local = next_at.astimezone(_zone(db, job.username))
    message = (f"Saker tried {tries} time{'s' if tries != 1 else ''} and couldn't finish looking for ideas. "
               f"It looks again on {local:%A, %B} {local.day}. To try now, open Saker Care and tap Look for ideas.")
    key = f"{job.id}:care_check_failed"
    identity = hashlib.sha256(f"{job.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=job.username, event_key=key, kind="care_check_failed",
                            work_job_id=job.id, mission_id=None, title=f"Saker Care couldn't finish for {name}"[:200],
                            message=message[:1000], created_at=_now()))


PROPOSE_IDEA_SPEC = {
    "name": "propose_idea",
    "description": ("Saker Care: bring the person one concrete idea to improve their project. They approve, change or "
                    "dismiss it; once approved, a task does the 'action'."),
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short and specific, e.g. 'Add a pricing FAQ to cut support emails'"},
            "why": {"type": "string", "description": "The benefit for them and the evidence, in 2-4 sentences"},
            "example": {"type": "string", "description": "A concrete example: draft post, new copy, before/after, the exact change (Markdown)"},
            "evidence": {"type": "array", "description": (
                "1-3 sources that show it works: pages you opened in this check (web_fetch or the browser) as {title, url}, "
                "or readings from their connected apps in this check as {title, app}"),
                         "items": {"type": "object", "properties": {
                             "title": {"type": "string", "description": "What it shows, e.g. 'Orders, last 30 days'"},
                             "url": {"type": "string", "description": "A page you opened"},
                             "app": {"type": "string", "description": "The app id you read, e.g. shopify"}},
                                   "required": ["title"]}},
            "action": {"type": "string", "description": "Full instruction for the Saker task that does it once approved"},
            "impact": {"type": "string", "enum": ["high", "medium", "low"]},
            "effort": {"type": "string", "enum": ["small", "medium", "large"]},
            "safe": {"type": "boolean", "description": "True only if reversible, inside this project, and nothing is published, sent, deleted or paid for"},
        },
        "required": ["title", "why", "example", "evidence", "action", "impact", "safe"],
    },
}


# ------------------------------------------------------------------ Guardians: several per project, real checks

CHECK_EVERY_HOURS = 24
KEEP_CHECKS = 30
MAX_GUARDIANS = 10
MAX_ASSETS = 10
KINDS = {
    "website": ("Website care", "Keep the site healthy, fast and easy to find, and fix what holds it back."),
    "growth": ("Growth care", "Find realistic ways to get more customers, sales or sign-ups."),
    "social": ("Social care", "Grow the audience on social pages with content that works right now."),
    "general": ("Saker Care", "Keep looking after this and make it better."),
}


def _clean_assets(assets: list[dict] | None) -> list[dict]:
    cleaned = []
    for item in (assets or [])[:MAX_ASSETS]:
        url = str((item or {}).get("url") or "").strip()
        if not url:
            continue
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        if not url.split("//", 1)[1].split("/")[0].count("."):
            raise HTTPException(422, f"\"{url}\" doesn't look like a web address.")
        entry = {"url": url[:500], "label": str((item or {}).get("label") or "").strip()[:80]}
        if (item or {}).get("role") == "competitor":
            entry["role"] = "competitor"
        cleaned.append(entry)
    return cleaned


def _guardian(db: Session, username: str, guardian_id: str) -> CarePlan:
    plan = db.get(CarePlan, guardian_id)
    if not plan or plan.username != username:
        raise HTTPException(404, "That care plan wasn't found.")
    return plan


def list_guardians(db: Session, username: str, project_id: str) -> list[dict[str, Any]]:
    project = _project(db, username, project_id)
    plans = db.query(CarePlan).filter(CarePlan.project_id == project.id).order_by(CarePlan.created_at).all()
    out = []
    for plan in plans:
        waiting = db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.status == "new").count()
        out.append({**plan_out(plan, project), "ideas_waiting": waiting})
    return out


def create_guardian(db: Session, username: str, project_id: str, *, kind: str, name: str | None, about: str, goals: str,
                    assets: list[dict] | None, cadence: str, auto_apply: bool) -> dict[str, Any]:
    project = _project(db, username, project_id)
    if kind not in KINDS:
        raise HTTPException(422, "Choose website, growth, social or general.")
    if cadence not in CADENCE_DAYS:
        raise HTTPException(422, "Choose daily, weekly or monthly.")
    if db.query(CarePlan).filter(CarePlan.project_id == project.id).count() >= MAX_GUARDIANS:
        raise HTTPException(409, f"A project can have up to {MAX_GUARDIANS} care plans.")
    clean = _clean_assets(assets)
    if kind == "website" and not [a for a in clean if a.get("role") != "competitor"]:
        raise HTTPException(422, "Add the address of the site Saker should look after.")
    if len(about.strip()) < 10 and not clean:
        raise HTTPException(422, "Tell Saker what to look after (a website, a page, a business…).")
    now = _now()
    plan = CarePlan(id=uuid4().hex, username=username, project_id=project.id, created_at=now, updated_at=now,
                    name=(name or KINDS[kind][0]).strip()[:120], kind=kind, assets_json=clean or None,
                    about=about.strip()[:4000] or ", ".join(a["url"] for a in clean), goals=goals.strip()[:2000] or KINDS[kind][1],
                    cadence=cadence, auto_apply=auto_apply, enabled=True, next_run_at=now + timedelta(minutes=2))
    db.add(plan)
    db.commit()
    db.refresh(plan)
    if clean:
        run_checks(db, plan)  # the first measurements right away
    return {**plan_out(plan, project), "ideas_waiting": 0}


def update_guardian(db: Session, username: str, guardian_id: str, **changes: Any) -> dict[str, Any]:
    plan = _guardian(db, username, guardian_id)
    if "assets" in changes and changes["assets"] is not None:
        plan.assets_json = _clean_assets(changes.pop("assets")) or None
    changes.pop("assets", None)
    if changes.get("cadence") and changes["cadence"] not in CADENCE_DAYS:
        raise HTTPException(422, "Choose daily, weekly or monthly.")
    for key in ("name", "about", "goals", "cadence", "auto_apply", "enabled"):
        if changes.get(key) is not None:
            setattr(plan, key, changes[key].strip() if isinstance(changes[key], str) else changes[key])
    if changes.get("enabled") is True and plan.next_run_at is None:
        plan.next_run_at = _now() + timedelta(minutes=2)
    if changes.get("enabled") is False:
        plan.next_run_at = None
    plan.updated_at = _now()
    db.commit()
    project = db.get(Project, plan.project_id)
    return plan_out(plan, project)


def delete_guardian(db: Session, username: str, guardian_id: str) -> None:
    plan = _guardian(db, username, guardian_id)
    db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.status == "new").delete()
    db.delete(plan)
    db.commit()


def run_guardian(db: Session, username: str, guardian_id: str) -> dict[str, Any]:
    plan = _guardian(db, username, guardian_id)
    if not plan.enabled:
        raise HTTPException(409, "This care plan is paused. Turn it back on first.")
    return _run_or_explain(db, plan)


def check_now(db: Session, username: str, guardian_id: str) -> dict[str, Any]:
    plan = _guardian(db, username, guardian_id)
    if not plan.assets_json:
        raise HTTPException(409, "Add a site or page for Saker to check.")
    snapshot = run_checks(db, plan)
    return {**plan_out(plan, db.get(Project, plan.project_id)), "last_check": snapshot}


def _own(plan: CarePlan) -> list[dict]:
    return [a for a in plan.assets_json or [] if a.get("role") != "competitor"]


def _rivals(plan: CarePlan) -> list[dict]:
    return [a for a in plan.assets_json or [] if a.get("role") == "competitor"]


def run_checks(db: Session, plan: CarePlan) -> dict[str, Any]:
    """Measure every site the Guardian looks after, watch competitors, alert on what broke or changed,
    and record results of applied ideas."""
    snapshot: dict[str, Any] = {"at": _now().isoformat(), "sites": [guardian_checks.check_site(a["url"]) for a in _own(plan)]}
    previous = (plan.checks_json or [])[-1] if plan.checks_json else None
    _add_lighthouse(plan, snapshot)
    if rivals := _rivals(plan):
        before = {c.get("url"): c for c in (previous or {}).get("competitors") or []}
        watched = []
        for rival in rivals:
            page = guardian_checks.watch_page(rival["url"])
            page["label"] = rival.get("label") or ""
            page["changes"] = guardian_checks.competitor_changes(before.get(rival["url"]), page)
            if not page.get("up") and before.get(rival["url"], {}).get("up"):
                page = {**before[rival["url"]], "changes": [], "missed": page.get("error")}  # keep the last good look
            watched.append(page)
        snapshot["competitors"] = watched
    plan.checks_json = [*(plan.checks_json or []), snapshot][-KEEP_CHECKS:]
    flag_modified(plan, "checks_json")
    plan.last_check_at = _now()
    _alert(db, plan, previous, snapshot)
    _competitor_alert(db, plan, snapshot)
    _measure_results(db, plan, snapshot)
    _weekly_report(db, plan, snapshot)
    db.commit()
    return snapshot


REPORT_EVERY_DAYS = 7


def _add_lighthouse(plan: CarePlan, snapshot: dict) -> None:
    """Lighthouse scores once a week per site (it takes a while); in between, carry the last ones forward."""
    last: dict[str, dict] = {}
    for check in plan.checks_json or []:
        for site in check.get("sites") or []:
            if site.get("lighthouse"):
                last[site.get("url")] = site["lighthouse"]
    for site in snapshot["sites"]:
        if not site.get("up"):
            continue
        old = last.get(site.get("url"))
        fresh = old and (_now() - (_parse(old.get("at")) or _now())) < timedelta(days=guardian_checks.LIGHTHOUSE_EVERY_DAYS)
        scores = old if fresh else (guardian_checks.lighthouse(site.get("final_url") or site["url"]) or old)
        if scores:
            site["lighthouse"] = scores
            site["issues"] = [*(site.get("issues") or []), *guardian_checks.lighthouse_issues(scores)]
            if old and not fresh and scores is not old and old.get("performance", 0) - scores.get("performance", 0) >= 10:
                site["issues"].append(f"Its speed score dropped from {old['performance']} to {scores['performance']} this week.")


def weekly_report(db: Session, plan: CarePlan, snapshot: dict) -> str:
    """The week in a few lines: is everything up, what's still worth fixing, ideas waiting, and results measured."""
    sites = snapshot.get("sites") or []
    week_ago = _now() - timedelta(days=REPORT_EVERY_DAYS)
    checks = [c for c in plan.checks_json or [] if (_parse(c.get("at")) or _now()) >= week_ago]
    down_checks = sum(1 for c in checks for site in c.get("sites") or [] if not site.get("up"))
    lines = []
    if sites:
        up = sum(1 for site in sites if site.get("up"))
        speed = [site["ms"] for site in sites if site.get("ms")]
        lines.append(f"{up} of {len(sites)} site{'s' if len(sites) != 1 else ''} up now"
                     + (f", answering in {sum(speed) / len(speed) / 1000:.1f} s on average" if speed else "")
                     + (f"; it was down in {down_checks} check{'s' if down_checks != 1 else ''} this week" if down_checks else "") + ".")
        scored = [(site.get("url"), site["lighthouse"]) for site in sites if site.get("lighthouse")]
        if scored:
            lines.append("Lighthouse on phones: " + "; ".join(
                f"{(url or '').split('://')[-1].rstrip('/')} speed {s.get('performance', '?')}, accessibility "
                f"{s.get('accessibility', '?')}, SEO {s.get('seo', '?')}" for url, s in scored[:3]) + ".")
        issues = [i for site in sites for i in site.get("issues") or []]
        if issues:
            lines.append(f"Still worth fixing: {'; '.join(issues[:3])}" + ("…" if len(issues) > 3 else "."))
    moved = sorted({(c.get("label") or c.get("url")) for check in checks for c in check.get("competitors") or [] if c.get("changes")})
    if moved:
        lines.append(f"Competitors that changed their pages this week: {', '.join(moved[:4])}.")
    waiting = db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.status == "new").count()
    if waiting:
        lines.append(f"{waiting} idea{'s are' if waiting != 1 else ' is'} waiting for your OK.")
    measured = (db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.measured_at.isnot(None),
                                          CareIdea.measured_at >= week_ago).all())
    for idea in measured[:3]:
        lines.append(f"Result of \"{idea.title}\": {result_summary(idea.result_json) or 'measured'}.")
    return " ".join(lines) or "All quiet this week."


def _parse(value: Any) -> datetime | None:
    try:
        return _utc(datetime.fromisoformat(str(value)))
    except (TypeError, ValueError):
        return None


def _weekly_report(db: Session, plan: CarePlan, snapshot: dict) -> None:
    from app.services.notification_service import work_enabled

    started = _utc(plan.last_report_at) or _utc(plan.created_at) or _now()
    if _now() - started < timedelta(days=REPORT_EVERY_DAYS) or not work_enabled(db, plan.username):
        return
    plan.last_report_at = _now()
    key = f"guardian-report:{plan.id}:{_now().date().isoformat()}"
    identity = hashlib.sha256(f"{plan.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=plan.username, event_key=key, kind="care_report", work_job_id=None,
                            mission_id=None, title=f"{plan.name or 'Saker Care'}: your week"[:200],
                            message=weekly_report(db, plan, snapshot)[:1000], created_at=_now()))
        _email(db, plan.username, f"{plan.name or 'Saker Care'}: your week"[:200], weekly_report(db, plan, snapshot))


def _email(db: Session, username: str, subject: str, body: str) -> None:
    """Also send it by email, when the person has a verified address and notifications on. Never fails the check."""
    from app.core.settings import settings
    from app.models import User
    from app.services import saker_email
    from app.services.security_service import send_designed

    user = db.query(User).filter(User.username == username).first()
    if not user or not getattr(user, "email", None) or not getattr(user, "email_verified", 0):
        return
    try:
        send_designed(user.email, saker_email.update(
            subject, body, link=f"{settings.public_base_url.rstrip('/')}/#/care", label="Open Saker Care",
            footer_reason="You get these because Care is on. Turn emails off in Settings → Notifications."))
    except Exception as exc:  # noqa: BLE001 - mail trouble never stops Care
        log.warning("Care email failed (%s)", type(exc).__name__)


def _competitor_alert(db: Session, plan: CarePlan, snapshot: dict) -> None:
    """Tell the person when a competitor changes prices, adds a section or rewrites their page."""
    from app.services.notification_service import work_enabled

    moved = [(c.get("label") or c.get("url"), c["changes"]) for c in snapshot.get("competitors") or [] if c.get("changes")]
    if not moved or not work_enabled(db, plan.username):
        return
    message = " ".join(f"{who}: {' '.join(changes)}" for who, changes in moved)[:1000]
    key = f"guardian-rival:{plan.id}:{snapshot['at']}"
    identity = hashlib.sha256(f"{plan.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        title = f"{moved[0][0]} changed their page" if len(moved) == 1 else f"{len(moved)} competitors changed their pages"
        db.add(Notification(id=identity, username=plan.username, event_key=key, kind="care_competitor", work_job_id=None,
                            mission_id=None, title=title[:200], message=message, created_at=_now()))
        _email(db, plan.username, f"Saker Care: {title}"[:200], message)


def _alert(db: Session, plan: CarePlan, previous: dict | None, snapshot: dict) -> None:
    """Tell the person right away when a site goes down or new links break (not every day for the same thing)."""
    from app.services.notification_service import work_enabled

    before = {s.get("url"): s for s in (previous or {}).get("sites") or []}
    problems = []
    for site in snapshot["sites"]:
        old = before.get(site.get("url"))
        if not site.get("up") and (old is None or old.get("up")):
            problems.append(f"{site['url']} is down: {(site.get('issues') or ['no answer'])[0]}")
        new_broken = set(site.get("broken_links") or []) - set((old or {}).get("broken_links") or [])
        if new_broken and old is not None:
            problems.append(f"{len(new_broken)} link{'s' if len(new_broken) != 1 else ''} broke on {site['url']}")
    if not problems or not work_enabled(db, plan.username):
        return
    key = f"guardian:{plan.id}:{snapshot['at']}"
    identity = hashlib.sha256(f"{plan.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=plan.username, event_key=key, kind="care_alert", work_job_id=None,
                            mission_id=None, title=f"{plan.name or 'Saker Care'} found a problem"[:200],
                            message=("; ".join(problems) + ".")[:1000], created_at=_now()))
        _email(db, plan.username, f"{plan.name or 'Saker Care'} found a problem"[:200], "; ".join(problems) + ".")


def _measure_results(db: Session, plan: CarePlan, snapshot: dict) -> None:
    """For approved ideas whose task has finished: compare today's check with the one from when it was approved."""
    for idea in (db.query(CareIdea).filter(CareIdea.plan_id == plan.id, CareIdea.status.in_(("approved", "auto")),
                                           CareIdea.job_id.is_not(None)).all()):
        earlier = idea.result_json or {}
        if earlier.get("checked_at") or earlier.get("undo_job_id"):  # measured on the site already, or put back
            continue
        job = db.get(WorkJob, idea.job_id)
        if job is None:
            continue
        if not idea.baseline_json:
            if job.status != "completed":
                idea.baseline_json = snapshot  # measured before its task changes anything
            continue
        if job.status != "completed":
            continue
        idea.result_json = {**earlier, **guardian_checks.compare(idea.baseline_json, snapshot), "checked_at": snapshot["at"]}
        flag_modified(idea, "result_json")
        idea.measured_at = _now()
        if _worse(idea.result_json):
            _regressed(db, plan, idea)


def _worse(result: dict | None) -> bool:
    """Something measurable got worse and nothing got better."""
    changes = (result or {}).get("changes") or []
    return bool(changes) and not any(c.get("better") for c in changes)


def _undo_goal(idea: CareIdea, job: WorkJob | None) -> str:
    result = idea.result_json or {}
    measured = "; ".join(f"{c['what']}: {c['before']} → {c['after']}"
                         for c in [*(result.get("changes") or []), *((result.get("app") or {}).get("changes") or [])])
    return (f"Undo the change Saker made for \"{idea.title}\" and put the project back the way it was before it.\n\n"
            f"That change was: {idea.action}\n\n"
            + (f"It was done in the task \"{job.title}\". Read what that task changed first, then reverse exactly that, nothing else.\n\n"
               if job is not None and job.title else "")
            + (f"After it, the checks measured worse: {measured}.\n\n" if measured else "")
            + "When you're done, check the result and say in two lines what you restored.")


def _start_undo(db: Session, idea: CareIdea, *, status: str) -> WorkJob:
    from app.services import agent_loop

    job = db.get(WorkJob, idea.job_id) if idea.job_id else None
    undo = agent_loop.create(db, idea.username, idea.project_id, _undo_goal(idea, job), title=f"Undo · {idea.title}"[:200],
                             persist=False)
    idea.result_json = {**(idea.result_json or {}), "undo_job_id": undo.id, "undone_at": _now().isoformat()}
    flag_modified(idea, "result_json")
    idea.status = status
    return undo


def _regressed(db: Session, plan: CarePlan, idea: CareIdea) -> None:
    """A change made things worse. Done automatically: undo it automatically. Approved by the person: ask them."""
    from app.services.notification_service import work_enabled

    automatic = idea.status == "auto"
    if automatic:
        _start_undo(db, idea, status="rolled_back")
        title = "Saker undid a change that made things worse"
        message = (f"\"{idea.title}\" was applied automatically, and the next check measured worse "
                   f"({result_summary(idea.result_json)}). Saker is putting it back as it was.")
    else:
        title = "A change you approved made things worse"
        message = (f"After \"{idea.title}\", the checks measured worse ({result_summary(idea.result_json)}). Open the project to undo it with one tap, "
                   "or keep it if you expected this.")
    if not work_enabled(db, plan.username):
        return
    key = f"care_regressed:{idea.id}"
    identity = hashlib.sha256(f"{plan.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is None:
        db.add(Notification(id=identity, username=plan.username, event_key=key, kind="care_regressed", work_job_id=idea.job_id,
                            mission_id=None, title=title[:200], message=message[:1000], created_at=_now()))
        _email(db, plan.username, title[:200], message)


def undo(db: Session, username: str, idea_id: str) -> dict[str, Any]:
    """The person asks Saker to put back a change it made for an idea."""
    from app.services import work_usage

    idea = _idea(db, username, idea_id)
    if idea.status not in {"approved", "auto"} or not idea.job_id:
        raise HTTPException(409, "Only changes Saker has made can be undone.")
    if (idea.result_json or {}).get("undo_job_id"):
        raise HTTPException(409, "This change is already being undone.")
    job = db.get(WorkJob, idea.job_id)
    if job is not None and job.status not in {"completed", "failed", "cancelled"}:
        raise HTTPException(409, "Its task is still running. Stop it first, or undo once it's done.")
    try:
        work_usage.require_task_available(db, username)
    except PermissionError as exc:
        raise HTTPException(402, str(exc)) from exc
    undo_job = _start_undo(db, idea, status="undone")
    db.commit()
    return {**idea_out(idea), "job_id": undo_job.id}


# ------------------------------------------------------------------ morning brief

BRIEF_HOUR = 8  # local time, once a day


def _zone(db: Session, username: str):
    from zoneinfo import ZoneInfo

    for (plan_json,) in (db.query(WorkJob.plan_json).filter(WorkJob.username == username)
                         .order_by(WorkJob.created_at.desc()).limit(5).all()):
        name = (plan_json or {}).get("time_zone")
        if name:
            try:
                return ZoneInfo(name)
            except Exception:  # noqa: BLE001 - unknown zone: use UTC
                break
    return timezone.utc


def brief_text(db: Session, username: str, since: datetime) -> str | None:
    """What happened in Care since yesterday, project by project, in plain lines. None when there's nothing to say."""
    lines: list[str] = []
    plans = db.query(CarePlan).filter(CarePlan.username == username, CarePlan.enabled.is_(True)).all()
    by_project: dict[str, list[CarePlan]] = {}
    for plan in plans:
        by_project.setdefault(plan.project_id, []).append(plan)
    for project_id, project_plans in by_project.items():
        project = db.get(Project, project_id)
        if project is None:
            continue
        items: list[str] = []
        ideas = db.query(CareIdea).filter(CareIdea.username == username, CareIdea.project_id == project_id).all()
        waiting = [i for i in ideas if i.status == "new"]
        if waiting:
            items.append(f"{len(waiting)} idea{'s' if len(waiting) != 1 else ''} waiting for your OK, "
                         f"starting with \"{waiting[0].title}\"")
        for i in ideas:
            measured = _utc(i.measured_at)
            if measured and measured >= since and i.result_json:
                items.append(f"\"{i.title}\": {result_summary(i.result_json) or 'measured'}")
            decided = _utc(i.decided_at)
            if i.status == "auto" and decided and decided >= since:
                items.append(f"Done automatically: \"{i.title}\"")
            if i.status == "rolled_back" and measured and measured >= since:
                items.append(f"Undone automatically because it made things worse: \"{i.title}\"")
        for plan in project_plans:
            run = _last_run(plan)
            ended = _parse((run or {}).get("ended_at"))
            if run and run["state"] == "gave_up" and ended and ended >= since:
                again = _utc(plan.next_run_at)
                local = again.astimezone(_zone(db, username)) if again else None
                items.append("Looking for ideas didn't finish"
                             + (f"; Saker looks again on {local:%A, %B} {local.day}" if local else ""))
            last = (plan.checks_json or [])[-1] if plan.checks_json else None
            for site in (last or {}).get("sites") or []:
                if not site.get("up"):
                    items.append(f"{site.get('url')} is down")
                elif site.get("broken_links"):
                    n = len(site["broken_links"])
                    items.append(f"{n} broken link{'s' if n != 1 else ''} on {site.get('url')}")
        if items:
            lines.append(f"{project.name}\n" + "\n".join(f"- {item}" for item in items[:8]))
    return "\n\n".join(lines) if lines else None


def morning_briefs(db: Session, now: datetime | None = None) -> int:
    """Scheduler: once a day after 8:00 in each person's time zone, one short brief of what Care did and found."""
    from app.services.notification_service import work_enabled

    now = now or _now()
    sent = 0
    for (username,) in db.query(CarePlan.username).filter(CarePlan.enabled.is_(True)).distinct().limit(500).all():
        local = now.astimezone(_zone(db, username))
        if local.hour < BRIEF_HOUR:
            continue
        key = f"care_brief:{local.date().isoformat()}"
        identity = hashlib.sha256(f"{username}\0{key}".encode()).hexdigest()
        if db.get(Notification, identity) is not None or not work_enabled(db, username):
            continue
        body = brief_text(db, username, now - timedelta(days=1))
        if body is None:
            continue
        title = f"Your Saker Care brief for {local:%A, %B} {local.day}"
        db.add(Notification(id=identity, username=username, event_key=key, kind="care_brief", work_job_id=None,
                            mission_id=None, title=title[:200], message=body[:1000], created_at=now))
        _email(db, username, title[:200], body)
        sent += 1
    db.commit()
    return sent
