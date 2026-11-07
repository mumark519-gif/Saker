from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.package_release import build_archive


def _write(root: Path, name: str, text: str = "fixture"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_release_excludes_private_runtime_and_dependencies(tmp_path):
    root = tmp_path / "source"
    for name in ("app/main.py", "frontend/package-lock.json", "frontend/src/App.tsx", ".env.example"):
        _write(root, name)
    for name in (".env", ".env.production", "frontend/.env.local", "frontend/node_modules/a/index.js",
                 "app/__pycache__/cache.py", "data/uploads/private.txt", "frontend/dist/index.html",
                 "private-memo.md.bak", "tests/credentials.json", "app/key.pem", "falcon.db"):
        _write(root, name, "private fixture")
    archive = tmp_path / "release.zip"
    report = build_archive(root, archive)
    expected = {"app/main.py", "frontend/package-lock.json", "frontend/src/App.tsx", ".env.example"}
    assert set(report["files"]) == expected
    with ZipFile(archive) as package:
        assert set(package.namelist()) == expected | {"release-manifest.json"}
        assert package.testzip() is None
    assert (root / ".env").read_text() == "private fixture"
    with pytest.raises(FileExistsError):
        build_archive(root, archive)


def test_release_refuses_credential_and_never_logs_it(tmp_path):
    secret = "ghp_" + "A" * 36
    _write(tmp_path, "app/config.py", f"TOKEN = '{secret}'")
    with pytest.raises(ValueError) as error:
        build_archive(tmp_path, tmp_path / "release.zip")
    assert secret not in str(error.value)
    assert not (tmp_path / "release.zip").exists()


def test_release_is_reproducible(tmp_path):
    _write(tmp_path, "app/main.py", "print('hello')")
    first, second = tmp_path / "one.zip", tmp_path / "two.zip"
    build_archive(tmp_path, first)
    build_archive(tmp_path, second)
    assert first.read_bytes() == second.read_bytes()


def test_release_excludes_known_audit_and_ui_snapshot_directories_without_deleting_them(tmp_path):
    expected = {"app/main.py", "app/old/source.py", "frontend/src/backup/restore.ts"}
    snapshots = {"tests/.audit_tmp_20260902_2325/customer.json",
                 "frontend/.falcon-premium-backup-20260902/src/App.tsx"}
    for name in expected | snapshots:
        _write(tmp_path, name)
    report = build_archive(tmp_path, tmp_path / "release.zip")
    assert set(report["files"]) == expected
    assert all((tmp_path / name).is_file() for name in snapshots)


def test_release_keeps_importable_data_package_and_deployment_templates(tmp_path):
    expected = {"app/finance/data/__init__.py", "app/finance/data/providers.py",
                "frontend/nginx.conf", "migrations/script.py.mako"}
    excluded = {"app/finance/data/export.csv", "app/finance/data/customer.json",
                "app/data/private.py", "private-memo.md", "customers.json", "notes.txt"}
    for name in expected | excluded:
        _write(tmp_path, name)
    report = build_archive(tmp_path, tmp_path / "release.zip")
    assert set(report["files"]) == expected


@pytest.mark.parametrize("assignment", ["API_KEY=some-real-looking-value", "export SMTP_PASSWORD='private password'",
                                        'CLIENT_SECRET="private-value" # comment', "ACCESS_TOKEN=12345"])
def test_env_examples_must_not_contain_nonplaceholder_credentials(tmp_path, assignment):
    _write(tmp_path, ".env.example", assignment)
    with pytest.raises(ValueError, match="Possible credential") as error:
        build_archive(tmp_path, tmp_path / "release.zip")
    assert assignment not in str(error.value)
    assert not (tmp_path / "release.zip").exists()


@pytest.mark.parametrize("value", ["", '""', "your-api-key", "replace-me", "<client-secret>", "${SERVICE_TOKEN}"])
def test_env_examples_allow_explicit_placeholders(tmp_path, value):
    _write(tmp_path, ".env.example", f"API_KEY={value}")
    assert ".env.example" in build_archive(tmp_path, tmp_path / "release.zip")["files"]


def test_token_expiry_is_configuration_but_arbitrary_token_values_are_not(tmp_path):
    _write(tmp_path, ".env.example", "ACCESS_TOKEN_EXPIRE_MINUTES=60")
    assert ".env.example" in build_archive(tmp_path, tmp_path / "valid.zip")["files"]
    _write(tmp_path, ".env.example", "ACCESS_TOKEN_EXPIRE_MINUTES=private-token")
    with pytest.raises(ValueError, match="Possible credential"):
        build_archive(tmp_path, tmp_path / "invalid.zip")


def test_release_rejects_hardlinked_source_files(tmp_path):
    _write(tmp_path, "private.txt", "private fixture")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "config.py").hardlink_to(tmp_path / "private.txt")
    with pytest.raises(ValueError, match="Unsafe source file"):
        build_archive(tmp_path, tmp_path / "release.zip")
    assert not (tmp_path / "release.zip").exists()


def test_release_manifest_hashes_match_archived_bytes(tmp_path):
    import hashlib
    import json

    _write(tmp_path, "app/main.py", "print('hello')")
    destination = tmp_path / "release.zip"
    report = build_archive(tmp_path, destination)
    with ZipFile(destination) as archive:
        assert json.loads(archive.read("release-manifest.json")) == report
        for name, metadata in report["files"].items():
            content = archive.read(name)
            assert metadata == {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
