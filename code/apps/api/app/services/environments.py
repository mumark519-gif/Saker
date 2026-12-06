"""Cloud environments: how a project's cloud computer is set up.

An environment has a name, whether it can reach the internet, environment variables and a setup
script that runs once when the computer starts. People keep several and pick one per project.
Stored in the person's preferences (key ``cloud_environments``); variable values never leave the
server once saved (the API only returns their names).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import Project, UserPreference

KEY = "cloud_environments"
PROJECT_KEY = "project_environments"
MAX_ENVIRONMENTS = 20
MAX_VARS = 50
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
DEFAULT = {"id": "default", "name": "Default", "network": "on", "env": {}, "setup": ""}


def _prefs(db: Session, user_id) -> UserPreference:
    row = db.query(UserPreference).filter(UserPreference.user_id == user_id).one_or_none()
    if not row:
        row = UserPreference(user_id=user_id, data={})
        db.add(row)
        db.flush()
    return row


def _all(db: Session, user_id) -> list[dict]:
    row = db.query(UserPreference).filter(UserPreference.user_id == user_id).one_or_none()
    envs = list(((row.data or {}) if row else {}).get(KEY) or [])
    return [DEFAULT, *[e for e in envs if e.get("id") != "default"]]


def public(env: dict) -> dict:
    """What the browser sees: variable names only."""
    return {"id": env["id"], "name": env["name"], "network": env.get("network", "on"),
            "variables": sorted((env.get("env") or {}).keys()), "setup": env.get("setup", ""), "builtin": env["id"] == "default"}


def list_for(db: Session, user_id) -> list[dict]:
    return [public(e) for e in _all(db, user_id)]


def save(db: Session, user_id, body: dict, env_id: str | None = None) -> dict:
    name = " ".join(str(body.get("name") or "").split())[:60]
    if not name:
        raise ValueError("Give the environment a name.")
    network = "off" if body.get("network") == "off" else "on"
    setup = str(body.get("setup") or "")[:8000]
    row = _prefs(db, user_id)
    data = json.loads(json.dumps(row.data or {}))  # a real copy, so the change is saved
    envs = [e for e in (data.get(KEY) or []) if e.get("id") != "default"]
    current = next((e for e in envs if e["id"] == env_id), None) if env_id else None
    if env_id and not current:
        raise LookupError("That environment doesn't exist.")
    variables = dict((current or {}).get("env") or {})
    # Values: a new value replaces; null removes; names not mentioned are kept.
    for raw_name, value in (body.get("variables") or {}).items():
        var = str(raw_name).strip()
        if not NAME_RE.match(var):
            raise ValueError(f"“{var}” isn't a valid variable name. Use letters, numbers and _ (not starting with a number).")
        if value is None:
            variables.pop(var, None)
        else:
            variables[var] = str(value)[:4000]
    if len(variables) > MAX_VARS:
        raise ValueError(f"An environment can have up to {MAX_VARS} variables.")
    if current:
        current.update(name=name, network=network, setup=setup, env=variables)
        env = current
    else:
        if len(envs) >= MAX_ENVIRONMENTS:
            raise ValueError(f"You can keep up to {MAX_ENVIRONMENTS} environments.")
        env = {"id": uuid.uuid4().hex[:12], "name": name, "network": network, "setup": setup, "env": variables}
        envs.append(env)
    data[KEY] = envs
    row.data = data
    flag_modified(row, "data")
    db.commit()
    return public(env)


def delete(db: Session, user_id, env_id: str) -> None:
    if env_id == "default":
        raise ValueError("The default environment can't be deleted.")
    row = _prefs(db, user_id)
    data = json.loads(json.dumps(row.data or {}))  # a real copy, so the change is saved
    data[KEY] = [e for e in (data.get(KEY) or []) if e.get("id") != env_id]
    data[PROJECT_KEY] = {p: e for p, e in (data.get(PROJECT_KEY) or {}).items() if e != env_id}
    row.data = data
    flag_modified(row, "data")
    db.commit()


def choose(db: Session, user_id, project_id, env_id: str) -> dict:
    env = next((e for e in _all(db, user_id) if e["id"] == env_id), None)
    if not env:
        raise LookupError("That environment doesn't exist.")
    row = _prefs(db, user_id)
    data = json.loads(json.dumps(row.data or {}))  # a real copy, so the change is saved
    data[PROJECT_KEY] = {**(data.get(PROJECT_KEY) or {}), str(project_id): env_id}
    row.data = data
    flag_modified(row, "data")
    db.commit()
    return public(env)


def for_project(db: Session, project_id) -> dict:
    """The full environment (with variable values) a project's cloud computer should use."""
    project = db.get(Project, uuid.UUID(str(project_id))) if not isinstance(project_id, uuid.UUID) else db.get(Project, project_id)
    if not project:
        return DEFAULT
    row = db.query(UserPreference).filter(UserPreference.user_id == project.owner_id).one_or_none()
    chosen = (((row.data or {}) if row else {}).get(PROJECT_KEY) or {}).get(str(project.id), "default")
    return next((e for e in _all(db, project.owner_id) if e["id"] == chosen), DEFAULT)


def chosen_id(db: Session, user_id, project_id) -> str:
    row = db.query(UserPreference).filter(UserPreference.user_id == user_id).one_or_none()
    return (((row.data or {}) if row else {}).get(PROJECT_KEY) or {}).get(str(project_id), "default")


def fingerprint(env: dict) -> str:
    """Changes whenever the computer would need to restart to match the environment."""
    blob = json.dumps({k: env.get(k) for k in ("id", "network", "env", "setup")}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def hide_from_preferences(data: dict[str, Any]) -> dict[str, Any]:
    """The general preferences API never returns environment variable values."""
    return {k: v for k, v in (data or {}).items() if k != KEY}
