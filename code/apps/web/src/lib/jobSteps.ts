/**
 * Plain words for background jobs in the agent's step list: a dev server started with run_terminal
 * (background=true), then checked on with check_job or stopped with stop_job. The server reports what
 * really happened (serving on a port, stopped right away, still starting), so the line says that.
 */

export type JobInfo = {
  job_id?: string;
  command?: string;
  status?: "serving" | "running" | "failed" | "finished" | "stopped" | "unknown" | string;
  running?: boolean | null;
  exit_code?: number | null;
  port?: number;
  url?: string;
  /** "computer": it runs on the person's own computer (Saker Connect or the desktop app). */
  where?: string;
};

type Result = { ok?: boolean; job?: JobInfo; stopped?: boolean; jobs?: JobInfo[] } & JobInfo;

const short = (t: string, n = 48) => (t.length > n ? `${t.slice(0, n - 1)}…` : t);

/** The job a step is about, if any: run_terminal's `job`, or check_job's own fields. */
export function jobOf(tool: string, result: unknown): JobInfo | null {
  const r = (result || {}) as Result;
  if (tool === "run_terminal") return r.job && r.job.job_id ? r.job : null;
  if (tool === "check_job" && r.job_id) return r;
  return null;
}

/**
 * A link worth offering: only for something still serving, either a public preview on the cloud computer or
 * localhost on the person's own computer (where they can open it themselves).
 */
export function previewOf(tool: string, result: unknown): { url: string; port?: number; onComputer: boolean } | null {
  const job = jobOf(tool, result);
  if (!job?.url || job.running === false) return null;
  const onComputer = job.where === "computer";
  if (onComputer ? !/^http:\/\/localhost:\d{2,5}\/?$/.test(job.url) : !/^https:\/\//.test(job.url)) return null;
  return { url: job.url, port: job.port, onComputer };
}

export function backgroundLabel(command: string, result: unknown, live: boolean): string {
  const cmd = short(command);
  if (live || result == null) return `Starting ${cmd} in the background`;
  const job = jobOf("run_terminal", result);
  switch (job?.status) {
    case "serving": return `Started ${cmd} · serving on port ${job.port}${job.where === "computer" ? " on your computer" : ""}`;
    case "failed": return `${cmd} stopped right after starting${job.exit_code != null ? ` (exit code ${job.exit_code})` : ""}`;
    case "finished": return `Ran ${cmd} in the background · finished`;
    case "running": return job.port ? `Started ${cmd} · port ${job.port}, not reachable yet` : `Started ${cmd} · still starting`;
    default: return `Started ${cmd} in the background`;
  }
}

export function checkJobLabel(args: Record<string, unknown>, result: unknown, live: boolean): string {
  const r = (result || {}) as Result;
  if (!args.job_id) return live ? "Checking background jobs" : `Checked background jobs${Array.isArray(r.jobs) ? ` · ${r.jobs.filter((j) => j.running).length} running` : ""}`;
  const what = r.command ? short(r.command) : "a background job";
  if (live || result == null) return `Checking on ${what}`;
  switch (r.status) {
    case "serving": return `Checked on ${what} · serving on port ${r.port}`;
    case "running": return `Checked on ${what} · still running`;
    case "failed": return `Checked on ${what} · it stopped${r.exit_code != null ? ` (exit code ${r.exit_code})` : ""}`;
    case "finished": return `Checked on ${what} · finished`;
    case "stopped": return `Checked on ${what} · stopped`;
    default: return `Checked on ${what}`;
  }
}

export function stopJobLabel(result: unknown, live: boolean): string {
  if (live || result == null) return "Stopping a background job";
  const r = (result || {}) as Result;
  return r.stopped === false ? "The background job had already ended" : "Stopped a background job";
}
