import json

import pytest

from app.intelligence.training_pipeline import (
    TrainingConfig,
    evaluate_baseline,
    export_model,
    load_jsonl,
    serve_baseline,
    split_records,
    train_baseline,
)


def test_split_keeps_duplicate_and_alternative_responses_out_of_holdout():
    rows = [
        {"prompt": " finance ", "response": "sources"},
        {"prompt": "finance", "response": "sources"},
        {"prompt": "finance", "response": "valuation"},
        {"prompt": "code", "response": "tests"},
        {"prompt": "research", "response": "citations"},
    ]
    config = TrainingConfig(validation_fraction=0.5)
    train, validation = split_records(rows, config)
    assert train and validation
    assert {row["prompt"] for row in train}.isdisjoint(row["prompt"] for row in validation)
    assert len(train) + len(validation) == 4
    assert split_records(reversed(rows), config) == (train, validation)
    assert train_baseline(rows, config) == train_baseline(reversed(rows), config)


def test_empty_training_dataset_is_rejected():
    with pytest.raises(ValueError, match="no usable records"):
        train_baseline([], TrainingConfig())


def test_exported_model_carries_exact_holdout_evaluation(tmp_path):
    rows = [{"prompt": f"question {i}", "response": f"answer {i}"} for i in range(6)]
    config = TrainingConfig(order=2)
    model = train_baseline(rows, config)
    train, validation = split_records(rows, config)
    assert model["records"] == len(train)
    assert model["validation_evaluation"] == {
        "status": "evaluated", "metrics": evaluate_baseline(model, validation),
    }
    assert model["split_provenance"]["training_sha256"] != model["split_provenance"]["validation_sha256"]
    destination = tmp_path / "model.json"
    export_model(model, destination)
    assert json.loads(destination.read_text(encoding="utf-8"))["validation_evaluation"] == model["validation_evaluation"]


def test_single_prompt_model_does_not_claim_validation():
    model = train_baseline([{"prompt": "one", "response": "answer"}], TrainingConfig())
    assert model["validation_records"] == 0
    assert model["validation_evaluation"] == {"status": "unavailable_no_holdout", "metrics": None}


def test_training_evaluation_export_and_serving_are_reproducible(tmp_path):
    dataset = tmp_path / "data.jsonl"
    dataset.write_text(json.dumps({"prompt": "finance", "response": "show sources"}) + "\n" + json.dumps({"prompt": "code", "response": "run tests"}) + "\n", encoding="utf-8")
    rows = load_jsonl(dataset)
    config = TrainingConfig(seed=4, validation_fraction=0.5, order=2)
    first, second = train_baseline(rows, config), train_baseline(rows, config)
    assert first == second
    metrics = evaluate_baseline(first, rows)
    assert metrics["schema_version"] and 0 <= metrics["next_character_accuracy"] <= 1
    destination = tmp_path / "model.json"
    manifest = export_model(first, destination)
    assert destination.is_file() and manifest["sha256"]
    assert serve_baseline(first, "finance")


@pytest.mark.parametrize("payload", ["{bad", json.dumps({"prompt": "", "response": "x"}), json.dumps({"prompt": "x", "response": "sk-" + "a" * 30})])
def test_training_dataset_validation_rejects_bad_or_secret_records(tmp_path, payload):
    path = tmp_path / "bad.jsonl"
    path.write_text(payload + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_jsonl(path)


def test_training_config_and_serving_bounds_are_enforced():
    with pytest.raises(ValueError):
        TrainingConfig(order=0)
    with pytest.raises(ValueError):
        serve_baseline({"counts": {}}, " ")


@pytest.mark.parametrize("field", ["prompt", "response"])
@pytest.mark.parametrize("credential", ["sk-" + "a" * 30, "ghp_" + "b" * 30, "password=" + "c" * 20])
def test_all_training_entry_points_reject_credentials_without_echoing_them(tmp_path, field, credential):
    row = {"prompt": "finance", "response": "show sources", field: credential}
    path = tmp_path / "unsafe.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    safe_model = train_baseline([{"prompt": "finance", "response": "show sources"}], TrainingConfig())
    for operation in (
        lambda: load_jsonl(path),
        lambda: train_baseline([row], TrainingConfig()),
        lambda: evaluate_baseline(safe_model, [row]),
    ):
        with pytest.raises(ValueError, match="possible credential") as error:
            operation()
        assert credential not in str(error.value)


def test_evaluation_accepts_generators_without_losing_example_count():
    rows = ({"prompt": "x", "response": "y"} for _ in range(2))
    model = train_baseline([{"prompt": "x", "response": "y"}, {"prompt": "z", "response": "q"}], TrainingConfig())
    assert evaluate_baseline(model, rows)["examples"] == 2


def test_evaluation_counts_unseen_sequences_as_misses():
    model = {"config": {"order": 1}, "counts": {"a": {"\n": 1}}}
    metrics = evaluate_baseline(model, [{"prompt": "a", "response": "xy"}])
    assert metrics["scored_positions"] == 3
    assert metrics["covered_positions"] == 1
    assert metrics["coverage"] == pytest.approx(1 / 3)
    assert metrics["next_character_accuracy"] == pytest.approx(1 / 3)
    assert metrics["evaluation_scope"] == "character_prediction_only_not_task_capability"


def test_evaluation_reports_zero_coverage_for_unseen_dataset():
    metrics = evaluate_baseline(
        {"config": {"order": 1}, "counts": {}},
        [{"prompt": "a", "response": "xy"}],
    )
    assert metrics["scored_positions"] == 3
    assert metrics["covered_positions"] == 0
    assert metrics["coverage"] == 0
    assert metrics["next_character_accuracy"] == 0


def test_training_cli_documented_output_and_evaluation(monkeypatch, tmp_path, capsys):
    from scripts.falcon_train import main

    data = tmp_path / "data.jsonl"
    data.write_text(json.dumps({"prompt": "finance", "response": "show sources"}) + "\n", encoding="utf-8")
    model = tmp_path / "model.json"
    monkeypatch.setattr("sys.argv", ["falcon_train", "train", "--data", str(data), "--output", str(model)])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "baseline-character-ngram"
    monkeypatch.setattr("sys.argv", ["falcon_train", "evaluate", "--data", str(data), "--model", str(model)])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["examples"] == 1


@pytest.mark.parametrize("command,extra", [("train", []), ("evaluate", []), ("evaluate", ["--output", "unused.json"])])
def test_training_cli_rejects_invalid_arguments_before_loading(monkeypatch, command, extra):
    from scripts import falcon_train

    monkeypatch.setattr("sys.argv", ["falcon_train", command, "--data", "missing.jsonl", *extra])
    monkeypatch.setattr(falcon_train, "load_jsonl", lambda _: pytest.fail("Must validate arguments first"))
    with pytest.raises(SystemExit) as error:
        falcon_train.main()
    assert error.value.code == 2


def test_training_cli_cannot_overwrite_input_dataset(monkeypatch, tmp_path):
    from scripts.falcon_train import main

    data = tmp_path / "data.jsonl"
    original = json.dumps({"prompt": "finance", "response": "show sources"}) + "\n"
    data.write_text(original, encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["falcon_train", "train", "--data", str(data), "--output", str(data)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert data.read_text(encoding="utf-8") == original
