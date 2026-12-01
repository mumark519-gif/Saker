import uuid
from unittest.mock import patch

from app.services import sandbox_fleet as fleet


def test_fleet_status_fail_closed_without_docker(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "ws"))
    monkeypatch.setattr(fleet, "_FLEET_STATE", tmp_path / "state.json")
    with patch.object(fleet, "docker_available", return_value=False):
        status = fleet.fleet_status()
        assert status["docker_available"] is False
        assert status["production_blocker"] is True


def test_provision_refuses_without_docker(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "ws"))
    monkeypatch.setattr(fleet, "_FLEET_STATE", tmp_path / "state.json")
    from app.config import get_settings

    get_settings.cache_clear()
    with patch.object(fleet, "docker_available", return_value=False):
        try:
            fleet.provision(user_id=uuid.uuid4(), project_id=uuid.uuid4())
            assert False, "expected RuntimeError"
        except RuntimeError as exc:
            assert "Docker" in str(exc)


def test_state_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(fleet, "_FLEET_STATE", tmp_path / "state.json")
    inst = fleet.SandboxInstance(
        id="abc",
        user_id="u1",
        project_id="p1",
        container_id="cid",
        status="running",
        created_at=fleet._now(),
        last_heartbeat=fleet._now(),
        memory="512m",
        cpus="1",
        network="none",
    )
    state = {"instances": {inst.id: inst.to_dict()}}
    fleet._save_state(state)
    loaded = fleet.get_instance("abc")
    assert loaded is not None
    assert loaded.container_id == "cid"
