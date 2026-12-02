# Saker Code agent Runtime

**Updated:** 2026-11-15

## Loop

1. Task persisted in DB (`queued`).
2. Worker leases task (heartbeat / reclaim).
3. Engine loads project tree, rules, mode from `task.context.mode`.
4. Model called via provider gateway with filtered tool specs.
5. Tool calls parsed from fenced JSON; executed via typed registry.
6. Events streamed to `agent_events` for UI polling.
7. Result + checkpoints written; lease released.

## Modes (enforced)

| Mode | Allowed tools |
|------|----------------|
| ask / review / plan | `list_files`, `glob`, `read_file`, `search_code` |
| agent / debug | all tools including write/edit/delete/`run_terminal` |

Blocked tools emit `tool_result` with `ok: false`, `reason: "blocked by mode"` — never silent.

## Surfaces

- Saker Code agent (`surface=agent`)
- Saker Code IDE sidebar (`surface=ide`)

Shared engine: `apps/api/app/agent/engine.py`.

## Honest gaps

- Live MCP tool invocation requires transport runner (config + probe exist; probe stays disconnected until runner).
- Skills listed / authored; not auto-selected into every request (load-on-relevance pending).
- Plan mode stores plan text in result; no separate markdown plan artifact UI yet.
