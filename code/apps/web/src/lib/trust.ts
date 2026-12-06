import { api, type Project } from "./api";

// Folders and repos the person has said they trust Saker to work in. Kept with their account,
// so the question is asked once per project, on any device.
let cache: Set<string> | null = null;

export async function trustedProjects(): Promise<Set<string>> {
  if (cache) return cache;
  try {
    const prefs = await api.getPreferences();
    const list = prefs.data.trusted_projects;
    cache = new Set(Array.isArray(list) ? list.map(String) : []);
  } catch {
    cache = new Set();
  }
  return cache;
}

export async function trustProject(id: string): Promise<void> {
  const set = await trustedProjects();
  set.add(id);
  try { await api.putPreferences({ trusted_projects: [...set].slice(-500) }); } catch { /* still trusted for this visit */ }
}

/** Only real code needs the question: a folder on the computer, or a repo cloned from GitHub. */
export function needsTrust(p: Project | undefined): boolean {
  return Boolean(p && (p.local_path || p.github_repo));
}

const GH_URL = /(?:https?:\/\/)?(?:www\.)?github\.com\/([A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+?)(?:\.git)?(?=[/\s?#)]|$)/i;

export type Target =
  | { kind: "clone"; repo: string }
  | { kind: "project"; project: Project }
  | null;

/** What the message asks Saker to work on, if it names a GitHub repo or one of the person's folders. */
export function targetFromMessage(text: string, projects: Project[], current: Project | undefined): Target {
  const gh = text.match(GH_URL);
  if (gh) {
    const repo = gh[1].replace(/\.git$/, "");
    const have = projects.find((p) => (p.github_repo || "").toLowerCase() === repo.toLowerCase());
    if (have) return have.id === current?.id ? null : { kind: "project", project: have };
    return { kind: "clone", repo };
  }
  const lower = text.toLowerCase();
  const named = projects
    .filter((p) => p.id !== current?.id && p.name.length >= 3)
    .filter((p) => new RegExp(`(^|[\\s"'\`(])${p.name.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([\\s"'\`).,:;!?]|$)`).test(lower))
    .filter(() => /\b(folder|repo|project|directory|in|on|open|use|work)\b/.test(lower));
  return named.length === 1 ? { kind: "project", project: named[0] } : null;
}
