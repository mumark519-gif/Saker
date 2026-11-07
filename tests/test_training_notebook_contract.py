"""Execute only notebook dataset construction; never download or train a model."""
import json
from pathlib import Path

import pytest


@pytest.mark.parametrize("position", [0, 1])
def test_experiment_dataset_matches_trainer_collator_and_masks_padding(position, monkeypatch):
    for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        monkeypatch.setenv(key, "1")
    import torch
    from transformers import default_data_collator

    notebook = json.loads((Path(__file__).resolve().parents[1] / "training.ipynb").read_text(encoding="utf-8"))
    cells = ["".join(cell.get("source", [])) for cell in notebook["cells"]
             if "dataset = Dataset.from_dict" in "".join(cell.get("source", []))]
    assert len(cells) == 2
    ids = torch.tensor([[11, 12, 0], [21, 0, 0]])
    mask = torch.tensor([[1, 1, 0], [1, 0, 0]])
    namespace = {"tokens": {"input_ids": ids, "attention_mask": mask}, "labels": ids.clone()}
    exec(compile(cells[position], "training-dataset-cell", "exec"), namespace)
    dataset = namespace["dataset"]
    assert len(dataset) == 2
    assert set(dataset[0]) == {"input_ids", "attention_mask", "labels"}
    batch = default_data_collator([dataset[0], dataset[1]])
    assert torch.equal(batch["input_ids"], ids)
    assert batch["labels"].tolist() == [[11, 12, -100], [21, -100, -100]]
    assert namespace["labels"].tolist() == ids.tolist()
