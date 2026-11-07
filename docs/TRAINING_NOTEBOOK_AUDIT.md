# Training notebook audit — 2026-10-15

Source inspection only; no model download, training, provider call or credential change was performed.

At initial inspection, `training.ipynb` contained 30 code cells, 22 with execution counts and 23 with stored outputs. Its source loads the externally pretrained `distilgpt2` model, constructs five short customer-support examples, used `TensorDataset`, configures one training epoch and `save_strategy="no"`, then calls Transformers Trainer. Stored output includes the TypeError from passing tuple samples to the default collator. Execution counts and a printed training message are not acceptance evidence. The notebook does not demonstrate a reproducible Falcon checkpoint, independent held-out task evaluation, safety/tool-use/execution evaluation, export/serving/versioning/rollback or production integration. It is preserved as an experiment, not a proprietary Falcon model implementation.

Dataset construction cells were subsequently repaired to use named Hugging Face Dataset features and mask attention-padding labels with -100. Stored execution outputs were preserved as historical evidence, not regenerated or treated as current success. `tests/test_training_notebook_contract.py` exercises only these cells with synthetic tensors and the installed default collator; passing this contract is not a training/evaluation/checkpoint acceptance claim.

Verification report `.test-tmp/training-notebook-contract-20261015.xml` records both cases passed with no failures/errors/skips (170.436 seconds). The process handle expired before terminal output was recovered; no exit code is asserted. This is evidence of the dataset/collator repair only. No trained model or notebook-wide execution is certified.

`app/intelligence/training.ipynb` contains one empty, unexecuted code cell with no outputs. It is not an operational training pipeline.

The existing `scripts/falcon_train.py` and `app/intelligence/training_pipeline.py` provide the separately audited offline baseline path. Their character-prediction baseline and deterministic application logic must not be described as a capable trained foundation model. No notebook output was used to certify current weights or live inference.

Remaining work is the original model requirement: validated/licensed data and reproducible training; held-out finance, tool-use, execution and safety evaluations; durable checkpoint provenance; export and independently tested serving; versioning and rollback. Repair and validate the notebook data/trainer contract before reusing the experiment. Use operator-approved compute and model/data licenses; do not infer authority to start costly training from this audit.
