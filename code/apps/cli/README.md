# Saker Code CLI

Run Saker Code agents from your terminal, using the same account, projects and agent engine as the web app.

```bash
pip install typer httpx rich
python -m saker_cli login --api https://code.saker.llc
python -m saker_cli whoami
python -m saker_cli projects
python -m saker_cli agent "Add a health check endpoint" -p <PROJECT_ID>
python -m saker_cli ask "Explain how sessions expire"
```

Set `SAKER_CODE_API_URL` to change the default API. Your session is stored in `~/.saker/cli_state.json`.
