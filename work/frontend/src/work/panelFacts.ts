import type { AgentEntry, AgentView, Source } from "./api";

type Tool = Extract<AgentEntry, { type: "tool" }>;

export type TaskState = { status: string; waiting: AgentView["waiting"] };

/** What the whole task looks like right now, from the task's real record (nothing simulated). */
export function taskFacts(transcript: AgentEntry[], state: TaskState) {
  const asks = transcript.filter((e): e is Extract<AgentEntry, { type: "user" }> => e.type === "user");
  const tools = transcript.filter((e): e is Tool => e.type === "tool");
  const running = [...tools].reverse().find(t => t.status === "running");
  const waitingEntry = state.waiting ? transcript.find(e => e.id === state.waiting!.entry) : undefined;
  const sources = new Map<string, Source>();
  for (const t of tools) for (const s of t.sources ?? []) if (s.url && !sources.has(s.url)) sources.set(s.url, s);
  const files = transcript.filter(e => e.type === "file" || e.type === "artifact");
  const problems = transcript.filter(e => e.type === "error" || (e.type === "tool" && e.status === "error"));
  const limit = [...transcript].reverse().find(e => e.type === "limit");
  const working = state.status === "running" || state.status === "pending";
  const headline = state.waiting ? "Waiting for you"
    : working ? (running ? running.label : "Thinking")
    : limit ? "Paused at your usage limit"
    : state.status === "failed" ? "Stopped" : state.status === "cancelled" ? "Stopped" : "Done";
  return { request: asks[0]?.text ?? "", followUps: asks.length - 1, tools, done: tools.filter(t => t.status === "done").length,
    running, waitingEntry, sources: [...sources.values()], files, problems, working, headline };
}

