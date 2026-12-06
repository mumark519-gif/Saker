// The model picked in the message bar, remembered on this device. "auto" lets Saker choose per task.
const KEY = "saker_code_model";

export function savedModel(): string {
  try { return localStorage.getItem(KEY) || "auto"; } catch { return "auto"; }
}

export function saveModel(id: string): void {
  try { localStorage.setItem(KEY, id); } catch { /* storage unavailable */ }
}

/** Keep the saved choice if it can still be used; otherwise fall back to Auto. */
export function usableModel(id: string, models: { id: string; configured: boolean }[]): string {
  if (id === "auto") return id;
  return models.some((m) => m.id === id && m.configured) ? id : "auto";
}
