import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Boxes,
  Cable,
  CreditCard,
  Gauge,
  Github,
  KeyRound,
  Monitor,
  Package,
  Shield,
  Sparkles,
  User,
  Wand2,
  Bell,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";

const SECTIONS = [
  { id: "general", label: "General", icon: Monitor },
  { id: "account", label: "Account", icon: User },
  { id: "models", label: "Models", icon: Sparkles },
  { id: "plans", label: "Plans & billing", icon: CreditCard },
  { id: "usage", label: "Usage", icon: Gauge },
  { id: "skills", label: "Skills", icon: Wand2 },
  { id: "marketplace", label: "Marketplace", icon: Package },
  { id: "mcp", label: "MCP & connectors", icon: Cable },
  { id: "github", label: "GitHub", icon: Github },
  { id: "security", label: "Security & privacy", icon: Shield },
  { id: "sessions", label: "Sessions", icon: KeyRound },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "desktop", label: "Desktop", icon: Boxes },
] as const;

type SectionId = (typeof SECTIONS)[number]["id"];

export default function Settings() {
  const { section } = useParams();
  const nav = useNavigate();
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const active = (SECTIONS.find((s) => s.id === section)?.id || "general") as SectionId;

  const [models, setModels] = useState<{ id: string; name: string; provider: string; configured: boolean; roles: string[] }[]>([]);
  const [credits, setCredits] = useState<Record<string, unknown> | null>(null);
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [plans, setPlans] = useState<Record<string, unknown>[]>([]);
  const [catalog, setCatalog] = useState<Record<string, unknown>[]>([]);
  const [installed, setInstalled] = useState<string[]>([]);
  const [skills, setSkills] = useState<Record<string, unknown>[]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [projectId, setProjectId] = useState("");
  const [skillName, setSkillName] = useState("");
  const [skillBody, setSkillBody] = useState("> Describe the workflow.\n\n## Steps\n1. Inspect\n2. Edit\n3. Verify\n");
  const [gh, setGh] = useState<Record<string, unknown> | null>(null);
  const [repos, setRepos] = useState<{ full_name: string; default_branch: string }[]>([]);
  const [privacyMode, setPrivacyMode] = useState(true);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void api.models().then((m) => setModels(m.models));
    void api.credits().then(setCredits).catch(() => setCredits(null));
    void api.usage().then(setUsage).catch(() => setUsage(null));
    void api.plans().then((p) => setPlans(p.plans));
    void api.marketplaceCatalog().then((c) => setCatalog(c.items));
    void api.marketplaceInstalled().then((i) => setInstalled(i.installed)).catch(() => setInstalled([]));
    void api.bundledSkills().then((s) => setSkills(s.skills));
    void api.projects().then((p) => {
      setProjects(p);
      if (p[0]) setProjectId(p[0].id);
    });
    void api.githubStatus().then(setGh).catch(() => setGh(null));
  }, []);

  useEffect(() => {
    if (!projectId) return;
    void api.projectSkills(projectId).then((s) => setSkills(s.skills)).catch(() => undefined);
  }, [projectId]);

  const title = useMemo(() => SECTIONS.find((s) => s.id === active)?.label || "Settings", [active]);

  async function checkout(plan: string) {
    setError("");
    setMessage("");
    try {
      const res = await api.checkout(plan);
      setMessage(JSON.stringify(res));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed");
    }
  }

  async function installPlugin(id: string) {
    setError("");
    try {
      await api.marketplaceInstall(id);
      const i = await api.marketplaceInstalled();
      setInstalled(i.installed);
      setMessage(`Installed ${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Install failed");
    }
  }

  async function uninstallPlugin(id: string) {
    await api.marketplaceUninstall(id);
    const i = await api.marketplaceInstalled();
    setInstalled(i.installed);
  }

  async function saveSkill(e: FormEvent) {
    e.preventDefault();
    if (!projectId) return;
    setError("");
    try {
      await api.createProjectSkill(projectId, skillName, skillBody);
      const s = await api.projectSkills(projectId);
      setSkills(s.skills);
      setMessage(`Saved skill ${skillName}`);
      setSkillName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save skill");
    }
  }

  return (
    <div className="settings-shell">
      <aside className="settings-rail">
        <h2>Settings</h2>
        <nav>
          {SECTIONS.map((s) => (
            <button
              key={s.id}
              type="button"
              className={active === s.id ? "rail-link active" : "rail-link"}
              onClick={() => nav(`/app/settings/${s.id}`)}
            >
              <s.icon size={16} />
              <span>{s.label}</span>
            </button>
          ))}
        </nav>
        <Link className="muted" to="/app">← Back to app</Link>
      </aside>
      <section className="settings-main">
        <header className="app-page-head">
          <div>
            <h1>{title}</h1>
            <p className="muted">Enterprise-style settings surface covering models, plans, usage, skills, marketplace, and security.</p>
          </div>
        </header>
        {error && <p className="error">{error}</p>}
        {message && <p className="banner-ok">{message}</p>}

        {active === "general" && (
          <div className="panel settings-panel">
            <h3>Appearance</h3>
            <p className="muted">Theme applies across marketing, `/app`, Agent, and IDE.</p>
            <button type="button" onClick={toggle}>Switch to {theme === "dark" ? "light" : "dark"}</button>
            <h3>Product surfaces</h3>
            <ul>
              <li><Link to="/app/agents">Kernel Agent</Link></li>
              <li><Link to="/app/projects">Projects / IDE</Link></li>
              <li><Link to="/app/chat">Chat</Link></li>
              <li><Link to="/download">Desktop downloads</Link></li>
            </ul>
          </div>
        )}

        {active === "account" && (
          <div className="panel settings-panel">
            <h3>Profile</h3>
            <p><strong>{user?.name || "—"}</strong></p>
            <p>{user?.email}</p>
            <p className="muted">Plan: {user?.plan} · Email verified: {String(user?.email_verified)}</p>
            <button type="button" onClick={() => void logout()}>Log out</button>
          </div>
        )}

        {active === "models" && (
          <div className="panel settings-panel">
            <h3>Model gateway</h3>
            <p className="muted">Providers are configured with server-side API keys. Unconfigured models stay unavailable — never pretended live.</p>
            <div className="plan-grid">
              {models.map((m) => (
                <div key={m.id} className="plan-card">
                  <h3>{m.name}</h3>
                  <p className="muted">{m.provider} · {m.id}</p>
                  <span className="status-pill">{m.configured ? "configured" : "unavailable"}</span>
                  <p className="muted">Roles: {(m.roles || []).join(", ") || "—"}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {active === "plans" && (
          <div className="panel settings-panel">
            <h3>Plans & billing</h3>
            <p className="muted">Individual: Free / Pro / Max. Business: Team / Enterprise. Checkout fails closed without a merchant provider.</p>
            <div className="plan-grid">
              {plans.map((p) => (
                <div key={String(p.code)} className="plan-card">
                  <h3>{String(p.name)}</h3>
                  <p className="muted">{String(p.tagline)}</p>
                  <button type="button" onClick={() => void checkout(String(p.code))}>Checkout {String(p.name)}</button>
                </div>
              ))}
            </div>
            <Link to="/pricing">Open public pricing & feature matrix →</Link>
          </div>
        )}

        {active === "usage" && (
          <div className="panel settings-panel">
            <h3>Credits wallet</h3>
            <pre>{JSON.stringify(credits, null, 2)}</pre>
            <h3>Token usage</h3>
            <pre>{JSON.stringify(usage, null, 2)}</pre>
            <Link to="/app/usage">Full ledger →</Link>
          </div>
        )}

        {active === "skills" && (
          <div className="panel settings-panel">
            <h3>Skills</h3>
            <p className="muted">Bundled skills plus project skills in <code>.kernel/skills/*/SKILL.md</code> (Claude Code–style skill packs, Kernel-native).</p>
            <label>
              Project
              <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <ul>
              {skills.map((s) => (
                <li key={String(s.id)}>
                  <strong>{String(s.invoke || s.name)}</strong> — {String(s.description)} <span className="muted">({String(s.source)})</span>
                </li>
              ))}
            </ul>
            <form className="form-stack" onSubmit={saveSkill}>
              <h4>Create project skill</h4>
              <input placeholder="skill-name" value={skillName} onChange={(e) => setSkillName(e.target.value)} required />
              <textarea rows={8} value={skillBody} onChange={(e) => setSkillBody(e.target.value)} required />
              <button className="primary" type="submit">Save SKILL.md</button>
            </form>
          </div>
        )}

        {active === "marketplace" && (
          <div className="panel settings-panel">
            <h3>Marketplace</h3>
            <p className="muted">First-party Kernel catalog. Third-party Open VSX–style extension fleets require supply-chain review before we claim parity.</p>
            <div className="plan-grid">
              {catalog.map((item) => {
                const id = String(item.id);
                const on = installed.includes(id);
                return (
                  <div key={id} className="plan-card">
                    <h3>{String(item.name)}</h3>
                    <p className="muted">{String(item.kind)} · {String(item.publisher)} · v{String(item.version)}</p>
                    <p>{String(item.description)}</p>
                    <span className="status-pill">{item.verified ? "verified" : "unverified"}</span>
                    {on ? (
                      <button type="button" onClick={() => void uninstallPlugin(id)}>Uninstall</button>
                    ) : (
                      <button className="primary" type="button" disabled={!item.installable} onClick={() => void installPlugin(id)}>
                        {item.installable ? "Install" : "Blocked"}
                      </button>
                    )}
                    {item.note ? <p className="muted">{String(item.note)}</p> : null}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {active === "mcp" && (
          <div className="panel settings-panel">
            <h3>MCP & connectors</h3>
            <p className="muted">MCP servers extend agents with external tools. Connectors that need secrets stay server-side. GitHub MCP installs only after OAuth is configured.</p>
            <ul>
              {catalog.filter((c) => c.kind === "mcp").map((c) => (
                <li key={String(c.id)}>{String(c.name)} — {String(c.description)}</li>
              ))}
            </ul>
          </div>
        )}

        {active === "github" && (
          <div className="panel settings-panel">
            <h3>GitHub</h3>
            <p className="muted">Tokens never return to the browser. Live import requires OAuth app credentials.</p>
            <pre>{JSON.stringify(gh, null, 2)}</pre>
            <div className="cta-row">
              <button className="primary" type="button" onClick={() => void api.githubConnect().then((r) => { window.location.href = r.authorize_url; }).catch((e) => setError(e.message))}>Connect GitHub</button>
              <button type="button" onClick={() => void api.githubRepos().then((r) => setRepos(r.repos)).catch((e) => setError(e.message))}>List repos</button>
            </div>
            <ul>
              {repos.map((r) => (
                <li key={r.full_name}>
                  {r.full_name}{" "}
                  <button type="button" onClick={() => void api.githubImport(r.full_name, r.default_branch).then((res) => setMessage(`Imported ${res.imported_files} files`)).catch((e) => setError(e.message))}>Import</button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {active === "security" && (
          <div className="panel settings-panel">
            <h3>Security & privacy</h3>
            <label className="check-row">
              <input type="checkbox" checked={privacyMode} onChange={(e) => setPrivacyMode(e.target.checked)} />
              <span>Privacy mode — do not use my code to train Kernel or third-party models (policy preference; enforce in contracts when hosted).</span>
            </label>
            <ul>
              <li>httpOnly session cookies + CSRF on mutating routes</li>
              <li>Sandbox fail-closed without Docker</li>
              <li>Provider keys only in server env</li>
              <li>Credit ledger with idempotent debits</li>
            </ul>
            <Link to="/security">Public security page →</Link>
          </div>
        )}

        {active === "sessions" && (
          <div className="panel settings-panel">
            <h3>Sessions</h3>
            <p className="muted">Active browser session is cookie-backed. Logout revokes the current session token.</p>
            <button type="button" onClick={() => void logout()}>Sign out this device</button>
          </div>
        )}

        {active === "notifications" && (
          <div className="panel settings-panel">
            <h3>Notifications</h3>
            <p className="muted">Cloud task completion notifications will use email/desktop when SMTP and desktop notification plugins are configured. No fake delivery.</p>
            <label className="check-row"><input type="checkbox" disabled /> Email when agent completes (requires SMTP)</label>
            <label className="check-row"><input type="checkbox" disabled /> Desktop notification (Tauri plugin)</label>
          </div>
        )}

        {active === "desktop" && (
          <div className="panel settings-panel">
            <h3>Desktop</h3>
            <p className="muted">Tauri 2 Windows scaffold is in-repo. Installer links stay disabled until Rust builds produce verified artifacts with checksums.</p>
            <Link to="/download"><button className="primary" type="button">Open download page</button></Link>
          </div>
        )}
      </section>
    </div>
  );
}
