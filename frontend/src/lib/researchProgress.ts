import type { ResearchRun } from "./api";

export async function loadResearchSelection(current: unknown, list: () => Promise<ResearchRun[]>,
  get: (id: string) => Promise<ResearchRun>): Promise<{runs: ResearchRun[]; selected: unknown}> {
  const id = current && typeof current === "object" && "id" in current && typeof current.id === "string" ? current.id : null;
  const [runs, selected] = await Promise.all([list(), id ? get(id) : Promise.resolve(current)]);
  return {runs, selected};
}

export function editedResearchQueries(draft: string): string[] | undefined {
  if (!draft.trim()) return undefined;
  const queries = draft.split("\n").map(value => value.trim()).filter(Boolean);
  if (queries.length > 6 || queries.some(value => value.length > 2000)) {
    throw new Error("Use one to six search queries, each up to 2000 characters.");
  }
  if (new Set(queries).size !== queries.length) throw new Error("Search queries must be distinct.");
  return queries;
}

export function needsResearchRefresh(runs: ResearchRun[], selected?: unknown): boolean {
  const active = (run: ResearchRun) => Boolean(run.work_job_id) && ["queued", "running"].includes(run.status || "");
  return runs.some(active) || Boolean(selected && typeof selected === "object" && active(selected as ResearchRun));
}

export function refreshedResearchSelection(current: unknown, runs: ResearchRun[]): unknown {
  if (!current || typeof current !== "object" || !("id" in current)) return current;
  return runs.find(run => run.id === (current as ResearchRun).id) ?? current;
}
