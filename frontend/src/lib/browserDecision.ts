import type { WorkAction } from "./api";

export interface BrowserDecisionDetail { label: string; value: string }

export function canApproveBrowserAction(action: WorkAction, now = Date.now()): boolean {
  const expires = action.approval_expires_at ? Date.parse(action.approval_expires_at) : null;
  return action.status === "awaiting_approval" && !action.payload_error
    && (expires === null || (Number.isFinite(expires) && expires > now));
}

export function browserDecisionDetails(action: WorkAction): BrowserDecisionDetail[] {
  const payload = action.payload || {};
  const details: BrowserDecisionDetail[] = [
    { label: "Action", value: action.action_type.replace(/_/g, " ") },
    { label: "Destination", value: action.target_url },
  ];
  if (action.approval_expires_at) {
    const expires = new Date(action.approval_expires_at);
    details.push({ label: "Approval expires", value: Number.isFinite(expires.getTime()) ? expires.toLocaleString() : "Unavailable" });
  }
  if (action.payload_error) {
    details.push({ label: "Values unavailable", value: action.payload_error });
    return details;
  }
  if (action.action_type === "submit_form") {
    details.push({ label: "Method", value: String(payload.method || "get").toUpperCase() });
    const fields = payload.fields;
    if (fields && typeof fields === "object" && !Array.isArray(fields)) {
      for (const [name, value] of Object.entries(fields).sort(([a], [b]) => a.localeCompare(b))) {
        details.push({ label: `Field: ${name}`, value: String(value) });
      }
    }
    if (!fields || typeof fields !== "object" || Object.keys(fields).length === 0) {
      details.push({ label: "Fields", value: "No field values" });
    }
  }
  if (action.action_type === "click") {
    const target = payload.target_element;
    if (target && typeof target === "object" && !Array.isArray(target)) {
      const control = target as Record<string, unknown>;
      details.push({ label: "Control", value: `${String(control.name || "Unnamed")} (${String(control.tag || "element")}, ${String(control.ref || "no ref")})` });
    }
  }
  if (action.action_type === "press") details.push({ label: "Key", value: String(payload.key || "Unknown") });
  return details;
}
