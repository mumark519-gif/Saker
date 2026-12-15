"""Find the code a question is about, like Cursor's @codebase: rank pieces of the project by relevance (BM25 over
identifiers and words, with camelCase and snake_case split), instead of needing the exact text.

The index is built in memory per project and rebuilt when files change (by size and modified time). Folders on
the person's computer (Saker Connect) are searched through their bridge with the question's key words instead.
"""
from __future__ import annotations

import math
import os
import re
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.services import files as file_service

CHUNK_LINES = 60
STEP_LINES = 45  # chunks overlap a little so a function isn't cut in two
MAX_FILES = 4000
MAX_FILE_BYTES = 300_000
CODE_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".swift", ".rb", ".php", ".cs",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".m", ".scala", ".sql", ".html", ".css", ".scss", ".vue", ".svelte", ".md",
    ".json", ".yaml", ".yml", ".toml", ".sh", ".dart", ".lua", ".ex", ".exs", ".prisma", ".graphql", ".proto",
}
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock"}
STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "be", "it", "this", "that", "with", "as",
    "by", "at", "from", "where", "what", "how", "which", "does", "do", "we", "our", "my", "i", "you", "code", "file",
    "function", "find", "show", "get", "set", "self", "return", "const", "let", "var", "def", "import", "export",
}
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def stem(word: str) -> str:
    """Light stemming so 'payments', 'confirmed' and 'limiting' meet 'payment', 'confirm' and 'limit'."""
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            base = word[: -len(suffix)]
            return base + "y" if suffix == "ies" else base
    return word


def tokens(text: str) -> list[str]:
    out: list[str] = []
    for word in _WORD.findall(text):
        parts = [p.lower() for p in _CAMEL.findall(word)] if not word.islower() else [word]
        low = word.lower()
        for p in {low, *parts}:
            if len(p) > 1 and p not in STOP:
                out.append(stem(p))
    return out


@dataclass
class Chunk:
    path: str
    start: int
    end: int
    text: str
    terms: Counter = field(repr=False)
    length: int = 0


@dataclass
class Index:
    signature: tuple
    chunks: list[Chunk]
    df: Counter
    avg_len: float


_cache: dict[str, Index] = {}
_lock = threading.Lock()


def _walk(base: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in file_service.SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix.lower() in CODE_EXT and name not in SKIP_NAMES:
                found.append(p)
                if len(found) >= MAX_FILES:
                    return found
    return found


def _build(base: Path, paths: list[Path], signature: tuple) -> Index:
    chunks: list[Chunk] = []
    df: Counter = Counter()
    for p in paths:
        try:
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        rel = p.relative_to(base).as_posix()
        path_terms = tokens(rel.replace("/", " ").replace(".", " "))
        for start in range(0, max(len(lines), 1), STEP_LINES):
            piece = lines[start:start + CHUNK_LINES]
            if not piece:
                break
            text = "\n".join(piece)
            # The file's path counts too (twice): "billing" finds routers/billing.py.
            terms = Counter(tokens(text) + path_terms * 2)
            if not terms:
                continue
            chunks.append(Chunk(rel, start + 1, start + len(piece), text, terms, sum(terms.values())))
            df.update(terms.keys())
            if start + CHUNK_LINES >= len(lines):
                break
    avg = sum(c.length for c in chunks) / len(chunks) if chunks else 1.0
    return Index(signature, chunks, df, avg)


def _index(project_id: uuid.UUID) -> Index:
    base = file_service.project_root(project_id)
    paths = _walk(base)
    signature = tuple(sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths if p.exists()))
    key = str(project_id)
    with _lock:
        cached = _cache.get(key)
        if cached and cached.signature == signature:
            return cached
    built = _build(base, paths, signature)
    with _lock:
        _cache[key] = built
    return built


def search(project_id: uuid.UUID, query: str, limit: int = 8) -> list[dict]:
    """The pieces of code most about the query: path, line range and the text."""
    q = [t for t in dict.fromkeys(tokens(query))]
    if not q:
        return []
    if file_service._local(project_id):  # noqa: SLF001 - a computer folder: ask its bridge for each key word
        return _search_local(project_id, q, limit)
    idx = _index(project_id)
    n = len(idx.chunks) or 1
    k1, b = 1.4, 0.75
    scored: list[tuple[float, Chunk]] = []
    for c in idx.chunks:
        score = 0.0
        for t in q:
            tf = c.terms.get(t, 0)
            if not tf:
                continue
            idf = math.log(1 + (n - idx.df[t] + 0.5) / (idx.df[t] + 0.5))
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * c.length / idx.avg_len))
        if score > 0:
            # Pieces that match more of the question's words rank first.
            covered = sum(1 for t in q if c.terms.get(t))
            scored.append((score * (1 + covered / len(q)), c))
    scored.sort(key=lambda x: -x[0])
    out: list[dict] = []
    per_file: Counter = Counter()
    for score, c in scored:
        if per_file[c.path] >= 2:  # at most two pieces per file, so more files show up
            continue
        per_file[c.path] += 1
        out.append({"path": c.path, "lines": f"{c.start}-{c.end}", "score": round(score, 2), "text": c.text[:2400]})
        if len(out) >= limit:
            break
    return out


def _search_local(project_id: uuid.UUID, words: list[str], limit: int) -> list[dict]:
    counts: Counter = Counter()
    lines: dict[str, list[int]] = {}
    for w in words[:6]:
        try:
            hits = file_service.search_files(project_id, w, limit=60)
        except Exception:  # noqa: BLE001 - the computer may be offline
            continue
        for h in hits or []:
            counts[h["path"]] += 1
            lines.setdefault(h["path"], []).append(int(h.get("line") or 0))
    out = []
    for path, hits in counts.most_common(limit):
        first = min(x for x in lines[path] if x) if any(lines[path]) else 1
        out.append({"path": path, "lines": f"{first}-{first + CHUNK_LINES}", "score": hits,
                    "text": "Read this file with read_file; it matched: " + ", ".join(words[:6])})
    return out
