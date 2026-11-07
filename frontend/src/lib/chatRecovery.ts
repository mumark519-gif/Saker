import type { Message, RouteInfo, WorkflowRun } from "./api";

/** Keep observed output only; never invent an answer for a failed request. */
export function recoverPartialResponse(text: string, state: "stopped" | "interrupted", routing: RouteInfo | null, workflow: WorkflowRun | null): Message | null {
  if (!text && !workflow) return null;
  return { role: "assistant", message: text, routing, workflow_run: workflow, response_state: state };
}
