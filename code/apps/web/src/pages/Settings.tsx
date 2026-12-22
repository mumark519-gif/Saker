import { inStoreApp, STORE_APP_PLAN_NOTE } from "../lib/storeApp";
import { ShieldCheck } from "lucide-react";
import { useOnReturn } from "../lib/onReturn";
import { openWork } from "../lib/sharedSignIn";
import { useIdeDialog } from "../ide/useIdeDialog";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { showChosen } from "../lib/showChosen";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BRAND, planLabel } from "../brand";
import UsageBars from "../components/UsageBars";
import type { UsageStatus } from "../lib/usage";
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
  Users,
  Brain,
} from "lucide-react";
import type React from "react";
import { api, type SecurityCenterData, type ProviderKey } from "../lib/api";
import { friendlyError } from "../lib/friendlyError";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { applyReadingPrefs, readingPrefs, type ChatFont, type TextSize } from "../lib/readingPrefs";

const SECTIONS = [
  { id: "general", label: "General", icon: Monitor, group: "You" },
  { id: "account", label: "Account", icon: User, group: "You" },
  { id: "notifications", label: "Notifications", icon: Bell, group: "You" },
  { id: "memory", label: "Memory", icon: Brain, group: "You" },
  { id: "security", label: "Privacy", icon: Shield, group: "You" },
  { id: "sessions", label: "Sessions", icon: KeyRound, group: "You" },
  { id: "models", label: "Models", icon: Sparkles, group: "Saker Code" },
  { id: "skills", label: "Skills", icon: Wand2, group: "Saker Code" },
  { id: "marketplace", label: "Extensions", icon: Package, group: "Saker Code" },
  { id: "mcp", label: "MCP servers", icon: Cable, group: "Saker Code" },
  { id: "github", label: "GitHub", icon: Github, group: "Saker Code" },
  ...(BRAND.desktopApp ? [{ id: "desktop", label: "Desktop app", icon: Boxes, group: "Saker Code" }] : []),
  { id: "plans", label: "Plans and billing", icon: CreditCard, group: "Billing" },
  { id: "usage", label: "Usage", icon: Gauge, group: "Billing" },
  { id: "teams", label: "Teams", icon: Users, group: "Billing" },
] as const;
// Names people type or old links use.
const ALSO: Record<string, string> = { billing: "plans", plan: "plans", privacy: "security", extensions: "marketplace", appearance: "general", tools: "mcp" };
const GROUPS = ["You", "Saker Code", "Billing"] as const;
const PROVIDER_NAMES: Record<string, string> = { anthropic: "Anthropic", openai: "OpenAI", google: "Google" };

function Row({ label, hint, children }: { label: React.ReactNode; hint?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="set-row">
      <div className="set-row-text"><span className="set-row-label">{label}</span>{hint ? <span className="set-row-hint">{hint}</span> : null}</div>
      {children ? <div className="set-row-control">{children}</div> : null}
    </div>
  );
}
function Group({ title, children, note }: { title?: string; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <section className="set-group">
      {title && <h3>{title}</h3>}
      <div className="set-group-rows">{children}</div>
      {note ? <p className="set-note">{note}</p> : null}
    </section>
  );
}
function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} className="set-switch" disabled={disabled} onClick={() => onChange(!checked)}><span /></button>;
}

type SectionId = (typeof SECTIONS)[number]["id"];

export default function Settings() {
  const { section } = useParams();
  const navRef = useRef<HTMLElement>(null);
  useEffect(() => { showChosen(navRef.current, '[aria-current="page"]'); }, [section]);
  const nav = useNavigate();
  const { user, logout, refresh } = useAuth();
  const { pref, setPref } = useTheme();
  const active = (SECTIONS.find((s) => s.id === (ALSO[section || ""] || section))?.id || "general") as SectionId;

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
  const [emailAvailable, setEmailAvailable] = useState(true);
  const [notifyDesktop, setNotifyDesktop] = useState(false);
  const [billingHistory, setBillingHistory] = useState<Record<string, unknown>[]>([]);
  const [yearly, setYearly] = useState(false);
  const [sub, setSub] = useState<Record<string, unknown> | null>(null);
  const [billingBusy, setBillingBusy] = useState("");
  useOnReturn(() => { setBillingBusy(""); void refreshBilling(); });
  const billingDialog = useIdeDialog();
  const [ledger, setLedger] = useState<Record<string, unknown>[]>([]);
  const [mcpServers, setMcpServers] = useState<Record<string, unknown>[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [organizations, setOrganizations] = useState<{ id: string; name: string; role: string; seat_limit: number; status?: "active" | "invited" }[]>([]);
  const [organizationId, setOrganizationId] = useState("");
  const [organizationMembers, setOrganizationMembers] = useState<{ email: string; role: string; status: string }[]>([]);
  const [organizationName, setOrganizationName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");

  // Back from connecting GitHub: return to where the person started (e.g. the repo picker).
  useEffect(() => {
    if (!window.location.search.includes("github=connected")) return;
    let back: string | null = null;
    try { back = sessionStorage.getItem("saker_after_github"); sessionStorage.removeItem("saker_after_github"); } catch { /* storage unavailable */ }
    if (back && back.startsWith("/app")) nav(back.includes("?") ? `${back}&repo=pick` : `${back}?repo=pick`, { replace: true });
  }, [nav]);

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
      setEmailAvailable(p.email_available !== false);
      setNotifyDesktop(Boolean(p.data.notify_desktop));
    }).catch(() => undefined);
    void api.billingHistory().then((h) => setBillingHistory(h.events || [])).catch(() => undefined);
    void api.subscription().then(setSub).catch(() => undefined);
    void api.creditTransactions().then((t) => setLedger(t.transactions || [])).catch(() => undefined);
    void api.mcpServers().then((r) => setMcpServers((r.servers as Record<string, unknown>[]) || [])).catch(() => setMcpServers([]));
  }, []);

  useEffect(() => {
    if (!projectId) return;
    void api.projectSkills(projectId).then((s) => setSkills(s.skills)).catch(() => undefined);
  }, [projectId]);

  useEffect(() => {
    void api.organizations().then((r) => {
      setOrganizations(r.organizations);
      const joined = r.organizations.filter((o) => o.status !== "invited");
      if (!organizationId && joined[0]) setOrganizationId(joined[0].id);
    }).catch(() => setOrganizations([]));
  }, []);

  useEffect(() => {
    if (!organizationId) return;
    void api.organizationMembers(organizationId).then((r) => setOrganizationMembers(r.members)).catch(() => setOrganizationMembers([]));
  }, [organizationId]);

  const title = useMemo(() => SECTIONS.find((s) => s.id === active)?.label || "Settings", [active]);

  async function checkout(plan: string, interval: "month" | "year" = yearly ? "year" : "month") {
    setError("");
    setMessage("");
    setBillingBusy(plan);
    try {
      const res = await api.checkout(plan, interval);
      const url = typeof res.checkout_url === "string" ? res.checkout_url : "";
      if (url) {
        window.location.assign(`${url}${url.includes("?") ? "&" : "?"}plan=${plan}&interval=${interval}`);
        return;
      }
      setBillingBusy("");
      setMessage(
        typeof res.message === "string"
          ? res.message
          : "Checkout didn't open. Try again, or contact support to upgrade.",
      );
    } catch (err) {
      setBillingBusy("");
      setError(err instanceof Error ? err.message : "Checkout failed");
    }
  }

  const paidSub = sub?.provider === "paddle" && sub?.status !== "cancelled" && (user?.plan || "free") !== "free";
  const live = (sub?.paddle || null) as null | { interval?: string; next_billed_at?: string; next_amount?: number; currency?: string;
    cancels_at?: string; update_payment_url?: string };
  const fmtDate = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "");
  const fmtMoney = (cents?: number | null, currency = "USD") =>
    cents == null ? "" : new Intl.NumberFormat(undefined, { style: "currency", currency }).format(cents / 100);

  async function switchPlan(plan: string, name: string) {
    const interval = yearly ? "year" : "month";
    setError("");
    setBillingBusy(plan);
    try {
      const p = await api.previewPlanChange(plan, interval);
      setBillingBusy("");
      const ok = await billingDialog.confirm({
        title: `Switch to ${name}?`,
        description: `${p.due_today > 0 ? `You'll pay ${fmtMoney(p.due_today, p.currency)} today for the rest of this period` : p.credit > 0 ? `Unused time on your current plan (${fmtMoney(p.credit, p.currency)}) goes toward future payments` : "Nothing to pay today"}. Then ${fmtMoney(p.renews_at, p.currency)} every ${interval}.`,
        confirmLabel: `Switch to ${name}`,
      });
      if (!ok) return;
      setBillingBusy(plan);
      await api.changePlan(plan, interval);
      setMessage(`Switching to ${name}. It shows here in a few seconds.`);
      window.setTimeout(() => void refreshBilling(), 4000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't switch plans.");
    } finally {
      setBillingBusy("");
    }
  }

  async function cancelPlan() {
    const until = fmtDate(live?.next_billed_at || (sub?.current_period_end as string | undefined));
    const ok = await billingDialog.confirm({
      title: "Cancel your plan?",
      description: `You keep everything until ${until || "the end of this period"}, then your account moves to the free tier. You can keep the plan any time before then.`,
      confirmLabel: "Cancel plan",
      danger: true,
    });
    if (!ok) return;
    try { await api.cancelPlan(); setMessage(`Your plan ends on ${until || "the end of this period"}.`); await refreshBilling(); }
    catch (err) { setError(err instanceof Error ? err.message : "Couldn't cancel."); }
  }

  async function resumePlan() {
    try { await api.resumePlan(); setMessage("Your plan will keep renewing."); await refreshBilling(); }
    catch (err) { setError(err instanceof Error ? err.message : "Couldn't keep the plan."); }
  }

  async function refreshBilling() {
    await Promise.all([
      api.subscription().then(setSub).catch(() => undefined),
      api.billingHistory().then((h) => setBillingHistory(h.events || [])).catch(() => undefined),
      refresh(),
    ]);
  }

  async function openReceipt(transactionId: string) {
    try { const r = await api.receipt(transactionId); window.open(r.url, "_blank", "noopener"); }
    catch (err) { setError(err instanceof Error ? err.message : "Couldn't open the receipt."); }
  }

  async function manageBilling() {
    setError("");
    try {
      const res = await api.billingPortal();
      window.location.assign(res.url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't open billing.");
    }
  }

  useEffect(() => {
    const result = new URLSearchParams(window.location.search).get("checkout");
    if (result === "success") setMessage("Thanks. Your plan is updated, and it may take a minute to show here.");
    if (result === "cancel") setMessage("Checkout cancelled. Your plan hasn't changed.");
    // From the pricing page: /app/settings/plans?buy=pro&interval=year goes straight to checkout.
    const q = new URLSearchParams(window.location.search);
    const buy = q.get("buy");
    if (buy && ["pro", "max", "ultra", "team"].includes(buy) && !inStoreApp()) {
      const interval = q.get("interval") === "year" ? "year" : "month";
      setYearly(interval === "year");
      window.history.replaceState(null, "", window.location.pathname);
      void checkout(buy, interval);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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

  const savePref = (key: string, value: boolean, set: (v: boolean) => void) => {
    set(value);
    void api.putPreferences({ [key]: value }).then(() => setMessage("Saved")).catch((err) => { set(!value); setError(err.message); });
  };
  const ghConnected = Boolean(gh && (gh.connected || gh.login));

  return (
    <div className="set-shell">
      <nav className="set-nav" aria-label="Settings" ref={navRef}>
        <h1>Settings</h1>
        {GROUPS.map((g) => (
          <div key={g} className="set-nav-group">
            <span className="set-nav-label">{g}</span>
            {SECTIONS.filter((s) => s.group === g).map((s) => (
              <button key={s.id} type="button" aria-current={active === s.id ? "page" : undefined} onClick={() => { setMessage(""); setError(""); nav(`/app/settings/${s.id}`); }}>
                <s.icon size={15} />
                <span>{s.label}</span>
              </button>
            ))}
          </div>
        ))}
      </nav>
      <section className="set-main">
        <h2 className="set-title">{title}</h2>
        {error && <p className="set-banner set-banner-error" role="alert">{error}</p>}
        {message && <p className="set-banner" role="status">{message}</p>}

        {active === "general" && (
          <>
            <Group title="Theme">
              <div className="set-theme-cards" role="radiogroup" aria-label="Theme">
                {([["light", "Light"], ["dark", "Dark"], ["system", "System"]] as const).map(([id, label]) => (
                  <button key={id} type="button" role="radio" aria-checked={pref === id} data-preview={id} className="set-theme-card" onClick={() => setPref(id)}>
                    <span className="set-theme-preview" aria-hidden><i /><i /><i /></span>
                    <strong>{label}</strong>
                  </button>
                ))}
              </div>
            </Group>
            <ReadingPrefs />
            <Personalization onError={setError} />
            <Group title="Where you work">
              <Row label="Chats" hint="Ask Saker about code, plan changes, review diffs."><Link className="set-btn" to="/app/chat">Open</Link></Row>
              <Row label="Background agents" hint="Agents that work on a branch and hand back a diff for you to review."><Link className="set-btn" to="/app/agents">Open</Link></Row>
              {BRAND.desktopApp ? <Row label="Saker Editor" hint="The desktop editor with Saker built in."><Link className="set-btn" to="/download">Download</Link></Row> : null}
              <Row label={BRAND.workName} hint="Hand Saker work beyond code: research, email, calendar and documents."><button type="button" className="set-btn" onClick={() => void openWork()}>Open</button></Row>
            </Group>
          </>
        )}

        {active === "account" && (
          <>
            <Group title="Profile">
              <Row label="Name" hint="How Saker greets you, and what teammates see.">
                <NameField current={user?.name || ""} onSaved={() => void refresh()} onError={setError} />
              </Row>
              <Row label="Email" hint={user?.email_verified ? "Verified" : "Not verified yet. Check your inbox for the link."}><span className="set-value">{user?.email}</span></Row>
              <Row label="Plan"><button type="button" className="set-btn" onClick={() => nav("/app/settings/plans")}>{planLabel(user?.plan, user?.trial_active)}</button></Row>
            </Group>
            <Group title="Session">
              <Row label="Log out" hint="Signs you out of Saker Code and Saker Work on this device."><button type="button" className="set-btn" onClick={() => void logout()}>Log out</button></Row>
            </Group>
          </>
        )}

        {active === "models" && <OwnKeys onError={setError} onMessage={setMessage} />}

        {active === "models" && (
          <Group title="Available models" note="Models are connected on the server. A model shows as unavailable until its provider key is set; Saker never pretends one is live.">
            {models.length === 0 && <Row label="No models listed" hint="Ask your administrator to connect a model provider." />}
            {models.map((m) => (
              <Row key={m.id} label={m.name} hint={`${PROVIDER_NAMES[m.provider] ?? m.provider} · ${(m.roles || []).join(", ") || "general"}`}>
                <span className={`set-tag ${m.configured ? "set-tag-ok" : ""}`}>{m.configured ? "Available" : "Unavailable"}</span>
              </Row>
            ))}
          </Group>
        )}

        {active === "plans" && (
          <>
            {paidSub && (
              <div className={`set-plan-status ${sub?.status === "past_due" ? "is-warn" : ""}`}>
                <div>
                  <strong>{String(plans.find((p) => String(p.code) === user?.plan)?.name || user?.plan)} plan{live?.interval ? `, billed ${live.interval === "year" ? "yearly" : "monthly"}` : ""}</strong>
                  <span>
                    {sub?.status === "past_due" ? "Your last payment didn't go through. Update your card to keep your plan."
                      : live?.cancels_at || sub?.status === "cancelling" ? `Ends on ${fmtDate(live?.cancels_at || (sub?.current_period_end as string))}. You keep everything until then.`
                      : live?.next_billed_at ? `Renews on ${fmtDate(live.next_billed_at)}${live.next_amount != null ? ` for ${fmtMoney(live.next_amount, live.currency || "USD")}` : ""}.`
                      : "Active."}
                  </span>
                </div>
                <div className="set-plan-status-actions">
                  {!inStoreApp() && sub?.status === "past_due" && live?.update_payment_url && <a className="set-btn set-btn-primary" href={live.update_payment_url}>Update card</a>}
                  {(live?.cancels_at || sub?.status === "cancelling") ? <button type="button" className="set-btn set-btn-primary" onClick={() => void resumePlan()}>Keep my plan</button>
                    : <button type="button" className="set-btn" onClick={() => void cancelPlan()}>Cancel plan</button>}
                  {!inStoreApp() && <button type="button" className="set-btn" onClick={() => void manageBilling()}>Card and invoices</button>}
                </div>
              </div>
            )}
            {inStoreApp() ? <p className="set-note">{STORE_APP_PLAN_NOTE}</p> : <>
            <div className="set-cycle" role="radiogroup" aria-label="Billing">
              <button type="button" role="radio" aria-checked={!yearly} onClick={() => setYearly(false)}>Monthly</button>
              <button type="button" role="radio" aria-checked={yearly} onClick={() => setYearly(true)}>Yearly <span>2 months free</span></button>
            </div>
            <div className="set-plans">
              {plans.map((p) => {
                const code = String(p.code);
                const current = code === (user?.plan || "free");
                const busy = billingBusy === code;
                return (
                  <div key={code} className={`set-plan ${current ? "is-current" : ""} ${p.recommended ? "is-recommended" : ""}`}>
                    <strong>{String(p.name)}{p.recommended ? <em className="set-plan-pick">Most popular</em> : null}</strong>
                    <div className="set-plan-price">{planPrice(p, yearly)}</div>
                    <p>{String(p.tagline)}</p>
                    <ul className="set-plan-facts">
                      {(p.highlights as string[] | undefined)?.slice(0, 5).map((h) => <li key={h}>{h}</li>)}
                    </ul>
                    {current ? <span className="set-tag set-tag-ok">Current plan</span>
                      : code === "enterprise" ? <Link className="set-btn" to="/contact">Contact sales</Link>
                      : code === "free" ? <span className="set-plan-hint">Free forever</span>
                      : <button type="button" className="set-btn set-btn-primary" disabled={!!billingBusy}
                                onClick={() => void (paidSub ? switchPlan(code, String(p.name)) : checkout(code))}>
                          {busy ? "Opening…" : paidSub ? `Switch to ${String(p.name)}` : `Get ${String(p.name)}`}
                        </button>}
                  </div>
                );
              })}
            </div>
            <p className="set-note">One plan covers {BRAND.name} and {BRAND.workName}. Prices include no hidden fees; tax is added at checkout where it applies. Payments are handled by Paddle, our merchant of record. <Link to="/pricing">Compare plans in detail</Link></p>
            </>}
            <Group title="Payments and receipts">
              {billingHistory.length === 0 && <Row label="No payments yet" hint="Receipts for every payment show up here." />}
              {billingHistory.slice(0, 24).map((e) => (
                <Row key={String(e.id)} label={String(e.label || e.kind)} hint={new Date(String(e.created_at || "")).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}>
                  {Number(e.amount_cents || 0) > 0 && <span className="set-value">{fmtMoney(Number(e.amount_cents), String(e.currency || "usd").toUpperCase())}</span>}
                  {e.receipt ? <button type="button" className="set-btn" onClick={() => void openReceipt(String(e.transaction_id))}>Receipt</button> : null}
                </Row>
              ))}
            </Group>
            {billingDialog.element}
          </>
        )}

        {active === "usage" && (
          <>
            <Group title="Usage limits">
              {credits?.session ? <div className="set-limits"><UsageBars usage={credits as unknown as UsageStatus} /></div>
                : <Row label="Loading your usage…" />}
            </Group>
            <ExtraUsage balance={Number((credits as unknown as { extra_credits?: number })?.extra_credits ?? 0)} plan={String(credits?.plan_name || planLabel(user?.plan))} />
            <Group title="Recent activity">
              {ledger.filter((t) => ledgerLabel(String(t.kind))).length === 0 && <Row label="No activity yet" hint="Each answer shows up here with what it used." />}
              {ledger.filter((t) => ledgerLabel(String(t.kind))).slice(0, 20).map((t) => {
                const amt = Number(t.amount || 0);
                const meta = (t.meta || {}) as Record<string, unknown>;
                return (
                  <Row key={String(t.id)} label={ledgerLabel(String(t.kind))} hint={`${new Date(String(t.created_at || "")).toLocaleString()}${meta.own_key ? " · your own key" : ""}`}>
                    {amt !== 0 && <span className={`set-value ${amt < 0 ? "is-neg" : "is-pos"}`}>{amt > 0 ? "+" : ""}${(Math.abs(amt) / 10_000).toFixed(amt > -100 && amt < 100 ? 4 : 2)}</span>}
                  </Row>
                );
              })}
            </Group>

          </>
        )}

        {active === "skills" && (
          <>
            <Group title="Project">
              <Row label="Skills for" hint={<>Project skills live in <code>.saker/skills/&lt;name&gt;/SKILL.md</code>.</>}>
                {projects.length === 0
                  ? <Link className="set-btn" to="/app/chat">Start a project</Link>
                  : (
                    <select className="set-input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                      {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  )}
              </Row>
            </Group>
            <Group title="Installed skills">
              {skills.length === 0 && <Row label="No skills yet" hint="Skills are saved instructions Saker follows when you type their /name." />}
              {skills.map((sk) => (
                <Row key={String(sk.id)} label={<code>{String(sk.invoke || sk.name)}</code>} hint={String(sk.description)}>
                  <span className="set-tag">{({ bundled: "Built in", project: "This project", user: "Yours", marketplace: "Extension" } as Record<string, string>)[String(sk.source)] || String(sk.source)}</span>
                </Row>
              ))}
            </Group>
            <Group title="New skill">
              <form className="set-form" onSubmit={saveSkill}>
                <label>Name<input className="set-input" placeholder="release-checklist" value={skillName} onChange={(e) => setSkillName(e.target.value)} required /></label>
                <label>Instructions<textarea className="set-input set-mono" rows={8} value={skillBody} onChange={(e) => setSkillBody(e.target.value)} required /></label>
                <div className="set-actions"><button className="set-btn set-btn-primary" type="submit" disabled={!projectId}>Save skill</button></div>
              </form>
            </Group>
          </>
        )}

        {active === "marketplace" && (
          <Group title="Extensions" note="Only reviewed first-party extensions can be installed today.">
            {catalog.map((item) => {
              const id = String(item.id);
              const on = installed.includes(id);
              return (
                <Row key={id} label={<>{String(item.name)} {item.verified ? <span className="set-tag set-tag-ok">Verified</span> : null}</>}
                     hint={`${String(item.description)} · ${String(item.publisher)} · v${String(item.version)}`}>
                  {on ? <button type="button" className="set-btn" onClick={() => void uninstallPlugin(id)}>Remove</button>
                    : <button type="button" className="set-btn set-btn-primary" disabled={!item.installable} onClick={() => void installPlugin(id)}>{item.installable ? "Install" : "Not available"}</button>}
                </Row>
              );
            })}
          </Group>
        )}

        {active === "mcp" && (
          <>
            <Group title="Your MCP servers" note={<>Keys stay on the server. <Link to="/app/customize/tools">Add or edit them in Customize</Link></>}>
              {mcpServers.length === 0 && <Row label="No servers yet" hint="Connect tools like databases, issue trackers or docs so agents can use them." />}
              {mcpServers.map((sv) => (
                <Row key={String(sv.id)} label={String(sv.name)} hint={`${sv.transport === "stdio" ? "Command" : "Address"} · ${(sv.tools as unknown[] | undefined)?.length || 0} tools`}>
                  <span className={`set-tag ${sv.status === "connected" ? "set-tag-ok" : ""}`}>{sv.status === "connected" ? "Connected" : sv.status === "disabled" ? "Off" : "Not tested"}</span>
                </Row>
              ))}
            </Group>
            {catalog.some((c) => c.kind === "mcp") && (
              <Group title="From the catalog">
                {catalog.filter((c) => c.kind === "mcp").map((c) => <Row key={String(c.id)} label={String(c.name)} hint={String(c.description)} />)}
              </Group>
            )}
          </>
        )}

        {active === "github" && (
          <>
            <Group title="Connection" note="Your GitHub token stays on the server and is never sent to the browser.">
              <Row label="GitHub" hint={ghConnected ? `Connected${gh?.login ? ` as ${String(gh.login)}` : ""}` : "Connect to import repositories and open pull requests."}>
                {ghConnected
                  ? <button type="button" className="set-btn" onClick={() => void api.githubRepos().then((r) => setRepos(r.repos)).catch((e) => setError(e.message))}>Show repositories</button>
                  : <button type="button" className="set-btn set-btn-primary" onClick={() => void api.githubConnect().then((r) => { window.location.href = r.authorize_url; }).catch((e) => setError(e.message))}>Connect GitHub</button>}
              </Row>
            </Group>
            {repos.length > 0 && (
              <Group title="Repositories">
                {repos.map((r) => (
                  <Row key={r.full_name} label={r.full_name} hint={`Default branch ${r.default_branch}`}>
                    <button type="button" className="set-btn" onClick={() => void api.githubClone(r.full_name, r.default_branch).then((res) => setMessage(res.existing ? `${r.full_name} is already a project` : `Cloned ${r.full_name}`)).catch((e) => setError(e.message))}>Import</button>
                  </Row>
                ))}
              </Group>
            )}
          </>
        )}

        {active === "security" && (
          <Group title="Your code" note={<>How we protect your account and code: <Link to="/security">Security at {BRAND.company}</Link></>}>
            <Row label="Privacy mode" hint={`Don't use my code or chats to train ${BRAND.ai} or third-party models.`}>
              <Toggle checked={privacyMode} label="Privacy mode" onChange={(v) => savePref("privacy_mode", v, setPrivacyMode)} />
            </Row>
          </Group>
        )}
        {active === "security" && <YourData onError={setError} />}

        {active === "sessions" && (
          <>
            <Group title="This device" note="You stay signed in with a secure, http-only cookie.">
              <Row label="Current browser" hint="Signed in now"><button type="button" className="set-btn" onClick={() => void logout()}>Sign out</button></Row>
            </Group>
            <Group title="All your devices" note="Saker Work and Saker Code share one sign-in, so devices are managed in one place.">
              <Row label="See where you're signed in" hint="Every browser, phone and desktop app, with a button to sign out of all the others.">
                <a className="set-btn" href={`${BRAND.workUrl.replace(/\/$/, "")}/#/settings/security`} target="_blank" rel="noopener noreferrer">Manage devices</a>
              </Row>
            </Group>
          </>
        )}

        {active === "memory" && (
          <Group title="Memory" note="Saker and Saker Code share one memory: short, lasting facts you share, like your role, your stack and how you like answers. Ask either one to remember or forget something.">
            <Row label="See and edit what Saker remembers" hint="View, edit, delete or clear memories, or turn memory off. It opens in Saker.">
              <a className="set-btn" href={`${BRAND.workUrl.replace(/\/$/, "")}/#/settings/memory`} target="_blank" rel="noopener noreferrer">Open memory</a>
            </Row>
          </Group>
        )}

        {active === "notifications" && (
          <Group title="When an agent finishes">
            <Row label="Email" hint={emailAvailable ? "Send me an email when a background agent finishes or needs me." : "Email notifications aren't available yet. Desktop and in-app notifications still work."}>
              <Toggle checked={emailAvailable && notifyEmail} disabled={!emailAvailable} label="Email notifications" onChange={(v) => savePref("notify_email", v, setNotifyEmail)} />
            </Row>
            <Row label="Desktop" hint="Show a system notification in the desktop app.">
              <Toggle checked={notifyDesktop} label="Desktop notifications" onChange={(v) => savePref("notify_desktop", v, setNotifyDesktop)} />
            </Row>
          </Group>
        )}

        {active === "teams" && (
          <>
            {organizations.some((o) => o.status === "invited") && (
              <Group title="Invitations" note="When you join, the team's rules apply to you (for example, which networks you can use Saker from).">
                {organizations.filter((o) => o.status === "invited").map((o) => (
                  <Row key={o.id} label={o.name} hint="You've been invited to this team.">
                    <button type="button" className="set-btn set-btn-primary" onClick={() => void api.acceptOrganization(o.id)
                      .then(() => api.organizations()).then((r) => { setOrganizations(r.organizations); setOrganizationId(o.id); setMessage(`Joined ${o.name}`); })
                      .catch((err) => setError(err instanceof Error ? err.message : "Could not join"))}>Join</button>
                    <button type="button" className="set-btn" onClick={() => void api.declineOrganization(o.id)
                      .then(() => api.organizations()).then((r) => setOrganizations(r.organizations))
                      .catch((err) => setError(err instanceof Error ? err.message : "Could not decline"))}>Decline</button>
                  </Row>
                ))}
              </Group>
            )}
            {!organizations.some((o) => o.status !== "invited") && (
              <Group title="Work together" note="Team plans are $40 a seat a month, with one bill.">
                <Row label="Share Saker with your team" hint="Shared projects, skills and scheduled tasks, one bill, admin controls, audit logs, and sign-in with your company's identity provider." />
              </Group>
            )}
            <Group title="Create a team">
              <form className="set-form set-form-inline" onSubmit={(e) => {
                e.preventDefault();
                void api.createOrganization(organizationName).then((org) => {
                  setOrganizationName("");
                  setOrganizationId(org.id);
                  setMessage(`Created ${org.name}`);
                  return api.organizations();
                }).then((r) => setOrganizations(r.organizations)).catch((err) => setError(err instanceof Error ? err.message : "Could not create the team"));
              }}>
                <input className="set-input" value={organizationName} onChange={(e) => setOrganizationName(e.target.value)} placeholder="Engineering" aria-label="Team name" required />
                <button className="set-btn set-btn-primary" type="submit">Create team</button>
              </form>
            </Group>
            {organizations.some((o) => o.status !== "invited") && (
              <Group title="Members" note="Single sign-on is available once your identity provider is connected.">
                <Row label="Team">
                  <select className="set-input" value={organizationId} onChange={(e) => setOrganizationId(e.target.value)}>
                    {organizations.filter((org) => org.status !== "invited").map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
                  </select>
                  <a className="set-btn" href={`/api/organizations/${organizationId}/audit.csv`}>Export audit log</a>
                </Row>
                {organizationMembers.map((member) => (
                  <Row key={member.email} label={member.email} hint={member.status}><span className="set-tag">{member.role}</span></Row>
                ))}
                <div className="set-form set-form-inline">
                  <input className="set-input" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="name@company.com" type="email" aria-label="Email to invite" />
                  <button type="button" className="set-btn set-btn-primary" disabled={!inviteEmail} onClick={() => void api.addOrganizationMember(organizationId, inviteEmail).then(() => {
                    setInviteEmail("");
                    setMessage("Invitation sent. They join from Settings → Teams.");
                    return api.organizationMembers(organizationId);
                  }).then((r) => setOrganizationMembers(r.members)).catch((err) => setError(err instanceof Error ? err.message : "Could not add the member"))}>Invite</button>
                </div>
              </Group>
            )}
            {(() => { const org = organizations.find((o) => o.id === organizationId && o.status !== "invited");
              return org && (org.role === "owner" || org.role === "admin")
                ? <SecurityCenter key={org.id} organizationId={org.id} seatLimit={org.seat_limit} onError={setError} /> : null; })()}
          </>
        )}

        {active === "desktop" && (
          <>
            <Group title="Saker for desktop" note="The full editor with Saker built in, plus Saker Work, Quick Entry from anywhere and notifications. The editor is only in the desktop app.">
              <Row label="Windows" hint="Windows 10 and 11, 64-bit."><Link className="set-btn set-btn-primary" to="/download">Download</Link></Row>
              <Row label="macOS" hint="Apple silicon and Intel."><Link className="set-btn" to="/download">Download</Link></Row>
              <Row label="Linux" hint="AppImage, .deb and .rpm."><Link className="set-btn" to="/download">Download</Link></Row>
            </Group>
            <Group title="Already installed?">
              <Row label="Open Saker for desktop" hint="Your projects, chats and settings are the same there.">
                <a className="set-btn" href="saker://code/app/chat">Open the app</a>
              </Row>
            </Group>
          </>
        )}
      </section>
    </div>
  );
}

// Bring your own provider key: requests on it use the user's account with that
// provider and don't use Saker credits. The key never comes back to the browser.
function OwnKeys({ onError, onMessage }: { onError: (m: string) => void; onMessage: (m: string) => void }) {
  const [keys, setKeys] = useState<ProviderKey[] | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [value, setValue] = useState("");
  useEffect(() => { api.providerKeys().then((r) => setKeys(r.keys)).catch(() => setKeys([])); }, []);
  const save = async (provider: string) => {
    try {
      setKeys((await api.saveProviderKey(provider, value)).keys);
      setEditing(null); setValue(""); onMessage("Key saved. Requests to this provider now use your key and don't use credits.");
    } catch (e) { onError(e instanceof Error ? e.message : "Could not save the key."); }
  };
  const remove = async (provider: string) => {
    try { setKeys((await api.deleteProviderKey(provider)).keys); onMessage("Key removed."); }
    catch (e) { onError(e instanceof Error ? e.message : "Could not remove the key."); }
  };
  if (!keys) return null;
  return (
    <Group title="Your API keys" note="Add your own provider key to use your account with that provider. Those requests don't use Saker credits. Keys are encrypted and only the last four characters are shown.">
      {keys.map((k) => (
        <div key={k.provider}>
          <Row label={k.name} hint={k.connected ? `Your key ending in ${k.last4}` : "Using Saker's key"}>
            {k.connected
              ? <button type="button" className="set-btn" onClick={() => void remove(k.provider)}>Remove</button>
              : editing !== k.provider && <button type="button" className="set-btn" onClick={() => { setEditing(k.provider); setValue(""); }}>Add key</button>}
          </Row>
          {editing === k.provider && (
            <form className="set-form set-form-inline" onSubmit={(e) => { e.preventDefault(); void save(k.provider); }}>
              <input className="set-input" type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)}
                     placeholder={`Paste your ${k.name} API key`} aria-label={`${k.name} API key`} required />
              <button type="button" className="set-btn" onClick={() => setEditing(null)}>Cancel</button>
              <button type="submit" className="set-btn set-btn-primary">Save key</button>
            </form>
          )}
        </div>
      ))}
    </Group>
  );
}

function fmtNum(v: unknown) {
  return v === undefined || v === null ? "—" : Number(v).toLocaleString();
}

function planPrice(p: Record<string, unknown>, yearly = false) {
  const code = String(p.code);
  if (code === "enterprise") return <>Custom</>;
  const month = Number(p.price_month_cents || 0);
  if (!month) return <>$0</>;
  const year = Number(p.price_year_cents || 0);
  const cents = yearly && year ? year / 12 : month;
  const unit = `${code === "team" ? "per seat / " : "/ "}month`;
  return <>${(cents / 100).toFixed(cents % 100 ? 2 : 0)}<small>{unit}</small>{yearly && year ? <span className="set-plan-billed">${(year / 100).toFixed(0)} billed yearly</span> : null}</>;
}

function ledgerLabel(kind: string): string {
  const map: Record<string, string> = {
    usage: "Saker Code",
    work_usage: "Saker Work",
    plan_upgrade: "Extra credits added",
    grant: "Extra credits added",
    extra_usage: "Extra usage bought",
  };
  return map[kind] || "";
}



// Download or permanently delete your Saker Code data. No browser dialogs: deleting needs your email typed in.
function YourData({ onError }: { onError: (m: string) => void }) {
  const { user } = useAuth();
  const [confirmEmail, setConfirmEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      const data = await api.exportMyData();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      link.download = "saker-code-export.json";
      link.click();
      URL.revokeObjectURL(link.href);
    } catch (e) { onError(e instanceof Error ? e.message : "Couldn't export your data."); }
    finally { setBusy(false); }
  };
  const remove = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.deleteMyAccount(confirmEmail);
      window.location.assign("/");
    } catch (err) { onError(err instanceof Error ? err.message : "Couldn't delete your account."); setBusy(false); }
  };
  return (
    <Group title="Your data" note="Deleting your account in Saker Work also deletes your Saker Code data.">
      <Row label="Download your data" hint="Projects, chats, agent tasks, tool servers, billing and usage, as JSON. Keys and tokens are never included.">
        <button type="button" className="set-btn" disabled={busy} onClick={() => void download()}>Download</button>
      </Row>
      <form className="set-row" onSubmit={(e) => void remove(e)}>
        <div className="set-row-text">
          <span className="set-row-label">Delete account</span>
          <span className="set-row-hint">Permanently deletes your Saker Code account, projects, chats and keys, and cancels your plan. This can't be undone. Type <strong>{user?.email}</strong> to confirm.</span>
          <input className="set-input" type="email" value={confirmEmail} onChange={(e) => setConfirmEmail(e.target.value)} placeholder={user?.email || "you@example.com"} aria-label="Type your email to confirm" />
        </div>
        <div className="set-row-control">
          <button type="submit" className="set-btn set-btn-danger" disabled={busy || confirmEmail.trim().toLowerCase() !== (user?.email || "").toLowerCase()}>Delete account</button>
        </div>
      </form>
    </Group>
  );
}

const LANGUAGES = ["English", "Urdu", "Arabic", "Hindi", "Bengali", "Punjabi", "Pashto", "Persian", "Turkish", "Spanish",
  "Portuguese", "French", "German", "Italian", "Dutch", "Russian", "Ukrainian", "Polish", "Chinese (Simplified)",
  "Chinese (Traditional)", "Japanese", "Korean", "Indonesian", "Malay", "Vietnamese", "Thai", "Filipino", "Swahili"];

function timeZones(): string[] {
  try { return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone"); }
  catch { return ["UTC"]; }
}

/** Your name, editable in place. */
function NameField({ current, onSaved, onError }: { current: string; onSaved: () => void; onError: (m: string) => void }) {
  const [name, setName] = useState(current);
  const [busy, setBusy] = useState(false);
  useEffect(() => setName(current), [current]);
  const dirty = name.trim() !== current && name.trim().length > 0;
  return (
    <form className="set-name" onSubmit={(e) => {
      e.preventDefault();
      if (!dirty) return;
      setBusy(true);
      void api.updateProfile(name.trim()).then(onSaved).catch((err) => onError(friendlyError(err))).finally(() => setBusy(false));
    }}>
      <input className="set-input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} aria-label="Your name" placeholder="Your name" />
      {dirty && <button className="set-btn set-btn-primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save"}</button>}
    </form>
  );
}

/** Chat font and text size, like Claude's appearance settings (this device). */
function ReadingPrefs() {
  const [p, setP] = useState(readingPrefs);
  const set = (next: Partial<{ font: ChatFont; size: TextSize }>) => { applyReadingPrefs(next); setP(readingPrefs()); };
  return (
    <Group title="Reading" note="Applies to chats on this device.">
      <Row label="Chat font">
        <div className="set-seg" role="radiogroup" aria-label="Chat font">
          {([["default", "Default"], ["system", "System"], ["serif", "Serif"], ["mono", "Mono"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={p.font === id} className={p.font === id ? "is-on" : ""}
                    data-font={id} onClick={() => set({ font: id })}>{label}</button>
          ))}
        </div>
      </Row>
      <Row label="Text size">
        <div className="set-seg" role="radiogroup" aria-label="Text size">
          {([["small", "Small"], ["default", "Default"], ["large", "Large"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={p.size === id} className={p.size === id ? "is-on" : ""}
                    onClick={() => set({ size: id })}>{label}</button>
          ))}
        </div>
      </Row>
    </Group>
  );
}

/** How Saker works for you: your instructions, the language it replies in, and your time zone. */
function Personalization({ onError }: { onError: (m: string) => void }) {
  const detected = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const [loaded, setLoaded] = useState(false);
  const [text, setText] = useState("");
  const [lang, setLang] = useState("auto");
  const [tz, setTz] = useState("");
  const [saved, setSaved] = useState({ text: "", lang: "auto", tz: "" });
  const [state, setState] = useState<"" | "saving" | "saved">("");
  const zones = useMemo(timeZones, []);
  useEffect(() => {
    void api.getPreferences().then((p) => {
      const t = String(p.data.custom_instructions || ""), l = String(p.data.reply_language || "auto"), z = String(p.data.time_zone || "");
      setText(t); setLang(l); setTz(z); setSaved({ text: t, lang: l, tz: z }); setLoaded(true);
      // First visit: use this device's time zone so dates come out right without asking.
      if (!z && detected) void api.putPreferences({ time_zone: detected }).then(() => { setTz(detected); setSaved((s) => ({ ...s, tz: detected })); }).catch(() => undefined);
    }).catch(() => setLoaded(true));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const dirty = text !== saved.text || lang !== saved.lang || tz !== saved.tz;
  async function save() {
    setState("saving");
    try {
      await api.putPreferences({ custom_instructions: text.slice(0, 4000), reply_language: lang, time_zone: tz });
      setSaved({ text, lang, tz }); setState("saved"); window.setTimeout(() => setState(""), 1800);
    } catch (e) { onError(friendlyError(e)); setState(""); }
  }
  if (!loaded) return null;
  return (
    <Group title="Personalization" note="Used in every chat and agent run, in Saker Code and on desktop.">
      <div className="set-personal">
        <label className="set-personal-label" htmlFor="pers-instructions">Instructions for Saker</label>
        <p className="set-hint">Your role, your stack, how you like answers and code written, what to always or never do. They never give Saker extra permissions.</p>
        <textarea id="pers-instructions" className="set-textarea" rows={6} maxLength={4000} value={text}
                  placeholder={"e.g. I'm a solo founder. Use TypeScript and Tailwind. Explain changes in two or three plain sentences. Always add tests."}
                  onChange={(e) => setText(e.target.value)} />
        <span className="set-count">{text.length.toLocaleString()} / 4,000</span>
      </div>
      <Row label="Language" hint="The language Saker replies in. Code and file names stay as they are.">
        <select className="set-select" value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Reply language">
          <option value="auto">Same as my message</option>
          {LANGUAGES.map((l) => <option key={l} value={l}>{l}</option>)}
        </select>
      </Row>
      <Row label="Time zone" hint={tz === detected ? "Matches this device." : `This device is on ${detected}.`}>
        <select className="set-select" value={tz || detected} onChange={(e) => setTz(e.target.value)} aria-label="Time zone">
          {zones.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
        </select>
      </Row>
      <div className="set-personal-save">
        <button type="button" className="set-btn set-btn-primary" disabled={!dirty || state === "saving"} onClick={() => void save()}>
          {state === "saving" ? "Saving…" : state === "saved" ? "Saved" : "Save"}
        </button>
      </div>
    </Group>
  );
}

/** Extra usage, like Claude's: more usage when you reach a limit, paid once, spent only after a limit. */
function ExtraUsage(props: { balance: number; plan: string }) {
  return inStoreApp() ? null : <ExtraUsageInner {...props} />; // no buying inside the Google Play app
}

function ExtraUsageInner({ balance, plan }: { balance: number; plan: string }) {
  const [busy, setBusy] = useState<number | null>(null);
  useOnReturn(() => setBusy(null));
  const [error, setError] = useState<string | null>(null);
  const dollars = balance / 10_000;
  const [custom, setCustom] = useState("");
  const customOk = /^\d+$/.test(custom) && Number(custom) >= 5 && Number(custom) <= 500;
  async function buy(usd: number) {
    setBusy(usd); setError(null);
    try { window.location.assign((await api.buyExtraUsage(usd)).checkout_url); }
    catch (e) { setError(e instanceof Error ? e.message : "Checkout didn't open."); setBusy(null); }
  }
  return (
    <Group title="Extra usage">
      <div className="set-extra">
        <div className="set-extra-head">
          <div>
            <strong>{dollars > 0 ? `$${dollars.toFixed(2)} of extra usage` : "No extra usage yet"}</strong>
            <p>When you reach your {plan} plan's 5-hour or weekly limit, Saker keeps going on extra usage instead of stopping.
              It never expires and works in Saker and Saker Code.</p>
          </div>
        </div>
        <div className="set-extra-packs" role="group" aria-label="Buy extra usage">
          {[10, 25, 50, 100].map((usd) => (
            <button key={usd} type="button" className="set-btn" disabled={busy !== null} onClick={() => void buy(usd)}>
              {busy === usd ? "Opening…" : `Add $${usd}`}
            </button>
          ))}
          <span className="set-extra-custom">
            <label htmlFor="extra-amount">Other amount</label>
            <span className="set-extra-input"><i aria-hidden>$</i>
              <input id="extra-amount" type="number" inputMode="numeric" min={5} max={500} step={1} placeholder="5–500"
                     value={custom} onChange={(e) => setCustom(e.target.value.replace(/[^0-9]/g, "").slice(0, 3))} />
            </span>
            <button type="button" className="set-btn" disabled={busy !== null || !customOk} onClick={() => void buy(Number(custom))}>
              {busy === Number(custom) && customOk ? "Opening…" : "Add"}
            </button>
          </span>
        </div>
        <p className="set-hint">Heavier models use it faster, just like your plan's limits. Paid once through Paddle; tax added where it applies.</p>
        {error && <p className="set-error" role="alert">{error}</p>}
      </div>
    </Group>
  );
}

// ---------------------------------------------------------------- Security Center (teams)

const ACTIONS: Record<string, string> = {
  "auth.login": "Signed in", "auth.register": "Created an account", "auth.handoff_in": "Signed in from Saker Work",
  "org.security_updated": "Changed security settings", "org.member_invited": "Invited someone", "org.member_joined": "Joined the team",
};
const label = (a: string) => ACTIONS[a] ?? a.replace(/[._]/g, " ");

/** Security Center, like Claude Enterprise's: who can use Saker from where, phones, share links, and recent activity. */
function SecurityCenter({ organizationId, seatLimit, onError }: { organizationId: string; seatLimit: number; onError: (m: string) => void }) {
  const [data, setData] = useState<SecurityCenterData | null>(null);
  const [ranges, setRanges] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const load = () => api.securityCenter(organizationId).then((d) => { setData(d); setRanges(d.settings.ip_allowlist.join("\n")); })
    .catch((e) => onError(friendlyError(e)));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void load(); }, [organizationId]);
  if (!data) return null;

  async function save(next: Partial<SecurityCenterData["settings"]> & { ip_allowlist?: string[] }) {
    if (!data) return;
    setBusy(true); setSaved(false);
    try {
      await api.organizationSettings(organizationId, { seat_limit: seatLimit, pooled_credit_limit: 0, ...data.settings, ...next });
      await load(); setSaved(true);
    } catch (e) { onError(friendlyError(e)); }
    finally { setBusy(false); }
  }
  const s = data.settings;
  return (
    <>
      <Group title="Security Center" note={`${data.members.active} active member${data.members.active === 1 ? "" : "s"}, ${data.members.admins} admin${data.members.admins === 1 ? "" : "s"}. Rules apply to people who joined, on every device.`}>
        <Row label="Allowed networks" hint={`Saker only works from these addresses or ranges, one per line (like 203.0.113.0/24). Empty means anywhere. Saker sees you at ${data.your_ip || "an unknown address"}.`}>
          <div className="sk-sec-ranges">
            <textarea className="set-input" rows={3} value={ranges} onChange={(e) => setRanges(e.target.value)} placeholder="203.0.113.0/24" aria-label="Allowed networks" />
            <button type="button" className="set-btn set-btn-primary" disabled={busy}
                    onClick={() => void save({ ip_allowlist: ranges.split(/[\s,]+/).filter(Boolean) })}>Save networks</button>
          </div>
        </Row>
        <Row label="Keep Saker off phones" hint="Members can use Saker on computers only.">
          <Toggle checked={s.block_mobile} disabled={busy} onChange={(v) => void save({ block_mobile: v })} label="Keep Saker off phones" />
        </Row>
        <Row label="Turn off public share links" hint="Members can't share chats as public links.">
          <Toggle checked={s.disable_sharing} disabled={busy} onChange={(v) => void save({ disable_sharing: v })} label="Turn off public share links" />
        </Row>
        {saved && <p className="pg-note" role="status">Saved.</p>}
      </Group>
      <Group title="Recent security activity">
        {data.events.length === 0 ? <Row label="Nothing yet" hint="Sign-ins and setting changes show here." /> : data.events.slice(0, 20).map((e, i) => (
          <Row key={i} label={`${e.who || "Someone"}: ${label(e.action)}`}
               hint={[e.at ? new Date(e.at).toLocaleString() : null, e.ip].filter(Boolean).join(" · ")}><ShieldCheck size={14} aria-hidden /></Row>
        ))}
      </Group>
    </>
  );
}
