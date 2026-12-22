"""Code review, like Claude's Code Review and /code-review: several reviewers read a pull request at the same time,
each looking for something different, then a checker keeps only real problems (no style nitpicks dressed up as bugs,
no duplicates) and Saker posts them on GitHub as inline comments, or keeps them in Saker if you'd rather.

Depth: quick (1 reviewer), standard (3: correctness, security, performance and maintainability), deep (5: also
tests and edge cases, compatibility). Every model answer counts toward the person's plan like any other.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import CodeReview, User
from app.services.github_pr import _GH, _gh_headers, _token, parse_pr_url

log = logging.getLogger(__name__)
MAX_FILES = 120
MAX_PATCH_CHARS = 160_000
MAX_FINDINGS = 25
SKIP = re.compile(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum)$|\.min\.(js|css)$|(^|/)(dist|build|vendor)/")

FOCUS = {
    "correctness": "bugs: wrong logic, off-by-one, null/None handling, broken error handling, race conditions, wrong "
                   "API use, code that doesn't do what the PR says it does",
    "security": "security: injection (SQL, shell, HTML), missing authorization or ownership checks, secrets in code, "
                "unsafe deserialization, SSRF, path traversal, weak crypto, data leaking to logs or other users",
    "performance": "performance and maintainability: N+1 queries, work in loops that should be batched, unbounded memory "
                   "or requests, blocking calls in async code, duplicated logic that will drift, dead code",
    "tests": "tests and edge cases: changed behaviour without tests, tests that can't fail, empty input, very large "
             "input, unicode, time zones, concurrency, retries",
    "compatibility": "compatibility: breaking changes to public APIs, database migrations that lose data or lock big "
                     "tables, config or environment changes not documented, version mismatches",
}
DEPTHS = {"quick": ["correctness"], "standard": ["correctness", "security", "performance"],
          "deep": ["correctness", "security", "performance", "tests", "compatibility"]}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def annotate(patch: str) -> tuple[str, set[int]]:
    """A file's diff with the new file's line numbers in front, and the lines GitHub accepts comments on."""
    out, lines, new = [], set(), 0
    for raw in (patch or "").splitlines():
        if raw.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", raw)
            new = int(m.group(1)) if m else new
            out.append(raw)
        elif raw.startswith("+"):
            out.append(f"{new:>5} + {raw[1:]}")
            lines.add(new)
            new += 1
        elif raw.startswith("-"):
            out.append(f"      - {raw[1:]}")
        elif raw.startswith("\\"):
            continue
        else:
            out.append(f"{new:>5}   {raw[1:] if raw.startswith(' ') else raw}")
            lines.add(new)
            new += 1
    return "\n".join(out), lines


def fetch(token: str | None, url: str) -> dict[str, Any]:
    repo, number = parse_pr_url(url)
    with httpx.Client(timeout=30) as client:
        pr = client.get(f"{_GH}/repos/{repo}/pulls/{number}", headers=_gh_headers(token))
        if pr.status_code >= 400:
            raise HTTPException(404, "Couldn't open that pull request on GitHub. For a private repo, connect GitHub in Settings.")
        files: list[dict[str, Any]] = []
        for page in range(1, 5):
            got = client.get(f"{_GH}/repos/{repo}/pulls/{number}/files", headers=_gh_headers(token),
                             params={"per_page": 100, "page": page})
            batch = got.json() if got.status_code < 400 else []
            files += batch
            if len(batch) < 100:
                break
    data = pr.json()
    out, total = [], 0
    for f in files[:MAX_FILES]:
        name, patch = f.get("filename") or "", f.get("patch") or ""
        if not patch or SKIP.search(name) or f.get("status") == "removed":
            continue
        text, lines = annotate(patch)
        if total + len(text) > MAX_PATCH_CHARS:
            break
        total += len(text)
        out.append({"path": name, "diff": text, "lines": sorted(lines)})
    return {"repo": repo, "number": number, "title": data.get("title") or "", "body": (data.get("body") or "")[:4000],
            "head_sha": data.get("head", {}).get("sha"), "files": out}


def _json(text: str) -> dict[str, Any]:
    found = re.search(r"\{.*\}", text or "", re.S)
    if not found:
        return {}
    try:
        value = json.loads(found.group(0))
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _diff_text(pr: dict[str, Any]) -> str:
    return "\n\n".join(f"### {f['path']}\n{f['diff']}" for f in pr["files"])


REVIEWER = (
    "You review a GitHub pull request for {focus}. Lines show the NEW file's line number, then + (added), a space "
    "(unchanged) or - (removed, no number). Report only real problems you can point to in this diff, with the new line "
    "number. No praise, no style preferences, no guesses about code you can't see. Reply with JSON only:\n"
    '{{"findings": [{{"path": "...", "line": 12, "severity": "important" | "nit" | "pre_existing", '
    '"title": "under 60 characters", "body": "what goes wrong, when, and why", "suggestion": "the fix, short"}}]}}\n'
    'important = a bug or risk this PR adds; pre_existing = a real bug the PR didn\'t add; nit = minor. '
    'Empty list when there is nothing real.')

CHECKER = (
    "You check code review findings before they're posted on a pull request. Keep a finding only if the diff shows "
    "it's real and the line is right. Merge duplicates. Drop style opinions, speculation and anything already handled "
    "in the diff. Rank the most severe first, at most {limit}. Reply with JSON only:\n"
    '{{"keep": [{{"id": 0, "severity": "important" | "nit" | "pre_existing", "title": "...", "body": "...", '
    '"suggestion": "..."}}], "summary": "two or three sentences on the PR and the main risks, plain words"}}')


async def _review(model_id: str, pr: dict[str, Any], charge) -> tuple[list[dict[str, Any]], str]:
    from app.ai.adapters import complete_with_fallback

    diff = _diff_text(pr)
    header = f"Pull request: {pr['title']}\n\n{pr['body']}\n\nDiff:\n{diff}"

    async def one(focus: str) -> list[dict[str, Any]]:
        result = await complete_with_fallback(model_id, [
            {"role": "system", "content": REVIEWER.format(focus=FOCUS[focus])},
            {"role": "user", "content": header}])
        await charge(result)
        found = _json(result.text).get("findings") or []
        return [{**f, "focus": focus} for f in found if isinstance(f, dict) and f.get("path") and f.get("title")]

    batches = await asyncio.gather(*(one(f) for f in pr["focus"]))
    candidates = [f for batch in batches for f in batch][:80]
    if not candidates:
        return [], "No problems found."
    listed = json.dumps([{"id": i, **{k: c.get(k) for k in ("path", "line", "severity", "title", "body", "suggestion")}}
                         for i, c in enumerate(candidates)], ensure_ascii=False)
    result = await complete_with_fallback(model_id, [
        {"role": "system", "content": CHECKER.format(limit=MAX_FINDINGS)},
        {"role": "user", "content": f"{header}\n\nFindings to check:\n{listed}"}])
    await charge(result)
    verdict = _json(result.text)
    kept = []
    for k in (verdict.get("keep") or [])[:MAX_FINDINGS]:
        try:
            base = candidates[int(k.get("id"))]
        except (TypeError, ValueError, IndexError):
            continue
        severity = k.get("severity") if k.get("severity") in {"important", "nit", "pre_existing"} else base.get("severity")
        kept.append({"path": base["path"], "line": int(base.get("line") or 0) or None,
                     "severity": severity or "important", "title": str(k.get("title") or base["title"])[:120],
                     "body": str(k.get("body") or base.get("body") or "")[:2000],
                     "suggestion": str(k.get("suggestion") or base.get("suggestion") or "")[:1000], "focus": base["focus"]})
    order = {"important": 0, "pre_existing": 1, "nit": 2}
    kept.sort(key=lambda f: order.get(f["severity"], 3))
    return kept, str(verdict.get("summary") or "")[:1500]


def post(token: str, pr: dict[str, Any], findings: list[dict[str, Any]], summary: str) -> str | None:
    """Post one GitHub review: inline comments on lines in the diff, the rest in the review body."""
    lines = {f["path"]: set(f["lines"]) for f in pr["files"]}
    label = {"important": "Important", "pre_existing": "Pre-existing", "nit": "Nit"}
    inline, other = [], []
    for f in findings:
        text = f"**{label.get(f['severity'], 'Note')}: {f['title']}**\n\n{f['body']}" + (
            f"\n\n**Fix:** {f['suggestion']}" if f.get("suggestion") else "")
        if f.get("line") and f["line"] in lines.get(f["path"], set()):
            inline.append({"path": f["path"], "line": f["line"], "side": "RIGHT", "body": text})
        else:
            other.append(f"- `{f['path']}`{':' + str(f['line']) if f.get('line') else ''}: {text}")
    body = f"## Saker code review\n\n{summary or 'Reviewed.'}\n\n" + (
        f"{len(findings)} finding{'s' if len(findings) != 1 else ''}." if findings else "No problems found.")
    if other:
        body += "\n\n### Not on a changed line\n" + "\n".join(other)
    payload = {"commit_id": pr["head_sha"], "event": "COMMENT", "body": body[:60000], "comments": inline[:50]}
    with httpx.Client(timeout=30) as client:
        url = f"{_GH}/repos/{pr['repo']}/pulls/{pr['number']}/reviews"
        resp = client.post(url, headers=_gh_headers(token), json=payload)
        if resp.status_code == 422 and inline:  # GitHub refused a line: post everything in the body instead
            extra = "\n".join(f"- `{c['path']}:{c['line']}`: {c['body']}" for c in inline)
            resp = client.post(url, headers=_gh_headers(token),
                               json={"commit_id": pr["head_sha"], "event": "COMMENT", "body": (body + "\n\n" + extra)[:60000]})
    if resp.status_code >= 400:
        raise HTTPException(403 if resp.status_code in (401, 403, 404) else 502,
                            "GitHub didn't accept the review. Check that you can comment on this repository.")
    return resp.json().get("html_url")


def out(row: CodeReview) -> dict[str, Any]:
    counts = {k: sum(1 for f in row.findings or [] if f.get("severity") == k) for k in ("important", "pre_existing", "nit")}
    return {"id": str(row.id), "pr_url": row.pr_url, "repo": row.repo, "number": row.number, "title": row.title,
            "depth": row.depth, "post": row.post, "status": row.status, "summary": row.summary,
            "findings": row.findings or [], "counts": counts, "review_url": row.review_url, "error": row.error,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "finished_at": row.finished_at.isoformat() if row.finished_at else None}


def start(db: Session, user: User, url: str, depth: str = "standard", post_comments: bool = False,
          model_id: str | None = None) -> CodeReview:
    from app.ai.registry import resolve_model_id
    from app.services.credits import require_usage

    if depth not in DEPTHS:
        raise HTTPException(422, "Choose quick, standard or deep.")
    model = resolve_model_id(model_id, "agent")
    try:
        require_usage(db, user, model)
    except PermissionError as exc:
        raise HTTPException(402, str(exc)) from exc
    token = _token(db, user.id)
    if post_comments and not token:
        raise HTTPException(409, "Connect GitHub in Settings so Saker can comment as you, or review without posting.")
    if db.query(CodeReview).filter(CodeReview.user_id == user.id, CodeReview.status == "running").count() >= 3:
        raise HTTPException(429, "Three reviews are already running. Wait for one to finish.")
    pr = fetch(token, url)
    if not pr["files"]:
        raise HTTPException(422, "That pull request has no changes Saker can review (only removed, binary or lock files).")
    row = CodeReview(user_id=user.id, pr_url=url.strip(), repo=pr["repo"], number=pr["number"], title=pr["title"][:500],
                     depth=depth, post=post_comments, status="running", findings=[])
    db.add(row)
    db.commit()
    db.refresh(row)
    launch(row.id, model, pr)
    return row


def launch(review_id: uuid.UUID, model_id: str, pr: dict[str, Any]) -> None:
    threading.Thread(target=run, args=(review_id, model_id, pr), name="saker-review", daemon=True).start()


def run(review_id: uuid.UUID, model_id: str, pr: dict[str, Any]) -> None:
    from app.db import SessionLocal
    from app.services.credits import debit_usage, require_usage

    with SessionLocal() as db:
        row = db.get(CodeReview, review_id)
        user = db.get(User, row.user_id) if row else None
        if row is None or user is None:
            return
        pr = {**pr, "focus": DEPTHS[row.depth]}
        calls = {"n": 0}

        async def charge(result) -> None:
            calls["n"] += 1
            row.tokens += result.tokens_in + result.tokens_out
            debit_usage(db, user, model_id=result.model_id, tokens_in=result.tokens_in, tokens_out=result.tokens_out,
                        idempotency_key=f"review:{row.id}:{calls['n']}", meta={"code_review": str(row.id)})
            db.commit()
            require_usage(db, user)  # the model was checked against the plan before the review started

        try:
            findings, summary = asyncio.run(_review(model_id, pr, charge))
            row.findings, row.summary = findings, summary
            if row.post:
                token = _token(db, user.id)
                row.review_url = post(token, pr, findings, summary) if token else None
            row.status = "done"
        except PermissionError as exc:
            row.status, row.error = "failed", str(exc)
        except HTTPException as exc:
            row.status, row.error = "failed", str(exc.detail)
        except Exception as exc:  # noqa: BLE001 - shown to the person in plain words
            log.exception("Code review failed")
            row.status, row.error = "failed", f"The review stopped ({type(exc).__name__}). Try again."
        row.finished_at = _now()
        db.commit()
