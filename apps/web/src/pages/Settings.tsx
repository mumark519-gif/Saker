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
  { id: "teams", label: "Teams & organizations", icon: Boxes },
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
  const [notifyEmail, setNotifyEmail] = useState(false);
  const [notifyDesktop, setNotifyDesktop] = useState(false);
  const [billingHistory, setBillingHistory] = useState<Record<string, unknown>[]>([]);
  const [mcpServers, setMcpServers] = useState<Record<string, unknown>[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [organizations, setOrganizations] = useState<{ id: string; name: string; role: string; seat_limit: number }[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [organizationMembers, setOrganizationMembers] = useState<{ email: string; role: string; status: string }[]>([]);
  const [organizationName, setOrganizationName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");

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
    void api.getPreferences().then((p) => {
      setPrivacyMode(p.data.privacy_mode !== false);
      setNotifyEmail(Boolean(p.data.notify_email));
      setNotifyDesktop(Boolean(p.data.notify_desktop));
    }).catch(() => undefined);
    void api.billingHistory().then((h) => setBillingHistory(h.events || [])).catch(() => undefined);
    void api.mcpServers().then((r) => setMcpServers((r.servers as Record<string, unknown>[]) || [])).catch(() => setMcpServers([]));
  }, []);

  useEffect(() => {
    if (!projectId) return;
    void api.projectSkills(projectId).then((s) => setSkills(s.skills)).catch(() => undefined);
  }, [projectId]);

  useEffect(() => {
    void api.organizations().then((r) => {
      setOrganizations(r.organizations);
      if (!organizationId && r.organizations[0]) setOrganizationId(r.organizations[0].id);
    }).catch(() => setOrganizations([]));
  }, []);

  useEffect(() => {
    if (!organizationId) return;
    void api.organizationMembers(organizationId).then((r) => setOrganizationMembers(r.members)).catch(() => setOrganizationMembers([]));
  }, [organizationId]);

  const title = useMemo(() => SECTIONS.find((s) => s.id === active)?.label || "Settings", [active]);

  async function checkout(plan: string) {
    setError("");
    setMessage("");
    try {
      const res = await api.checkout(plan);
      const url = typeof res.checkout_url === "string" ? res.checkout_url : "";
      if (url) {
        window.location.assign(url);
        return;
      }
      setMessage(
        typeof res.message === "string"
          ? res.message
          : "Checkout session created but no redirect URL (provider may be misconfigured).",
      );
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
              <li><Link to="/app/chat">Agents Window (web)</Link></li>
              <li><Link to="/app/agents">Background agents</Link></li>
              <li><Link to="/app/projects">Projects</Link></li>
              <li><Link to="/download">Falcon Build IDE (desktop)</Link></li>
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
            <div className="dash-grid">
              <div className="panel">
                <h4>Balance</h4>
                <p style={{ fontSize: "1.4rem", margin: 0 }}>{String(credits?.balance ?? "—")}</p>
                <p className="muted">Monthly grant {String(credits?.monthly_grant ?? "—")} · plan {String(credits?.plan ?? user?.plan ?? "—")}</p>
              </div>
              <div className="panel">
                <h4>Tokens</h4>
                <p className="muted">In: {String(usage?.tokens_in ?? 0)}</p>
                <p className="muted">Out: {String(usage?.tokens_out ?? 0)}</p>
              </div>
            </div>
            <h3>Billing history</h3>
            {billingHistory.length === 0 && <p className="muted">No billing events yet.</p>}
            <ul>
              {billingHistory.slice(0, 12).map((e) => (
                <li key={String(e.id)}>
                  {String(e.kind)} · {String(e.provider)} · {String(e.amount_cents || 0)}¢ · {String(e.created_at || "")}
                </li>
              ))}
            </ul>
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
            <p className="muted">First-party Falcon Build catalog. Third-party Open VSX–style extension fleets require supply-chain review before we claim parity.</p>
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
            <p className="muted">
              Live MCP servers from your account. Catalog MCP plugins still require install from Marketplace / Customize.
              Secrets stay server-side.
            </p>
            <h4>Connected servers</h4>
            {mcpServers.length === 0 && <p className="muted">No MCP servers configured yet. Add them in Customize.</p>}
            <ul>
              {mcpServers.map((s) => (
                <li key={String(s.id)}>
                  {String(s.name)} · {String(s.transport)} · {String(s.status)} · tools {(s.tools as unknown[] | undefined)?.length || 0}
                </li>
              ))}
            </ul>
            <h4>Catalog MCP</h4>
            <ul>
              {catalog.filter((c) => c.kind === "mcp").map((c) => (
                <li key={String(c.id)}>{String(c.name)} — {String(c.description)}</li>
              ))}
            </ul>
            <Link to="/app/customize">Open Customize hub →</Link>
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
              <input
                type="checkbox"
                checked={privacyMode}
                onChange={(e) => {
                  const next = e.target.checked;
                  setPrivacyMode(next);
                  void api
                    .putPreferences({ privacy_mode: next })
                    .then(() => setMessage("Privacy preference saved"))
                    .catch((err) => setError(err.message));
                }}
              />
              <span>Privacy mode — do not use my code to train Falcon or third-party models (policy preference; enforce in contracts when hosted).</span>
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
            <p className="muted">Preferences are saved. Delivery stays off until SMTP / desktop plugins are configured — no fake delivery.</p>
            <label className="check-row">
              <input
                type="checkbox"
                checked={notifyEmail}
                onChange={(e) => {
                  const next = e.target.checked;
                  setNotifyEmail(next);
                  void api.putPreferences({ notify_email: next }).catch((err) => setError(err.message));
                }}
              />
              Email when agent completes (requires SMTP)
            </label>
            <label className="check-row">
              <input
                type="checkbox"
                checked={notifyDesktop}
                onChange={(e) => {
                  const next = e.target.checked;
                  setNotifyDesktop(next);
                  void api.putPreferences({ notify_desktop: next }).catch((err) => setError(err.message));
                }}
              />
              Desktop notification preference (Tauri)
            </label>
          </div>
        )}

        {active === "teams" && (
          <div className="panel settings-panel">
            <h3>Teams & organizations</h3>
            <p className="muted">Create a team, manage seats, and export organization audit logs. SSO remains provider-configured until an Identity Provider is connected.</p>
            <form className="form-stack" onSubmit={(e) => {
              e.preventDefault();
              void api.createOrganization(organizationName).then((org) => {
                setOrganizationName("");
                setOrganizationId(org.id);
                setMessage(`Created ${org.name}`);
                return api.organizations();
              }).then((r) => setOrganizations(r.organizations)).catch((err) => setError(err instanceof Error ? err.message : "Create failed"));
            }}>
              <h4>New organization</h4>
              <input value={organizationName} onChange={(e) => setOrganizationName(e.target.value)} placeholder="Engineering" required />
              <button className="primary" type="submit">Create organization</button>
            </form>
            {organizations.length > 0 && (
              <>
                <label>
                  Organization
                  <select value={organizationId} onChange={(e) => setOrganizationId(e.target.value)}>
                    {organizations.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
                  </select>
                </label>
                <div className="cta-row">
                  <input value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="member@company.com" type="email" />
                  <button type="button" className="primary" onClick={() => void api.addOrganizationMember(organizationId, inviteEmail).then(() => {
                    setInviteEmail("");
                    setMessage("Member added");
                    return api.organizationMembers(organizationId);
                  }).then((r) => setOrganizationMembers(r.members)).catch((err) => setError(err instanceof Error ? err.message : "Invite failed"))}>Add member</button>
                  <a href={`/api/organizations/${organizationId}/audit.csv`}><button type="button">Export audit CSV</button></a>
                </div>
                <ul>
                  {organizationMembers.map((member) => (
                    <li key={member.email}><strong>{member.email}</strong> · {member.role} · {member.status}</li>
                  ))}
                </ul>
              </>
            )}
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
