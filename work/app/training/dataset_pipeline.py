from __future__ import annotations

import hashlib
import json
import re
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

APPROVED_LICENSES = {
    "apache-2.0",
    "cdla-permissive-2.0",
    "mit",
    "proprietary-falcon",
}
SECRET_PATTERN = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"(?:api[_ -]?key|secret[_ -]?key|password)\s*[:=]\s*['\"]?[A-Za-z0-9_./+-]{16,})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DatasetSource:
    id: str
    loader: str
    license: str
    commercial_status: str
    purpose: str
    enabled: bool
    max_samples: int
    config: dict[str, Any]


def load_manifest(path: Path) -> list[DatasetSource]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    sources = []
    for raw in payload.get("sources", []):
        sources.append(
            DatasetSource(
                id=str(raw["id"]),
                loader=str(raw["loader"]),
                license=str(raw["license"]).lower(),
                commercial_status=str(raw.get("commercial_status", "review")),
                purpose=str(raw.get("purpose", "train")),
                enabled=bool(raw.get("enabled", False)),
                max_samples=max(0, int(raw.get("max_samples", 0))),
                config=dict(raw.get("config") or {}),
            )
        )
    return sources


def _messages(value: Any) -> list[dict[str, str]] | None:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    if not isinstance(value, list):
        return None
    output = []
    for message in value:
        if not isinstance(message, Mapping):
            return None
        role_value, content_value = message.get("role"), message.get("content")
        if not isinstance(role_value, str) or not isinstance(content_value, str):
            return None
        role = role_value.strip().lower()
        content = content_value.strip()
        if role not in {"system", "user", "assistant", "tool"} or not content:
            return None
        output.append({"role": role, "content": content})
    if not output or not any(item["role"] == "user" for item in output):
        return None
    return output


def _finqa_messages(row: Mapping[str, Any]) -> list[dict[str, str]] | None:
    qa = row.get("qa")
    if not isinstance(qa, Mapping):
        return None
    question = str(qa.get("question", "")).strip()
    answer = str(qa.get("answer", "")).strip()
    if not question or not answer:
        return None
    context_parts = []
    for field in ("pre_text", "post_text"):
        value = row.get(field)
        if isinstance(value, list):
            context_parts.extend(str(item) for item in value)
    table = row.get("table")
    if isinstance(table, list):
        context_parts.extend(" | ".join(map(str, line)) if isinstance(line, list) else str(line) for line in table)
    context = "\n".join(part for part in context_parts if part).strip()
    user = f"Financial context:\n{context}\n\nQuestion: {question}" if context else question
    program = qa.get("program")
    explanation = f"\nSource-provided program (not independently verified): {program}" if program else ""
    return [
        {"role": "user", "content": user},
        {"role": "assistant", "content": f"Answer: {answer}{explanation}"},
    ]


def normalize_row(source: DatasetSource, row: Mapping[str, Any], index: int) -> dict[str, Any] | None:
    if not isinstance(row, Mapping):
        return None
    messages = _messages(row.get("messages"))
    if "messages" in row and messages is None:
        return None
    if messages is None and source.config.get("format") == "finqa":
        messages = _finqa_messages(row)
    if messages is None:
        prompt = row.get("prompt", row.get("instruction", row.get("problem", row.get("question"))))
        answer = row.get("response", row.get("output", row.get("solution", row.get("answer"))))
        if isinstance(prompt, str) and isinstance(answer, str) and prompt.strip() and answer.strip():
            messages = [
                {"role": "user", "content": str(prompt).strip()},
                {"role": "assistant", "content": str(answer).strip()},
            ]
    if not messages or messages[-1]["role"] != "assistant":
        return None
    combined = "\n".join(item["content"] for item in messages)
    if len(combined) < 20 or len(combined) > 120_000 or SECRET_PATTERN.search(combined):
        return None
    stable_id = str(row.get("id") or row.get("problem_id") or f"{source.id}-{index}")
    return {
        "id": stable_id,
        "messages": messages,
        "metadata": {
            "source": source.id,
            "license": source.license,
            "purpose": source.purpose,
        },
    }


class DatasetPipeline:
    def __init__(self, manifest: Path) -> None:
        self.manifest = manifest.resolve()
        self.sources = load_manifest(self.manifest)

    @staticmethod
    def _approved(source: DatasetSource) -> bool:
        return source.commercial_status == "approved" and source.license in APPROVED_LICENSES

    def audit(self) -> dict[str, Any]:
        return {
            "manifest": str(self.manifest),
            "sources": [
                {
                    "id": source.id,
                    "enabled": source.enabled,
                    "purpose": source.purpose,
                    "license": source.license,
                    "commercial_status": source.commercial_status,
                    "eligible": source.enabled and self._approved(source),
                    "max_samples": source.max_samples,
                }
                for source in self.sources
            ],
        }

    def _rows(self, source: DatasetSource) -> Iterable[Mapping[str, Any]]:
        if source.loader == "local_jsonl":
            path = (self.manifest.parent / str(source.config["path"])).resolve()
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    yield json.loads(line)
            return
        if source.loader == "http_json":
            import requests

            response = requests.get(str(source.config["url"]), timeout=60)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, list):
                yield from payload
            elif isinstance(payload, Mapping):
                rows = payload.get("data", payload.get("rows", []))
                if isinstance(rows, list):
                    yield from rows
            return
        if source.loader == "huggingface":
            try:
                from datasets import load_dataset
            except ImportError as exc:
                raise RuntimeError("Install requirements-training.txt before downloading Hugging Face data.") from exc
            kwargs: dict[str, Any] = {
                "path": str(source.config["dataset"]),
                "split": str(source.config.get("split", "train")),
                "streaming": True,
            }
            if source.config.get("subset"):
                kwargs["name"] = str(source.config["subset"])
            dataset = load_dataset(**kwargs)
            yield from dataset
            return
        raise ValueError(f"Unsupported dataset loader: {source.loader}")

    def prepare(self, output: Path, *, source_ids: set[str] | None = None) -> dict[str, Any]:
        """Publish a complete dataset into a new version directory only."""
        output = output.resolve()
        if output.exists():
            raise FileExistsError("Dataset output already exists; choose a new version directory.")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".falcon-dataset-", dir=output.parent) as staging:
            staged_output = Path(staging) / "dataset"
            result = self._prepare(staged_output, source_ids=source_ids)
            # A source failure leaves neither partial published data nor changes
            # to an earlier dataset. Rename stays on the destination filesystem.
            staged_output.rename(output)
        for key, filename in (("train_path", "train.jsonl"), ("eval_path", "eval.jsonl"),
                              ("attribution_path", "attribution.jsonl")):
            result[key] = str(output / filename)
        return result

    def _prepare(self, output: Path, *, source_ids: set[str] | None = None) -> dict[str, Any]:
        output.mkdir(parents=True, exist_ok=True)
        train_path = output / "train.jsonl"
        eval_path = output / "eval.jsonl"
        attribution_path = output / "attribution.jsonl"
        seen: set[str] = set()
        totals = {"train": 0, "eval": 0, "rejected": 0, "duplicates": 0}
        ledger: list[dict[str, Any]] = []

        with train_path.open("w", encoding="utf-8") as train_file, eval_path.open(
            "w", encoding="utf-8"
        ) as eval_file:
            # Reserve explicit evaluation examples before training sources,
            # regardless of manifest order, to prevent answer variants leaking
            # the same context into both partitions.
            for source in sorted(self.sources, key=lambda item: item.purpose != "eval"):
                if source_ids and source.id not in source_ids:
                    continue
                if not source.enabled or not self._approved(source):
                    continue
                accepted = 0
                rejected = 0
                duplicates = 0
                for index, row in enumerate(self._rows(source)):
                    if accepted >= source.max_samples:
                        break
                    normalized = normalize_row(source, row, index)
                    if normalized is None:
                        rejected += 1
                        continue
                    fingerprint = hashlib.sha256(
                        json.dumps(normalized["messages"], sort_keys=True, ensure_ascii=False).encode("utf-8")
                    ).hexdigest()
                    prompt_fingerprint = hashlib.sha256(
                        json.dumps(normalized["messages"][:-1], sort_keys=True, ensure_ascii=False).encode("utf-8")
                    ).hexdigest()
                    if prompt_fingerprint in seen:
                        duplicates += 1
                        continue
                    seen.add(prompt_fingerprint)
                    normalized["metadata"]["fingerprint"] = fingerprint
                    normalized["metadata"]["prompt_fingerprint"] = prompt_fingerprint
                    is_eval = source.purpose == "eval" or int(prompt_fingerprint[:8], 16) % 100 < 5
                    target = eval_file if is_eval else train_file
                    target.write(json.dumps(normalized, ensure_ascii=False) + "\n")
                    totals["eval" if is_eval else "train"] += 1
                    accepted += 1
                totals["rejected"] += rejected
                totals["duplicates"] += duplicates
                ledger.append(
                    {
                        "source": source.id,
                        "license": source.license,
                        "commercial_status": source.commercial_status,
                        "accepted": accepted,
                        "rejected": rejected,
                        "duplicates": duplicates,
                    }
                )

        attribution_path.write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in ledger),
            encoding="utf-8",
        )
        return {
            **totals,
            "train_path": str(train_path),
            "eval_path": str(eval_path),
            "attribution_path": str(attribution_path),
            "sources": ledger,
        }


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)
