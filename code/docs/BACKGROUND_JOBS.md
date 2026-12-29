# Background jobs (dev servers, watchers)

When Saker Code's agent starts something that keeps running (`run_terminal` with `background=true`) on the
project's cloud computer, it now learns what really happened instead of guessing:

- **Serving**: the server printed where it listens (`http://localhost:5173`, `Uvicorn running on …:8000`,
  `listening on port 3000` …). The agent gets the port and a public preview link, and the person sees
  **Open preview** next to the step. Start returns as soon as this shows up.
- **Failed**: it stopped right after starting. The exit code and the output (the actual error) come back,
  the step is marked failed, and the agent is told to fix that first.
- **Still starting**: nothing conclusive within 12 seconds. The agent checks again with `check_job`.
- **Only listening inside the computer** (Vite without `--host`): flagged, with how to fix it, and no
  preview link that wouldn't open.

Tools:

| Tool | What it does |
| --- | --- |
| `check_job` | State (serving / running / failed / finished / stopped), port, preview, newest output. Pass `since=` the last `next_since` to get only new output. Without `job_id` it lists the jobs. |
| `stop_job` | Stops the job and everything it started (its whole process group), forcefully after 3 s. |

How it works (`app/services/cloud_box.py`): each job runs under `setsid -w` in its own process group, next to
`.saker/jobs/<job>.log` sit `<job>.pid` and, once it ends, `<job>.exit`. One small probe command reads state,
log size and log from an offset. Exit codes 130/137/143 (stopped by a signal) count as stopped, not failed.
Jobs are remembered per cloud computer (last 20); when the computer shuts down when idle, they're gone and
`check_job` says so.

Not yet: background jobs on Saker Connect folders (the person's own computer) and the desktop app's linked
folders — those still run commands in the foreground only.

Tests: `code/tests/test_background_jobs.py` runs the real scripts in a local shell (a real HTTP server is
started, found on its port and stopped with its child process); `apps/web/src/lib/jobSteps.test.ts`.
