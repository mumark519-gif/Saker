import React, { useEffect, useState } from "react";
import {
  addOrganizationMember,
  createApiKey,
  createOrganization,
  deleteDocument,
  getCapabilityProviders,
  getAdminOverview,
  getEvaluationMetrics,
  getOrganization,
  getProviders,
  getSecurityPolicy,
  getSubscription,
  getSystemHealth,
  getSystemReadiness,
  getUsage,
  listApiKeys,
  listDocuments,
  listPlans,
  revokeApiKey,
  uploadDocumentFile,
  type ApiKeyInfo,
  type CreatedApiKey,
  type DocumentFile,
  type Organization,
  type Readiness,
  type SecurityPolicy,
  type SubscriptionInfo,
  type SystemHealth,
  type UsageInfo,
} from "../lib/api";
import type { WorkspaceMode } from "../app/App";

type ControlSection = "overview" | "documents" | "organization" | "api" | "security" | "admin";

export default function ControlCenter({
  section,
  onMenuClick,
}: {
  section: ControlSection;
  onMenuClick: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [ready, setReady] = useState<Readiness | null>(null);
  const [providers, setProviders] = useState<unknown>(null);
  const [metrics, setMetrics] = useState<unknown>(null);
  const [policy, setPolicy] = useState<SecurityPolicy | null>(null);
  const [usage, setUsage] = useState<UsageInfo | null>(null);
  const [subscription, setSubscription] = useState<SubscriptionInfo | null>(null);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [documents, setDocuments] = useState<DocumentFile[]>([]);
  const [keys, setKeys] = useState<ApiKeyInfo[]>([]);
  const [plans, setPlans] = useState<Record<string, Record<string, unknown>>>({});
  const [newOrg, setNewOrg] = useState("");
  const [memberUsername, setMemberUsername] = useState("");
  const [memberRole, setMemberRole] = useState<"admin" | "developer" | "analyst" | "user">("user");
  const [keyName, setKeyName] = useState("");
  const [createdKey, setCreatedKey] = useState<CreatedApiKey | null>(null);
  const [adminData, setAdminData] = useState<unknown>(null);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falcon could not complete the request.");
    } finally {
      setBusy(false);
    }
  };

  const refreshOverview = () => run(async () => {
    const [h, r, p, m, u, sub] = await Promise.all([
      getSystemHealth(),
      getSystemReadiness(),
      getProviders(),
      getEvaluationMetrics(),
      getUsage(),
      getSubscription(),
    ]);
    setHealth(h); setReady(r); setProviders(p); setMetrics(m); setUsage(u); setSubscription(sub);
  });

  const refreshDocuments = () => run(async () => setDocuments(await listDocuments()));

  const refreshOrganization = () => run(async () => {
    const [org, u, sub, planData] = await Promise.all([
      getOrganization(), getUsage(), getSubscription(), listPlans(),
    ]);
    setOrganization(org); setUsage(u); setSubscription(sub); setPlans(planData.plans || {});
  });

  const refreshApi = () => run(async () => setKeys(await listApiKeys()));

  const refreshAdmin = () => run(async () => setAdminData(await getAdminOverview()));

  const refreshSecurity = () => run(async () => {
    const [p, r, h, providersData] = await Promise.all([
      getSecurityPolicy(), getSystemReadiness(), getSystemHealth(), getCapabilityProviders(),
    ]);
    setPolicy(p); setReady(r); setHealth(h); setProviders(providersData);
  });

  useEffect(() => {
    if (section === "overview") refreshOverview();
    if (section === "documents") refreshDocuments();
    if (section === "organization") refreshOrganization();
    if (section === "api") refreshApi();
    if (section === "security") refreshSecurity();
    if (section === "admin") refreshAdmin();
    // section intentionally controls loading.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section]);

  const title: Record<ControlSection, string> = {
    overview: "System overview",
    documents: "Document library",
    organization: "Organization",
    api: "Developer API",
    security: "Security & diagnostics",
    admin: "Administration",
  };

  const upload = async (file: File) => {
    await run(async () => {
      await uploadDocumentFile(file);
      setDocuments(await listDocuments());
      setMessage(`${file.name} uploaded and indexed.`);
    });
  };

  const createOrg = () => run(async () => {
    if (!newOrg.trim()) return;
    setOrganization(await createOrganization(newOrg.trim()));
    setNewOrg("");
    setMessage("Organization created.");
  });

  const addMember = () => run(async () => {
    if (!organization || !memberUsername.trim()) return;
    await addOrganizationMember(organization.id, memberUsername.trim(), memberRole);
    setOrganization(await getOrganization());
    setMemberUsername("");
    setMessage("Member updated.");
  });

  const makeKey = () => run(async () => {
    const key = await createApiKey(keyName.trim() || "API key");
    setCreatedKey(key);
    setKeyName("");
    setKeys(await listApiKeys());
    setMessage("API key created. Copy it now; it will not be shown again.");
  });

  const removeKey = (id: string) => run(async () => {
    await revokeApiKey(id);
    setKeys(await listApiKeys());
    setMessage("API key revoked.");
  });

  const removeDocument = (id: string) => run(async () => {
    await deleteDocument(id);
    setDocuments(await listDocuments());
    setMessage("Document deleted.");
  });

  return (
    <section className="control-center">
      <header className="top-bar">
        <button className="mobile-menu-btn" onClick={onMenuClick} aria-label="Open sidebar">=</button>
        <div className="top-bar-title">
          <span className="eyebrow">Falcon control plane</span>
          <strong>{title[section]}</strong>
        </div>
        <span className="status-pill">{busy ? "Working" : error ? "Request failed" : "Idle"}</span>
      </header>

      <div className="control-content">
        <div className="workspace-header">
          <div>
            <div className="workspace-eyebrow">FALCON CONTROL PLANE</div>
            <h1>{title[section]}</h1>
            <p>Manage the parts of Falcon already exposed by the backend.</p>
          </div>
          <button className="workspace-reset" disabled={busy} onClick={() => {
            if (section === "overview") refreshOverview();
            if (section === "documents") refreshDocuments();
            if (section === "organization") refreshOrganization();
            if (section === "api") refreshApi();
            if (section === "security") refreshSecurity();
            if (section === "admin") refreshAdmin();
          }}>Refresh</button>
        </div>

        {error && <div className="workspace-error">{error}</div>}
        {message && <div className="success-banner">{message}</div>}

        {section === "admin" && (
          <div className="control-grid"><InfoCard title="Administration" value={adminData && !error ? "Authorized" : "Not verified"} detail="Platform permission is enforced by the server"/><DataCard title="Platform metrics" value={adminData}/></div>
        )}

        {section === "overview" && (
          <div className="control-grid">
            <InfoCard title="Service" value={health?.status || "—"} detail={health?.service || "Falcon AI"} />
            <InfoCard title="Readiness" value={ready?.status || "—"} detail={`Database: ${ready?.database || "—"}`} />
            <InfoCard title="Plan" value={subscription?.plan || usage?.plan || "—"} detail={subscription?.status || "—"} />
            <InfoCard title="Usage" value={usage ? `${usage.used} / ${usage.limit}` : "—"} detail={usage ? `${usage.remaining} requests remaining` : "—"} />
            <DataCard title="Providers" value={providers} />
            <DataCard title="Evaluation metrics" value={metrics} />
          </div>
        )}

        {section === "documents" && (
          <>
            <div className="workspace-card">
              <h2>Upload to knowledge</h2>
              <p>Accepted by the current backend: PDF, DOCX, TXT and CSV.</p>
              <label className="workspace-upload">
                <span>Choose document</span>
                <input type="file" accept=".pdf,.docx,.txt,.csv" disabled={busy}
                  onChange={e => { const file = e.target.files?.[0]; e.target.value = ""; if (file) upload(file); }} />
              </label>
            </div>
            <div className="workspace-card">
              <div className="section-heading"><h2>Library</h2><span>{documents.length} files</span></div>
              {documents.length === 0 ? <Empty text="No documents uploaded yet." /> : (
                <div className="resource-list">
                  {documents.map(doc => (
                    <div className="resource-row" key={doc.id}>
                      <div>
                        <strong>{doc.filename}</strong>
                        <span>{doc.status} · {doc.extracted_characters.toLocaleString()} chars · {formatBytes(doc.size_bytes)}</span>
                      </div>
                      <button className="danger-outline" disabled={busy} onClick={() => removeDocument(doc.id)}>Delete</button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {section === "organization" && (
          <>
            <div className="control-grid">
              <InfoCard title="Current plan" value={usage?.plan || "free"} detail={subscription?.status || "active"} />
              <InfoCard title="Monthly usage" value={usage ? `${usage.used} / ${usage.limit}` : "—"} detail={`${usage?.remaining ?? 0} remaining`} />
            </div>
            <div className="workspace-card">
              <h2>Organization</h2>
              {organization ? (
                <>
                  <div className="resource-row"><div><strong>{organization.name}</strong><span>Owner: {organization.owner_username} · Plan: {organization.plan}</span></div></div>
                  <div className="member-list">
                    {organization.members.map(member => <div className="member-row" key={member.username}><span>@{member.username}</span><span>{member.role}</span></div>)}
                  </div>
                  <div className="inline-form">
                    <input value={memberUsername} onChange={e => setMemberUsername(e.target.value)} placeholder="Username to add" />
                    <select value={memberRole} onChange={e => setMemberRole(e.target.value as typeof memberRole)}>
                      <option value="user">User</option><option value="analyst">Analyst</option><option value="developer">Developer</option><option value="admin">Admin</option>
                    </select>
                    <button className="workspace-run" onClick={addMember} disabled={busy || !memberUsername.trim()}>Add member</button>
                  </div>
                </>
              ) : (
                <div className="inline-form"><input value={newOrg} onChange={e => setNewOrg(e.target.value)} placeholder="Organization name" /><button className="workspace-run" onClick={createOrg} disabled={busy || !newOrg.trim()}>Create</button></div>
              )}
            </div>
            <div className="workspace-card">
              <h2>Available plans</h2>
              <div className="plan-grid">{Object.entries(plans).map(([name, plan]) => <div className="plan-card" key={name}><strong>{name}</strong><pre>{JSON.stringify(plan, null, 2)}</pre></div>)}</div>
            </div>
          </>
        )}

        {section === "api" && (
          <>
            <div className="workspace-card">
              <h2>Create API key</h2>
              <p>Keys are shown only once. Store the value securely.</p>
              <div className="inline-form"><input value={keyName} onChange={e => setKeyName(e.target.value)} placeholder="Key name" /><button className="workspace-run" onClick={makeKey} disabled={busy}>Create key</button></div>
              {createdKey && <div className="secret-box"><strong>{createdKey.api_key}</strong><button onClick={() => navigator.clipboard?.writeText(createdKey.api_key)}>Copy</button></div>}
            </div>
            <div className="workspace-card">
              <h2>Your keys</h2>
              {keys.length === 0 ? <Empty text="No API keys." /> : <div className="resource-list">{keys.map(key => <div className="resource-row" key={key.id}><div><strong>{key.name}</strong><span>{key.prefix} · {key.revoked ? "revoked" : "active"} · {key.created_at ? new Date(key.created_at).toLocaleString() : ""}</span></div>{!key.revoked && <button className="danger-outline" onClick={() => removeKey(key.id)}>Revoke</button>}</div>)}</div>}
            </div>
          </>
        )}

        {section === "security" && (
          <>
            <div className="control-grid">
              <InfoCard title="Service" value={health?.status || "—"} detail={health?.environment || ""} />
              <InfoCard title="Database" value={ready?.database || "—"} detail={ready?.provider_configured ? "Provider configured" : "No provider configured"} />
              <InfoCard title="Max file size" value={policy ? formatBytes(policy.max_file_bytes) : "—"} detail="Security policy" />
            </div>
            <div className="workspace-card"><h2>Approval policy</h2><DataCard title="" value={policy?.approval_required_for || []} /></div>
            <div className="workspace-card"><h2>Provider diagnostics</h2><DataCard title="" value={providers} /></div>
          </>
        )}
      </div>
    </section>
  );
}

function InfoCard({ title, value, detail }: { title: string; value: string; detail: string }) {
  return <div className="metric-card"><span>{title}</span><strong>{value}</strong><small>{detail}</small></div>;
}
function DataCard({ title, value }: { title: string; value: unknown }) {
  return <div className="workspace-card"><h2>{title}</h2><Result value={value} /></div>;
}
function Result({ value }: { value: unknown }) {
  return <pre className="workspace-result">{typeof value === "string" ? value : JSON.stringify(value ?? "—", null, 2)}</pre>;
}
function Empty({ text }: { text: string }) { return <div className="sidebar-state">{text}</div>; }
function formatBytes(n: number) {
  if (!n) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), units.length - 1);
  return `${(n / Math.pow(1024, i)).toFixed(i ? 1 : 0)} ${units[i]}`;
}
