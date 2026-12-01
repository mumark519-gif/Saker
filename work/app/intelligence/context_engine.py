from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import islice
from typing import Any

from app.intelligence.contracts import ContextBundle, ContextItem

SENSITIVE_KEYS = {
    "access_token",
    "api_key",
    "authorization",
    "cookie",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "secret_key",
    "token",
}

_SECRET_FIELD = re.compile(r"(?:^|_)(?:api_?key|access_?token|refresh_?token|secret(?:_key)?|password|private_?key|authorization|cookie|token)$", re.I)
_SECRET_TEXT = re.compile(
    r"(?i)(\b[\w.-]*(?:api_?key|access_?token|refresh_?token|secret(?:_key)?|password|authorization|cookie)\b[\"']?\s*[:=]\s*)(?:[\"'][^\"'\n]*[\"']|[^\s,;\n}]+)"
)


def _sensitive_key(key: str) -> bool:
    normalized = re.sub(r"([a-z])([A-Z])", r"\1_\2", key).lower().replace("-", "_")
    return normalized in SENSITIVE_KEYS or bool(_SECRET_FIELD.search(normalized))

BASE_PRIORITIES = {
    "system": 1.0,
    "project": 0.96,
    "repository": 0.94,
    "finance": 0.94,
    "news": 0.94,
    "tool": 0.92,
    "document": 0.86,
    "memory": 0.78,
    "conversation": 0.72,
    "extra": 0.62,
}


@dataclass(frozen=True)
class _Candidate:
    kind: str
    content: str
    source: str
    base_priority: float
    recency: float
    ordinal: int
    metadata: dict[str, Any]


def _estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


def _terms(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9_./-]+", text.lower())
        if len(token) > 2
    }


def _redact(value: Any, depth: int = 0) -> tuple[Any, int]:
    if depth > 16:
        return "[nested context omitted]", 0
    if hasattr(value, "__dict__"):
        value = {key: item for key, item in vars(value).items() if not key.startswith("_")}
    if isinstance(value, Mapping):
        output: dict[str, Any] = {}
        redacted = 0
        for raw_key, raw_value in value.items():
            key = str(raw_key)
            if _sensitive_key(key):
                output[key] = "[REDACTED]"
                redacted += 1
                continue
            # Stored memories may use {key: "api_key", value: "..."}.
            if key == "value" and _sensitive_key(str(value.get("key", ""))):
                output[key] = "[REDACTED]"
                redacted += 1
                continue
            clean, count = _redact(raw_value, depth + 1)
            output[key] = clean
            redacted += count
        return output, redacted
    if isinstance(value, (list, tuple)):
        output_list = []
        redacted = 0
        for item in value:
            clean, count = _redact(item, depth + 1)
            output_list.append(clean)
            redacted += count
        return output_list, redacted
    if isinstance(value, str):
        clean, count = _SECRET_TEXT.subn(r"\1[REDACTED]", value)
        clean, tokens = re.subn(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{20,}|Bearer\s+[A-Za-z0-9._~-]{12,})", "[REDACTED]", clean, flags=re.I)
        return clean, count + tokens
    return value, 0


def _text(value: Any) -> tuple[str, int]:
    if value is None:
        return "", 0
    if isinstance(value, str):
        clean, redacted = _redact(value)
        return clean.strip(), redacted
    if hasattr(value, "__dict__"):
        value = {
            key: item
            for key, item in vars(value).items()
            if not key.startswith("_")
        }
    clean, redacted = _redact(value)
    try:
        return json.dumps(clean, ensure_ascii=False, default=str, sort_keys=True), redacted
    except (TypeError, ValueError):
        return str(clean), redacted


def _iter_values(value: Any) -> Iterable[Any]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes, Mapping)):
        return (value,)
    if isinstance(value, Iterable):
        return value
    return (value,)


class FalconContextEngine:
    """Selects compact, attributable context instead of dumping every input."""

    def __init__(self, default_budget: int = 8_000) -> None:
        self.default_budget = max(512, default_budget)

    @staticmethod
    def _message(value: Any) -> str:
        if isinstance(value, Mapping):
            role = value.get("role", "unknown")
            content = value.get("content", value.get("message", ""))
        else:
            role = getattr(value, "role", "unknown")
            content = getattr(value, "content", getattr(value, "message", value))
        return f"{role}: {content}".strip()

    @staticmethod
    def _memory(value: Any) -> str:
        if isinstance(value, Mapping):
            key = value.get("key", value.get("kind", "memory"))
            content = value.get("value", value.get("text", value))
        else:
            key = getattr(value, "key", getattr(value, "kind", "memory"))
            content = getattr(value, "value", getattr(value, "text", value))
        return f"{key}: {content}".strip()

    @staticmethod
    def _document(value: Any) -> str:
        if isinstance(value, Mapping):
            content = value.get("text", value.get("content", value))
            metadata = value.get("metadata") or {}
            title = metadata.get("title") if isinstance(metadata, Mapping) else None
            return f"{title}: {content}" if title else str(content)
        return str(value)

    def _candidate(
        self,
        *,
        kind: str,
        value: Any,
        source: str,
        recency: float,
        ordinal: int,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[_Candidate | None, int]:
        value, redacted = _redact(value)
        if kind == "conversation":
            value = self._message(value)
        elif kind == "memory":
            value = self._memory(value)
        elif kind == "document":
            value = self._document(value)
        content, formatted_redactions = _text(value)
        redacted += formatted_redactions
        content = content.strip()
        if not content:
            return None, redacted
        if len(content) > 12_000:
            content = content[:9_000] + "\n...[context compressed]...\n" + content[-2_000:]
        return (
            _Candidate(
                kind=kind,
                content=content,
                source=source,
                base_priority=BASE_PRIORITIES.get(kind, 0.5),
                recency=max(0.0, min(1.0, recency)),
                ordinal=ordinal,
                metadata=dict(metadata or {}),
            ),
            redacted,
        )

    def build(
        self,
        goal: str,
        *,
        system: Any = None,
        conversation: Any = None,
        memories: Any = None,
        documents: Any = None,
        project: Any = None,
        repository: Any = None,
        finance: Any = None,
        news: Any = None,
        tool_results: Any = None,
        extra: Any = None,
        token_budget: int | None = None,
    ) -> ContextBundle:
        budget = max(1, self.default_budget if token_budget is None else int(token_budget))
        groups = (
            ("system", system, "system"),
            ("project", project, "project"),
            ("repository", repository, "repository"),
            ("finance", finance, "finance"),
            ("news", news, "news"),
            ("tool", tool_results, "tool-results"),
            ("document", documents, "documents"),
            ("memory", memories, "memory"),
            ("conversation", conversation, "conversation"),
            ("extra", extra, "request-context"),
        )
        candidates: list[_Candidate] = []
        redacted_fields = 0
        ordinal = 0
        for kind, values, source in groups:
            normalized = list(islice(_iter_values(values), 1000))
            total = max(1, len(normalized))
            for index, value in enumerate(normalized):
                recency = (index + 1) / total if kind == "conversation" else 0.5
                candidate, redacted = self._candidate(
                    kind=kind,
                    value=value,
                    source=source,
                    recency=recency,
                    ordinal=ordinal,
                )
                ordinal += 1
                redacted_fields += redacted
                if candidate is not None:
                    candidates.append(candidate)

        query_terms = _terms(goal)

        def relevance(candidate: _Candidate) -> float:
            content_terms = _terms(candidate.content)
            overlap = len(query_terms & content_terms) / max(1, len(query_terms))
            recent_bonus = candidate.recency * 0.12 if candidate.kind == "conversation" else 0.0
            return candidate.base_priority + min(0.35, overlap) + recent_bonus

        ranked = sorted(candidates, key=lambda item: (relevance(item), item.ordinal), reverse=True)
        selected: list[ContextItem] = []
        used = 0
        for candidate in ranked:
            remaining = budget - used
            if remaining <= 0:
                break
            content = candidate.content
            header = f"[{candidate.kind} | source={candidate.source}]\n"
            overhead = _estimate_tokens(header + "\n\n")
            tokens = _estimate_tokens(content) + overhead
            if tokens > remaining:
                marker = "\n...[trimmed to context budget]"
                available_chars = (remaining - overhead) * 4
                if available_chars <= len(marker):
                    continue
                content = content[:available_chars - len(marker)] + marker
                tokens = _estimate_tokens(content) + overhead
            selected.append(
                ContextItem(
                    kind=candidate.kind,
                    content=content,
                    source=candidate.source,
                    priority=round(relevance(candidate), 4),
                    token_estimate=tokens,
                    metadata={**candidate.metadata, "ordinal": candidate.ordinal},
                )
            )
            used += tokens

        selected.sort(key=lambda item: int(item.metadata.get("ordinal", 0)))
        return ContextBundle(
            items=selected,
            token_budget=budget,
            token_estimate=used,
            omitted_items=max(0, len(candidates) - len(selected)),
            redacted_fields=redacted_fields,
        )

    @staticmethod
    def render(bundle: ContextBundle) -> str:
        if not bundle.items:
            return "No relevant persisted context was selected."
        sections = []
        for item in bundle.items:
            sections.append(f"[{item.kind} | source={item.source}]\n{item.content}")
        return "\n\n".join(sections)


context_engine = FalconContextEngine()
