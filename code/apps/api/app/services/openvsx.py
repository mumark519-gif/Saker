"""Extensions from Open VSX, the open VS Code extension marketplace that Cursor and VSCodium use.

Saker's editor is Monaco, not VS Code, so an extension's own code (its `main` script) doesn't run here.
What does carry over is everything an extension *declares*, which is what most of the popular ones are:
colour themes (One Dark Pro, Dracula, GitHub Theme, Catppuccin…), snippets (ES7 React, Python…) and the
file types it adds. Installing downloads the .vsix from Open VSX, reads its package.json and turns those
parts into the same form as Saker's own extensions (see extension_host.runtime_contributions).
"""

from __future__ import annotations

import io
import json
import logging
import posixpath
import re
import zipfile
from typing import Any

import httpx

from app.services import extension_host as host

logger = logging.getLogger(__name__)

API = "https://open-vsx.org/api"
MAX_VSIX = 60 * 1024 * 1024
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")
UA = {"User-Agent": "SakerCode/1.0 (+https://saker.llc)"}


class OpenVsxError(ValueError):
    pass


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, headers=UA)


# ---------------------------------------------------------------- search

def search(query: str, size: int = 30) -> list[dict[str, Any]]:
    params = {"query": query.strip(), "size": max(1, min(size, 50)), "sortBy": "relevance" if query.strip() else "downloadCount",
              "sortOrder": "desc", "includeAllVersions": "false"}
    try:
        with _client() as c:
            r = c.get(f"{API}/-/search", params=params)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("open vsx search failed: %s", type(exc).__name__)
        raise OpenVsxError("Couldn't reach the extension marketplace. Try again in a moment.") from exc
    out = []
    for e in data.get("extensions") or []:
        ns, name = str(e.get("namespace") or ""), str(e.get("name") or "")
        if not ns or not name:
            continue
        out.append({
            "id": f"{ns}.{name}",
            "name": str(e.get("displayName") or name),
            "publisher": ns,
            "version": str(e.get("version") or ""),
            "description": str(e.get("description") or "")[:300],
            "icon": (e.get("files") or {}).get("icon"),
            "downloads": int(e.get("downloadCount") or 0),
            "rating": e.get("averageRating"),
            "source": "open-vsx",
        })
    return out


# ---------------------------------------------------------------- reading a .vsix

def loads_jsonc(text: str) -> Any:
    """JSON with comments and trailing commas, as VS Code themes are written."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(ch)
            i += 1
    cleaned = re.sub(r",(\s*[}\]])", r"\1", "".join(out))
    return json.loads(cleaned.lstrip("\ufeff"))


class Vsix:
    def __init__(self, data: bytes):
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise OpenVsxError("That extension package couldn't be opened.") from exc
        self.names = set(self.zip.namelist())

    def read(self, path: str, base: str = "extension") -> str | None:
        full = posixpath.normpath(posixpath.join(base, path))
        if not full.startswith("extension/") or full not in self.names:
            return None
        info = self.zip.getinfo(full)
        if info.file_size > 5 * 1024 * 1024:
            return None
        return self.zip.read(full).decode("utf-8", "replace")

    def json(self, path: str, base: str = "extension") -> Any:
        text = self.read(path, base)
        return loads_jsonc(text) if text is not None else None


# ---------------------------------------------------------------- themes

def _hex(c: Any) -> str | None:
    if not isinstance(c, str) or not c.startswith("#"):
        return None
    h = c[1:]
    if len(h) in (3, 4):
        h = "".join(x * 2 for x in h[:3])
    return h[:6].lower() if re.fullmatch(r"[0-9a-fA-F]{6,8}", h) else None


TOKEN_MAP = [  # TextMate scope prefix -> Monaco token, most specific first
    ("comment", "comment"), ("string.regexp", "regexp"), ("string", "string"),
    ("constant.numeric", "number"), ("constant.language", "keyword"), ("constant", "constant"),
    ("keyword.operator", "operator"), ("keyword", "keyword"), ("storage.type", "keyword"), ("storage", "keyword"),
    ("entity.name.tag", "tag"), ("entity.other.attribute-name", "attribute.name"),
    ("entity.name.type", "type"), ("entity.name.class", "type"), ("support.type", "type"), ("support.class", "type"),
    ("entity.name.function", "function"), ("support.function", "function"),
    ("variable.parameter", "variable.parameter"), ("variable", "variable"),
    ("punctuation", "delimiter"), ("meta.tag", "tag"),
]


def _token_for(scope: str) -> str | None:
    s = scope.strip().split(" ")[-1]
    for prefix, token in TOKEN_MAP:
        if s == prefix or s.startswith(prefix + "."):
            return token
    return None


def _theme_doc(vsix: Vsix, path: str, depth: int = 0) -> dict[str, Any]:
    doc = vsix.json(path) or {}
    if not isinstance(doc, dict):
        return {}
    include = doc.get("include")
    if isinstance(include, str) and depth < 4:
        base = _theme_doc(vsix, posixpath.join(posixpath.dirname(path), include), depth + 1)
        merged_colors = {**(base.get("colors") or {}), **(doc.get("colors") or {})}
        merged_tokens = list(base.get("tokenColors") or []) + list(doc.get("tokenColors") if isinstance(doc.get("tokenColors"), list) else [])
        doc = {**base, **doc, "colors": merged_colors, "tokenColors": merged_tokens}
    return doc


def convert_theme(vsix: Vsix, ext_id: str, contrib: dict[str, Any]) -> dict[str, Any] | None:
    path = str(contrib.get("path") or "")
    if not path.endswith((".json", ".jsonc")):
        return None  # .tmTheme (XML) themes aren't converted
    doc = _theme_doc(vsix, path)
    colors = {k: v for k, v in (doc.get("colors") or {}).items() if isinstance(v, str)}
    ui = str(contrib.get("uiTheme") or doc.get("type") or "vs-dark")
    dark = ui not in ("vs", "light", "hc-light")
    get = lambda *keys: next((h for k in keys if (h := _hex(colors.get(k)))), None)  # noqa: E731
    editor_bg = get("editor.background") or ("1e1e1e" if dark else "ffffff")
    fg = get("editor.foreground", "foreground") or ("d4d4d4" if dark else "1f1f1f")
    side = get("sideBar.background", "activityBar.background") or editor_bg
    panel = get("panel.background", "editorGroupHeader.tabsBackground") or side
    line = get("sideBar.border", "panel.border", "editorGroup.border", "contrastBorder") or ("333333" if dark else "e5e5e5")
    css = {
        "--bg": f"#{editor_bg}", "--ide-editor": f"#{editor_bg}", "--bg-panel": f"#{panel}",
        "--bg-elev": f"#{get('editorWidget.background', 'dropdown.background') or panel}",
        "--bg-sidebar": f"#{side}", "--ide-bg": f"#{get('activityBar.background') or side}",
        "--text": f"#{fg}", "--text-secondary": f"#{get('descriptionForeground', 'sideBar.foreground') or fg}",
        "--muted": f"#{get('editorLineNumber.foreground', 'disabledForeground') or ('858585' if dark else '6e7681')}",
        "--line": f"#{line}", "--line-strong": f"#{get('input.border', 'focusBorder') or line}",
        "--accent": f"#{get('button.background', 'focusBorder', 'activityBarBadge.background', 'textLink.foreground') or '20b486'}",
        "--bg-hover": f"#{get('list.hoverBackground', 'toolbar.hoverBackground') or side}",
        "--bg-active": f"#{get('list.activeSelectionBackground', 'list.inactiveSelectionBackground') or side}",
    }
    rules: list[dict[str, Any]] = [{"token": "", "foreground": fg}]
    seen: set[str] = {""}
    for tc in doc.get("tokenColors") or []:
        if not isinstance(tc, dict):
            continue
        settings = tc.get("settings") or {}
        scopes = tc.get("scope") or []
        if isinstance(scopes, str):
            scopes = [s.strip() for s in scopes.split(",")]
        for scope in scopes:
            token = _token_for(str(scope))
            if not token or token in seen:
                continue
            rule: dict[str, Any] = {"token": token}
            if (c := _hex(settings.get("foreground"))):
                rule["foreground"] = c
            if isinstance(settings.get("fontStyle"), str) and settings["fontStyle"].strip():
                rule["fontStyle"] = settings["fontStyle"].strip()
            if len(rule) > 1:
                rules.append(rule)
                seen.add(token)
    editor_colors = {k: v for k, v in colors.items() if k.startswith(("editor", "editorCursor", "editorLineNumber", "minimap", "scrollbar"))
                     and _hex(v)}
    label = str(contrib.get("label") or contrib.get("id") or posixpath.basename(path))
    slug = re.sub(r"[^a-z0-9]+", "-", f"{ext_id}-{label}".lower()).strip("-")[:80]
    return {"id": slug, "label": label, "type": "dark" if dark else "light", "cssVariables": css,
            "editor": {"base": "vs-dark" if dark else "vs", "inherit": True, "rules": rules, "colors": editor_colors}}


# ---------------------------------------------------------------- snippets

LANG_ALIASES = {"typescriptreact": ["typescript"], "javascriptreact": ["javascript"], "jsonc": ["json"], "shellscript": ["shell"]}


def convert_snippets(vsix: Vsix, contrib: dict[str, Any]) -> dict[str, Any] | None:
    lang = str(contrib.get("language") or "")
    doc = vsix.json(str(contrib.get("path") or ""))
    if not lang or not isinstance(doc, dict):
        return None
    items = []
    for name, s in doc.items():
        if not isinstance(s, dict):
            continue
        prefixes = s.get("prefix") or []
        body = s.get("body") or ""
        body = "\n".join(map(str, body)) if isinstance(body, list) else str(body)
        for prefix in ([prefixes] if isinstance(prefixes, str) else prefixes)[:3]:
            items.append({"prefix": str(prefix), "label": str(name)[:80], "body": body[:5000], "description": str(s.get("description") or "")[:200]})
        if len(items) >= 400:
            break
    languages = [lang, *LANG_ALIASES.get(lang, [])]
    return {"languages": languages, "items": items} if items else None


# ---------------------------------------------------------------- install

def manifest_from_vsix(ext_id: str, data: bytes) -> dict[str, Any]:
    vsix = Vsix(data)
    pkg = vsix.json("package.json")
    if not isinstance(pkg, dict):
        raise OpenVsxError("That extension has no package.json.")
    contributes = pkg.get("contributes") or {}
    themes = [t for c in contributes.get("themes") or [] if isinstance(c, dict) and (t := convert_theme(vsix, ext_id, c))]
    snippets = [s for c in contributes.get("snippets") or [] if isinstance(c, dict) and (s := convert_snippets(vsix, c))]
    languages = [
        {"id": str(lang.get("id")), "extensions": [str(e) for e in lang.get("extensions") or []][:20],
         "aliases": [str(a) for a in lang.get("aliases") or []][:5]}
        for lang in contributes.get("languages") or [] if isinstance(lang, dict) and lang.get("id")
    ]
    runs_code = bool(pkg.get("main") or pkg.get("browser"))
    if not (themes or snippets or languages):
        raise OpenVsxError(
            "This extension runs its own code, which only works inside VS Code. Saker can install themes, "
            "snippets and file types from the marketplace; for language features use a language pack."
            if runs_code else "This extension has nothing Saker's editor can use yet.")
    parts = [f"{len(themes)} theme{'s' if len(themes) != 1 else ''}" if themes else "",
             f"snippets for {', '.join(sorted({s['languages'][0] for s in snippets}))}" if snippets else "",
             f"{len(languages)} file type{'s' if len(languages) != 1 else ''}" if languages else ""]
    return {
        "id": ext_id,
        "name": str(pkg.get("displayName") or pkg.get("name") or ext_id)[:120],
        "version": str(pkg.get("version") or "0.0.0"),
        "publisher": str(pkg.get("publisher") or ext_id.split(".")[0]),
        "description": str(pkg.get("description") or "")[:300],
        "engines": {"vscode": str((pkg.get("engines") or {}).get("vscode") or "")},
        "permissions": [],
        "contributes": {"themes": themes, "snippets": snippets, "languages": languages},
        "category": "Themes" if themes else "Snippets" if snippets else "Languages",
        "source": "open-vsx",
        "uses": ", ".join(p for p in parts if p),
        "partial": runs_code,
    }


def install(user_id: str, ext_id: str) -> dict[str, Any]:
    if not ID_RE.fullmatch(ext_id or ""):
        raise OpenVsxError("That isn't an extension name.")
    ns, name = ext_id.split(".", 1)
    try:
        with _client() as c:
            meta = c.get(f"{API}/{ns}/{name}")
            if meta.status_code == 404:
                raise OpenVsxError("That extension isn't on the marketplace.")
            meta.raise_for_status()
            url = (meta.json().get("files") or {}).get("download")
            if not url or not str(url).startswith("https://"):
                raise OpenVsxError("That extension has no download.")
            with c.stream("GET", url) as r:
                r.raise_for_status()
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_VSIX:
                        raise OpenVsxError("That extension is too large to install.")
    except OpenVsxError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("open vsx install %s failed: %s", ext_id, type(exc).__name__)
        raise OpenVsxError("Couldn't download that extension. Try again in a moment.") from exc
    record = {**manifest_from_vsix(ext_id, bytes(buf)), "enabled": True, "installed_path": ""}
    data = host._load_installed()  # noqa: SLF001 - same store as Saker's own extensions
    data.setdefault("extensions", {}).setdefault(user_id, {})[ext_id] = record
    host._save_installed(data)  # noqa: SLF001
    return record
