import { useEffect, useRef, useState } from "react";
import {
  approveGitHubAction,
  connectGitHub,
  disconnectConnector,
  listGitHubActions,
  runGitHubAction,
  verifySavedGitHub,
  type ConnectorAction,
  type FalconConnector,
} from "../lib/api";

const READ_OPERATIONS = ["inspect_repository", "list_branches", "read_file", "list_commits", "list_pull_requests", "list_issues", "search_code", "search_issues"];
const WRITE_OPERATIONS = ["create_issue", "update_issue", "create_file", "update_file", "delete_file", "create_branch", "create_pull_request", "create_pull_request_comment"];

export default function GitHubConnectorWorkspace({ connector, onChanged }: { connector:FalconConnector; onChanged:()=>Promise<void> }) {
  const connected = connector.connection_status === "connected";
  const [token, setToken] = useState("");
  const [repository, setRepository] = useState(String(connector.metadata?.repository || ""));
  const [operation, setOperation] = useState("inspect_repository");
  const [parameters, setParameters] = useState("{}");
  const [actions, setActions] = useState<ConnectorAction[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(true);
  const mutation = useRef(false);
  const mounted = useRef(true);
  const historyRequest = useRef(0);

  async function refreshActions() {
    const request = ++historyRequest.current;
    setHistoryLoading(true);
    try {
      const rows = connected ? await listGitHubActions() : [];
      if (mounted.current && request === historyRequest.current) { setActions(rows); setHistoryError(null); }
    } catch (err) {
      if (mounted.current && request === historyRequest.current) setHistoryError(err instanceof Error ? err.message : "Could not load GitHub history");
    } finally {
      if (mounted.current && request === historyRequest.current) setHistoryLoading(false);
    }
  }
  useEffect(() => {
    mounted.current = true;
    void refreshActions();
    return () => { mounted.current = false; historyRequest.current++; };
  }, [connected, connector.metadata?.verified_at]);

  async function mutate(action: () => Promise<void>) {
    if (mutation.current) return;
    mutation.current = true;
    setBusy(true); setError(null);
    try { await action(); }
    catch (err) { if (mounted.current) setError(err instanceof Error ? err.message : "GitHub action failed. Refresh history before retrying."); }
    finally { mutation.current = false; if (mounted.current) setBusy(false); }
  }

  async function connect() {
    await mutate(async () => { await connectGitHub(token, repository); if (mounted.current) setToken(current => current === token ? "" : current); await onChanged(); });
  }

  async function execute() {
    await mutate(async () => {
      const parsed = JSON.parse(parameters);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") throw new Error("Parameters must be a JSON object.");
      await runGitHubAction(operation, parsed);
      if (mounted.current) await refreshActions();
    });
  }

  return <div className="product-panel">
    <div className="result-head"><strong>GitHub execution</strong><span className="mini-badge">{connected ? `Connected as ${String(connector.metadata?.account_login || "GitHub user")}` : "Not verified"}</span></div>
    {connected && <small>Last identity check: {String(connector.metadata?.verified_at || "unavailable")}. This is not a current provider health check.</small>}
    {connector.installed && <div className="panel-actions">
      <button className="soft-button" disabled={busy} onClick={() => void mutate(async () => {
        try { await verifySavedGitHub(); }
        finally { if (mounted.current) await onChanged(); }
      })}>Verify saved configuration</button>
      <small>Uses your encrypted saved token. Existing pending actions require a new review after verification.</small>
    </div>}
    {error && <div className="research-error" role="alert">{error}</div>}
    {!connected ? <div className="builder-grid">
      <label>Personal access token<input type="password" autoComplete="off" value={token} onChange={event => setToken(event.target.value)} placeholder="Fine-grained GitHub token" /></label>
      <label>Default repository<input value={repository} onChange={event => setRepository(event.target.value)} placeholder="owner/repository (optional)" /></label>
      <small className="wide-field">Falcon verifies the token against GitHub before marking this connector connected. The token is encrypted at rest and never returned.</small>
      <div className="panel-actions wide-field"><button className="primary-button" disabled={busy || !token.trim()} onClick={() => void connect()}>{busy ? "Verifying…" : "Verify and connect"}</button></div>
    </div> : <>
      <div className="builder-grid">
        <label>Operation<select value={operation} onChange={event => setOperation(event.target.value)}>
          <optgroup label="Read immediately">{READ_OPERATIONS.map(item => <option key={item}>{item}</option>)}</optgroup>
          <optgroup label="Require approval">{WRITE_OPERATIONS.map(item => <option key={item}>{item}</option>)}</optgroup>
        </select></label>
        <label className="wide-field">Parameters JSON<textarea rows={6} value={parameters} onChange={event => setParameters(event.target.value)} /></label>
        <div className="panel-actions wide-field"><button className="primary-button" disabled={busy || historyLoading || Boolean(historyError)} onClick={() => void execute()}>{busy ? "Working…" : WRITE_OPERATIONS.includes(operation) ? "Stage for approval" : "Run read operation"}</button><button className="ghost-button" disabled={busy} onClick={() => void mutate(async () => { await disconnectConnector("github"); await onChanged(); })}>Disconnect</button></div>
      </div>
      {historyLoading && <p role="status">Loading GitHub history…</p>}
      {historyError && <p role="alert">{historyError} History is unavailable; refresh before another action.</p>}
      <button className="soft-button" disabled={busy || historyLoading} onClick={() => void refreshActions()}>Refresh history</button>
      <div className="source-list">{actions.map(action => <div className="source-row" key={action.id}>
        <span className="source-icon">{action.status === "completed" ? "✓" : "…"}</span>
        <div><strong>{action.operation}</strong><small>{action.status} · {JSON.stringify(action.parameters)}</small>{action.error && <small>{action.error}</small>}</div>
        {action.status === "pending_approval" && <button className="soft-button" disabled={busy || historyLoading || Boolean(historyError)} onClick={() => void mutate(async () => { await approveGitHubAction(action.id); if (mounted.current) await refreshActions(); })}>Approve exact action</button>}
        {action.result != null && <button className="ghost-button" onClick={() => window.alert(JSON.stringify(action.result, null, 2))}>Result</button>}
      </div>)}{!actions.length && !historyLoading && !historyError && <small>No GitHub operations yet.</small>}</div>
    </>}
  </div>;
}
