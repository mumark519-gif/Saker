import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";

type Tab = "plugins" | "skills" | "mcp" | "rules";

export default function CustomizePage() {
  const [tab, setTab] = useState<Tab>("plugins");
  const [catalog, setCatalog] = useState<Record<string, unknown>[]>([]);
  const [installed, setInstalled] = useState<string[]>([]);
  const [skills, setSkills] = useState<Record<string, unknown>[]>([]);
  const [servers, setServers] = useState<Record<string, unknown>[]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [projectId, setProjectId] = useState("");
  const [rules, setRules] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [mcpName, setMcpName] = useState("");
  const [mcpCmd, setMcpCmd] = useState("");
  const [mcpTransport, setMcpTransport] = useState("stdio");
  const [skillName, setSkillName] = useState("");
  const [skillBody, setSkillBody] = useState("> Describe the skill.\n\n## Steps\n1. …\n");

  async function refresh() {
    const [c, i, s, m, p] = await Promise.all([
      api.marketplaceCatalog(),
      api.marketplaceInstalled(),
      api.bundledSkills(),
      api.mcpServers().catch(() => ({ servers: [] })),
      api.projects().catch(() => []),
    ]);
    setCatalog(c.items || []);
    setInstalled(i.installed || []);
    setSkills(s.skills || []);
    setServers(m.servers || []);
    setProjects(p);
    if (!projectId && p[0]) setProjectId(p[0].id);
  }

  useEffect(() => {
    void refresh().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  useEffect(() => {
    if (!projectId || tab !== "rules") return;
    void api
      .projectRules(projectId)
      .then((r) => setRules(r.content || ""))
      .catch(() => setRules(""));
  }, [projectId, tab]);

  async function onCreateMcp(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const body: Record<string, unknown> = { name: mcpName, transport: mcpTransport };
      if (mcpTransport === "stdio") body.command = mcpCmd || undefined;
      else body.url = mcpCmd || undefined;
      await api.createMcpServer(body);
      setMcpName("");
      setMcpCmd("");
      setNote("MCP server saved. Use Probe to run a live handshake and list tools.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  }

  async function onSaveRules(e: FormEvent) {
    e.preventDefault();
    if (!projectId) return;
    setError("");
    try {
      await api.saveProjectRules(projectId, rules);
      setNote("Saved .kernel/rules.md — injected into Agent + IDE prompts.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  }

  return (
    <div className="app-page customize-page">
      <header className="app-page-head">
        <div>
          <p className="eyebrow">Customize</p>
          <h1>Extend Kernel</h1>
          <p className="muted">Plugins, skills, MCP, and rules — Kernel Customize hub with real install side-effects.</p>
        </div>
        <Link to="/app/settings/general"><button type="button">All settings</button></Link>
      </header>

      <div className="k-tabs">
        {(["plugins", "skills", "mcp", "rules"] as Tab[]).map((t) => (
          <button key={t} type="button" className={tab === t ? "active" : ""} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>

      {error && <p className="error">{error}</p>}
      {note && <p className="banner-ok">{note}</p>}

      {tab === "plugins" && (
        <>
          <label className="muted micro">Materialize into project
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
              <option value="">Install flag only</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <div className="model-grid">
            {catalog.map((item) => {
              const id = String(item.id);
              const on = installed.includes(id);
              return (
                <div key={id} className="model-card">
                  <div className="model-card-top">
                    <span className="status-pill">{String(item.kind || "plugin")}</span>
                    <span className={`status-pill ${on ? "ok" : ""}`}>{on ? "installed" : "available"}</span>
                  </div>
                  <h3>{String(item.name)}</h3>
                  <p className="muted">{String(item.description || "")}</p>
                  <button
                    type="button"
                    className={on ? "" : "primary"}
                    disabled={item.installable === false}
                    onClick={() =>
                      void (on ? api.marketplaceUninstall(id) : api.marketplaceInstall(id, projectId || undefined))
                        .then((r) => {
                          const mat = r.materialized as { applied?: string[] } | undefined;
                          if (mat?.applied?.length) setNote(`Applied: ${mat.applied.join(", ")}`);
                          return refresh();
                        })
                        .catch((e) => setError(e.message))
                    }
                  >
                    {item.installable === false ? "Not installable" : on ? "Uninstall" : "Install"}
                  </button>
                </div>
              );
            })}
          </div>
        </>
      )}

      {tab === "skills" && (
        <div className="customize-split">
          <form
            className="panel-card form-stack"
            onSubmit={(e) => {
              e.preventDefault();
              if (!projectId || !skillName.trim()) {
                setError("Pick a project and skill name");
                return;
              }
              void api
                .createProjectSkill(projectId, skillName.trim(), skillBody)
                .then(() => {
                  setNote(`Saved .kernel/skills/${skillName.trim()}/SKILL.md — invoke with /${skillName.trim()}`);
                  setSkillName("");
                  return refresh();
                })
                .catch((err) => setError(err instanceof Error ? err.message : "Skill save failed"));
            }}
          >
            <h3>New project skill</h3>
            <label>Project
              <select value={projectId} onChange={(e) => setProjectId(e.target.value)} required>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <label>Name<input value={skillName} onChange={(e) => setSkillName(e.target.value)} placeholder="refactor-api" pattern="[a-z0-9][a-z0-9\-_]{1,63}" required /></label>
            <label>SKILL.md<textarea rows={8} value={skillBody} onChange={(e) => setSkillBody(e.target.value)} required /></label>
            <button className="primary" type="submit" disabled={!projects.length}>Save skill</button>
          </form>
          <div className="model-grid">
            {skills.map((s) => (
              <div key={String(s.id || s.name)} className="model-card">
                <h3>{String(s.invoke || s.name)}</h3>
                <p className="muted">{String(s.description || s.path || "SKILL.md")}</p>
              </div>
            ))}
            {skills.length === 0 && <p className="muted">No bundled skills returned.</p>}
            <p className="muted micro">Type slash skills in the composer — e.g. <code>/plan</code>, <code>/code-review</code>.</p>
          </div>
        </div>
      )}

      {tab === "mcp" && (
        <div className="customize-split">
          <form className="panel-card form-stack" onSubmit={onCreateMcp}>
            <h3>Add MCP server</h3>
            <label>Name<input value={mcpName} onChange={(e) => setMcpName(e.target.value)} required /></label>
            <label>Transport
              <select value={mcpTransport} onChange={(e) => setMcpTransport(e.target.value)}>
                <option value="stdio">stdio</option>
                <option value="sse">sse</option>
                <option value="http">http</option>
              </select>
            </label>
            <label>Command / URL<input value={mcpCmd} onChange={(e) => setMcpCmd(e.target.value)} placeholder="npx -y @modelcontextprotocol/server-…" /></label>
            <button className="primary" type="submit">Save server</button>
          </form>
          <div className="model-grid">
            {servers.map((s) => (
              <div key={String(s.id)} className="model-card">
                <div className="model-card-top">
                  <span className="status-pill">{String(s.transport)}</span>
                  <span className="status-pill">{String(s.status)}</span>
                </div>
                <h3>{String(s.name)}</h3>
                <p className="muted">{String(s.command || s.url || "")}</p>
                {Array.isArray(s.tools) && s.tools.length > 0 ? (
                  <p className="muted micro">
                    Tools: {(s.tools as { name?: string }[]).map((t) => t.name).filter(Boolean).join(", ")}
                  </p>
                ) : null}
                <div className="cta-row">
                  <button type="button" onClick={() => void api.probeMcpServer(String(s.id)).then((r) => setNote(String(r.note || r.status))).then(refresh)}>Probe</button>
                  <button type="button" className="danger" onClick={() => void api.deleteMcpServer(String(s.id)).then(refresh)}>Delete</button>
                </div>
              </div>
            ))}
            {servers.length === 0 && <p className="muted">No MCP servers configured.</p>}
          </div>
        </div>
      )}

      {tab === "rules" && (
        <form className="panel-card form-stack" onSubmit={onSaveRules}>
          <h3>Project rules</h3>
          <p className="muted">Loads <code>.kernel/rules.md</code>, <code>AGENTS.md</code>, <code>CLAUDE.md</code>, and <code>.cursor/rules</code>.</p>
          <label>Project
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)} required>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          {!projects.length ? (
            <Link to="/app/projects"><button type="button" className="primary">Create a project</button></Link>
          ) : (
            <>
              <textarea rows={14} value={rules} onChange={(e) => setRules(e.target.value)} placeholder="# Rules…" />
              <button className="primary" type="submit">Save rules</button>
            </>
          )}
        </form>
      )}
    </div>
  );
}
