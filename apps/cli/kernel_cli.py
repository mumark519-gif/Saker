#!/usr/bin/env python3
"""Kernel CLI — Claude Code / Codex-style headless agent against the Kernel API."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional

import httpx
import typer
from rich.console import Console
from rich.markdown import Markdown

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Kernel AI CLI")
console = Console()

DEFAULT_API = os.environ.get("KERNEL_API_URL", "http://127.0.0.1:8000")
STATE_FILE = Path(os.environ.get("KERNEL_CLI_COOKIE", Path.home() / ".kernel" / "cli_state.json"))


def _load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _save_state(client: httpx.Client, *, csrf: str | None = None) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    state = _load_state()
    state["cookies"] = dict(client.cookies)
    if csrf:
        state["csrf"] = csrf
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _client(base: str) -> httpx.Client:
    state = _load_state()
    cookies = state.get("cookies") or {}
    return httpx.Client(base_url=base.rstrip("/"), cookies=cookies, timeout=120.0, follow_redirects=True)


def _csrf(client: httpx.Client) -> str:
    state = _load_state()
    if state.get("csrf"):
        return str(state["csrf"])
    r = client.get("/api/auth/csrf")
    if r.status_code < 400:
        token = (r.json() or {}).get("csrf_token") or ""
        if token:
            _save_state(client, csrf=token)
            return token
    return ""


def _mutate_headers(client: httpx.Client) -> dict[str, str]:
    token = _csrf(client)
    return {"X-CSRF-Token": token, "Content-Type": "application/json"} if token else {"Content-Type": "application/json"}


@app.command()
def login(
    email: str = typer.Option(..., prompt=True),
    password: str = typer.Option(..., prompt=True, hide_input=True),
    api: str = typer.Option(DEFAULT_API, "--api", help="API base URL"),
) -> None:
    """Sign in and persist session cookies for later commands."""
    with _client(api) as client:
        client.get("/api/auth/me")  # may 401; establishes CSRF cookie when available
        r = client.post("/api/auth/login", json={"email": email, "password": password}, headers=_mutate_headers(client))
        if r.status_code >= 400:
            # retry after reading Set-Cookie from a public endpoint
            client.get("/health")
            r = client.post("/api/auth/login", json={"email": email, "password": password}, headers=_mutate_headers(client))
        if r.status_code >= 400:
            console.print(f"[red]Login failed[/red]: {r.status_code} {r.text[:300]}")
            raise typer.Exit(1)
        csrf = r.headers.get("X-CSRF-Token") or ""
        _save_state(client, csrf=csrf or None)
        user = r.json()
        console.print(f"[green]Signed in[/green] as {user.get('email')} ({user.get('plan')})")


@app.command()
def whoami(api: str = typer.Option(DEFAULT_API, "--api")) -> None:
    """Show the current session user."""
    with _client(api) as client:
        r = client.get("/api/auth/me")
        if r.status_code >= 400:
            console.print("[yellow]Not signed in[/yellow]. Run: kernel login")
            raise typer.Exit(1)
        console.print_json(data=r.json())


@app.command("projects")
def list_projects(api: str = typer.Option(DEFAULT_API, "--api")) -> None:
    """List projects."""
    with _client(api) as client:
        r = client.get("/api/projects")
        if r.status_code >= 400:
            console.print(f"[red]Failed[/red]: {r.text[:300]}")
            raise typer.Exit(1)
        data = r.json()
        items = data if isinstance(data, list) else data.get("projects") or data
        console.print_json(data=items)


@app.command()
def agent(
    goal: str = typer.Argument(..., help="Task goal for the shared Kernel agent engine"),
    project_id: str = typer.Option(..., "--project", "-p", help="Project UUID"),
    model: str = typer.Option("xai:grok-4.7", "--model", "-m"),
    yolo: bool = typer.Option(False, "--yolo", help="Auto-approve dangerous commands"),
    api: str = typer.Option(DEFAULT_API, "--api"),
    poll: float = typer.Option(1.0, "--poll", help="Seconds between status polls"),
) -> None:
    """Enqueue a cloud agent task and stream status until terminal."""
    with _client(api) as client:
        body = {
            "project_id": project_id,
            "goal": goal,
            "model_id": model,
            "surface": "agent",
            "approve_dangerous": yolo,
            "context": {"source": "cli", "permission_mode": "yolo" if yolo else "ask"},
        }
        r = client.post("/api/agent/tasks", json=body, headers=_mutate_headers(client))
        if r.status_code >= 400:
            console.print(f"[red]Create failed[/red]: {r.status_code} {r.text[:400]}")
            raise typer.Exit(1)
        task = r.json()
        tid = task["id"]
        console.print(f"[cyan]queued[/cyan] task {tid}")
        terminal = {"completed", "failed", "cancelled"}
        while True:
            tr = client.get(f"/api/agent/tasks/{tid}")
            if tr.status_code >= 400:
                console.print(f"[red]poll failed[/red]: {tr.text[:200]}")
                raise typer.Exit(1)
            t = tr.json()
            status = t.get("status")
            console.print(f"  [{status}]")
            if status == "awaiting_approval":
                pending = (t.get("result") or {}).get("pending_command") or ""
                console.print(f"[yellow]awaiting approval[/yellow]: {pending}")
                if not typer.confirm("Approve dangerous command?", default=False):
                    client.post(
                        f"/api/agent/tasks/{tid}/approve",
                        json={"approved": False, "note": "cli rejected"},
                        headers=_mutate_headers(client),
                    )
                    raise typer.Exit(2)
                client.post(
                    f"/api/agent/tasks/{tid}/approve",
                    json={"approved": True, "note": "cli approved"},
                    headers=_mutate_headers(client),
                )
                continue
            if status in terminal:
                result = t.get("result") or {}
                err = t.get("error")
                if err:
                    console.print(f"[red]error[/red]: {err}")
                elif result:
                    console.print(Markdown(f"```json\n{json.dumps(result, indent=2)[:4000]}\n```"))
                raise typer.Exit(0 if status == "completed" else 1)
            time.sleep(poll)


@app.command()
def ask(
    prompt: str = typer.Argument(...),
    model: str = typer.Option("xai:grok-4.7", "--model", "-m"),
    api: str = typer.Option(DEFAULT_API, "--api"),
) -> None:
    """One-shot chat completion (no tools)."""
    with _client(api) as client:
        r = client.post(
            "/api/ai/chat",
            json={"message": prompt, "model_id": model, "surface": "agent"},
            headers=_mutate_headers(client),
        )
        if r.status_code >= 400:
            console.print(f"[red]Failed[/red]: {r.status_code} {r.text[:400]}")
            raise typer.Exit(1)
        data = r.json()
        text = data.get("reply") or data.get("message") or data.get("content") or json.dumps(data)[:2000]
        console.print(Markdown(str(text)))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
