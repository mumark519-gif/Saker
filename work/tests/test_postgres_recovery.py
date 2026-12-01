from pathlib import Path

import pytest
from sqlalchemy.engine import URL

from scripts import postgres_recovery as recovery


def synthetic_url(database="falcon", *, driver="postgresql", password="secret", port=None):
    """Synthetic parser/mocked-command fixtures, never real credentials."""
    return URL.create(driver, username="test-user", password=password, host="db",
                      port=port, database=database).render_as_string(hide_password=False)


def test_connection_environment_hides_password_from_commands():
    environment, name = recovery.connection_env(synthetic_url(driver="postgresql+psycopg", password="s@cret", port=5440))
    assert name == "falcon"
    assert environment["PGPASSWORD"] == "s@cret"
    assert environment["PGHOST"] == "db"
    assert environment["PGPORT"] == "5440"
    with pytest.raises(ValueError):
        recovery.connection_env("sqlite:///local.db")


def test_backup_verifies_archive_and_restore_requires_exact_target(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, environment):
        calls.append(command)
        if command[0] == "pg_dump":
            Path(command[-1]).write_bytes(b"custom-format-backup")

    monkeypatch.setattr(recovery, "_run", fake_run)
    archive = tmp_path / "falcon.dump"
    record = recovery.backup(synthetic_url(), archive)
    assert record["bytes"] == archive.stat().st_size
    assert archive.with_suffix(".dump.json").exists()
    assert recovery.verify(archive)["sha256"] == record["sha256"]
    assert all("secret" not in str(command) for command in calls)
    with pytest.raises(ValueError):
        recovery.restore(synthetic_url(), archive, "wrong")
    with pytest.raises(ValueError, match="new database"):
        recovery.restore(synthetic_url(), archive, "falcon")
    recovery.restore(synthetic_url("falcon_restore"), archive, "falcon_restore")
    assert calls[-1][0] == "pg_restore"
    assert "--clean" not in calls[-1]
    archive.write_bytes(b"tampered")
    with pytest.raises(ValueError):
        recovery.verify(archive)


def test_backup_never_overwrites_existing_file(tmp_path, monkeypatch):
    archive = tmp_path / "falcon.dump"
    archive.write_bytes(b"keep-me")
    with pytest.raises(FileExistsError):
        recovery.backup(synthetic_url(), archive)
    assert archive.read_bytes() == b"keep-me"
