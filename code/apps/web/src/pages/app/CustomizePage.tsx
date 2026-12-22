import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import BrandIcon from "../../components/BrandIcon";
import { BRAND } from "../../brand";
import { CONNECTOR_APPS, connectorApp, groupConnectorApps, type ConnectorApp } from "../../lib/connectors";
import { BookText, Boxes, LogIn, Plug, Plus, ScrollText, Sparkles, Trash2, Wand2 } from "lucide-react";
import { api } from "../../lib/api";
import { useToast } from "../../lib/toast";
import { useIdeDialog } from "../../ide/useIdeDialog";
import { Empty, Group, Page, PageHeader, Row, Segmented, Tag } from "../../components/ui/Page";
import EnvironmentsPanel from "../../components/EnvironmentsPanel";

type Section = "extensions" | "skills" | "tools" | "rules" | "environments";
const SECTIONS: { id: Section; label: string }[] = [
  { id: "extensions", label: "Extensions" },
  { id: "skills", label: "Skills" },
  { id: "tools", label: "Tools (MCP)" },
  { id: "rules", label: "Project rules" },
  { id: "environments", label: "Environments" },
];
// Older links used these names.
const ALIASES: Record<string, Section> = { plugins: "extensions", mcp: "tools", marketplace: "extensions" };

const KIND_LABEL: Record<string, string> = {
  skill: "Skill", "skill-pack": "Skill pack", plugin: "Rules", mcp: "Tool", theme: "Theme", snippets: "Snippets", language: "Language",
};
const KIND_ICON: Record<string, JSX.Element> = {
  skill: <Wand2 size={16} />, "skill-pack": <Boxes size={16} />, plugin: <ScrollText size={16} />, mcp: <Plug size={16} />,
};

type Item = Record<string, unknown>;
type McpPolicy = Awaited<ReturnType<typeof api.mcpPolicy>>;

// "Authorization: Bearer x" (URL servers) or "TOKEN=x" (command servers), one per line.
function parseKeys(text: string, transport: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const sep = transport === "stdio" ? line.indexOf("=") : line.indexOf(":");
    if (sep <= 0) throw new Error(transport === "stdio" ? `Write each variable as NAME=value: “${line}”` : `Write each header as Name: value: “${line}”`);
    out[line.slice(0, sep).trim()] = line.slice(sep + 1).trim();
  }
  return out;
}

export default function CustomizePage() {
  const params = useParams();
  const navigate = useNavigate();
  const { push: toast } = useToast();
  const { confirm, element: dialog } = useIdeDialog();
  const raw = params.section || "extensions";
  const section: Section = (SECTIONS.find((s) => s.id === raw)?.id) ?? ALIASES[raw] ?? "extensions";

  const [catalog, setCatalog] = useState<Item[]>([]);
  const [appQuery, setAppQuery] = useState("");
  const [installed, setInstalled] = useState<string[]>([]);
  const [skills, setSkills] = useState<Item[]>([]);
  const [servers, setServers] = useState<Item[]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [projectId, setProjectId] = useState("");
  const [rules, setRules] = useState("");
  const [rulesLoaded, setRulesLoaded] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [mcpName, setMcpName] = useState("");
  const [mcpTarget, setMcpTarget] = useState("");
  const [mcpTransport, setMcpTransport] = useState("http");
  const [mcpKeys, setMcpKeys] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [policy, setPolicy] = useState<McpPolicy | null>(null);
  const [clientFor, setClientFor] = useState<{ id: string; message: string } | null>(null);
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [search, setSearch] = useSearchParams();
  const [skillName, setSkillName] = useState("");
  const [skillBody, setSkillBody] = useState("Describe when to use this skill.\n\n## Steps\n1. \n");

  async function refresh() {
    const [c, i, s, m, p, pol] = await Promise.all([
      api.marketplaceCatalog(),
      api.marketplaceInstalled(),
      api.bundledSkills(),
      api.mcpServers().catch(() => ({ servers: [] })),
      api.projects().catch(() => []),
      api.mcpPolicy().catch(() => null),
    ]);
    setPolicy(pol);
    setCatalog(c.items || []);
    setInstalled(i.installed || []);
    setSkills(s.skills || []);
    setServers(m.servers || []);
    setProjects(p);
    setProjectId((cur) => cur || p[0]?.id || "");
  }

  useEffect(() => { void refresh().catch((e) => setError(e instanceof Error ? e.message : "Couldn't load.")); }, []);

  // One-click apps: add the vendor's server if it's missing, then go straight to its sign-in.
  const serverFor = (app: ConnectorApp) => servers.find((x) => String(x.url || "") === app.url || String(x.name) === app.id);
  async function connectApp(app: ConnectorApp) {
    await run(`app-${app.id}`, async () => {
      const existing = serverFor(app);
      const id = existing ? String(existing.id) : String((await api.createMcpServer({ name: app.id, transport: app.transport, url: app.url })).id);
      await beginSignIn(id);
    });
  }
  // Saker links here with ?connect=<app>&from=saker to connect an app for both products.
  const [returnTo, setReturnTo] = useState<string | null>(() => { try { return sessionStorage.getItem("saker_connect_return"); } catch { return null; } });
  useEffect(() => {
    const wanted = search.get("connect");
    if (!wanted || !policy) return;
    const app = connectorApp(wanted);
    if (search.get("from") === "saker") {
      try { sessionStorage.setItem("saker_connect_return", BRAND.workUrl); } catch { /* storage unavailable */ }
      setReturnTo(BRAND.workUrl);
    }
    const next = new URLSearchParams(search); next.delete("connect"); next.delete("from");
    const link = search.get("url"), linkName = search.get("name"), linkTransport = search.get("transport");
    ["url", "name", "transport"].forEach((k) => next.delete(k));
    setSearch(next, { replace: true });
    if (app && canUseMcp) void connectApp(app);
    // An app Saker found in the public directory: the form opens filled in, and the person checks it and adds it.
    else if (wanted === "custom" && link && /^https:\/\/[^\s]+$/.test(link) && canUseMcp) {
      openServerForm();
      setMcpName((linkName || "").replace(/[^a-z0-9-]/gi, "-").toLowerCase().slice(0, 40));
      setMcpTransport(linkTransport === "sse" ? "sse" : "http");
      setMcpTarget(link);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [policy]);
  // Coming back from a service's sign-in page.
  useEffect(() => {
    const connected = search.get("mcp_connected");
    const failed = search.get("mcp_error");
    if (!connected && !failed) return;
    if (connected) toast({ title: `${connected} is connected`, tone: "success" });
    if (failed) setError(failed);
    const next = new URLSearchParams(search);
    ["mcp_connected", "mcp_error", "server"].forEach((k) => next.delete(k));
    setSearch(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { setAdding(false); setEditingId(null); setNote(""); setError(""); }, [section]);
  useEffect(() => {
    if (!projectId || section !== "rules") return;
    setRulesLoaded(false);
    void api.projectRules(projectId).then((r) => setRules(r.content || "")).catch(() => setRules("")).finally(() => setRulesLoaded(true));
  }, [projectId, section]);

  const run = async (key: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(key); setError(""); setNote("");
    try { await fn(); await refresh(); if (done) toast({ title: done, tone: "success" }); }
    catch (e) { setError(e instanceof Error ? e.message : "Something went wrong."); }
    finally { setBusy(null); }
  };

  const stdioMode = policy?.stdio ?? "off";
  const canUseMcp = policy?.plan_allows ?? true;

  function openServerForm(server?: Item) {
    setEditingId(server ? String(server.id) : null);
    setMcpName(server ? String(server.name) : "");
    const transport = server ? String(server.transport) : (stdioMode === "open" ? "stdio" : "http");
    setMcpTransport(transport);
    setMcpTarget(server ? String((transport === "stdio" ? server.command : server.url) || "") : "");
    if (!server && transport === "stdio" && stdioMode === "allowlist") setMcpTarget(policy?.approved_commands[0] || "");
    setMcpKeys("");
    setAdding(true);
  }

  function closeServerForm() {
    setAdding(false); setEditingId(null); setMcpName(""); setMcpTarget(""); setMcpKeys("");
  }

  // Sends the browser to the service's sign-in page; it comes back to this screen when done.
  async function beginSignIn(id: string, client?: { client_id: string; client_secret?: string }) {
    const r = await api.startMcpSignIn(id, client);
    if (r.needs_client_id) { setClientFor({ id, message: r.message || "" }); return; }
    if (r.authorize_url) window.location.assign(r.authorize_url);
  }

  async function onSaveServer(e: FormEvent) {
    e.preventDefault();
    let keys: Record<string, string> | undefined;
    try { keys = mcpKeys.trim() ? parseKeys(mcpKeys, mcpTransport) : undefined; }
    catch (err) { setError(err instanceof Error ? err.message : "Check the keys."); return; }
    const body: Record<string, unknown> = { name: mcpName.trim(), transport: mcpTransport };
    if (mcpTransport === "stdio") body.command = mcpTarget.trim(); else body.url = mcpTarget.trim();
    if (keys) body.secrets = keys;
    let ok = false;
    await run("add-mcp", async () => {
      const saved = editingId ? await api.updateMcpServer(editingId, body) : await api.createMcpServer(body);
      ok = true;
      // Test right away so agents can use it without an extra click.
      const r = await api.probeMcpServer(String(saved.id));
      if (r.status === "needs_auth") { await beginSignIn(String(saved.id)); return; }
      setNote(String(r.note || ""));
    }, editingId ? "Tool server saved" : "Tool server added");
    if (ok) closeServerForm();
  }

  async function onSaveSkill(e: FormEvent) {
    e.preventDefault();
    const slug = skillName.trim();
    await run("skill", () => api.createProjectSkill(projectId, slug, skillBody), `Saved /${slug}`);
    setSkillName(""); setAdding(false);
  }

  const projectPicker = (label: string) => (
    <label className="pg-inline-select">{label}
      <select className="set-input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
        {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
    </label>
  );

  return (
    <Page>
      {dialog}
      <PageHeader title="Customize" description="Teach Saker how your team works and give agents the tools they need. Everything here applies to chats, agents and Saker Editor." />
      <div className="pg-toolbar">
        <Segmented label="Section" value={section} options={SECTIONS} onChange={(s) => navigate(`/app/customize/${s}`)} />
        {(section === "extensions" || section === "rules" || (section === "skills" && adding)) && projects.length > 0 && projectPicker(section === "extensions" ? "Add to" : "Project")}
      </div>
      {error && <div className="pg-alert is-error" role="alert">{error}</div>}
      {note && <div className="pg-alert is-ok" role="status">{note}</div>}

      {section === "extensions" && (
        <Group title="Made by Saker" note="Only reviewed extensions can be installed. Colour themes, snippets and language packs live in Saker Editor's Extensions view.">
          {catalog.length === 0 && <Empty title="Nothing to install yet" />}
          {catalog.map((item) => {
            const id = String(item.id);
            const kind = String(item.kind || "plugin");
            const on = installed.includes(id);
            const blocked = item.installable === false;
            return (
              <Row key={id} icon={KIND_ICON[kind] ?? <Sparkles size={16} />}
                title={<><span>{String(item.name)}</span><Tag tone="muted">{KIND_LABEL[kind] ?? kind}</Tag>{on && <Tag tone="ok">Installed</Tag>}</>}
                meta={String(item.description || "")}>
                {blocked ? (
                  <span className="pg-tag is-muted" title="Needs GitHub sign-in to be set up on the server">Needs setup</span>
                ) : on ? (
                  <button type="button" className="set-btn" disabled={busy === id} onClick={() => void run(id, () => api.marketplaceUninstall(id), "Removed")}>Remove</button>
                ) : (
                  <button type="button" className="set-btn set-btn-primary" disabled={busy === id}
                    onClick={() => void run(id, async () => {
                      const r = await api.marketplaceInstall(id, projectId || undefined);
                      const applied = (r.materialized as { applied?: string[] } | undefined)?.applied;
                      if (applied?.length) setNote(`Added to the project: ${applied.join(", ")}`);
                    }, "Installed")}>
                    {busy === id ? "Installing…" : "Install"}
                  </button>
                )}
              </Row>
            );
          })}
        </Group>
      )}

      {section === "skills" && (
        <>
          {adding ? (
            <Group title="New skill">
              <form className="pg-form" onSubmit={onSaveSkill}>
                <label><span>Name <small>Lowercase, used as /name in the message bar</small></span>
                  <input autoFocus value={skillName} onChange={(e) => setSkillName(e.target.value.toLowerCase().replace(/[^a-z0-9-_]/g, "-"))}
                    placeholder="release-checklist" pattern="[a-z0-9][a-z0-9\-_]{1,63}" required />
                </label>
                <label>Instructions
                  <textarea className="is-code" rows={9} value={skillBody} onChange={(e) => setSkillBody(e.target.value)} required />
                </label>
                <div className="pg-form-actions">
                  <button type="button" className="set-btn" onClick={() => setAdding(false)}>Cancel</button>
                  <button type="submit" className="set-btn set-btn-primary" disabled={!projectId || !skillName.trim() || busy === "skill"}>Save skill</button>
                </div>
              </form>
            </Group>
          ) : null}
          <Group title="Built-in skills" action={!adding && <button type="button" className="set-btn" onClick={() => setAdding(true)} disabled={!projects.length}><Plus size={13} />New skill</button>}
            note="Type / in the message bar to use a skill. Your own skills are saved in the project under .saker/skills.">
            {skills.length === 0 && <Empty title="No skills yet" />}
            {skills.map((s) => (
              <Row key={String(s.id || s.name)} icon={<Wand2 size={16} />}
                title={<span className="pg-mono">{String(s.invoke || `/${s.name}`)}</span>}
                meta={String(s.description || "")} />
            ))}
          </Group>
        </>
      )}

      {section === "tools" && (
        <>
          {returnTo && (
            <div className="pg-alert apps-return" role="status">
              Connected apps work in Saker and Saker Code. <a href={returnTo} onClick={() => { try { sessionStorage.removeItem("saker_connect_return"); } catch { /* ignore */ } }}>Back to Saker</a>
            </div>
          )}
          <Group title="Apps" note={`${CONNECTOR_APPS.length} apps. Sign in once and both Saker and Saker Code can use them.`}>
            <input className="apps-search" type="search" value={appQuery} onChange={(e) => setAppQuery(e.target.value)}
              placeholder="Search apps, like Shopify or Vercel" aria-label="Search apps" />
            {groupConnectorApps(appQuery).map(({ category, apps }) => (
              <section key={category} className="apps-section">
                <h3 className="apps-category">{category}</h3>
                <ul className="apps-grid">
                  {apps.map((app) => {
                    const server = serverFor(app);
                    const signedIn = Boolean((server?.sign_in as { signed_in?: boolean } | null | undefined)?.signed_in);
                    return (
                      <li key={app.id} className="apps-card">
                        <span className="apps-icon"><BrandIcon brand={app.brand} size={22} /></span>
                        <span className="apps-main"><strong>{app.name}</strong><small>{app.blurb}</small>
                          {app.note && !signedIn && <small className="apps-note">{app.note}</small>}</span>
                        {signedIn
                          ? <span className="apps-on">Connected</span>
                          : <button type="button" className="set-btn set-btn-primary" disabled={!canUseMcp || busy === `app-${app.id}`} onClick={() => void connectApp(app)}>
                              {server ? "Sign in" : "Connect"}
                            </button>}
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
            {groupConnectorApps(appQuery).length === 0 && <p className="apps-empty">No app matches that. You can still add any MCP server below.</p>}
          </Group>
          {!canUseMcp && (
            <div className="pg-alert" role="status">
              {policy?.upgrade_message || "Tool servers come with the Pro plan and above."} <Link to="/app/settings/plans">See plans</Link>
            </div>
          )}
          {adding && (
            <Group title={editingId ? "Edit tool server" : "Add a tool server"}>
              <form className="pg-form" onSubmit={onSaveServer}>
                <div className="pg-form-row">
                  <label><span>Name <small>Letters, numbers, dashes</small></span>
                    <input autoFocus value={mcpName} onChange={(e) => setMcpName(e.target.value.replace(/[^A-Za-z0-9_-]/g, "-"))}
                      placeholder="linear" pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,39}" required />
                  </label>
                  <label>Connects through
                    <select value={mcpTransport} onChange={(e) => {
                      const t = e.target.value; setMcpTransport(t); setMcpKeys("");
                      setMcpTarget(t === "stdio" && stdioMode === "allowlist" ? (policy?.approved_commands[0] || "") : "");
                    }}>
                      <option value="http">A web address</option>
                      <option value="sse">A web address (older event-stream servers)</option>
                      {(stdioMode !== "off" || mcpTransport === "stdio") && <option value="stdio">A command on the server</option>}
                    </select>
                  </label>
                </div>
                {mcpTransport === "stdio" && stdioMode === "off" && (
                  <div className="pg-alert is-error" role="alert">Servers that run as a command are turned off on this Saker. Use a web address instead.</div>
                )}
                {mcpTransport === "stdio" && stdioMode === "allowlist" ? (
                  <label>Approved server
                    <select className="pg-mono" value={mcpTarget} onChange={(e) => setMcpTarget(e.target.value)} required>
                      {(policy?.approved_commands || []).length === 0 && <option value="">None approved yet</option>}
                      {(policy?.approved_commands || []).map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </label>
                ) : (
                  <label>{mcpTransport === "stdio" ? "Command" : "Address"}
                    <input className="pg-mono" value={mcpTarget} onChange={(e) => setMcpTarget(e.target.value)} required
                      placeholder={mcpTransport === "stdio" ? "npx -y @modelcontextprotocol/server-memory" : "https://mcp.example.com/mcp"} />
                  </label>
                )}
                <label><span>{mcpTransport === "stdio" ? "Environment variables" : "Headers"} <small>Optional, one per line. {editingId ? "Leave empty to keep the saved ones." : "Stored encrypted."}</small></span>
                  <textarea className="is-code" rows={3} value={mcpKeys} onChange={(e) => setMcpKeys(e.target.value)} autoComplete="off" spellCheck={false}
                    placeholder={mcpTransport === "stdio" ? "GITHUB_TOKEN=your-token" : "Authorization: Bearer your-key"} />
                </label>
                <div className="pg-form-actions">
                  <button type="button" className="set-btn" onClick={closeServerForm}>Cancel</button>
                  <button type="submit" className="set-btn set-btn-primary" disabled={busy === "add-mcp" || !canUseMcp}>
                    {busy === "add-mcp" ? "Connecting…" : editingId ? "Save and test" : "Add and test"}
                  </button>
                </div>
              </form>
            </Group>
          )}
          {clientFor && (
            <Group title="One more step to sign in">
              <form className="pg-form" onSubmit={(e) => {
                e.preventDefault();
                const target = clientFor;
                void run(`signin-${target.id}`, async () => {
                  await beginSignIn(target.id, { client_id: clientId.trim(), client_secret: clientSecret.trim() || undefined });
                  setClientFor(null); setClientId(""); setClientSecret("");
                });
              }}>
                <p className="pg-note">{clientFor.message}</p>
                <div className="pg-form-row">
                  <label>Client ID<input className="pg-mono" value={clientId} onChange={(e) => setClientId(e.target.value)} required autoComplete="off" /></label>
                  <label><span>Client secret <small>If the service gave you one</small></span>
                    <input className="pg-mono" type="password" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} autoComplete="off" />
                  </label>
                </div>
                <div className="pg-form-actions">
                  <button type="button" className="set-btn" onClick={() => setClientFor(null)}>Cancel</button>
                  <button type="submit" className="set-btn set-btn-primary" disabled={!clientId.trim()}>Continue to sign in</button>
                </div>
              </form>
            </Group>
          )}
          <Group title="Your tool servers" action={!adding && canUseMcp && <button type="button" className="set-btn" onClick={() => openServerForm()}><Plus size={13} />Add server</button>}
            note="Tool servers use the Model Context Protocol (MCP) to let agents reach databases, issue trackers and docs. Saker Work uses the same servers when you name them in a task. Keys stay on the server and are never shown again.">
            {servers.length === 0 && (
              <Empty icon={<Plug size={18} />} title="No tool servers yet" body="Connect a database, issue tracker or docs site so agents can use it."
                action={!adding && canUseMcp && <button type="button" className="set-btn set-btn-primary" onClick={() => openServerForm()}>Add server</button>} />
            )}
            {servers.map((s) => {
              const id = String(s.id);
              const tools = Array.isArray(s.tools) ? (s.tools as { name?: string }[]).map((t) => t.name).filter(Boolean) : [];
              const keyNames = Array.isArray(s.secret_names) ? (s.secret_names as string[]) : [];
              const status = String(s.status);
              const enabled = s.enabled !== false;
              const signIn = s.sign_in as { signed_in?: boolean } | null | undefined;
              const signedIn = Boolean(signIn?.signed_in);
              const needsSignIn = enabled && status === "needs_auth";
              const tag = !enabled ? <Tag tone="muted">Off</Tag>
                : status === "connected" ? <Tag tone="ok">Connected</Tag>
                : needsSignIn ? <Tag tone="warn">Needs sign-in</Tag>
                : <Tag tone="muted">Not connected</Tag>;
              const meta = [
                tools.length ? `${tools.length} tool${tools.length === 1 ? "" : "s"}: ${tools.join(", ")}` : String(s.command || s.url || ""),
                keyNames.length ? `Keys: ${keyNames.join(", ")}` : "",
                signedIn ? "Signed in" : "",
              ].filter(Boolean).join(" · ");
              return (
                <Row key={id} icon={<Plug size={16} />} title={<><span>{String(s.name)}</span>{tag}</>} meta={meta}>
                  {needsSignIn && canUseMcp && (
                    <button type="button" className="set-btn set-btn-primary" disabled={busy === `signin-${id}`}
                      onClick={() => void run(`signin-${id}`, () => beginSignIn(id))}>
                      <LogIn size={13} />{busy === `signin-${id}` ? "Opening…" : "Sign in"}
                    </button>
                  )}
                  {enabled && !needsSignIn && (
                    <button type="button" className="set-btn" disabled={busy === id || !canUseMcp}
                      onClick={() => void run(id, async () => {
                        const r = await api.probeMcpServer(id);
                        setNote(r.status === "needs_auth" ? "This server needs you to sign in." : String(r.note || ""));
                      })}>
                      {busy === id ? "Testing…" : "Test"}
                    </button>
                  )}
                  {signedIn && (
                    <button type="button" className="set-btn" disabled={busy === id}
                      onClick={() => void run(id, () => api.signOutMcpServer(id), "Signed out")}>
                      Sign out
                    </button>
                  )}
                  <button type="button" className="set-btn" disabled={busy === id || (!enabled && !canUseMcp)}
                    onClick={() => void run(id, () => api.updateMcpServer(id, { enabled: !enabled }), enabled ? "Turned off" : "Turned on")}>
                    {enabled ? "Turn off" : "Turn on"}
                  </button>
                  {canUseMcp && <button type="button" className="set-btn" onClick={() => openServerForm(s)}>Edit</button>}
                  <button type="button" className="set-btn set-btn-danger" aria-label={`Remove ${String(s.name)}`}
                    onClick={() => void confirm({ title: `Remove ${String(s.name)}?`, confirmLabel: "Remove", danger: true })
                      .then((yes) => { if (yes) void run(id, () => api.deleteMcpServer(id), "Removed"); })}>
                    <Trash2 size={14} />
                  </button>
                </Row>
              );
            })}
          </Group>
        </>
      )}

      {section === "environments" && <EnvironmentsPanel />}

      {section === "rules" && (
        projects.length === 0 ? (
          <div className="pg-rows"><Empty icon={<BookText size={18} />} title="Create a project first" body="Rules belong to a project."
            action={<Link className="set-btn set-btn-primary" to="/app/projects">Go to Projects</Link>} /></div>
        ) : (
          <Group title="Rules for this project" note="Every agent and chat in this project follows these. Saker also reads AGENTS.md and CLAUDE.md if the project has them.">
            <form className="pg-form" onSubmit={(e) => { e.preventDefault(); void run("rules", () => api.saveProjectRules(projectId, rules), "Rules saved"); }}>
              <textarea className="is-code" rows={14} value={rules} onChange={(e) => setRules(e.target.value)} disabled={!rulesLoaded}
                placeholder={"# How we work\n- Use TypeScript strict mode\n- Every change needs a test\n- Never edit generated files in /dist"} />
              <div className="pg-form-actions">
                <button type="submit" className="set-btn set-btn-primary" disabled={busy === "rules" || !rulesLoaded}>{busy === "rules" ? "Saving…" : "Save rules"}</button>
              </div>
            </form>
          </Group>
        )
      )}
    </Page>
  );
}
