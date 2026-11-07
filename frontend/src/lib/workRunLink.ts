/** Resolve an explicit handoff before a bounded recent-Run snapshot. */
export function initialWorkRunId(href: string, jobs: readonly {id:string}[]): string | undefined {
  let requested: string[];
  try { requested = new URL(href).searchParams.getAll("work_run"); }
  catch { throw new Error("The Work Run link is invalid. Open Runs and choose the intended Run."); }
  if (!requested.length) return jobs[0]?.id;
  if (requested.length !== 1 || !/^[a-f0-9]{32}$/.test(requested[0])) {
    throw new Error("The Work Run link is invalid. Open Runs and choose the intended Run.");
  }
  return requested[0];
}
