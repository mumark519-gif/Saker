"""Reject malformed training content instead of converting it into supervision."""

import json

import pytest

from app.training.dataset_pipeline import DatasetPipeline, DatasetSource, iter_jsonl, normalize_row


def source(**config):
    return DatasetSource("local", "local_jsonl", "mit", "approved", "train", True, 10, config)


@pytest.mark.parametrize("content", [None, 42, {}, [], "   "])
def test_invalid_message_content_cannot_fall_back_to_other_fields(content):
    row = {"messages": [{"role": "user", "content": "Calculate revenue growth"},
                        {"role": "assistant", "content": content}],
           "prompt": "A valid fallback prompt", "response": "A valid fallback answer"}
    assert normalize_row(source(), row, 0) is None


@pytest.mark.parametrize("row", [None, [], 42, {"prompt": {}, "response": "Revenue grew ten percent"},
                                {"prompt": "Calculate revenue growth", "response": []},
                                {"prompt": "   ", "response": "Revenue grew ten percent"}])
def test_nontext_and_empty_pairs_are_rejected(row):
    assert normalize_row(source(), row, 0) is None


def test_valid_text_keeps_source_attribution_without_inventing_verification():
    row = {"qa": {"question": "What is revenue growth?", "answer": "10%", "program": "subtract(110,100)"}}
    result = normalize_row(source(format="finqa"), row, 0)
    assert result is not None
    assert result["metadata"] == {"source": "local", "license": "mit", "purpose": "train"}
    assert "not independently verified" in result["messages"][-1]["content"]
    assert "Verified program:" not in result["messages"][-1]["content"]


@pytest.mark.parametrize("eval_first", [True, False])
def test_explicit_evaluation_reserves_prompt_against_different_training_answers(tmp_path, eval_first):
    prompt = "Explain how to verify a financial valuation calculation."
    sources = []
    for purpose, answer in [("train", "Training answer variant"), ("eval", "Held-out answer variant")]:
        path = tmp_path / f"{purpose}.jsonl"
        path.write_text(json.dumps({"prompt": prompt, "response": answer}) + "\n", encoding="utf-8")
        sources.append({"id": purpose, "loader": "local_jsonl", "license": "mit", "commercial_status": "approved",
                        "purpose": purpose, "enabled": True, "max_samples": 10, "config": {"path": path.name}})
    if eval_first:
        sources.reverse()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"sources": sources}), encoding="utf-8")
    pipeline = DatasetPipeline(manifest)
    first = pipeline.prepare(tmp_path / "first")
    second = pipeline.prepare(tmp_path / "second")
    assert first["train"] == 0 and first["eval"] == 1 and first["duplicates"] == 1
    assert list(iter_jsonl(tmp_path / "first" / "train.jsonl")) == []
    held_out = list(iter_jsonl(tmp_path / "first" / "eval.jsonl"))
    assert held_out[0]["messages"][-1]["content"] == "Held-out answer variant"
    assert held_out[0]["metadata"]["prompt_fingerprint"]
    for name in ("train.jsonl", "eval.jsonl", "attribution.jsonl"):
        assert (tmp_path / "first" / name).read_bytes() == (tmp_path / "second" / name).read_bytes()
    assert second["duplicates"] == 1


def test_preparation_failure_never_publishes_partial_dataset(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"sources": []}', encoding="utf-8")
    pipeline = DatasetPipeline(manifest)
    pipeline.sources = [source()]

    def failing_rows(_source):
        yield {"prompt": "Explain financial verification", "response": "Use cited inputs and audited formulas"}
        raise RuntimeError("Source unavailable")

    monkeypatch.setattr(pipeline, "_rows", failing_rows)
    destination = tmp_path / "release"
    with pytest.raises(RuntimeError, match="Source unavailable"):
        pipeline.prepare(destination)
    assert not destination.exists()
    assert list(tmp_path.glob(".falcon-dataset-*")) == []


def test_existing_dataset_is_preserved_without_opening_sources(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"sources": []}', encoding="utf-8")
    pipeline = DatasetPipeline(manifest)
    destination = tmp_path / "release"
    destination.mkdir()
    original = destination / "train.jsonl"
    original.write_bytes(b"previous verified dataset\n")
    monkeypatch.setattr(pipeline, "_prepare", lambda *args, **kwargs: pytest.fail("Must reject before preparation"))
    with pytest.raises(FileExistsError, match="new version directory"):
        pipeline.prepare(destination)
    assert original.read_bytes() == b"previous verified dataset\n"
    assert list(destination.iterdir()) == [original]
