import { useEffect, useRef, useState } from "react";
import { showChosen } from "../lib/showChosen";
import { BarChart3, Blocks, Briefcase, Code2, FileText, Globe, Plug, Search, Server, Sheet, Sparkles, Workflow, type LucideIcon } from "lucide-react";

// Each skill shows what it's for at a glance.
const SKILL_ICONS: [RegExp, LucideIcon][] = [
  [/research/i, Search], [/cod(e|ing)|software/i, Code2], [/spreadsheet|sheet|excel/i, Sheet],
  [/business/i, Briefcase], [/document|writ/i, FileText], [/browser|web page/i, Globe],
  [/automat|workflow/i, Workflow], [/data|analy[sz]/i, BarChart3],
];
function skillIcon(name: string): LucideIcon {
  return SKILL_ICONS.find(([pattern]) => pattern.test(name))?.[1] ?? Sparkles;
}
import { BRAND } from "./brand";
import Connections from "./Connections";
import { workApi, type Plugin, type Skill, type ToolServer } from "./api";

export type CustomizeTab = "connectors" | "skills" | "plugins" | "servers";
export const CUSTOMIZE_TABS: { id: CustomizeTab; label: string; hint: string; icon: typeof Plug }[] = [
  { id: "connectors", label: "Connectors", hint: "Accounts Saker can use", icon: Plug },
  { id: "skills", label: "Skills", hint: "Ways of working Saker can follow", icon: Sparkles },
  { id: "plugins", label: "Plugins", hint: "Extra tools for Saker", icon: Blocks },
  { id: "servers", label: "Tool servers", hint: "Your own MCP servers", icon: Server },
];

// One place to shape what Saker can reach and how it works.
export default function Customize({ tab }: { tab: CustomizeTab }) {
  const tabs = useRef<HTMLElement>(null);
  useEffect(() => { showChosen(tabs.current, '[aria-current="page"]'); }, [tab]);
  return (
    <div className="fw-page sk-customize">
      <header className="fw-page-head">
        <h1>Customize</h1>
        <p>Choose what {BRAND.ai} can reach and how it works for you.</p>
      </header>
      <nav className="sk-tabs" aria-label="Customize sections" ref={tabs}>
        {CUSTOMIZE_TABS.map(t => {
          const Icon = t.icon;
          return (
            <a key={t.id} href={`#/customize/${t.id}`} aria-current={t.id === tab ? "page" : undefined} title={t.hint}>
              <Icon size={15} aria-hidden />{t.label}
            </a>
          );
        })}
      </nav>
      {tab === "connectors" && <Connections embedded />}
      {tab === "skills" && <Skills />}
      {tab === "plugins" && <Plugins />}
      {tab === "servers" && <Servers />}
    </div>
  );
}

function useList<T>(load: () => Promise<T[]>) {
  const [rows, setRows] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = () => load().then(setRows).catch(e => setError(e instanceof Error ? e.message : "Couldn't load this list."));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void reload(); }, []);
  return { rows, error, setError, reload };
}

function Skills() {
  const { rows, error, setError, reload } = useList<Skill>(workApi.skills);
  const [busy, setBusy] = useState<string | null>(null);
  async function toggle(skill: Skill) {
    setBusy(skill.id); setError(null);
    try { await workApi.setSkill(skill.id, !skill.enabled); await reload(); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(null); }
  }
  return (
    <section aria-label="Skills">
      <p className="fw-lede">Turn on a skill and Saker follows that way of working when a task calls for it.</p>
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {rows === null ? <p className="fw-empty">Loading…</p> : (
        <ul className="sk-catalog">
          {rows.map(skill => (
            <li key={skill.id}>
              {(() => { const Icon = skillIcon(`${skill.name} ${skill.description}`); return <span className="sk-catalog-icon" aria-hidden><Icon size={16} /></span>; })()}
              <span className="sk-catalog-main"><strong>{skill.name}</strong><small>{skill.description}</small></span>
              <button type="button" role="switch" aria-checked={skill.enabled} aria-label={`${skill.name} ${skill.enabled ? "on" : "off"}`}
                      className="sk-toggle" disabled={busy === skill.id} onClick={() => void toggle(skill)}><i /></button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Plugins() {
  const { rows, error, setError, reload } = useList<Plugin>(workApi.plugins);
  const [busy, setBusy] = useState<string | null>(null);
  async function toggle(plugin: Plugin) {
    setBusy(plugin.id); setError(null);
    try { await (plugin.enabled ? workApi.removePlugin(plugin.id) : workApi.installPlugin(plugin.id)); await reload(); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(null); }
  }
  return (
    <section aria-label="Plugins">
      <p className="fw-lede">Plugins give Saker extra tools. Each one lists exactly what it can touch.</p>
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {rows === null ? <p className="fw-empty">Loading…</p> : (
        <ul className="sk-catalog">
          {rows.map(plugin => (
            <li key={plugin.id}>
              <span className="sk-catalog-icon" aria-hidden><Blocks size={16} /></span>
              <span className="sk-catalog-main"><strong>{plugin.name}</strong><small>{plugin.description} Can: {plugin.permissions.join(", ").toLowerCase()}.</small></span>
              <button type="button" className={`fw-btn fw-btn-small ${plugin.enabled ? "" : "fw-btn-primary"}`} disabled={busy === plugin.id}
                      onClick={() => void toggle(plugin)}>{plugin.enabled ? "Remove" : "Add"}</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Servers() {
  const [state, setState] = useState<{ available: boolean; servers: ToolServer[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { workApi.toolServers().then(setState).catch(e => setError(e instanceof Error ? e.message : "Couldn't load tool servers.")); }, []);
  return (
    <section aria-label="Tool servers">
      <p className="fw-lede">Connect any MCP server, such as Notion, Linear or your own, and Saker can use its tools. Anything that changes data waits for your OK.</p>
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {state === null ? <p className="fw-empty">Loading…</p> : state.servers.length === 0 ? (
        <div className="fw-card sk-servers-empty">
          <p>No tool servers yet. Add one in {BRAND.codeName} under Skills and tools, and it shows up here for every task.</p>
          <a className="fw-btn" href={`${BRAND.codeUrl.replace(/\/$/, "")}/app/customize/tools`} target="_blank" rel="noreferrer">Add a tool server</a>
        </div>
      ) : (
        <ul className="sk-catalog">
          {state.servers.map(server => (
            <li key={server.name}>
              <span className="sk-catalog-icon" aria-hidden><Server size={16} /></span>
              <span className="sk-catalog-main"><strong>{server.name}</strong><small>{server.tools} {server.tools === 1 ? "tool" : "tools"}</small></span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
