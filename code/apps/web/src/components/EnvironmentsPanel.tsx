import { useEffect, useState } from "react";
import { Cloud, CloudOff, Pencil, Plus, Trash2, X } from "lucide-react";
import { api, type CloudEnvironment } from "../lib/api";
import { useIdeDialog } from "../ide/useIdeDialog";
import { useToast } from "../lib/toast";
import { Group, Row, Tag } from "./ui/Page";

type Draft = { id?: string; name: string; network: "on" | "off"; setup: string; existing: string[]; removed: string[]; vars: { name: string; value: string }[] };

// Cloud environments: what a project's cloud computer starts with.
export default function EnvironmentsPanel() {
  const [list, setList] = useState<CloudEnvironment[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const dialog = useIdeDialog();
  const toast = useToast();
  const load = () => api.environments().then(setList).catch((e) => setError(e instanceof Error ? e.message : "Couldn't load environments."));
  useEffect(() => { void load(); }, []);

  async function save() {
    if (!draft) return;
    setBusy(true); setError("");
    const variables: Record<string, string | null> = {};
    for (const v of draft.vars) if (v.name.trim()) variables[v.name.trim()] = v.value;
    for (const name of draft.removed) variables[name] = null;
    try {
      await api.saveEnvironment({ name: draft.name, network: draft.network, setup: draft.setup, variables }, draft.id);
      toast.push({ title: draft.id ? "Environment saved" : "Environment created", tone: "success" });
      setDraft(null); await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't save."); }
    finally { setBusy(false); }
  }
  async function remove(env: CloudEnvironment) {
    const ok = await dialog.confirm({ title: `Delete “${env.name}”?`, description: "Projects using it go back to Default.", confirmLabel: "Delete", danger: true });
    if (!ok) return;
    try { await api.deleteEnvironment(env.id); await load(); } catch (e) { setError(e instanceof Error ? e.message : "Couldn't delete."); }
  }

  return (
    <>
      <Group title="Cloud environments" note="Each project's cloud computer starts with the environment you pick for it in the message bar: internet access, variables (like API keys) and a setup script that runs once."
             action={!draft && <button type="button" className="set-btn set-btn-primary" onClick={() => setDraft({ name: "", network: "on", setup: "", existing: [], removed: [], vars: [{ name: "", value: "" }] })}><Plus size={14} />New environment</button>}>
        {(list ?? []).map((env) => (
          <Row key={env.id} icon={env.network === "off" ? <CloudOff size={16} /> : <Cloud size={16} />} title={env.name}
               meta={[env.network === "off" ? "No internet" : "Internet on", env.variables.length ? `${env.variables.length} variable${env.variables.length === 1 ? "" : "s"}` : null, env.setup.trim() ? "Setup script" : null].filter(Boolean).join(" · ")}>
            {env.builtin ? <Tag tone="muted">Built in</Tag> : (
              <>
                <button type="button" className="set-btn" onClick={() => setDraft({ id: env.id, name: env.name, network: env.network, setup: env.setup, existing: env.variables, removed: [], vars: [] })}><Pencil size={14} />Edit</button>
                <button type="button" className="set-btn" aria-label={`Delete ${env.name}`} onClick={() => void remove(env)}><Trash2 size={14} /></button>
              </>
            )}
          </Row>
        ))}
      </Group>

      {draft && (
        <Group title={draft.id ? `Edit “${draft.name}”` : "New environment"}>
          <form className="pg-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
            <label>Name<input value={draft.name} maxLength={60} required onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="Staging" /></label>
            <label className="pg-check">
              <input type="checkbox" checked={draft.network === "on"} onChange={(e) => setDraft({ ...draft, network: e.target.checked ? "on" : "off" })} />
              Internet access <small>Turn off to keep code and data inside the computer.</small>
            </label>
            <fieldset className="pg-vars">
              <legend>Environment variables</legend>
              {draft.existing.filter((n) => !draft.removed.includes(n)).map((n) => (
                <div key={n} className="pg-var"><code>{n}</code><span className="muted">Saved, hidden</span>
                  <button type="button" className="set-btn" aria-label={`Remove ${n}`} onClick={() => setDraft({ ...draft, removed: [...draft.removed, n] })}><X size={13} /></button></div>
              ))}
              {draft.vars.map((v, i) => (
                <div key={i} className="pg-var">
                  <input aria-label="Variable name" placeholder="NAME" value={v.name} onChange={(e) => setDraft({ ...draft, vars: draft.vars.map((x, j) => (j === i ? { ...x, name: e.target.value.toUpperCase() } : x)) })} />
                  <input aria-label="Value" placeholder="value" type="password" autoComplete="off" value={v.value} onChange={(e) => setDraft({ ...draft, vars: draft.vars.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })} />
                  <button type="button" className="set-btn" aria-label="Remove" onClick={() => setDraft({ ...draft, vars: draft.vars.filter((_, j) => j !== i) })}><X size={13} /></button>
                </div>
              ))}
              <button type="button" className="set-btn" onClick={() => setDraft({ ...draft, vars: [...draft.vars, { name: "", value: "" }] })}><Plus size={13} />Add variable</button>
            </fieldset>
            <label>Setup script <small>Runs once in the project folder when the computer starts.</small>
              <textarea className="is-code" rows={6} value={draft.setup} onChange={(e) => setDraft({ ...draft, setup: e.target.value })} placeholder={"pip install -r requirements.txt\nnpm ci"} />
            </label>
            {error && <p className="error">{error}</p>}
            <div className="pg-form-actions">
              <button type="button" className="set-btn" onClick={() => { setDraft(null); setError(""); }}>Cancel</button>
              <button type="submit" className="set-btn set-btn-primary" disabled={busy || !draft.name.trim()}>{busy ? "Saving…" : "Save environment"}</button>
            </div>
          </form>
        </Group>
      )}
      {!draft && error && <p className="error">{error}</p>}
      {dialog.element}
    </>
  );
}
