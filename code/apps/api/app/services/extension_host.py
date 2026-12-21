"""Saker Extension Host — real installable packages with manifests (not localStorage toggles)."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import ROOT

logger = logging.getLogger(__name__)

EXT_ROOT = ROOT / "data" / "extensions"
CATALOG_DIR = ROOT / "infra" / "extensions" / "catalog"
INSTALLED = EXT_ROOT / "installed.json"


@dataclass
class ExtensionManifest:
    id: str
    name: str
    version: str
    publisher: str
    description: str
    engines: dict[str, str]
    permissions: list[str]
    contributes: dict[str, Any]
    signature: str | None = None
    category: str = "Other"
    requires: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "publisher": self.publisher,
            "description": self.description,
            "engines": self.engines,
            "permissions": self.permissions,
            "contributes": self.contributes,
            "signature": self.signature,
            "category": self.category,
            "requires": self.requires,
        }


def _load_installed() -> dict[str, Any]:
    EXT_ROOT.mkdir(parents=True, exist_ok=True)
    if not INSTALLED.exists():
        return {"extensions": {}}
    try:
        return json.loads(INSTALLED.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"extensions": {}}


def _save_installed(data: dict[str, Any]) -> None:
    EXT_ROOT.mkdir(parents=True, exist_ok=True)
    INSTALLED.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _parse_manifest(raw: dict[str, Any]) -> ExtensionManifest:
    return ExtensionManifest(
        id=str(raw["id"]),
        name=str(raw.get("name") or raw["id"]),
        version=str(raw.get("version") or "0.0.0"),
        publisher=str(raw.get("publisher") or "saker"),
        description=str(raw.get("description") or ""),
        engines=dict(raw.get("engines") or {"saker": ">=0.1.0"}),
        permissions=list(raw.get("permissions") or []),
        contributes=dict(raw.get("contributes") or {}),
        signature=raw.get("signature"),
        category=str(raw.get("category") or "Other"),
        requires=raw.get("requires"),
    )


def list_catalog() -> list[dict[str, Any]]:
    CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for path in sorted(CATALOG_DIR.glob("*/extension.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            man = _parse_manifest(raw)
            out.append({**man.to_dict(), "path": str(path.parent.relative_to(ROOT)).replace("\\", "/")})
        except Exception as exc:  # noqa: BLE001
            logger.warning("bad extension catalog entry %s: %s", path, exc)
    return out


def search_catalog(query: str = "") -> list[dict[str, Any]]:
    q = query.strip().lower()
    items = list_catalog()
    if not q:
        return items
    return [
        i
        for i in items
        if q in i["id"].lower()
        or q in i["name"].lower()
        or q in i.get("description", "").lower()
        or q in str(i.get("category", "")).lower()
    ]


def list_installed(user_id: str) -> list[dict[str, Any]]:
    data = _load_installed()
    return list((data.get("extensions") or {}).get(user_id, {}).values())


def _verify_signature(manifest: ExtensionManifest, package_dir: Path) -> bool:
    """HMAC-less first-party verify: require signature == sha256 of extension.json contents when present."""
    if not manifest.signature:
        # First-party catalog packages may omit signature in development
        return package_dir.resolve().is_relative_to(CATALOG_DIR.resolve()) or str(package_dir).startswith(str(CATALOG_DIR))
    digest = hashlib.sha256((package_dir / "extension.json").read_bytes()).hexdigest()
    return digest == manifest.signature


def install_from_catalog(user_id: str, extension_id: str) -> dict[str, Any]:
    catalog = {i["id"]: i for i in list_catalog()}
    item = catalog.get(extension_id)
    if not item:
        raise KeyError(f"Extension not in catalog: {extension_id}")
    src = ROOT / item["path"]
    man = _parse_manifest(json.loads((src / "extension.json").read_text(encoding="utf-8")))
    if not _verify_signature(man, src):
        raise PermissionError("Extension signature verification failed")
    # Compatibility: engines.saker
    dest = EXT_ROOT / "users" / user_id / man.id
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    record = {
        **man.to_dict(),
        "installed_path": str(dest.relative_to(ROOT)).replace("\\", "/"),
        "enabled": True,
    }
    data = _load_installed()
    data.setdefault("extensions", {}).setdefault(user_id, {})[man.id] = record
    _save_installed(data)
    return record


def uninstall(user_id: str, extension_id: str) -> dict[str, Any]:
    data = _load_installed()
    user_ext = data.setdefault("extensions", {}).setdefault(user_id, {})
    rec = user_ext.pop(extension_id, None)
    if not rec:
        raise KeyError("not installed")
    path = ROOT / rec.get("installed_path", "")
    if path.exists() and EXT_ROOT in path.parents:
        shutil.rmtree(path, ignore_errors=True)
    _save_installed(data)
    return {"ok": True, "id": extension_id}


def set_enabled(user_id: str, extension_id: str, enabled: bool) -> dict[str, Any]:
    data = _load_installed()
    rec = data.get("extensions", {}).get(user_id, {}).get(extension_id)
    if not rec:
        raise KeyError("not installed")
    rec["enabled"] = enabled
    _save_installed(data)
    return rec


def runtime_contributions(user_id: str) -> dict[str, Any]:
    """Aggregate enabled contributes for the IDE host."""
    themes: list[dict[str, Any]] = []
    lsp_packs: list[dict[str, Any]] = []
    mcp: list[dict[str, Any]] = []
    commands: list[dict[str, Any]] = []
    snippets: list[dict[str, Any]] = []
    languages: list[dict[str, Any]] = []
    for rec in list_installed(user_id):
        if not rec.get("enabled"):
            continue
        c = rec.get("contributes") or {}
        themes.extend(c.get("themes") or [])
        lsp_packs.extend(c.get("lsp") or [])
        mcp.extend(c.get("mcp") or [])
        commands.extend(c.get("commands") or [])
        snippets.extend(c.get("snippets") or [])
        languages.extend(c.get("languages") or [])
    return {"themes": themes, "lsp": lsp_packs, "mcp": mcp, "commands": commands, "snippets": snippets, "languages": languages}
