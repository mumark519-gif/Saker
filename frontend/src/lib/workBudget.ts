export const workBudgetFields = [
  {key: "max_runtime_seconds", label: "Runtime (seconds)", whole: false},
  {key: "max_model_calls", label: "Model calls", whole: true},
  {key: "max_tool_calls", label: "Tool invocations", whole: true},
  {key: "max_model_cost_usd", label: "Model cost reservation (USD)", whole: false},
  {key: "max_total_cost_usd", label: "Total cost reservation (USD)", whole: false},
  {key: "max_retries", label: "Retries", whole: true},
  {key: "max_repair_cycles", label: "Repair cycles", whole: true},
] as const;
export type WorkBudgetField = typeof workBudgetFields[number]["key"];
export type WorkBudgetDraft = Partial<Record<WorkBudgetField, string>>;
export type WorkBudgetOverrides = Partial<Record<WorkBudgetField, number>>;

export function parseWorkBudget(draft: WorkBudgetDraft): WorkBudgetOverrides | undefined {
  const result: WorkBudgetOverrides = {};
  for (const field of workBudgetFields) {
    const text = (draft[field.key] ?? "").trim();
    if (!text) continue;
    const value = Number(text);
    if (!/^\d+(?:\.\d+)?$/.test(text) || !Number.isFinite(value) || value <= 0 || (field.whole && !Number.isSafeInteger(value))) {
      throw new Error(`${field.label} must be a positive ${field.whole ? "whole number" : "finite number"}. Leave it blank to use server defaults.`);
    }
    result[field.key] = value;
  }
  return Object.keys(result).length ? result : undefined;
}

export function workBudgetError(draft: WorkBudgetDraft): string | null {
  try { parseWorkBudget(draft); return null; }
  catch (cause) { return cause instanceof Error ? cause.message : "Review the budget limits."; }
}
