"""Create, verify, and explicitly restore PostgreSQL custom-format backups.

Requires matching PostgreSQL client binaries (pg_dump and pg_restore). Keep
backup files and manifests in protected storage outside the application host.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import make_url


def connection_env(database_url: str) -> tuple[dict[str, str], str]:
    url = make_url(database_url)
    if not url.drivername.startswith("postgresql") or not url.database:
        raise ValueError("DATABASE_URL must identify a PostgreSQL database")
    environment = os.environ.copy()
    environment.update({"PGHOST": url.host or "localhost", "PGPORT": str(url.port or 5432),
                        "PGDATABASE": url.database, "PGUSER": url.username or "postgres"})
    if url.password is not None:
        environment["PGPASSWORD"] = url.password
    return environment, url.database


def _run(command: list[str], environment: dict[str, str]) -> None:
    # Never put a database URL/password in process arguments or captured output.
    subprocess.run(command, env=environment, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def backup(database_url: str, target: Path) -> dict:
    environment, database = connection_env(database_url)
    if target.exists() or target.with_suffix(target.suffix + ".json").exists():
        raise FileExistsError("Backup or manifest already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".partial")
    if temporary.exists():
        raise FileExistsError("A partial backup already exists")
    try:
        _run(["pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(temporary)], environment)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError("pg_dump did not create a nonempty archive")
        _run(["pg_restore", "--list", str(temporary)], environment)
        record = {"format": "postgresql-custom", "database": database,
                  "created_at": datetime.now(timezone.utc).isoformat(),
                  "bytes": temporary.stat().st_size, "sha256": digest(temporary)}
        os.replace(temporary, target)
        target.with_suffix(target.suffix + ".json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        return record
    finally:
        temporary.unlink(missing_ok=True)


def verify(target: Path) -> dict:
    manifest = target.with_suffix(target.suffix + ".json")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    if record.get("format") != "postgresql-custom" or target.stat().st_size != record.get("bytes") or digest(target) != record.get("sha256"):
        raise ValueError("Backup manifest does not match archive")
    _run(["pg_restore", "--list", str(target)], os.environ.copy())
    return record


def restore(database_url: str, target: Path, confirmed_database: str) -> None:
    environment, database = connection_env(database_url)
    if confirmed_database != database:
        raise ValueError("Restore target confirmation must exactly match the database name")
    record = verify(target)
    if database == record.get("database"):
        raise ValueError("Restore must target a new database, not the source database")
    # Intentionally no --clean/--create: this fails on conflicting existing
    # objects rather than dropping production data. Restore to a new database.
    _run(["pg_restore", "--exit-on-error", "--single-transaction", "--no-owner",
          "--no-privileges", "--dbname", database, str(target)], environment)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "verify", "restore"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("--confirm-database", default="")
    args = parser.parse_args()
    if args.action == "verify":
        verify(args.archive)
    elif args.action == "backup":
        backup(os.environ["DATABASE_URL"], args.archive)
    else:
        restore(os.environ["DATABASE_URL"], args.archive, args.confirm_database)
    print(f"{args.action} completed")


if __name__ == "__main__":
    main()
