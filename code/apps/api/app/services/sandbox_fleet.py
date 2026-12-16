"""Multi-tenant Docker sandbox fleet — provision, heartbeat, reclaim, fail closed."""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import ROOT, get_settings
from app.services.files import project_root
from app.services.sandbox import docker_available

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_FLEET_STATE = ROOT / "data" / "sandbox_fleet" / "state.json"


@dataclass
class SandboxInstance:
    id: str
    user_id: str
    project_id: str
    container_id: str | None
    status: str  # provisioning | running | stopped | error
    created_at: str
    last_heartbeat: str
    memory: str
    cpus: str
    network: str
    error: str | None = None
    labels: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_state() -> dict[str, Any]:
    _FLEET_STATE.parent.mkdir(parents=True, exist_ok=True)
    if not _FLEET_STATE.exists():
        return {"instances": {}}
    try:
        return json.loads(_FLEET_STATE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"instances": {}}


def _save_state(state: dict[str, Any]) -> None:
    _FLEET_STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _FLEET_STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(_FLEET_STATE)


def _audit(event: str, **payload: Any) -> None:
    log_dir = ROOT / "data" / "sandbox_fleet" / "audit"
    log_dir.mkdir(parents=True, exist_ok=True)
    line = {"ts": _now(), "event": event, **payload}
    path = log_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%d')}.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")
    logger.info("fleet_audit %s", line)


def _docker(args: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def list_instances(*, user_id: str | None = None) -> list[SandboxInstance]:
    with _lock:
        state = _load_state()
        out: list[SandboxInstance] = []
        for raw in state.get("instances", {}).values():
            inst = SandboxInstance(**raw)
            if user_id and inst.user_id != user_id:
                continue
            out.append(inst)
        return out


def get_instance(sandbox_id: str) -> SandboxInstance | None:
    with _lock:
        raw = _load_state().get("instances", {}).get(sandbox_id)
        return SandboxInstance(**raw) if raw else None


def provision(
    *,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    secrets: dict[str, str] | None = None,
) -> SandboxInstance:
    """Start a long-lived sandbox container bound to a project workspace."""
    settings = get_settings()
    uid = str(user_id)
    pid = str(project_id)

    if not settings.sandbox_enabled:
        raise RuntimeError("Sandbox disabled (SANDBOX_ENABLED=false)")
    if not docker_available():
        raise RuntimeError("Docker unavailable — refusing host sandbox")

    with _lock:
        existing = [i for i in list_instances(user_id=uid) if i.status == "running"]
        if len(existing) >= settings.fleet_max_per_user:
            # Reuse matching project sandbox if present
            for inst in existing:
                if inst.project_id == pid:
                    inst.last_heartbeat = _now()
                    state = _load_state()
                    state["instances"][inst.id] = inst.to_dict()
                    _save_state(state)
                    _audit("reuse", sandbox_id=inst.id, user_id=uid, project_id=pid)
                    return inst
            raise RuntimeError(f"Fleet limit reached ({settings.fleet_max_per_user} sandboxes per user)")

        for inst in existing:
            if inst.project_id == pid and inst.status == "running":
                inst.last_heartbeat = _now()
                state = _load_state()
                state["instances"][inst.id] = inst.to_dict()
                _save_state(state)
                return inst

        sid = uuid.uuid4().hex[:12]
        name = f"saker-sbx-{sid}"
        work = str(project_root(project_id))
        Path(work).mkdir(parents=True, exist_ok=True)

        env_args: list[str] = []
        # Secrets injected as env only — never logged in full
        secret_keys: list[str] = []
        for k, v in (secrets or {}).items():
            key = str(k).strip()
            if not key or not key.replace("_", "").isalnum():
                continue
            env_args.extend(["-e", f"{key}={v}"])
            secret_keys.append(key)

        docker_args = [
            "run",
            "-d",
            "--name",
            name,
            "--label",
            f"saker.user={uid}",
            "--label",
            f"saker.project={pid}",
            "--label",
            f"saker.sandbox={sid}",
            "--memory",
            settings.sandbox_memory,
            "--cpus",
            settings.sandbox_cpus,
            "--pids-limit",
            str(settings.sandbox_pids_limit),
            "--network",
            settings.sandbox_network,
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "-v",
            f"{work}:/workspace:rw",
            "-w",
            "/workspace",
            *env_args,
            settings.sandbox_image,
            "sh",
            "-c",
            "while true; do sleep 3600; done",
        ]

        inst = SandboxInstance(
            id=sid,
            user_id=uid,
            project_id=pid,
            container_id=None,
            status="provisioning",
            created_at=_now(),
            last_heartbeat=_now(),
            memory=settings.sandbox_memory,
            cpus=settings.sandbox_cpus,
            network=settings.sandbox_network,
            labels={"name": name},
        )
        state = _load_state()
        state.setdefault("instances", {})[sid] = inst.to_dict()
        _save_state(state)

    try:
        proc = _docker(docker_args, timeout=90)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "docker run failed")
        cid = (proc.stdout or "").strip().splitlines()[-1].strip()
        with _lock:
            inst.container_id = cid
            inst.status = "running"
            state = _load_state()
            state["instances"][sid] = inst.to_dict()
            _save_state(state)
        _audit("provision", sandbox_id=sid, user_id=uid, project_id=pid, secret_keys=secret_keys)
        return inst
    except Exception as exc:  # noqa: BLE001
        with _lock:
            inst.status = "error"
            inst.error = str(exc)
            state = _load_state()
            state["instances"][sid] = inst.to_dict()
            _save_state(state)
        _audit("provision_failed", sandbox_id=sid, error=str(exc))
        raise


def heartbeat(sandbox_id: str, *, user_id: uuid.UUID) -> SandboxInstance:
    with _lock:
        inst = get_instance(sandbox_id)
        if not inst or inst.user_id != str(user_id):
            raise KeyError("sandbox not found")
        inst.last_heartbeat = _now()
        state = _load_state()
        state["instances"][sandbox_id] = inst.to_dict()
        _save_state(state)
        return inst


def terminate(sandbox_id: str, *, user_id: uuid.UUID | None = None, force: bool = False) -> SandboxInstance:
    with _lock:
        inst = get_instance(sandbox_id)
        if not inst:
            raise KeyError("sandbox not found")
        if user_id is not None and inst.user_id != str(user_id) and not force:
            raise PermissionError("not owner")
        cid = inst.container_id or inst.labels.get("name")
        if cid and docker_available():
            _docker(["rm", "-f", cid], timeout=30)
        inst.status = "stopped"
        inst.container_id = None
        state = _load_state()
        state["instances"][sandbox_id] = inst.to_dict()
        _save_state(state)
        _audit("terminate", sandbox_id=sandbox_id, user_id=inst.user_id)
        return inst


def kill_containers_for_task_workspace(project_id: uuid.UUID) -> int:
    """Best-effort kill of fleet sandboxes for a project (cancel / cleanup)."""
    killed = 0
    for inst in list_instances():
        if inst.project_id == str(project_id) and inst.status == "running":
            try:
                terminate(inst.id, force=True)
                killed += 1
            except Exception:  # noqa: BLE001
                logger.exception("failed to terminate sandbox %s", inst.id)
    return killed


def reclaim_idle() -> int:
    settings = get_settings()
    now = time.time()
    reclaimed = 0
    for inst in list_instances():
        if inst.status != "running":
            continue
        try:
            last = datetime.fromisoformat(inst.last_heartbeat).timestamp()
        except ValueError:
            last = 0
        if now - last > settings.fleet_idle_ttl_seconds:
            try:
                terminate(inst.id, force=True)
                reclaimed += 1
            except Exception:  # noqa: BLE001
                logger.exception("reclaim failed %s", inst.id)
    if reclaimed:
        _audit("reclaim", count=reclaimed)
    return reclaimed


def exec_in_sandbox(sandbox_id: str, command: str, *, user_id: uuid.UUID, timeout: int | None = None) -> dict[str, Any]:
    settings = get_settings()
    inst = get_instance(sandbox_id)
    if not inst or inst.user_id != str(user_id):
        raise KeyError("sandbox not found")
    if inst.status != "running" or not inst.container_id:
        raise RuntimeError("sandbox not running")
    if not docker_available():
        raise RuntimeError("Docker unavailable")
    from app.services.command_output import clip, timeout_note

    limit = timeout or settings.sandbox_timeout_seconds
    try:
        proc = _docker(["exec", inst.container_id, "sh", "-lc", command], timeout=limit)
    except subprocess.TimeoutExpired as exc:
        # Keep what it printed before it was stopped.
        stdout, cut_out = clip(exc.stdout)
        stderr, cut_err = clip(exc.stderr)
        note = timeout_note(limit)
        return {"ok": False, "exit_code": -1, "stdout": stdout, "stderr": f"{stderr}\n{note}" if stderr else note,
                "timed_out": True, "truncated": cut_out or cut_err, "sandbox_id": sandbox_id}
    stdout, cut_out = clip(proc.stdout)
    stderr, cut_err = clip(proc.stderr)
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "timed_out": False,
        "truncated": cut_out or cut_err,
        "sandbox_id": sandbox_id,
    }


def fleet_status() -> dict[str, Any]:
    settings = get_settings()
    instances = list_instances()
    return {
        "docker_available": docker_available(),
        "enabled": settings.sandbox_enabled,
        "image": settings.sandbox_image,
        "running": sum(1 for i in instances if i.status == "running"),
        "total": len(instances),
        "max_per_user": settings.fleet_max_per_user,
        "idle_ttl_seconds": settings.fleet_idle_ttl_seconds,
        "production_blocker": settings.sandbox_enabled and not docker_available(),
    }
