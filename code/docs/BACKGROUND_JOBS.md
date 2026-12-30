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

## On the person's own computer

The same tools work when the project is a folder on the person's computer: Saker Connect
(`apps/web/public/saker-connect.mjs`) or a folder linked in the desktop app (`apps/desktop/src-tauri/src/jobs.rs`).
The API side is `app/services/local_jobs.py`; it reuses the same plain-words results as the cloud computer.

- The agent starts servers the way the person would (no `--host` needed). A serving job gets
  `url: http://localhost:<port>` and `where: "computer"`, and the step shows **Open localhost:5173**.
- `look_at_page` can't reach the person's computer, so the agent is told to check pages with `curl` instead.
- Each job runs in its own process group (a job tree on Windows, stopped with `taskkill /T`), so stopping it
  stops what it started. Output is kept in memory (last 512 KB), never written into the person's folder.
- `job_check` takes `wait=` (seconds): the computer answers as soon as new output arrives, so starting a server
  takes one or two round trips instead of polling.
- Stopping Saker Connect (Ctrl+C), unlinking a folder in the desktop app, or quitting the app stops every job
  Saker started there, so nothing keeps holding a port. Saker Connect prints what it stopped.
- Read-only folders (`--read-only`) can't start or stop jobs. Up to 8 run at once per computer.
- An older Saker Connect or desktop app answers "Unknown request"; the agent then says to get the latest
  Saker Connect (protocol version 2) or update the app.

Bridge operations: `job_start {command}` → `{job_id}`, `job_check {job_id, since, wait}` →
`{state: running|exited|missing, exit_code, size, output}`, `job_stop {job_id}` →
`{result: stopped|killed|already|missing}`, `job_list` → jobs.

Tests: `tests/test_local_background_jobs.py` (live API + real saker-connect.mjs + a real web server), and the
Rust tests in `jobs.rs` (a parent and child both stopped, crash exit codes, unlink stops everything).
