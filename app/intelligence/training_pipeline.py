"""Reproducible, offline Falcon model-data and evaluation pipeline.

This module deliberately does not download checkpoints or call a provider.  It
produces a deterministic baseline artifact (a versioned character n-gram model)
that exercises the same train/evaluate/export/serve contract a future neural
checkpoint must satisfy.  It is a baseline, not a foundation model.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Mapping

from app.training.dataset_pipeline import SECRET_PATTERN

SCHEMA_VERSION = "falcon-training-example-1"


@dataclass(frozen=True)
class TrainingConfig:
    seed: int = 17
    validation_fraction: float = 0.2
    order: int = 3

    def __post_init__(self):
        if self.order < 1 or self.order > 8:
            raise ValueError("order must be between 1 and 8")
        if not 0 < self.validation_fraction < 1:
            raise ValueError("validation_fraction must be between 0 and 1")


def _record(row: object, index: int) -> tuple[str, str]:
    if not isinstance(row, Mapping) or not isinstance(row.get("prompt"), str) or not isinstance(row.get("response"), str):
        raise ValueError(f"record {index} must contain string prompt and response fields")
    prompt, response = row["prompt"].strip(), row["response"].strip()
    if not prompt or not response or len(prompt) > 20_000 or len(response) > 50_000:
        raise ValueError(f"record {index} has an empty or oversized field")
    combined = prompt + "\n" + response
    if SECRET_PATTERN.search(combined) or any(
        token in combined.lower() for token in ("sk-", "ghp_", "xoxb-", "private key")
    ):
        raise ValueError(f"possible credential in record {index}; dataset rejected")
    return prompt, response


def load_jsonl(path: Path) -> list[dict[str, str]]:
    """Load UTF-8 JSONL and reject malformed, duplicate, or secret-bearing rows."""
    records, seen = [], set()
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON on line {index}") from exc
        prompt, response = _record(row, index)
        key = (prompt, response)
        if key in seen:
            continue
        seen.add(key)
        records.append({"prompt": prompt, "response": response})
    if not records:
        raise ValueError("dataset contains no usable records")
    return records


def split_records(records: Iterable[Mapping[str, str]], config: TrainingConfig) -> tuple[list[dict], list[dict]]:
    """Keep normalized prompt groups disjoint, independent of input ordering."""
    groups: dict[str, set[str]] = {}
    for i, row in enumerate(records, 1):
        prompt, response = _record(row, i)
        groups.setdefault(prompt, set()).add(response)
    if not groups:
        raise ValueError("dataset contains no usable records")
    prompts = sorted(groups)
    random.Random(config.seed).shuffle(prompts)
    cut = max(1, min(len(prompts) - 1, round(len(prompts) * (1 - config.validation_fraction)))) if len(prompts) > 1 else len(prompts)

    def expand(selected: list[str]) -> list[dict]:
        return [
            {"prompt": prompt, "response": response}
            for prompt in selected for response in sorted(groups[prompt])
        ]

    return expand(prompts[:cut]), expand(prompts[cut:])


def train_baseline(records: Iterable[Mapping[str, str]], config: TrainingConfig) -> dict:
    train, validation = split_records(records, config)
    counts: dict[str, dict[str, int]] = {}
    for row in train:
        text = row["prompt"] + "\n" + row["response"]
        for index in range(len(text) - config.order):
            prefix, following = text[index:index + config.order], text[index + config.order]
            counts.setdefault(prefix, {})[following] = counts.setdefault(prefix, {}).get(following, 0) + 1
    model = {"schema_version": SCHEMA_VERSION, "kind": "baseline-character-ngram", "config": asdict(config), "records": len(train), "validation_records": len(validation), "counts": counts}
    model["split_provenance"] = {
        "strategy": "normalized_prompt_groups_seeded_v1",
        "training_sha256": hashlib.sha256(json.dumps(train, sort_keys=True).encode()).hexdigest(),
        "validation_sha256": hashlib.sha256(json.dumps(validation, sort_keys=True).encode()).hexdigest(),
        "validation_fraction_unit": "prompt_groups",
    }
    model["validation_evaluation"] = {
        "status": "evaluated" if validation else "unavailable_no_holdout",
        "metrics": evaluate_baseline(model, validation) if validation else None,
    }
    model["training_sha256"] = hashlib.sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()
    return model


def evaluate_baseline(model: Mapping, records: Iterable[Mapping[str, str]]) -> dict:
    rows = list(records)
    counts = model.get("counts") or {}
    order = int((model.get("config") or {}).get("order", 3))
    total, covered, hits = 0, 0, 0
    for index, row in enumerate(rows, 1):
        prompt, response = _record(row, index)
        text = prompt + "\n" + response
        for pos in range(len(text) - order):
            total += 1
            options = counts.get(text[pos:pos + order], {})
            if options:
                covered += 1
                if text[pos + order] == max(options, key=options.get):
                    hits += 1
    return {
        "schema_version": SCHEMA_VERSION,
        "examples": len(rows),
        "next_character_accuracy": hits / total if total else 0.0,
        "scored_positions": total,
        "covered_positions": covered,
        "coverage": covered / total if total else 0.0,
        "evaluation_scope": "character_prediction_only_not_task_capability",
    }


def export_model(model: Mapping, destination: Path) -> dict:
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(model, sort_keys=True, separators=(",", ":")) + "\n"
    destination.write_text(payload, encoding="utf-8", newline="\n")
    return {"path": str(destination), "sha256": hashlib.sha256(payload.encode()).hexdigest(), "kind": model.get("kind"), "schema_version": model.get("schema_version")}


def serve_baseline(model: Mapping, prompt: str) -> str:
    """Return a deterministic bounded continuation for local contract tests."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 20_000:
        raise ValueError("prompt must be a non-empty string of at most 20,000 characters")
    counts, order = model.get("counts") or {}, int((model.get("config") or {}).get("order", 3))
    output = prompt.strip() + "\n"
    for _ in range(256):
        options = counts.get(output[-order:], {})
        if not options:
            break
        output += max(options, key=options.get)
    return output[len(prompt.strip()):].strip() or "No baseline continuation is available."
