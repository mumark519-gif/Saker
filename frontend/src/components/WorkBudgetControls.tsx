import { workBudgetError, workBudgetFields, type WorkBudgetDraft } from "../lib/workBudget";

export default function WorkBudgetControls({ draft, busy, scope, onChange }: {
  draft: WorkBudgetDraft; busy: boolean; scope: string; onChange: (draft: WorkBudgetDraft) => void;
}) {
  const error = workBudgetError(draft);
  return <details className="research-notes work-budget-controls">
    <summary>{scope} — optional per-Run limits</summary>
    <fieldset disabled={busy} aria-label={scope}>
      <legend>Budget overrides for each new Run</legend>
      <p>Blank fields use server policy defaults. The server rejects limits above its configured maximums; permissions and plan limits still apply. These are per-Run limits, not a total Mission spending cap.</p>
      {workBudgetFields.map(field => <label key={field.key}>{field.label}
        <input type="number" min={field.whole ? 1 : 0} step={field.whole ? 1 : "any"}
          aria-label={`${scope}: ${field.label}`} value={draft[field.key] ?? ""} placeholder="Server default"
          onChange={event => onChange({ ...draft, [field.key]: event.target.value })} />
      </label>)}
      {error && <p role="alert">{error}</p>}
      <p>Cost limits apply to recorded model cost reservations, not verified invoices or all unmetered external fees. They do not authorize external actions.</p>
    </fieldset>
  </details>;
}
