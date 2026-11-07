"""Offline Falcon baseline train/evaluate/export command.

Usage: python -m scripts.falcon_train train --data data.jsonl --output model.json
No network access, credentials, or external checkpoint downloads are used.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.intelligence.training_pipeline import (
    TrainingConfig,
    evaluate_baseline,
    export_model,
    load_jsonl,
    train_baseline,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("train", "evaluate"))
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--order", type=int, default=3)
    args = parser.parse_args()
    destination = args.output or args.model
    if args.command == "train":
        if destination is None:
            parser.error("train requires --output or --model")
        if destination.resolve() == args.data.resolve():
            parser.error("model output must not overwrite the input dataset")
    elif args.model is None:
        parser.error("evaluate requires --model")
    elif args.output is not None:
        parser.error("--output is only supported by train")
    rows = load_jsonl(args.data)
    if args.command == "train":
        model = train_baseline(rows, TrainingConfig(seed=args.seed, order=args.order))
        manifest = export_model(model, destination)
        print(json.dumps(manifest, sort_keys=True))
    else:
        model = json.loads(args.model.read_text(encoding="utf-8"))
        print(json.dumps(evaluate_baseline(model, rows), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
