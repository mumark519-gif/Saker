import { useEffect, useState } from "react";
import { configureWorkMissionFinanceCondition, listFinanceAlerts } from "../lib/api";
import type { FinanceAlert, WorkMission } from "../lib/api";

export default function MissionFinanceConditionControls({ mission, onSaved }: { mission: WorkMission; onSaved: (mission: WorkMission) => void }) {
  const saved = mission.finance_condition;
  const [alerts, setAlerts] = useState<FinanceAlert[]>([]);
  const [alertId, setAlertId] = useState(saved?.alert_id || "");
  const [maxRuns, setMaxRuns] = useState(saved?.max_runs || 1);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true);
    void listFinanceAlerts().then(next => { if (active) { setAlerts(next); setError(null); } })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : "Could not load Finance alerts."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [reload]);
  useEffect(() => { setAlertId(saved?.alert_id || ""); setMaxRuns(saved?.max_runs || 1); }, [saved?.alert_id, saved?.max_runs]);
  async function save(id: string | null) {
    setBusy(true); setError(null);
    try { onSaved(await configureWorkMissionFinanceCondition(mission.id, id, id === null ? 1 : maxRuns)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save condition."); }
    finally { setBusy(false); }
  }
  return <section>
    <fieldset disabled={busy || mission.status === "cancelled"}>
      <legend>Finance threshold condition</legend>
      <p>Attach a personal Finance alert to this Hub Mission. Only future triggered observations queue work; missed observations coalesce to the latest. Pause stops new dispatch, and revoke does not cancel queued Runs.</p>
      {saved && <p>Saved alert: {saved.alert_id} · maximum {saved.max_runs} Runs · events after {saved.after_event_id}</p>}
      {loading ? <p role="status">Loading Finance alerts…</p> : !alerts.length && <p>Create a threshold alert in Finance to use this condition.</p>}
      <label>Finance alert <select disabled={loading} value={alertId} onChange={event => setAlertId(event.target.value)}>
        <option value="">Select an alert</option>
        {saved && !alerts.some(alert => alert.id === saved.alert_id) && <option value={saved.alert_id}>Saved alert · {saved.alert_id} (unavailable)</option>}
        {alerts.map(alert => <option key={alert.id} value={alert.id}>{alert.symbol} · {alert.condition} {alert.threshold} · {alert.status}</option>)}
      </select></label>
      <label>Maximum follow-up Runs <input type="number" min={1} max={100} step={1} value={maxRuns} onChange={event => setMaxRuns(Number(event.target.value))} /></label>
      <button className="soft-button" disabled={loading || !alerts.some(alert => alert.id === alertId) || !Number.isInteger(maxRuns) || maxRuns < 1 || maxRuns > 100} onClick={() => void save(alertId)}>Save Finance condition</button>
      {saved && <button className="danger-button" onClick={() => void save(null)}>Revoke Finance condition</button>}
      <button className="soft-button" disabled={loading} onClick={() => setReload(value => value + 1)}>Refresh alerts</button>
      <small>Saving starts from the latest event cursor. Run caps count existing follow-ups for this alert. Triggered alerts must be rearmed in Finance for another observation.</small>
    </fieldset>
    {error && <p role="alert">{error}</p>}
  </section>;
}
