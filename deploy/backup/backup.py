"""Back up Saker's databases and email them, encrypted.

Runs once and exits (schedule it as a cron job). For each database URL it runs
pg_dump, encrypts the dump with AES-256 (openssl, PBKDF2) using BACKUP_PASSPHRASE,
and emails the files as attachments through Resend's HTTPS API.

Environment:
  WORK_DATABASE_URL, CODE_DATABASE_URL   postgres URLs (either may be omitted)
  BACKUP_PASSPHRASE                      required; keep a copy somewhere safe
  RESEND_API_KEY                         required
  BACKUP_TO                              recipient email
  BACKUP_FROM                            sender, e.g. "Saker backups <backups@saker.llc>"

Restore one file:
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in work-YYYY-MM-DD.dump.enc -out work.dump
  pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" work.dump
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone

MAX_ATTACHMENTS_BYTES = 35 * 1024 * 1024  # Resend allows 40 MB per email


def _plain_url(url: str) -> str:
    # pg_dump doesn't understand SQLAlchemy driver names.
    return url.replace("postgresql+psycopg://", "postgresql://").replace("postgresql+psycopg2://", "postgresql://")


def dump_and_encrypt(name: str, url: str, passphrase: str, folder: str, day: str) -> str:
    dump = os.path.join(folder, f"{name}-{day}.dump")
    encrypted = dump + ".enc"
    subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", dump, _plain_url(url)], check=True)
    subprocess.run(
        ["openssl", "enc", "-aes-256-cbc", "-salt", "-pbkdf2", "-iter", "200000",
         "-in", dump, "-out", encrypted, "-pass", "env:BACKUP_PASSPHRASE"],
        check=True,
        env={**os.environ, "BACKUP_PASSPHRASE": passphrase},
    )
    os.remove(dump)
    return encrypted


def send(api_key: str, sender: str, to: str, subject: str, text: str, files: list[str]) -> None:
    body = {
        "from": sender,
        "to": [to],
        "subject": subject,
        "text": text,
        "attachments": [
            {"filename": os.path.basename(path), "content": base64.b64encode(open(path, "rb").read()).decode()}
            for path in files
        ],
    }
    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "saker-backup"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        if response.status >= 300:
            raise RuntimeError(f"Email provider returned {response.status}")


def main() -> int:
    passphrase = os.environ.get("BACKUP_PASSPHRASE", "")
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    to = os.environ.get("BACKUP_TO", "").strip()
    sender = os.environ.get("BACKUP_FROM", "Saker backups <backups@saker.llc>")
    if len(passphrase) < 16 or not api_key or not to:
        print("BACKUP_PASSPHRASE (16+ chars), RESEND_API_KEY and BACKUP_TO are required.", file=sys.stderr)
        return 2
    databases = {name: os.environ.get(f"{name.upper()}_DATABASE_URL", "") for name in ("work", "code")}
    databases = {name: url for name, url in databases.items() if url}
    if not databases:
        print("No database URLs set.", file=sys.stderr)
        return 2

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with tempfile.TemporaryDirectory() as folder:
        files, failed = [], []
        for name, url in databases.items():
            try:
                files.append(dump_and_encrypt(name, url, passphrase, folder, day))
            except subprocess.CalledProcessError as exc:
                failed.append(f"{name} (exit {exc.returncode})")
        total = sum(os.path.getsize(path) for path in files)
        sizes = ", ".join(f"{os.path.basename(p)}: {os.path.getsize(p) // 1024} KB" for p in files)
        if total > MAX_ATTACHMENTS_BYTES:
            send(api_key, sender, to, f"Saker backup {day}: too large to email",
                 f"The backups ({total // (1024 * 1024)} MB) are too large to email. Move to a storage bucket.\n{sizes}", [])
            return 1
        status = "FAILED for " + ", ".join(failed) if failed else "OK"
        text = (
            f"Saker database backup for {day}: {status}.\n{sizes}\n\n"
            "Files are encrypted with your backup passphrase. To restore one:\n"
            "  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in FILE.dump.enc -out FILE.dump\n"
            "  pg_restore --clean --if-exists --no-owner -d \"$DATABASE_URL\" FILE.dump\n"
        )
        send(api_key, sender, to, f"Saker backup {day}: {status}", text, files)
        print(f"Backup {status}: {sizes}")
        return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
