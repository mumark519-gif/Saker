# Kernel CLI

Headless Kernel Agent (Claude Code / Codex lane) against the same API + shared engine.

## Install

```powershell
pip install -r apps/api/requirements.txt
$env:PYTHONPATH="apps/cli;apps/api"
```

## Usage

```powershell
python -m kernel_cli login --api http://127.0.0.1:8000
python -m kernel_cli whoami
python -m kernel_cli projects
python -m kernel_cli agent "Add health check" -p <PROJECT_UUID> --model xai:grok-4.7
python -m kernel_cli ask "Explain the agent lease model"
```

Requires API + worker running for cloud tasks. Session state is stored in `~/.kernel/cli_state.json`.
