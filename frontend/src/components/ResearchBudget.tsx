
const fields = [
  ["Tool invocations", "tool_calls", "max_tool_calls"],
  ["Model calls", "model_calls", "max_model_calls"],
  ["Model cost reservation (USD)", "model_cost_usd", "max_model_cost_usd"],
  ["Total cost reservation (USD)", "total_cost_usd", "max_total_cost_usd"],
  ["Retries", "retries", "max_retries"],
  ["Repair cycles", "repair_cycles", "max_repair_cycles"],
] as const;
const valid = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value) && value >= 0;

export default function ResearchBudget({run, label = "Research Run budget"}: {run: {work_job_id?: string | null; budget?: Record<string, number>; consumed?: Record<string, unknown>}; label?: string}) {
  if (!run.work_job_id) return null;
  return <section className="research-notes" aria-label={label}>
    <h3>Run budget and recorded usage</h3>
    {!run.budget || !Object.keys(run.budget).length ? <p>Run limits are unavailable. Refresh the Run.</p> : <dl>
      {fields.map(([label, usedKey, limitKey]) => {
        const limit = run.budget?.[limitKey];
        const used = run.consumed?.[usedKey];
        if (!valid(limit) || limit <= 0) return null;
        return <div key={limitKey}><dt>{label}</dt><dd>{valid(used) ? used : "Not recorded"} / {limit}
          {valid(used) && used >= limit * 0.8 && <span> — Approaching or at this limit</span>}
        </dd></div>;
      })}
      {valid(run.budget.max_runtime_seconds) && <div><dt>Runtime limit</dt><dd>{run.budget.max_runtime_seconds} seconds</dd></div>}
    </dl>}
    <p>Cost reservations are configured upper bounds, not measured invoices. Search-provider fees and other unmetered charges are not established by these values.</p>
  </section>;
}
