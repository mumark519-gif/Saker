import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  ApiError,
  addFinanceWatchlistItem,
  createFinanceAlert,
  createFinanceWatchlist,
  deleteFinanceAlert,
  deleteFinanceWatchlist,
  evaluateFinanceAlert,
  getFinanceAlert,
  getFinanceWatchlist,
  listFinanceAlerts,
  listFinanceWatchlists,
  removeFinanceWatchlistItem,
  updateFinanceAlert,
  type FinanceAlert,
  type FinanceAlertEvent,
  type FinanceAssetType,
  type FinanceWatchlist,
  type Project,
} from "../lib/api";
import { Icon } from "./ProductView";

const ASSET_TYPES: Array<{ value: FinanceAssetType; label: string }> = [
  { value: "stock", label: "Stock" },
  { value: "etf", label: "ETF" },
  { value: "crypto", label: "Crypto" },
  { value: "fx", label: "FX" },
  { value: "commodity", label: "Commodity" },
];

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return fallback;
}

function dateTime(value?: string | null): string {
  if (!value) return "Not checked";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(parsed);
  }
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(parsed);
}

function number(value?: number | null): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 }).format(value);
}

function httpUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

function AlertEvidence({ event }: { event: FinanceAlertEvent }) {
  const source = event.source || {};
  const citations = Array.isArray(source.citations) ? source.citations : [];
  return (
    <li className="finance-alert-event">
      <div><strong>{event.type === "triggered" ? "Threshold reached" : event.type === "error" ? "Check failed" : "Price checked"}</strong><time dateTime={event.created_at}>{dateTime(event.created_at)}</time></div>
      <p>{event.message}</p>
      {event.observed_value != null && <p>Observed {number(event.observed_value)}{typeof source.currency === "string" ? ` ${source.currency}` : ""} · Threshold {number(event.threshold)}</p>}
      {typeof source.as_of === "string" && <p>Market data as of {dateTime(source.as_of)}{typeof source.price_type === "string" ? ` · ${source.price_type.replace(/_/g, " ")}` : ""}</p>}
      {citations.length > 0 && <ul aria-label="Observation sources">{citations.map((citation: unknown, index: number) => {
        if (!citation || typeof citation !== "object") return null;
        const item = citation as Record<string, unknown>;
        const url = httpUrl(item.url);
        const label = String(item.title || item.dataset || item.provider || `Source ${index + 1}`);
        return <li key={String(item.citation_id || index)}>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{label}</a> : <span>{label}</span>}</li>;
      })}</ul>}
    </li>
  );
}

function AlertEditor({ alert, busy, onSave, onClose }: {
  alert: FinanceAlert;
  busy: boolean;
  onSave: (changes: { condition: "above" | "below"; threshold: number; label: string; check_interval_minutes: number }) => Promise<void>;
  onClose: () => void;
}) {
  const [condition, setCondition] = useState(alert.condition);
  const [threshold, setThreshold] = useState(String(alert.threshold));
  const [interval, setInterval] = useState(String(alert.check_interval_minutes));
  const [label, setLabel] = useState(alert.label);
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    const value = Number(threshold), minutes = Number(interval);
    if (!threshold.trim() || !Number.isFinite(value) || !Number.isInteger(minutes) || minutes < 1 || minutes > 10080) {
      setError("Enter a finite threshold and an interval from 1 to 10,080 minutes.");
      return;
    }
    setError("");
    await onSave({ condition, threshold: value, label: label.trim(), check_interval_minutes: minutes });
  };
  return <section id="finance-alert-editor" className="product-panel finance-alert-editor" aria-label={`Edit ${alert.symbol} alert`}>
    <div className="panel-heading"><div><h2>Edit {alert.symbol} rule</h2><p>Saving does not re-arm a paused or triggered alert. Previous observations stay in history.</p></div><button className="ghost-button" onClick={onClose} disabled={busy}>Cancel</button></div>
    {error && <p role="alert">{error}</p>}
    <form className="finance-alert-form" onSubmit={(event) => void submit(event)}>
      <label><span>Condition</span><select value={condition} onChange={(event) => setCondition(event.target.value as "above" | "below")} disabled={busy}><option value="above">At or above</option><option value="below">At or below</option></select></label>
      <label><span>Threshold</span><input type="number" step="any" value={threshold} onChange={(event) => setThreshold(event.target.value)} disabled={busy} required /></label>
      <label><span>Interval (minutes)</span><input type="number" min="1" max="10080" step="1" value={interval} onChange={(event) => setInterval(event.target.value)} disabled={busy} required /></label>
      <label><span>Label</span><input value={label} onChange={(event) => setLabel(event.target.value)} maxLength={240} disabled={busy} /></label>
      <button type="submit" className="primary-button" disabled={busy}>{busy ? "Saving…" : "Save rule"}</button>
    </form>
  </section>;
}

export default function FinanceMonitoring({ projects }: { projects: Project[] }) {
  const [watchlists, setWatchlists] = useState<FinanceWatchlist[]>([]);
  const [selected, setSelected] = useState<FinanceWatchlist | null>(null);
  const [alerts, setAlerts] = useState<FinanceAlert[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<FinanceAlert | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [editing, setEditing] = useState<FinanceAlert | null>(null);
  const selectedId = useRef<string | null>(null);
  const loadVersion = useRef(0);
  const historyVersion = useRef(0);
  const busyRef = useRef<string | null>(null);
  busyRef.current = busy;

  const [listName, setListName] = useState("");
  const [listDescription, setListDescription] = useState("");
  const [listProject, setListProject] = useState("");

  const [itemSymbol, setItemSymbol] = useState("");
  const [itemAssetType, setItemAssetType] = useState<FinanceAssetType>("stock");
  const [itemNotes, setItemNotes] = useState("");

  const [alertSymbol, setAlertSymbol] = useState("");
  const [alertAssetType, setAlertAssetType] = useState<FinanceAssetType>("stock");
  const [alertCondition, setAlertCondition] = useState<"above" | "below">("above");
  const [alertThreshold, setAlertThreshold] = useState("");
  const [alertQuoteCurrency, setAlertQuoteCurrency] = useState("USD");
  const [alertInterval, setAlertInterval] = useState("15");

  const load = useCallback(async (preferredId?: string | null) => {
    const version = ++loadVersion.current;
    const [nextWatchlists, nextAlerts] = await Promise.all([
      listFinanceWatchlists(),
      listFinanceAlerts(),
    ]);
    const requestedId = preferredId === undefined ? selectedId.current : preferredId;
    const targetId = nextWatchlists.find((item) => item.id === requestedId)?.id || nextWatchlists[0]?.id;
    const detail = targetId ? await getFinanceWatchlist(targetId) : null;
    if (version !== loadVersion.current) return;
    selectedId.current = detail?.id || null;
    setWatchlists(nextWatchlists);
    setAlerts(nextAlerts);
    setSelected(detail);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const start = async () => {
      setLoading(true);
      try {
        await load();
      } catch (loadError) {
        if (!cancelled) setError(errorMessage(loadError, "Could not load watchlists and alerts."));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void start();
    return () => { cancelled = true; ++loadVersion.current; ++historyVersion.current; };
  }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible" || busyRef.current) return;
      void load().catch((loadError) => setError(errorMessage(loadError, "Could not refresh alert status.")));
    }, 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  const refresh = async () => {
    if (busy) return;
    setBusy("refresh");
    setError(null);
    try { await load(); }
    catch (loadError) { setError(errorMessage(loadError, "Could not refresh monitoring.")); }
    finally { setBusy(null); }
  };

  const showHistory = async (alert: FinanceAlert) => {
    const version = ++historyVersion.current;
    setHistory(alert);
    setHistoryLoading(true);
    setError(null);
    try {
      const detail = await getFinanceAlert(alert.id);
      if (version === historyVersion.current) setHistory(detail);
    } catch (historyError) {
      if (version === historyVersion.current) setError(errorMessage(historyError, "Could not load alert history."));
    } finally {
      if (version === historyVersion.current) setHistoryLoading(false);
    }
  };

  const activeCount = useMemo(
    () => alerts.filter((alert) => alert.enabled && alert.status === "active").length,
    [alerts],
  );
  const triggeredCount = useMemo(
    () => alerts.filter((alert) => alert.status === "triggered").length,
    [alerts],
  );

  const createList = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (!listName.trim()) return;
    setBusy("create-list");
    setError(null);
    try {
      const created = await createFinanceWatchlist({
        name: listName.trim(),
        description: listDescription.trim(),
        ...(listProject ? { project_id: listProject } : {}),
      });
      setListName("");
      setListDescription("");
      await load(created.id);
    } catch (createError) {
      setError(errorMessage(createError, "Could not create the watchlist."));
    } finally {
      setBusy(null);
    }
  };

  const chooseList = async (watchlist: FinanceWatchlist) => {
    if (busy) return;
    setBusy(`list-${watchlist.id}`);
    setError(null);
    try {
      await load(watchlist.id);
    } catch (selectError) {
      setError(errorMessage(selectError, "Could not load this watchlist."));
    } finally {
      setBusy(null);
    }
  };

  const removeList = async () => {
    if (busy) return;
    if (!selected || !window.confirm(`Delete “${selected.name}”? Its alerts will be kept but detached.`)) return;
    setBusy(`delete-list-${selected.id}`);
    setError(null);
    try {
      await deleteFinanceWatchlist(selected.id);
      setSelected(null);
      await load(null);
    } catch (deleteError) {
      setError(errorMessage(deleteError, "Could not delete the watchlist."));
    } finally {
      setBusy(null);
    }
  };

  const addInstrument = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (!selected || !itemSymbol.trim()) return;
    setBusy("add-item");
    setError(null);
    try {
      await addFinanceWatchlistItem(selected.id, {
        symbol: itemSymbol.trim().toUpperCase(),
        asset_type: itemAssetType,
        notes: itemNotes.trim(),
      });
      setItemSymbol("");
      setItemNotes("");
      await load(selected.id);
    } catch (addError) {
      setError(errorMessage(addError, "Could not add this instrument."));
    } finally {
      setBusy(null);
    }
  };

  const removeInstrument = async (itemId: string) => {
    if (busy) return;
    if (!selected) return;
    setBusy(`remove-item-${itemId}`);
    setError(null);
    try {
      await removeFinanceWatchlistItem(selected.id, itemId);
      await load(selected.id);
    } catch (removeError) {
      setError(errorMessage(removeError, "Could not remove this instrument."));
    } finally {
      setBusy(null);
    }
  };

  const createAlert = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    const threshold = Number(alertThreshold);
    const interval = Number(alertInterval);
    if (!alertSymbol.trim() || !alertThreshold.trim() || !Number.isFinite(threshold) || !Number.isInteger(interval)) {
      setError("Enter a symbol, finite threshold and whole-number interval.");
      return;
    }
    setBusy("create-alert");
    setError(null);
    try {
      await createFinanceAlert({
        symbol: alertSymbol.trim().toUpperCase(),
        asset_type: alertAssetType,
        condition: alertCondition,
        threshold,
        check_interval_minutes: interval,
        ...(selected ? { watchlist_id: selected.id } : {}),
        ...(["fx", "crypto"].includes(alertAssetType) && !alertSymbol.includes("/")
          ? { quote_currency: alertQuoteCurrency.trim().toUpperCase() }
          : {}),
      });
      setAlertThreshold("");
      await load(selected?.id);
    } catch (createError) {
      setError(errorMessage(createError, "Could not create the alert."));
    } finally {
      setBusy(null);
    }
  };

  const evaluate = async (alert: FinanceAlert) => {
    if (busy) return;
    setBusy(`evaluate-${alert.id}`);
    setError(null);
    try {
      await evaluateFinanceAlert(alert.id);
      await load(selected?.id);
      await showHistory(alert);
    } catch (evaluateError) {
      // Failed observations are durable too; refresh their status and evidence.
      await load(selected?.id).catch(() => undefined);
      await showHistory(alert);
      setError(errorMessage(evaluateError, "Could not evaluate the alert."));
    } finally {
      setBusy(null);
    }
  };

  const setAlertEnabled = async (alert: FinanceAlert, enabled: boolean) => {
    if (busy) return;
    setBusy(`enable-${alert.id}`);
    setError(null);
    try {
      await updateFinanceAlert(alert.id, { enabled });
      await load(selected?.id);
    } catch (updateError) {
      setError(errorMessage(updateError, "Could not update the alert."));
    } finally {
      setBusy(null);
    }
  };

  const removeAlert = async (alert: FinanceAlert) => {
    if (busy) return;
    if (!window.confirm(`Delete the ${alert.symbol} alert and its event history?`)) return;
    setBusy(`delete-alert-${alert.id}`);
    setError(null);
    try {
      await deleteFinanceAlert(alert.id);
      if (editing?.id === alert.id) setEditing(null);
      if (history?.id === alert.id) { ++historyVersion.current; setHistory(null); }
      await load(selected?.id);
    } catch (deleteError) {
      setError(errorMessage(deleteError, "Could not delete the alert."));
    } finally {
      setBusy(null);
    }
  };

  const saveRule = async (changes: Parameters<typeof updateFinanceAlert>[1]) => {
    if (!editing || busy) return;
    setBusy(`edit-${editing.id}`);
    setError(null);
    try {
      await updateFinanceAlert(editing.id, changes);
      await load();
      setEditing(null);
    } catch (saveError) {
      setError(errorMessage(saveError, "Could not save this rule."));
    } finally {
      setBusy(null);
    }
  };

  if (loading) {
    return <section className="product-panel finance-monitor-loading" aria-label="Loading monitoring workspace"><i /><i /><i /></section>;
  }

  return (
    <div className="finance-monitoring">
      {error && (
        <div className="finance-error" role="alert">
          <Icon name="spark" size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} aria-label="Dismiss error">×</button>
        </div>
      )}

      <div className="finance-monitor-summary" aria-label="Market monitoring summary">
        <span><strong>{watchlists.length}</strong> watchlists</span>
        <span><strong>{activeCount}</strong> active alerts</span>
        <span><strong>{triggeredCount}</strong> triggered</span>
        <button className="ghost-button" onClick={() => void refresh()} disabled={busy !== null}>
          <Icon name="refresh" size={15} /> Refresh
        </button>
      </div>

      <div className="finance-monitor-grid">
        <section className="product-panel finance-watchlist-sidebar">
          <div className="panel-heading">
            <div><h2>Watchlists</h2><p>Organize market instruments by decision or project.</p></div>
          </div>
          <form className="finance-compact-form" onSubmit={createList}>
            <label><span>Name</span><input value={listName} onChange={(event) => setListName(event.target.value)} placeholder="Core holdings" required /></label>
            <label><span>Description</span><input value={listDescription} onChange={(event) => setListDescription(event.target.value)} placeholder="Optional context" /></label>
            <label><span>Project</span><select value={listProject} onChange={(event) => setListProject(event.target.value)}><option value="">No project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>
            <button className="primary-button" type="submit" disabled={busy === "create-list"}><Icon name="plus" size={15} /> {busy === "create-list" ? "Creating…" : "Create watchlist"}</button>
          </form>
          <div className="finance-watchlist-list">
            {watchlists.length ? watchlists.map((watchlist) => (
              <button className={selected?.id === watchlist.id ? "active" : ""} onClick={() => void chooseList(watchlist)} key={watchlist.id} disabled={busy === `list-${watchlist.id}`}>
                <span><strong>{watchlist.name}</strong><small>{watchlist.item_count || 0} instruments · {watchlist.alert_count || 0} alerts</small></span><b>›</b>
              </button>
            )) : <div className="finance-monitor-empty"><Icon name="chart" size={20} /><strong>No watchlists yet</strong><span>Create one to begin monitoring markets.</span></div>}
          </div>
        </section>

        <div className="finance-monitor-main">
          {selected ? (
            <>
              <section className="product-panel finance-instruments-panel">
                <div className="panel-heading finance-monitor-heading">
                  <div><h2>{selected.name}</h2><p>{selected.description || "Tracked instruments and related alerts."}</p></div>
                  <button className="danger-ghost-button" onClick={() => void removeList()} disabled={busy === `delete-list-${selected.id}`}>Delete</button>
                </div>
                <form className="finance-inline-form" onSubmit={addInstrument}>
                  <label><span>Symbol</span><input value={itemSymbol} onChange={(event) => setItemSymbol(event.target.value.toUpperCase())} placeholder="NVDA or EUR/USD" required /></label>
                  <label><span>Asset type</span><select value={itemAssetType} onChange={(event) => setItemAssetType(event.target.value as FinanceAssetType)}>{ASSET_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}</select></label>
                  <label className="finance-inline-grow"><span>Notes</span><input value={itemNotes} onChange={(event) => setItemNotes(event.target.value)} placeholder="Why this belongs here" /></label>
                  <button className="soft-button" type="submit" disabled={busy === "add-item"}><Icon name="plus" size={14} /> {busy === "add-item" ? "Adding…" : "Add"}</button>
                </form>
                {selected.items?.length ? (
                  <div className="finance-instrument-table" role="table" aria-label={`${selected.name} instruments`}>
                    <div className="finance-instrument-row finance-instrument-header" role="row"><span>Instrument</span><span>Type</span><span>Notes</span><span>Action</span></div>
                    {selected.items.map((item) => (
                      <div className="finance-instrument-row" role="row" key={item.id}>
                        <strong>{item.symbol}</strong><span>{item.asset_type.toUpperCase()}</span><span>{item.notes || "—"}</span>
                        <button onClick={() => void removeInstrument(item.id)} disabled={busy === `remove-item-${item.id}`}>{busy === `remove-item-${item.id}` ? "Removing…" : "Remove"}</button>
                      </div>
                    ))}
                  </div>
                ) : <div className="finance-monitor-empty compact"><span>Add the first stock, ETF, crypto, FX pair or commodity.</span></div>}
              </section>

              <section className="product-panel finance-alert-builder">
                <div className="panel-heading"><div><h2>Create a price alert</h2><p>Alerts check periodically while background monitoring is running. Each alert pauses after it triggers.</p></div></div>
                <p>Stock and ETF quotes may be end-of-day, not live. Stale or undated observations cannot trigger an alert; failed checks remain in history and are retried.</p>
                <form className="finance-alert-form" onSubmit={createAlert}>
                  <label><span>Symbol</span><input list="finance-watchlist-symbols" value={alertSymbol} onChange={(event) => setAlertSymbol(event.target.value.toUpperCase())} placeholder="NVDA" required /><datalist id="finance-watchlist-symbols">{selected.items?.map((item) => <option value={item.symbol} key={item.id} />)}</datalist></label>
                  <label><span>Type</span><select value={alertAssetType} onChange={(event) => setAlertAssetType(event.target.value as FinanceAssetType)}>{ASSET_TYPES.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}</select></label>
                  <label><span>Condition</span><select value={alertCondition} onChange={(event) => setAlertCondition(event.target.value as "above" | "below")}><option value="above">At or above</option><option value="below">At or below</option></select></label>
                  <label><span>Threshold</span><input type="number" step="any" value={alertThreshold} onChange={(event) => setAlertThreshold(event.target.value)} required /></label>
                  {(["fx", "crypto"] as FinanceAssetType[]).includes(alertAssetType) && !alertSymbol.includes("/") && <label><span>Quote currency</span><input value={alertQuoteCurrency} onChange={(event) => setAlertQuoteCurrency(event.target.value.toUpperCase())} maxLength={3} required /></label>}
                  <label><span>Check every</span><select value={alertInterval} onChange={(event) => setAlertInterval(event.target.value)}><option value="5">5 minutes</option><option value="15">15 minutes</option><option value="60">1 hour</option><option value="1440">1 day</option></select></label>
                  <button className="primary-button" type="submit" disabled={busy === "create-alert"}>{busy === "create-alert" ? "Creating…" : "Create alert"}</button>
                </form>
              </section>
            </>
          ) : <section className="product-panel finance-monitor-empty large"><Icon name="chart" size={28} /><strong>Select or create a watchlist</strong><span>Your instruments and alert builder will appear here.</span></section>}
        </div>
      </div>

      <section className="product-panel finance-alerts-panel">
        <div className="panel-heading"><div><h2>Alert activity</h2><p>Latest observed values, next checks and trigger state.</p></div></div>
        {alerts.length ? (
          <div className="finance-alert-list">
            {alerts.map((alert) => (
              <article className={`finance-alert-row finance-alert-${alert.status}`} key={alert.id}>
                <div className="finance-alert-symbol"><strong>{alert.symbol}</strong><span>{alert.asset_type.toUpperCase()}</span></div>
                <div><small>RULE</small><strong>{alert.condition === "above" ? "At or above" : "At or below"} {number(alert.threshold)}</strong></div>
                <div><small>LAST VALUE</small><strong>{number(alert.last_value)}</strong><span>{dateTime(alert.last_checked_at)}</span></div>
                <div><small>STATUS</small><strong className={`finance-alert-state ${alert.status}`}>{alert.status}</strong><span>{alert.enabled ? `Next ${dateTime(alert.next_check_at)}` : "Not scheduled"}</span></div>
                <div className="finance-alert-actions">
                  <button className="ghost-button" onClick={() => void showHistory(alert)} aria-controls="finance-alert-history" disabled={busy !== null}>History</button>
                  <button className="ghost-button" onClick={() => setEditing(alert)} aria-controls="finance-alert-editor" disabled={busy !== null}>Edit rule</button>
                  {alert.enabled ? <button className="soft-button" onClick={() => void evaluate(alert)} disabled={busy === `evaluate-${alert.id}`}>{busy === `evaluate-${alert.id}` ? "Checking…" : "Check now"}</button> : <button className="soft-button" onClick={() => void setAlertEnabled(alert, true)} disabled={busy === `enable-${alert.id}`}>Re-arm</button>}
                  {alert.enabled && <button className="ghost-button" onClick={() => void setAlertEnabled(alert, false)} disabled={busy === `enable-${alert.id}`}>Pause</button>}
                  <button className="danger-ghost-button" onClick={() => void removeAlert(alert)} disabled={busy === `delete-alert-${alert.id}`}>Delete</button>
                </div>
              </article>
            ))}
          </div>
        ) : <div className="finance-monitor-empty compact"><Icon name="chart" size={20} /><strong>No alerts yet</strong><span>Create a threshold rule above to track a market price.</span></div>}
      </section>
      {editing && <AlertEditor key={editing.id} alert={editing} busy={busy !== null} onSave={saveRule} onClose={() => setEditing(null)} />}
      {history && <section id="finance-alert-history" className="product-panel finance-alert-history" aria-label={`${history.symbol} alert history`}>
        <div className="panel-heading"><div><h2>{history.symbol} observation history</h2><p>Recorded prices, source dates and failed checks for this alert.</p></div><button className="ghost-button" onClick={() => { ++historyVersion.current; setHistory(null); }} aria-label="Close alert history">Close</button></div>
        {historyLoading ? <p role="status">Loading observations…</p> : history.events?.length ? <ol className="finance-alert-events">{history.events.map((event) => <AlertEvidence key={event.id} event={event} />)}</ol> : <p>No observations yet. Use Check now or wait for the next scheduled check.</p>}
      </section>}
    </div>
  );
}
