import { useEffect, useRef, useState, type ReactNode } from "react";
import type { ProductSurface, ThemeMode } from "../app/App";
import { billingReturnFromLocation } from "../lib/surfaceRoute";
import { editedResearchQueries, loadResearchSelection, needsResearchRefresh } from "../lib/researchProgress";
import ProjectDeleteButton from "./ProjectDeleteButton";
import ProjectEditor from "./ProjectEditor";
import AgentWorkspace from "./AgentWorkspace";
import GitHubConnectorWorkspace from "./GitHubConnectorWorkspace";
import ArtifactWorkspace from "./ArtifactWorkspace";
import ResearchLimitations from "./ResearchLimitations";
import ResearchProof from "./ResearchProof";
import ResearchRunControls from "./ResearchRunControls";
import ResearchSteps from "./ResearchSteps";
import ResearchBudget from "./ResearchBudget";
import WorkRunStatus from "./WorkRunStatus";
import NotificationInbox from "./NotificationInbox";
import ControlCenter from "./ControlCenter";
import {
  AgentTask,
  ApiKeyInfo,
  DocumentFile,
  FalconConnector,
  FalconSkill,
  PluginInfo,
  Memory,
  Project,
  KnowledgeSearchResult,
  ResearchMode,
  ResearchRun,
  Automation,
  analyzeBusiness,
  approveTask,
  createApiKey,
  createProject,
  createTask,
  deleteDocument,
  deleteAccount,
  deleteResearchRun,
  downloadAccountData,
  downloadResearchReport,
  disconnectConnector,
  getConnectors,
  getUsernameFromToken,
  getMemories,
  getMfaStatus,
  getOrganization,
  getProviders,
  getSessions,
  getSocialProviders,
  getSocialLinkAuthorizationUrl,
  listSocialIdentities,
  unlinkSocialIdentity,
  type SocialIdentity,
  revokeOtherSessions,
  getSubscription,
  getBillingStatus,
  createBillingCheckout,
  createBillingPortal,
  getUsage,
  getSkills,
  getPlugins,
  installPlugin,
  uninstallPlugin,
  invokePlugin,
  listApiKeys,
  listDocuments,
  listPlans,
  listProjects,
  listResearchRuns,
  getResearchRun,
  reindexDocument,
  searchKnowledge,
  updateDocumentScope,
  listTasks,
  logout,
  planResearch,
  runResearch,
  revokeApiKey,
  revokeSession,
  runAgent,
  runIntelligence,
  runSkill,
  setSkillEnabled,
  createSkillWork,
  rotateMfaRecoveryCodes,
  saveMemory,
  setupMfa,
  enableMfa,
  disableMfa,
  uploadDocument,
  listAutomations,
  createAutomation,
  updateAutomation,
  deleteAutomation,
  approveAutomation,
  getArtifacts,
  getMultimodalRequirements,
  getPreferences,
  setPreferences,
} from "../lib/api";

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const paths: Record<string, ReactNode> = {
    search: <><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4 4" /></>,
    folder: <><path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v7A2.5 2.5 0 0 1 18.5 19h-13A2.5 2.5 0 0 1 3 16.5z" /></>,
    file: <><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v5h5" /></>,
    code: <><path d="m8 8-5 4 5 4" /><path d="m16 8 5 4-5 4" /><path d="m14 5-4 14" /></>,
    image: <><rect x="3" y="4" width="18" height="16" rx="2" /><circle cx="8.5" cy="9" r="1.5" /><path d="m3 17 5-5 4 4 3-3 6 6" /></>,
    task: <><rect x="4" y="3" width="16" height="18" rx="2" /><path d="m8 9 2 2 4-4M8 15h8" /></>,
    plug: <><path d="M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.8 1.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V20h-2.6v-.1a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1-1.8-1.8.1-.1A1.7 1.7 0 0 0 8 15a1.7 1.7 0 0 0-1.5-1H6v-2.6h.1a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.9l-.1-.1L9 6.6l.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.5V5h2.6v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1 1.8 1.8-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.5 1h.1V14h-.1a1.7 1.7 0 0 0-1.1 1z" /></>,
    spark: <><path d="m12 3 1.6 5.4L19 10l-5.4 1.6L12 17l-1.6-5.4L5 10l5.4-1.6z" /><path d="m19 16 .7 2.3L22 19l-2.3.7L19 22l-.7-2.3L16 19l2.3-.7z" /></>,
    brain: <><path d="M9.5 4.5A3 3 0 0 0 5 7a3 3 0 0 0 .5 5.9A3 3 0 0 0 9 16v3" /><path d="M14.5 4.5A3 3 0 0 1 19 7a3 3 0 0 1-.5 5.9A3 3 0 0 1 15 16v3M9 9a2 2 0 0 1 6 0M12 7v10" /></>,
    agent: <><circle cx="12" cy="12" r="8" /><path d="M8.5 12h7M12 8.5v7" /></>,
    globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" /></>,
    mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M6 11a6 6 0 0 0 12 0M12 17v4M9 21h6" /></>,
    send: <><path d="M4 12 20 4l-6 16-2-7z" /></>,
    copy: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M4 16V6a2 2 0 0 1 2-2h10" /></>,
    refresh: <><path d="M20 12a8 8 0 1 1-2.2-5.5" /><path d="M20 4v6h-6" /></>,
    thumb: <><path d="M7 11v10H4a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1z" /><path d="M7 11 11 4h1a2 2 0 0 1 2 2v5h5.2a2 2 0 0 1 2 2.3l-1.1 6A2 2 0 0 1 18.3 21H7" /></>,
    sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
     moon: <><path d="M20 14.5A8 8 0 1 1 9.5 4 7 7 0 0 0 20 14.5z" /></>,
    lock: <><rect x="5" y="10" width="14" height="10" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    stop: <><rect x="7" y="7" width="10" height="10" rx="1.5" /></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" /><path d="M10 21h4" /></>,
  };
  return <svg className="ui-icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] ?? paths.spark}</svg>;
}

const meta: Record<
  Exclude<ProductSurface, "chat" | "finance" | "news" | "maps">,
  {
    eyebrow: string;
    title: string;
    desc: string;
    icon: string;
  }
> = {
  projects: {
    eyebrow: "WORKSPACE",
    title: "Projects",
    desc: "Persistent spaces for conversations, files, knowledge and deliverables.",
    icon: "folder",
  },
  research: {
    eyebrow: "INTELLIGENCE",
    title: "Research",
    desc: "Plan investigations, collect evidence and turn sources into decisions.",
    icon: "search",
  },
  agents: {
    eyebrow: "AUTONOMY",
    title: "Agents",
    desc: "Specialized workers with instructions, tools, knowledge, and approvals — same calm craft as Customize.",
    icon: "agent",
  },
  tasks: {
    eyebrow: "AUTONOMY",
    title: "Tasks & automations",
    desc: "Run work now or keep Falcon working in the background.",
    icon: "task",
  },
  work: {
    eyebrow: "WORK",
    title: "Work",
    desc: "Say the outcome. Falcon plans, asks when needed, and leaves proof — durable work, not a dashboard.",
    icon: "task",
  },
  runs: {
    eyebrow: "EXECUTION",
    title: "Runs",
    desc: "Owned outcomes, durable plans, Decisions, budgets and verified evidence.",
    icon: "task",
  },
  missions: {
    eyebrow: "EXECUTION", title: "Missions",
    desc: "Own persistent outcomes with success criteria, schedules and governed triggers.", icon: "task",
  },
  "live-view": {
    eyebrow: "EXECUTION", title: "Live View",
    desc: "Inspect browser observations and review authorized browser actions.", icon: "globe",
  },
  decisions: {
    eyebrow: "EXECUTION", title: "Decisions",
    desc: "Find outstanding Run-step reviews and inspect the exact action before authorizing it.", icon: "lock",
  },
  proof: {
    eyebrow: "EVIDENCE", title: "Proof",
    desc: "Discover available completion receipts and inspect their persisted Run evidence.", icon: "file",
  },
  routines: {
    eyebrow: "AUTOMATE", title: "Routines",
    desc: "Monitor scheduled and event-driven Missions, controls and recorded Run evidence.", icon: "task",
  },
  code: {
    eyebrow: "DEVELOPER",
    title: "Code",
    desc: "A repository-first development surface for implementation, tests and review.",
    icon: "code",
  },
  files: {
    eyebrow: "KNOWLEDGE",
    title: "Files",
    desc: "Upload, organize and reuse source material across your workspace.",
    icon: "file",
  },
  knowledge: {
    eyebrow: "KNOWLEDGE",
    title: "Knowledge",
    desc: "Persistent sources Falcon can retrieve from when solving your work.",
    icon: "brain",
  },
  memory: {
    eyebrow: "PERSONALIZATION",
    title: "Memory",
    desc: "Review and manage information Falcon has saved for future work.",
    icon: "brain",
  },
  multimodal: {
    eyebrow: "CREATE",
    title: "Media studio",
    desc: "Bring text, images, audio and vision into one creative workspace.",
    icon: "image",
  },
  connectors: {
    eyebrow: "ECOSYSTEM",
    title: "Connectors",
    desc: "Link GitHub and other services. Permissions stay explicit, reversible, and honest about what is live versus catalog-only.",
    icon: "plug",
  },
  skills: {
    eyebrow: "PERSONALIZE",
    title: "Customize",
    desc: "Skills, connectors, instructions, memory, and agents — one calm place to shape how Falcon works for you.",
    icon: "spark",
  },
  plugins: {
    eyebrow: "ECOSYSTEM",
    title: "Apps & plugins",
    desc: "Extend Falcon with focused tools. Only installed capabilities can run.",
    icon: "plug",
  },
  artifacts: {
    eyebrow: "LIBRARY",
    title: "Library",
    desc: "Reports, code, images, and deliverables you can reopen, share, and hand into Work.",
    icon: "file",
  },
  business: {
    eyebrow: "ANALYTICS",
    title: "Business",
    desc: "Turn business questions and source material into action plans.",
    icon: "spark",
  },
  intelligence: {
    eyebrow: "REASONING",
    title: "Intelligence",
    desc: "Planning, execution, reflection and verification in one workflow.",
    icon: "brain",
  },
  notifications: {
    eyebrow: "ACCOUNT", title: "Notifications",
    desc: "Review persisted Work attention notices and control future in-app notifications.", icon: "bell",
  },
  settings: {
    eyebrow: "ACCOUNT",
    title: "Settings",
    desc: "Appearance, personalization, models, and account controls — quiet and reversible.",
    icon: "settings",
  },
  usage: {
    eyebrow: "ACCOUNT",
    title: "Usage",
    desc: "See activity and limits without inventing spend that was not measured.",
    icon: "spark",
  },
  billing: {
    eyebrow: "ACCOUNT",
    title: "Billing",
    desc: "Plans, invoices, and workspace limits through the configured billing provider.",
    icon: "spark",
  },
  security: {
    eyebrow: "ACCOUNT",
    title: "Security",
    desc: "Sessions, MFA, and account protection — no silent privilege changes.",
    icon: "settings",
  },
  api: {
    eyebrow: "DEVELOPER",
    title: "API & developer",
    desc: "Create and manage Falcon API access.",
    icon: "code",
  },
  workspace: {
    eyebrow: "ORGANIZATION",
    title: "Workspace",
    desc: "Manage shared resources, members and roles.",
    icon: "folder",
  },
  admin: {
    eyebrow: "PLATFORM",
    title: "Platform administration",
    desc: "Requires explicit server-enforced platform administrator permission.",
    icon: "settings",
  },
};

function Panel({
  title,
  desc,
  action,
  children,
}: {
  title: string;
  desc?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="product-panel product-panel-surface">
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          {desc && <p>{desc}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function Stats({ items }: { items: Array<[string, string]> }) {
  return (
    <div className="stat-grid">
      {items.map(([value, label]) => (
        <div className="stat" key={label}>
          <strong>{value}</strong>
          <span>{label}</span>
        </div>
      ))}
    </div>
  );
}

function Output({ value }: { value: unknown }) {
  if (value == null) return null;

  const text =
    typeof value === "string"
      ? value
      : JSON.stringify(value, null, 2);

  return (
    <div className="result-shell">
      <div className="result-head">
        <span>Falcon output</span>
        <button
          className="ghost-button"
          onClick={() => void navigator.clipboard?.writeText(text)}
        >
          Copy
        </button>
      </div>
      <pre>{text}</pre>
    </div>
  );
}

function ResearchOutput({ value, onDownload }: { value: ResearchRun; onDownload?: () => void }) {
  return (
    <div className="research-output">
      <ResearchLimitations run={value} />
      <ResearchProof key={value.id || value.query} run={value} />
      {value.error && <div className="research-error" role="alert">{value.error}</div>}
      <div className="research-summary">
        <span>{value.mode || "deep"} research</span>
        <strong>{value.sources.length}</strong>
        <small>sources collected</small>
      </div>
      {value.sources.length > 0 ? (
        <div className="source-list">
          {value.sources.map((source, index) => (
            <a className="source-row" href={source.url} target="_blank" rel="noreferrer" key={`${source.url}-${index}`}>
              <span className="source-icon">{index + 1}</span>
              <div>
                <strong>{source.title || source.url}</strong>
                <small>{source.snippet || source.url}</small>
              </div>
              <span className="mini-badge">{Math.round((source.credibility || 0) * 100)}%</span>
            </a>
          ))}
        </div>
      ) : (
        <Empty title={value.status === "queued" || value.status === "running" ? "Research is in progress" : "No sources returned"} text={value.status === "queued" || value.status === "running" ? "The worker has not saved verified source evidence yet. Progress will refresh from the Run." : value.error || "Configure a web-search provider, then run this investigation again."} />
      )}
      {value.contradictions.length > 0 && (
        <div className="research-notes">
          <strong>Contradictions to review</strong>
          <Output value={value.contradictions} />
        </div>
      )}
      {Boolean(value.evidence?.length) && (
        <div className="research-notes">
          <strong>Evidence table</strong>
          <div className="source-list">
            {value.evidence?.map(item => (
              <a className="source-row" href={item.url} target="_blank" rel="noreferrer" key={item.source_id}>
                <span className="source-icon">{item.source_id}</span>
                <div><strong>{item.title}</strong><small>{item.excerpt}</small></div>
                <span className="mini-badge">{Math.round(item.quality_score * 100)}%</span>
              </a>
            ))}
          </div>
        </div>
      )}
      {value.report_markdown && (
        <div className="research-notes">
          <div className="result-head"><strong>Auditable report</strong>{onDownload && <button className="ghost-button" onClick={onDownload}>Download Markdown</button>}</div>
          <pre>{value.report_markdown}</pre>
        </div>
      )}
    </div>
  );
}

function Empty({
  title,
  text,
}: {
  title: string;
  text: string;
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <Icon name="spark" size={20} />
      </div>
      <strong>{title}</strong>
      <p>{text}</p>
    </div>
  );
}

export default function ProductView({
  surface,
  onMenuClick,
  onNavigate,
  onRegisterDeliverableLeaveCheck,
  theme,
  onThemeChange,
  onSearch,
}: {
  surface: Exclude<ProductSurface, "chat" | "finance" | "news" | "maps">;
  onMenuClick: () => void;
  onNavigate: (s: ProductSurface, after?: () => void) => void;
  onRegisterDeliverableLeaveCheck?: (check: (() => Promise<boolean>) | null) => void;
  theme: ThemeMode;
  onThemeChange: (t: ThemeMode) => void;
  onSearch?: () => void;
}) {
  const m = meta[surface];
  const reviewNotifiedRun = (id: string) => {
    onNavigate("runs", () => {
      const url = new URL(window.location.href);
      url.searchParams.set("work_run", id);
      url.searchParams.delete("finance_run");
      window.history.replaceState(window.history.state, "", url);
    });
  };
  const productScroll = useRef<HTMLDivElement>(null);
  useEffect(() => { productScroll.current?.scrollTo({ top: 0, left: 0 }); }, [surface]);

  const [input, setInput] = useState("");
  const [result, setResult] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsLoadError, setProjectsLoadError] = useState<string | null>(null);
  const [projectsRetry, setProjectsRetry] = useState(0);
  const [tab, setTab] = useState("Overview");

  const [projects, setProjects] = useState<Project[]>([]);
  const [projectDraftOpen, setProjectDraftOpen] = useState(false);
  const [projectDraftName, setProjectDraftName] = useState("");
  const [projectBusy, setProjectBusy] = useState<string | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [projectErrorSource, setProjectErrorSource] = useState<"new" | "template" | null>(null);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [docs, setDocs] = useState<DocumentFile[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [connectors, setConnectors] = useState<FalconConnector[]>([]);
  const [skills, setSkills] = useState<FalconSkill[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [pluginText, setPluginText] = useState("");
  const [pluginLinks, setPluginLinks] = useState<string[] | null>(null);
  const [busyPlugin, setBusyPlugin] = useState<string | null>(null);
  const [skillsLoading, setSkillsLoading] = useState(false);
  const [skillsLoadError, setSkillsLoadError] = useState<string | null>(null);
  const [skillQuery, setSkillQuery] = useState("");
  const [skillCategory, setSkillCategory] = useState("");
  const [enabledSkillsOnly, setEnabledSkillsOnly] = useState(false);
  const visibleSkills = skills.filter(skill =>
    (!enabledSkillsOnly || skill.enabled) &&
    (!skillCategory || skill.category === skillCategory) &&
    `${skill.name} ${skill.description} ${skill.category}`.toLowerCase().includes(skillQuery.trim().toLowerCase())
  );
  const [busySkill, setBusySkill] = useState<string | null>(null);
  const [skillProject, setSkillProject] = useState("");
  const [skillWorkCreated, setSkillWorkCreated] = useState<string | null>(null);
  const [usage, setUsage] = useState<any>(null);
  const [org, setOrg] = useState<any>(null);
  const [sessions, setSessions] = useState<any[]>([]);
  const [socialProviders, setSocialProviders] = useState<Record<string,boolean>>({});
  const [socialIdentities, setSocialIdentities] = useState<SocialIdentity[]>([]);
  const [socialPassword, setSocialPassword] = useState("");
  const [socialNotice, setSocialNotice] = useState("");
  const [apiKeys, setApiKeys] = useState<ApiKeyInfo[]>([]);
  const [newMemoryKey, setNewMemoryKey] = useState("");
  const [newMemoryValue, setNewMemoryValue] = useState("");
  const [apiKeyName, setApiKeyName] = useState("");
  const [newKey, setNewKey] = useState("");
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [artifacts, setArtifacts] = useState<any[]>([]);
  const [subscription, setSubscription] = useState<any>(null);
  const [plans, setPlans] = useState<Record<string, any>>({});
  const [billingProviderConfigured, setBillingProviderConfigured] = useState(false);
  const [billingBusy, setBillingBusy] = useState(false);
  const [billingReturn, setBillingReturn] = useState<"returned" | "cancelled" | null>(() => billingReturnFromLocation(window.location));
  const [settingsSection, setSettingsSection] = useState("General");
  const [customizeSection, setCustomizeSection] = useState("Skills");
  const [customInstructions, setCustomInstructions] = useState("");
  const [customInstructionsSaved, setCustomInstructionsSaved] = useState("");
  const [customInstructionsLoading, setCustomInstructionsLoading] = useState(false);
  const [customInstructionsBusy, setCustomInstructionsBusy] = useState(false);
  const [customInstructionsError, setCustomInstructionsError] = useState<string | null>(null);
  const [customInstructionsNotice, setCustomInstructionsNotice] = useState<string | null>(null);
  const [researchMode, setResearchMode] = useState<ResearchMode>("deep");
  const [researchResultType, setResearchResultType] = useState<"plan" | "run">("plan");
  const [researchRuns, setResearchRuns] = useState<ResearchRun[]>([]);
  const [researchHubId, setResearchHubId] = useState("");
  const [researchActionBusy, setResearchActionBusy] = useState(false);
  const researchActionActive = useRef(false);
  const performResearchAction = async (action: () => Promise<void>) => {
    if (researchActionActive.current) return;
    researchActionActive.current = true; setResearchActionBusy(true); setError(null);
    try { await action(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Research action failed. Please retry."); }
    finally { researchActionActive.current = false; setResearchActionBusy(false); }
  };
  const refreshResearch = async () => {
    const next = await loadResearchSelection(result, listResearchRuns, getResearchRun);
    setResearchRuns(next.runs); setResult(next.selected);
  };
  const [researchSearchPlan, setResearchSearchPlan] = useState("");
  const [knowledgeQuery, setKnowledgeQuery] = useState("");
  const [knowledgeResult, setKnowledgeResult] = useState<KnowledgeSearchResult | null>(null);
  const [deleteAccountPassword, setDeleteAccountPassword] = useState("");
  const [deleteAccountConfirmation, setDeleteAccountConfirmation] = useState("");
  const [mfaStatus, setMfaStatus] = useState<{enabled:boolean;recovery_codes_remaining:number} | null>(null);
  const [mfaSetupSecret, setMfaSetupSecret] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaRecoveryCodes, setMfaRecoveryCodes] = useState<string[]>([]);

  useEffect(() => {
    const needsPreferences =
      (surface === "skills" && customizeSection === "Instructions")
      || (surface === "settings" && settingsSection === "Personalization");
    if (!needsPreferences) return;
    let cancelled = false;
    setCustomInstructionsLoading(true);
    setCustomInstructionsError(null);
    void getPreferences()
      .then((prefs) => {
        if (cancelled) return;
        const value = prefs.custom_instructions || "";
        setCustomInstructions(value);
        setCustomInstructionsSaved(value);
      })
      .catch((cause) => {
        if (cancelled) return;
        setCustomInstructionsError(
          cause instanceof Error ? cause.message : "Could not load custom instructions.",
        );
      })
      .finally(() => {
        if (!cancelled) setCustomInstructionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [surface, customizeSection, settingsSection]);

  const openBillingUrl = (rawUrl: string) => {
    const destination = new URL(rawUrl);
    if (destination.protocol !== "https:") throw new Error("Billing provider returned an invalid destination.");
    window.location.assign(destination.href);
  };

  const chooseBillingPlan = async (name: string) => {
    setBillingBusy(true); setError(null);
    try {
      const session = await createBillingCheckout(name);
      openBillingUrl(session.checkout_url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Checkout is unavailable. No plan was changed.");
    } finally { setBillingBusy(false); }
  };

  const manageBilling = async () => {
    setBillingBusy(true); setError(null);
    try {
      const session = await createBillingPortal();
      openBillingUrl(session.portal_url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Billing management is unavailable.");
    } finally { setBillingBusy(false); }
  };

  const dismissBillingReturn = () => {
    setBillingReturn(null);
    if (billingReturnFromLocation(window.location)) {
      const url = new URL(window.location.href);
      url.pathname = "/";
      url.searchParams.delete("session_id");
      url.hash = "#/billing";
      window.history.replaceState(null, "", url);
    }
  };

  const run = async (intent: "default" | "research-plan" | "research-run" = "default") => {
    if (!input.trim()) return;

    setLoading(true);
    setError(null);

    try {
      if (surface === "agents") {
        setResult(await runAgent(input));
      } else if (surface === "research") {
        if (intent === "research-plan") {
          setResearchResultType("plan");
          const plan = await planResearch(input, researchMode);
          setResearchSearchPlan(plan.search_queries.join("\n"));
          setResult(plan);
        } else {
          setResearchResultType("run");
          if (!researchHubId) throw new Error("Select a Hub before starting durable research.");
          const queries = editedResearchQueries(researchSearchPlan);
          const queued = await runResearch(input, researchMode, researchHubId, queries);
          setResult(queued);
          setResearchRuns(await listResearchRuns());
        }
      } else if (surface === "business") {
        setResult(await analyzeBusiness(input));
      } else if (surface === "intelligence") {
        setResult(await runIntelligence(input));
      } else if (surface === "multimodal") {
        setResult(await getMultimodalRequirements(input));
      }
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Falcon could not complete the request.",
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (surface !== "projects") return;
    let current = true;
    setProjectsLoading(true);
    setProjectsLoadError(null);
    void listProjects().then(items => {
      if (current) setProjects(items);
    }).catch(() => {
      if (current) setProjectsLoadError("Projects could not be loaded. Previously loaded projects are preserved.");
    }).finally(() => {
      if (current) setProjectsLoading(false);
    });
    return () => { current = false; };
  }, [surface, projectsRetry]);

  useEffect(() => {
    const load = async () => {
      try {
        if (surface === "tasks") {
          setTasks(await listTasks());
          setAutomations(await listAutomations());
        }
        if (surface === "research") {
          const [runs, hubs] = await Promise.all([listResearchRuns(), listProjects()]);
          setResearchRuns(runs);
          setProjects(hubs);
        }

        if (surface === "files") {
          setDocs(await listDocuments());
        }
        if (surface === "knowledge") {
          const [nextDocs, nextProjects] = await Promise.all([listDocuments(), listProjects()]);
          setDocs(nextDocs);
          setProjects(nextProjects);
        }

        if (surface === "memory") {
          setMemories(await getMemories());
        }

        if (surface === "connectors") {
          setConnectors(await getConnectors());
        }

        if (surface === "skills") {
          setSkillsLoading(true);
          setSkillsLoadError(null);
          const [nextSkills, nextConnectors, nextProjects] = await Promise.allSettled([getSkills(), getConnectors(), listProjects()]);
          const failures: string[] = [];
          if (nextSkills.status === "fulfilled") setSkills(nextSkills.value);
          else { setSkills([]); failures.push("Skills could not be loaded."); }
          if (nextConnectors.status === "fulfilled") setConnectors(nextConnectors.value);
          else { setConnectors([]); failures.push("Connections could not be loaded."); }
          if (nextProjects.status === "fulfilled") setProjects(nextProjects.value);
          else { setProjects([]); setSkillProject(""); failures.push("Projects could not be loaded; Work task creation is unavailable."); }
          setSkillsLoadError(failures.length ? failures.join(" ") : null);
          setSkillsLoading(false);
        }

        if (surface === "plugins") {
          setPlugins((await getPlugins()).plugins);
        }

        if (surface === "usage") {
          setUsage(await getUsage());
        }

        if (surface === "workspace") {
          setOrg(await getOrganization());
        }

        if (surface === "security") {
          const [nextSessions, nextMfaStatus, nextSocialProviders, nextSocialIdentities] = await Promise.all([
            getSessions(),
            getMfaStatus(),
            getSocialProviders(),
            listSocialIdentities(),
          ]);
          setSessions(nextSessions);
          setMfaStatus(nextMfaStatus);
          setSocialProviders(nextSocialProviders);
          setSocialIdentities(nextSocialIdentities);
          const linked = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("oauth_linked");
          if (linked) { setSocialNotice(`${linked === "google" ? "Google" : "GitHub"} account linked.`); window.history.replaceState({}, "", window.location.pathname); }
        }

        if (surface === "api") {
          setApiKeys(await listApiKeys());
        }

        if (surface === "artifacts") {
          setArtifacts(await getArtifacts());
        }

        if (surface === "billing") {
          const [sub, planData, liveUsage, billingStatus] = await Promise.all([
            getSubscription(),
            listPlans(),
            getUsage(),
            getBillingStatus().catch(() => null),
          ]);

          setSubscription(sub);
          setPlans(planData.plans || {});
          setUsage(liveUsage);
          setBillingProviderConfigured(Boolean(billingStatus?.provider_configured));
        }
      } catch (e) {
        setError(
          e instanceof Error
            ? e.message
            : "Could not load this surface.",
        );
      }
    };

    void load();
  }, [surface]);

  useEffect(() => {
    if (surface !== "research" || !needsResearchRefresh(researchRuns, result)) return;
    let cancelled = false;
    let timer: number;
    const poll = async () => {
      try {
        const next = await loadResearchSelection(result, listResearchRuns, getResearchRun);
        if (cancelled) return;
        setResearchRuns(next.runs);
        setResult(next.selected);
      } catch (cause) {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "Research progress could not be refreshed.");
      } finally {
        if (!cancelled) timer = window.setTimeout(() => void poll(), 3000);
      }
    };
    timer = window.setTimeout(() => void poll(), 3000);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [surface, researchRuns, result]);

  const tabs =
    surface === "projects"
      ? ["Overview", "Files", "Knowledge"]
      : surface === "agents"
        ? ["Overview", "Builder", "Runs"]
        : ["Overview"];

  const projectCount = projects.length;
  const completedTasks = tasks.filter(
    (task) => task.status === "completed",
  ).length;

  const runningTasks = tasks.filter((task) =>
    ["running", "queued"].includes(task.status),
  ).length;

  const refreshProjects = async () => {
    setProjects(await listProjects());
  };

  const refreshTasks = async () => {
    setTasks(await listTasks());
  };

  const refreshDocs = async () => {
    setDocs(await listDocuments());
  };

  if (surface === "admin") return <ControlCenter section="admin" onMenuClick={onMenuClick} />;

  return (
    <section
      className={`product-page product-surface-${surface}${surface === "settings" ? " settings-surface" : ""}`}
      data-surface={surface}
      onMouseDown={surface === "settings" ? (event) => { if (event.target === event.currentTarget) onNavigate("chat"); } : undefined}
    >
      <header className="product-topbar">
        <button
          className="mobile-menu-btn"
          onClick={onMenuClick}
          aria-label="Open navigation"
        >
          <span />
          <span />
          <span />
        </button>

        <div className="breadcrumb">
          <span>Falcon</span>
          <i>/</i>
          <strong>{m.title}</strong>
        </div>

        <div className="topbar-actions">
          <button className="icon-action" aria-label="Search" type="button" onClick={() => onSearch?.()}>
            <Icon name="search" size={17} />
          </button>
          {surface === "settings" ? (
            <button className="settings-close" onClick={() => onNavigate("chat")} aria-label="Close settings">
              <span>×</span>
            </button>
          ) : (
            <button
              className="soft-button"
              onClick={() => onNavigate("settings")}
            >
              Settings
            </button>
          )}
        </div>
      </header>

      <div className="product-scroll" ref={productScroll}>
        <div className="product-hero">
          <div className="product-hero-main">
            <div className="hero-icon">
            <Icon name={m.icon} size={22} />
            </div>

            <div className="product-hero-copy">
              <div className="product-eyebrow">{m.eyebrow}</div>
            <h1>{m.title}</h1>
              <p>{m.desc}</p>
            </div>
          </div>

          <div className="product-hero-actions">
          <div className="product-content">

        {surface === "projects" && (
                <button
              className="primary-button"
              onClick={() => onNavigate("chat")}
            >
              New chat <span>+</span>
            </button>
          )}

          {surface === "billing" && (
            <button
              className="primary-button"
              disabled={billingBusy || !subscription?.provider_customer_id || !billingProviderConfigured}
              onClick={() => void manageBilling()}
            >
              {subscription?.provider_customer_id ? "Manage billing" : "Billing unavailable"} <span>→</span>
            </button>
          )}
          </div>
        </div>
        </div>
        {tabs.length > 1 && (
          <div className="page-tabs">
            {tabs.map((item) => (
              <button
                key={item}
                className={(surface === "projects" ? item === "Overview" : tab === item) ? "active" : ""}
                aria-current={surface === "projects" && item === "Overview" ? "page" : undefined}
                onClick={() => {
                  if (surface === "projects" && item !== "Overview") {
                    onNavigate(item === "Files" ? "files" : "knowledge");
                  } else setTab(item);
                }}
              >
                {item}
              </button>
            ))}
          </div>
        )}

        {surface === "projects" && (
          <>
            <Panel
              title="Your projects"
              desc="Persistent context keeps work organized across sessions."
              action={
                <button
                  className="soft-button"
                  type="button"
                  onClick={() => { setProjectDraftOpen(true); setProjectError(null); setProjectErrorSource(null); }}
                >
                  New project
                </button>
              }
            >
              {projectDraftOpen && <form className="project-create-form" onSubmit={async (event) => {
                event.preventDefault();
                const name = projectDraftName.trim();
                if (!name || projectBusy) return;
                setProjectBusy("new"); setProjectError(null); setProjectErrorSource(null);
                try {
                  const created = await createProject(name);
                  setProjects(current => [created, ...current]);
                  setProjectDraftName(""); setProjectDraftOpen(false);
                } catch (cause) {
                  setProjectError(cause instanceof Error ? cause.message : "Could not create this project. Please retry.");
                  setProjectErrorSource("new");
                } finally { setProjectBusy(null); }
              }}>
                <label htmlFor="project-create-name">Project name</label>
                <div><input id="project-create-name" value={projectDraftName} onChange={event => setProjectDraftName(event.target.value)} placeholder="Name this workspace" maxLength={120} autoFocus />
                  <button className="primary-button" type="submit" disabled={Boolean(projectBusy) || !projectDraftName.trim()}>{projectBusy === "new" ? "Creating…" : "Create project"}</button>
                  <button className="soft-button" type="button" onClick={() => { setProjectDraftOpen(false); setProjectError(null); }}>Cancel</button></div>
              </form>}
              {projectError && projectErrorSource === "new" && <p className="finance-error project-create-error" role="alert">{projectError}</p>}
              {projectsLoading && <p role="status">Loading projects…</p>}
              {projectsLoadError && <div role="alert" className="finance-error"><p>{projectsLoadError}</p><button type="button" className="soft-button" disabled={projectsLoading} onClick={() => setProjectsRetry(value => value + 1)}>Retry projects</button></div>}
              {projects.length ? (
                <div className="project-grid">
                  {projects.map((project) => (
                    <article className="project-card" key={project.id}>
                      <div className="project-mark">
                        {project.name.slice(0, 2).toUpperCase()}
                      </div>

                      <div>
                        <strong>{project.name}</strong>
                        <p>
                          {project.description ||
                            "Persistent Falcon workspace"}
                        </p>
                      </div>

                      <ProjectDeleteButton project={project} onDeleted={id => setProjects(current => current.filter(item => item.id !== id))} />
                      <ProjectEditor project={project} onSaved={saved => setProjects(current => current.map(item => item.id === saved.id ? saved : item))} />
                    </article>
                  ))}
                </div>
              ) : !projectsLoading && !projectsLoadError ? (
                <Empty
                  title="No projects yet"
                  text="Create a persistent workspace for a product, client, research effort or personal goal."
                />
              ) : null}
            </Panel>
          </>
        )}

        {surface === "projects" && (
          <Panel title="Suggested project starting points" desc="Create an empty, named project for a common kind of work.">
            {projectError && projectErrorSource === "template" && <p className="finance-error project-create-error" role="alert">{projectError}</p>}
            <div className="project-template-grid">
              {[
                ["Capital Strategy", "Investing, portfolio research and market decisions", "CS"],
                ["Growth Studio", "Marketing, customers, positioning and experiments", "GS"],
                ["Product Lab", "Build products, roadmaps and launch plans", "PL"],
                ["Client Operations", "Projects, deliverables and recurring client work", "CO"],
                ["Research Vault", "Long-running investigations and source material", "RV"],
                ["Content Studio", "Writing, campaigns, creative systems and publishing", "CT"],
              ].map(([name, desc, mark]) => (
                <button className="project-template" key={name} disabled={Boolean(projectBusy) || projects.some(project => project.name === name)} onClick={async () => {
                  setProjectBusy(name); setProjectError(null); setProjectErrorSource(null);
                  try {
                    const created = await createProject(name, desc);
                    setProjects(current => [created, ...current]);
                  } catch (cause) {
                    setProjectError(cause instanceof Error ? cause.message : "Could not create this project. Please retry.");
                    setProjectErrorSource("template");
                  } finally { setProjectBusy(null); }
                }}>
                  <span className="project-template-mark">{mark}</span>
                  <span><strong>{name}</strong><small>{desc}</small></span>
                  <b>{projects.some(project => project.name === name) ? "✓" : projectBusy === name ? "…" : "+"}</b>
                </button>
              ))}
            </div>
          </Panel>
        )}

        {surface === "research" && (
          <>
            <Panel
              title="Start a research run"
              desc="Choose the depth, then ask Falcon to plan the investigation or collect and rank live sources."
            >
              <label>Research Hub
                <select value={researchHubId} onChange={event => setResearchHubId(event.target.value)} disabled={loading}>
                  <option value="">Select a Hub</option>
                  {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
                </select>
              </label>
              {!projects.length && <p>Create a Hub in Work before starting a durable investigation.</p>}
              <textarea
                className="large-input"
                rows={6}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="What should Falcon investigate?"
              />

              <div className="choice-row">
                {(["deep", "quick", "market", "academic"] as ResearchMode[]).map(mode => (
                  <button
                    key={mode}
                    className={`choice${researchMode === mode ? " active" : ""}`}
                    aria-pressed={researchMode === mode}
                    onClick={() => setResearchMode(mode)}
                  >
                    {mode === "deep" ? "Deep research" : mode[0].toUpperCase() + mode.slice(1)}
                  </button>
                ))}
              </div>

              <div className="panel-actions">
                <button
                  className="soft-button"
                  disabled={loading || !input.trim()}
                  onClick={() => void run("research-plan")}
                >
                  {loading ? "Working…" : "Build plan"}
                </button>
                <button
                  className="primary-button"
                  disabled={loading || !input.trim() || !researchHubId}
                  onClick={() => void run("research-run")}
                >
                  {loading ? "Queuing…" : "Run research"}{" "}
                  <span>→</span>
                </button>
              </div>
              <label>Editable search plan
                <textarea className="large-input" rows={5} value={researchSearchPlan}
                  disabled={loading} onChange={event => setResearchSearchPlan(event.target.value)}
                  placeholder="Build a plan, then edit its queries. One query per line, up to six." />
              </label>
              <p>These queries are saved with the Run and executed within its budget. Leave blank to use the selected mode’s default plan.</p>
            </Panel>

            {Boolean(result) && (
              <Panel title={researchResultType === "run" ? "Research results" : "Research plan"}>
                {researchResultType === "run" && <ResearchSteps run={result as ResearchRun} />}
                {researchResultType === "run" && (result as ResearchRun).work_job_id && <WorkRunStatus job={{
                  status: (result as ResearchRun).status || "unknown", worker_active: (result as ResearchRun).worker_active,
                  execution_service: (result as ResearchRun).execution_service,
                }} />}
                {researchResultType === "run" && <ResearchBudget run={result as ResearchRun} />}
                {researchResultType === "run" && <ResearchRunControls key={`${(result as ResearchRun).id}:${(result as ResearchRun).version}`}
                  run={result as ResearchRun} onRefresh={async () => {
                    await refreshResearch();
                  }} />}
                {researchResultType === "run"
                  ? <ResearchOutput value={result as ResearchRun} onDownload={(result as ResearchRun).id ? () => void performResearchAction(() => downloadResearchReport((result as ResearchRun).id!)) : undefined} />
                  : <Output value={result} />}
                {researchResultType === "run" && (result as ResearchRun).status === "completed" && Boolean((result as ResearchRun).deliverables?.length) && (
                  <div className="research-notes">
                    <strong>Editable research Deliverable</strong>
                    <p>Edits create new versions. The original report version remains attached to this Run’s Proof.</p>
                    <ArtifactWorkspace key={(result as ResearchRun).id} initialArtifactId={(result as ResearchRun).deliverables![0].id} onRegisterLeaveCheck={onRegisterDeliverableLeaveCheck} />
                  </div>
                )}
              </Panel>
            )}

            <Panel title="Research history" desc="Durable investigations, evidence and reports owned by your account.">
              <button disabled={researchActionBusy} onClick={() => void performResearchAction(refreshResearch)}>Refresh research</button>
              {researchActionBusy && <p role="status">Updating research…</p>}
              <div className="source-list">
                {researchRuns.map(runItem => (
                  <div className="source-row" key={runItem.id}>
                    <span className="source-icon">{runItem.progress ?? 0}%</span>
                    <div><strong>{runItem.query}</strong><small>{runItem.mode} · {runItem.status} · {runItem.sources.length} sources</small></div>
                    <div className="agent-card-actions">
                      <button disabled={researchActionBusy} onClick={() => void performResearchAction(async () => {
                        const selected = runItem.id ? await getResearchRun(runItem.id) : runItem;
                        setResearchResultType("run"); setResult(selected);
                      })}>Open</button>
                      {runItem.id && runItem.report_markdown && <button disabled={researchActionBusy} onClick={() => void performResearchAction(() => downloadResearchReport(runItem.id!))}>Export</button>}
                      {runItem.id && <button disabled={researchActionBusy} onClick={() => {
                        if (!window.confirm("Delete this saved investigation and cancel its unfinished Run?")) return;
                        void performResearchAction(async () => {
                          await deleteResearchRun(runItem.id!);
                          if ((result as ResearchRun | null)?.id === runItem.id) setResult(null);
                          setResearchRuns(await listResearchRuns());
                        });
                      }}>Delete</button>}
                    </div>
                  </div>
                ))}
                {!researchRuns.length && <Empty title="No saved research" text="Run an investigation to create a durable evidence record and report." />}
              </div>
            </Panel>
          </>
        )}

        {surface === "agents" && <AgentWorkspace tab={tab} onTab={setTab} onOpenRun={reviewNotifiedRun} />}

        {false && surface === "agents" && (
          <>
            {tab === "Builder" ? (
              <Panel
                title="Agent builder"
                desc="Define the role, instructions and capabilities for a reusable worker."
              >
                <div className="builder-grid">
                  <label>
                    Agent name
                    <input placeholder="Research analyst" />
                  </label>

                  <label>
                    Model
                    <select>
                      <option>Auto</option>
                      <option>Reasoning</option>
                      <option>Fast</option>
                    </select>
                  </label>

                  <label className="wide-field">
                    Instructions
                    <textarea
                      rows={6}
                      placeholder="You are a rigorous research analyst…"
                    />
                  </label>

                  <div className="builder-block wide-field">
                    <span>Capabilities</span>

                    <div className="choice-row">
                      <button className="choice active">
                        Web search
                      </button>
                      <button className="choice active">Code</button>
                      <button className="choice">GitHub</button>
                      <button className="choice">Computer</button>
                    </div>
                  </div>
                </div>

                <div className="panel-actions">
                  <button
                    className="soft-button"
                    onClick={() => setTab("Overview")}
                  >
                    Cancel
                  </button>

                  <button
                    className="primary-button"
                    onClick={() => setTab("Overview")}
                  >
                    Save agent <span>→</span>
                  </button>
                </div>
              </Panel>
            ) : (
              <div className="agent-grid">
                {[
                  "Deep research",
                  "Software engineering",
                  "Business strategy",
                  "Personal assistant",
                  "Data analysis",
                  "Custom agent",
                ].map((name, index) => (
                  <article className="agent-card" key={name}>
                    <div className="agent-card-top">
                      <span className="agent-avatar">
                        {name.slice(0, 2).toUpperCase()}
                      </span>

                      <span className="mini-badge">
                        {index < 3 ? "Built-in" : "Custom"}
                      </span>
                    </div>

                    <h3>{name}</h3>

                    <p>
                      {
                        [
                          "Investigate topics and produce cited reports.",
                          "Implement, test and review software.",
                          "Turn business questions into decisions.",
                          "Handle planning and recurring workflows.",
                          "Explore datasets and explain findings.",
                          "Build a specialized worker.",
                        ][index]
                      }
                    </p>

                    <button
                      onClick={() => {
                        setInput(
                          `Run the ${name} agent on my current goal.`,
                        );
                        setTab("Runs");
                      }}
                    >
                      Run agent <span>→</span>
                    </button>
                  </article>
                ))}
              </div>
            )}

            {tab === "Runs" && (
              <Panel
                title="Agent run"
                desc="Send a goal to Falcon's agent runtime."
              >
                <textarea
                  className="large-input"
                  rows={5}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="What should the agent accomplish?"
                />

                <div className="panel-actions">
                  <button
                    className="primary-button"
                    disabled={loading || !input.trim()}
                    onClick={() => void run()}
                  >
                    {loading ? "Running…" : "Run agent"} <span>→</span>
                  </button>
                </div>

                {Boolean(result) && <Output value={result} />}
              </Panel>
            )}
          </>
        )}

        {surface === "tasks" && (
          <>
            <Stats
              items={[
                [String(runningTasks), "Running"],
                [
                  String(
                    tasks.filter(
                      (task) => task.status === "queued",
                    ).length,
                  ),
                  "Queued",
                ],
                [String(completedTasks), "Completed"],
                [
                  String(
                    tasks.filter(
                      (task) =>
                        task.approval_required && !task.approved,
                    ).length,
                  ),
                  "Needs approval",
                ],
              ]}
            />

            <Panel
              title="Task queue"
              desc="Foreground and background execution with explicit approvals."
              action={
                <button
                  className="soft-button"
                  onClick={async () => {
                    const goal = window.prompt("Task goal");

                    if (goal?.trim()) {
                      await createTask(goal.trim());
                      await refreshTasks();
                    }
                  }}
                >
                  New task
                </button>
              }
            >
              {tasks.length ? (
                <div className="task-list">
                  {tasks.map((task) => (
                    <div className="task-row" key={task.id}>
                      <span className={`task-state ${task.status}`} />

                      <div>
                        <strong>{task.goal}</strong>
                        <small>
                          {task.status}
                          {task.approval_required
                            ? " · approval"
                            : ""}
                        </small>
                      </div>

                      <span className="task-label">
                        {task.status}
                      </span>

                      {task.work_job_id ? (
                        <button className="soft-button" onClick={() => reviewNotifiedRun(task.work_job_id!)}>
                          {task.status === "awaiting_approval" ? "Review decision" : task.proof_available ? "View proof & result" : "Open Work run"}
                        </button>
                      ) : task.status === "awaiting_approval" && task.approval_required && !task.approved && (
                        <button
                          className="soft-button"
                          onClick={async () => {
                            await approveTask(task.id);
                            await refreshTasks();
                          }}
                        >
                          Approve
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <Empty
                  title="No tasks"
                  text="Create work for Falcon to execute now or approve queued work."
                />
              )}
            </Panel>

            <Panel
              title="Automations"
              desc="Persistent schedules are stored in Falcon. Connect a production scheduler/worker to execute them."
              action={
                <button
                  className="soft-button"
                  onClick={async () => {
                    const name = window.prompt("Automation name");
                    const instruction = window.prompt(
                      "What should Falcon do?",
                    );
                    const schedule = window.prompt(
                      "Schedule / cron expression (optional)",
                    );

                    if (name?.trim() && instruction?.trim()) {
                      await createAutomation({
                        name: name.trim(),
                        instruction: instruction.trim(),
                        schedule: schedule?.trim() || null,
                        enabled: true,
                        project_id: null,
                        approval_required: true,
                        approved: false,
                      });

                      setAutomations(await listAutomations());
                    }
                  }}
                >
                  New automation
                </button>
              }
            >
              {automations.length ? (
                <div className="task-list">
                  {automations.map((automation) => (
                    <div
                      className="task-row"
                      key={automation.id}
                    >
                      <span
                        className={`task-state ${
                          automation.enabled
                            ? "running"
                            : "cancelled"
                        }`}
                      />

                      <div>
                        <strong>{automation.name}</strong>
                        <small>
                          {automation.schedule || "Manual"} ·{" "}
                          {automation.approval_required
                            ? "approval required"
                            : "auto-run"}
                        </small>
                      </div>

                      <span className="task-label">
                        {automation.enabled ? "Enabled" : "Paused"}
                      </span>

                      {automation.approval_required &&
                        !automation.approved && (
                          <button
                            className="soft-button"
                            onClick={async () => {
                              await approveAutomation(
                                automation.id,
                              );
                              setAutomations(
                                await listAutomations(),
                              );
                            }}
                          >
                            Approve
                          </button>
                        )}

                      <button
                        className="ghost-button"
                        onClick={async () => {
                          await updateAutomation(automation.id, {
                            enabled: !automation.enabled,
                          });
                          setAutomations(
                            await listAutomations(),
                          );
                        }}
                      >
                        {automation.enabled ? "Pause" : "Enable"}
                      </button>

                      <button
                        className="danger-button"
                        onClick={async () => {
                          await deleteAutomation(automation.id);
                          setAutomations(
                            await listAutomations(),
                          );
                        }}
                      >
                        Delete
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <Empty
                  title="No automations"
                  text="Create a recurring workflow; execution becomes active when your scheduler/worker is configured."
                />
              )}
            </Panel>
          </>
        )}

        {surface === "files" && (
          <Panel
            title="File library"
            desc="Source material ready for chats and projects."
            action={
              <label className="primary-button upload-button">
                Upload

                <input
                  type="file"
                  onChange={async (event) => {
                    const file = event.target.files?.[0];

                    if (!file) return;

                    setLoading(true);

                    try {
                      await uploadDocument(file);
                      await refreshDocs();
                    } catch (err) {
                      setError(
                        err instanceof Error
                          ? err.message
                          : "Upload failed",
                      );
                    } finally {
                      setLoading(false);
                    }
                  }}
                />
              </label>
            }
          >
            {docs.length ? (
              <div className="file-table">
                <div className="file-head">
                  <span>Name</span>
                  <span>Type</span>
                  <span>Size</span>
                  <span>Status</span>
                  <span />
                </div>

                {docs.map((doc) => (
                  <div className="file-row" key={doc.id}>
                    <span>
                      <Icon name="file" size={15} />
                      <strong>{doc.filename}</strong>
                    </span>

                    <span>{doc.extension.toUpperCase()}</span>

                    <span>
                      {Math.max(
                        1,
                        Math.round(doc.size_bytes / 1024),
                      )}{" "}
                      KB
                    </span>

                    <span>
                      <span className="mini-badge">
                        {doc.status} · index {doc.index_revision}
                      </span>
                      <small>{doc.folder || "Unfiled"}</small>
                    </span>

                    <div className="agent-card-actions">
                      <button className="ghost-button" onClick={async () => { await reindexDocument(doc.id); await refreshDocs(); }}>Re-index</button>
                      <button className="ghost-button" onClick={async () => {
                        const folder = window.prompt("Folder path", doc.folder || "");
                        if (folder === null) return;
                        const projectName = window.prompt(`Project name (blank for none)\n${projects.map(project => project.name).join("\n")}`, projects.find(project => project.id === doc.project_id)?.name || "");
                        if (projectName === null) return;
                        const project = projects.find(item => item.name.toLowerCase() === projectName.trim().toLowerCase());
                        if (projectName.trim() && !project) { setError("Choose an existing project name."); return; }
                        await updateDocumentScope(doc.id, { project_id: project?.id || null, folder });
                        await refreshDocs();
                      }}>Organize</button>
                      <button className="ghost-button" onClick={async () => { await deleteDocument(doc.id); await refreshDocs(); }}>Delete</button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <Empty
                title="No files"
                text="Upload PDFs, DOCX, TXT or CSV files and Falcon will index them for retrieval."
              />
            )}
          </Panel>
        )}

        {surface === "knowledge" && (
          <>
            <Panel title="Search knowledge" desc="Search only your processed documents and inspect exact chunk citations.">
              <div className="memory-editor">
                <input value={knowledgeQuery} onChange={event => setKnowledgeQuery(event.target.value)} placeholder="Search your knowledge library…" />
                <div className="panel-actions"><button className="primary-button" disabled={!knowledgeQuery.trim() || loading} onClick={async () => {
                  setLoading(true); setError(null);
                  try { setKnowledgeResult(await searchKnowledge(knowledgeQuery)); }
                  catch (err) { setError(err instanceof Error ? err.message : "Knowledge search failed"); }
                  finally { setLoading(false); }
                }}>{loading ? "Searching…" : "Search"}</button></div>
              </div>
              {knowledgeResult && <div className="source-list">
                {knowledgeResult.results.map((item, index) => <div className="source-row" key={`${item.citation.document_id}-${item.citation.chunk}-${index}`}>
                  <span className="source-icon">{index + 1}</span>
                  <div><strong>{item.citation.filename}</strong><small>{item.text}</small><small>Page {item.citation.page ?? "n/a"} · chunk {item.citation.chunk ?? "n/a"} · index {item.citation.index_revision}</small></div>
                  <span className="mini-badge">{Math.round(item.score)}%</span>
                </div>)}
                {!knowledgeResult.results.length && <Empty title="No matching evidence" text={`Searched ${knowledgeResult.scope_count} processed documents.`} />}
              </div>}
            </Panel>
            <Panel title="Knowledge sources" desc="Real indexed documents organized by project and folder.">
              <div className="source-list">
                {docs.map(document => <div className="source-row" key={document.id}>
                  <span className="source-icon"><Icon name="file" size={16} /></span>
                  <div><strong>{document.filename}</strong><small>{document.folder || "Unfiled"} · {projects.find(project => project.id === document.project_id)?.name || "No project"}</small></div>
                  <span className="mini-badge">{document.status} · v{document.index_revision}</span>
                </div>)}
                {!docs.length && <Empty title="No knowledge sources" text="Upload a document in Files to index it for retrieval." />}
              </div>
            </Panel>
          </>
        )}

        {surface === "memory" && (
          <>
            <Panel
              title="Saved memory"
              desc="Memory is user-controlled. Review and add information Falcon can reuse."
              action={
                <button
                  className="soft-button"
                  onClick={async () =>
                    setMemories(await getMemories())
                  }
                >
                  Refresh
                </button>
              }
            >
              <div className="memory-editor">
                <input
                  value={newMemoryKey}
                  onChange={(e) =>
                    setNewMemoryKey(e.target.value)
                  }
                  placeholder="Memory key, e.g. preferred_style"
                />

                <textarea
                  rows={4}
                  value={newMemoryValue}
                  onChange={(e) =>
                    setNewMemoryValue(e.target.value)
                  }
                  placeholder="What should Falcon remember?"
                />

                <div className="panel-actions">
                  <button
                    className="primary-button"
                    disabled={
                      !newMemoryKey.trim() ||
                      !newMemoryValue.trim()
                    }
                    onClick={async () => {
                      await saveMemory(
                        newMemoryKey,
                        newMemoryValue,
                      );

                      setNewMemoryKey("");
                      setNewMemoryValue("");
                      setMemories(await getMemories());
                    }}
                  >
                    Save memory <span>→</span>
                  </button>
                </div>
              </div>
            </Panel>

            <Panel title="Current memories">
              {memories.length ? (
                <div className="memory-list">
                  {memories.map((memory) => (
                    <div
                      className="memory-row"
                      key={`${memory.id}-${memory.key}`}
                    >
                      <div>
                        <strong>{memory.key}</strong>
                        <p>{memory.value}</p>
                      </div>

                      <span>Saved</span>
                    </div>
                  ))}
                </div>
              ) : (
                <Empty
                  title="No saved memories"
                  text="Add only information you want Falcon to carry into future conversations."
                />
              )}
            </Panel>
          </>
        )}

        {surface === "connectors" && (
          <Panel
            title="Connected apps"
            desc="Connect services Falcon can use. GitHub is live with a PAT; other connectors stay catalog-honest until operators enable them."
          >
            <div className="connector-grid">
              {connectors.map((connector) => (
                <article
                  className="connector-card"
                  key={connector.id}
                >
                  <div className="connector-logo">
                    {connector.name.slice(0, 1)}
                  </div>

                  <div>
                    <strong>{connector.name}</strong>
                    <p>{connector.description}</p>
                    <small>
                      {connector.connection_status ||
                        connector.status}
                    </small>
                  </div>

                  <button
                    className={
                      connector.connection_status === "connected"
                        ? "connected-button"
                        : "soft-button"
                    }
                    disabled={connector.id !== "github" && !connector.installed}
                    onClick={async () => {
                      try {
                        if (connector.id === "github") {
                          return;
                        }
                        if (connector.installed) {
                          await disconnectConnector(
                            connector.id,
                          );
                        }

                        setConnectors(await getConnectors());
                      } catch (e) {
                        setError(
                          e instanceof Error
                            ? e.message
                            : "Connector action failed",
                        );
                      }
                    }}
                  >
                    {connector.id === "github"
                      ? connector.connection_status === "connected" ? "Verified" : "Configure below"
                      : connector.installed ? "Remove config" : "Not available"}
                  </button>
                </article>
              ))}
            </div>
            {connectors.find(connector => connector.id === "github") && <GitHubConnectorWorkspace connector={connectors.find(connector => connector.id === "github")!} onChanged={async () => setConnectors(await getConnectors())} />}
          </Panel>
        )}

        {surface === "skills" && (
          <div className="customize-layout">
            <aside className="customize-nav" aria-label="Customize sections">
              <div className="customize-nav-label">Customize</div>
              {[
                ["Skills", "spark"],
                ["Connectors", "plug"],
                ["Agents", "agent"],
                ["Instructions", "brain"],
                ["Memory", "brain"],
                ["Settings", "settings"],
              ].map(([section, icon]) => (
                <button key={section} className={customizeSection === section ? "active" : ""} onClick={() => {
                  if (section === "Memory") onNavigate("memory");
                  else if (section === "Settings") onNavigate("settings");
                  else if (section === "Agents") onNavigate("agents");
                  else setCustomizeSection(section);
                }}>
                  <Icon name={icon} size={15} /><span>{section}</span>
                </button>
              ))}
            </aside>

            <div className="customize-content">
              {skillsLoading && <p role="status">Loading capabilities…</p>}
              {skillsLoadError && <p role="alert">{skillsLoadError} Reopen Customize to retry.</p>}
              <div className="customize-intro">
                <h2>{customizeSection}</h2>
                <p>{
                  customizeSection === "Skills" ? "Reusable capabilities Falcon can apply to chats, Work and agents. Falcon turns an enabled skill on when the message needs it." :
                  customizeSection === "Instructions" ? "Account-wide guidance Falcon applies automatically to ordinary chat requests." :
                  customizeSection === "Connectors" ? "Connect apps Falcon can use. GitHub is live with a PAT; other catalog cards stay honest until enabled." :
                  "Open Agents to save specialist workers with tools, knowledge and approval policy."
                }</p>
              </div>

              {customizeSection === "Skills" && (
                <>
                  <div className="skill-filters">
                    <label>Search skills
                      <input type="search" value={skillQuery} onChange={event => setSkillQuery(event.target.value)} placeholder="Name or description" />
                    </label>
                    <label>Category
                      <select value={skillCategory} onChange={event => setSkillCategory(event.target.value)}>
                        <option value="">All categories</option>
                        {[...new Set(skills.map(skill => skill.category))].sort().map(category => <option key={category} value={category}>{category}</option>)}
                      </select>
                    </label>
                    <label><input type="checkbox" checked={enabledSkillsOnly} onChange={event => setEnabledSkillsOnly(event.target.checked)} /> Enabled only</label>
                    <button className="soft-button" onClick={() => { setSkillQuery(""); setSkillCategory(""); setEnabledSkillsOnly(false); }}>Clear filters</button>
                  </div>
                  <p role="status">{visibleSkills.length} of {skills.length} skills</p>
                  <label>Project for Work tasks
                    <select value={skillProject} onChange={event => setSkillProject(event.target.value)}>
                      <option value="">Select a project</option>
                      {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
                    </select>
                  </label>
                  <div className="skill-grid">
                    {visibleSkills.map((skill) => (
                      <article className="skill-card" key={skill.id}>
                        <div className="skill-number">{skill.category || "SKILL"}</div>
                        <h3>{skill.name}</h3>
                        <p>{skill.description}</p>
                        <small>Version {skill.version} · Run skill generates a response. Work tasks use the existing execution and approval controls.</small>
                        <button className="soft-button" disabled={!skill.enabled || !skillProject || busySkill !== null} onClick={async () => {
                          const instruction = window.prompt(`Work objective for ${skill.name}`);
                          if (!instruction?.trim()) return;
                          setBusySkill(skill.id);
                          setError(null);
                          try {
                            const job = await createSkillWork(skill.id, skillProject, instruction.trim());
                            setSkillWorkCreated(job.id);
                          }
                          catch (e) { setError(e instanceof Error ? e.message : "Could not create Work task."); }
                          finally { setBusySkill(null); }
                        }}>Create Work task</button>
                        <button className="soft-button" disabled={busySkill !== null} aria-pressed={skill.enabled} onClick={async () => {
                          setBusySkill(skill.id);
                          setError(null);
                          try {
                            const updated = await setSkillEnabled(skill.id, !skill.enabled);
                            setSkills(items => items.map(item => item.id === updated.id ? updated : item));
                          } catch (e) { setError(e instanceof Error ? e.message : "Could not update skill."); }
                          finally { setBusySkill(null); }
                        }}>{skill.enabled ? "Disable" : "Enable"}</button>
                        <button className="soft-button" disabled={!skill.enabled || busySkill !== null} onClick={async () => {
                          const instruction = window.prompt(`Instruction for ${skill.name}`);
                          if (!instruction?.trim()) return;
                          setBusySkill(skill.id);
                          setError(null);
                          try { setResult(await runSkill(skill.id, instruction.trim())); }
                          catch (e) { setError(e instanceof Error ? e.message : "Skill failed."); }
                          finally { setBusySkill(null); }
                        }}>{busySkill === skill.id ? "Working…" : "Run skill"}</button>
                      </article>
                    ))}
                  </div>
                  {skills.length > 0 && visibleSkills.length === 0 && <p>No skills match these filters. Try another search or clear the filters.</p>}
                  {skillWorkCreated && <div role="status">
                    <p>Work task created. Open Work to review its plan and progress.</p>
                    <button className="soft-button" onClick={() => onNavigate("work")}>Open Work</button>
                  </div>}
                  {Boolean(result) && <Output value={result} />}
                </>
              )}

              {customizeSection === "Connectors" && (
                <div className="customize-grid">
                  {connectors.map((connector) => (
                    <article className="customize-card" key={connector.id}>
                      <div><div className="customize-card-icon"><Icon name="plug" size={16} /></div><strong>{connector.name}</strong><p>{connector.description || "Connect this service to Falcon."}</p></div>
                      <button className="soft-button" onClick={async () => {
                        try {
                          if (connector.id === "github") onNavigate("connectors");
                          else if (connector.installed) { await disconnectConnector(connector.id); setConnectors(await getConnectors()); }
                        } catch (e) { setError(e instanceof Error ? e.message : "Connector action failed"); }
                      }} disabled={connector.id !== "github" && !connector.installed}>{connector.id === "github" ? "Open GitHub" : connector.installed ? "Remove config" : "Not available"}</button>
                    </article>
                  ))}
                </div>
              )}

              {customizeSection === "Instructions" && (
                <div className="settings-list">
                  {customInstructionsLoading && <p role="status">Loading custom instructions…</p>}
                  {customInstructionsError && <p role="alert">{customInstructionsError}</p>}
                  {customInstructionsNotice && <p role="status">{customInstructionsNotice}</p>}
                  <label>Custom instructions
                    <textarea
                      className="large-input"
                      rows={8}
                      maxLength={4000}
                      value={customInstructions}
                      disabled={customInstructionsLoading || customInstructionsBusy}
                      onChange={(event) => {
                        setCustomInstructions(event.target.value);
                        setCustomInstructionsNotice(null);
                      }}
                      placeholder="How Falcon should respond by default across your chats…"
                    />
                  </label>
                  <small>{customInstructions.length}/4000 · Applied to authenticated chat requests, not temporary chats.</small>
                  <div className="panel-actions">
                    <button
                      className="primary-button"
                      type="button"
                      disabled={
                        customInstructionsLoading
                        || customInstructionsBusy
                        || customInstructions === customInstructionsSaved
                      }
                      onClick={async () => {
                        setCustomInstructionsBusy(true);
                        setCustomInstructionsError(null);
                        setCustomInstructionsNotice(null);
                        try {
                          const saved = await setPreferences(customInstructions);
                          setCustomInstructions(saved.custom_instructions || "");
                          setCustomInstructionsSaved(saved.custom_instructions || "");
                          setCustomInstructionsNotice("Custom instructions saved.");
                        } catch (cause) {
                          setCustomInstructionsError(
                            cause instanceof Error ? cause.message : "Could not save custom instructions.",
                          );
                        } finally {
                          setCustomInstructionsBusy(false);
                        }
                      }}
                    >
                      {customInstructionsBusy ? "Saving…" : "Save instructions"}
                    </button>
                  </div>
                </div>
              )}

            </div>
          </div>
        )}
        {surface === "plugins" && (
          <Panel
            title="Plugin library"
            desc="Install reviewed tools for your account. Each plugin lists its permissions and available actions."
          >
            <div className="plugin-grid">
              {plugins.map(plugin => (
                <article className="plugin-card" key={plugin.id}>
                  <div className="plugin-card-icon"><Icon name="plug" size={18} /></div>
                  <div>
                    <strong>{plugin.name}</strong>
                    <p>{plugin.description}</p>
                    <small>{plugin.publisher} · v{plugin.version} · {plugin.category}</small>
                    <p>Permissions: {plugin.permissions.join(", ")} · {plugin.risk.replace(/_/g, " ")}</p>
                    <button className="soft-button" disabled={busyPlugin !== null} onClick={async () => {
                      setBusyPlugin(plugin.id);
                      setError(null);
                      try {
                        if (plugin.enabled) {
                          await uninstallPlugin(plugin.id);
                          setPlugins(items => items.map(item => item.id === plugin.id ? { ...item, enabled: false, installed_version: null } : item));
                          setPluginLinks(null);
                        } else {
                          const installed = await installPlugin(plugin.id);
                          setPlugins(items => items.map(item => item.id === plugin.id ? installed : item));
                        }
                      } catch (e) { setError(e instanceof Error ? e.message : "Could not update plugin."); }
                      finally { setBusyPlugin(null); }
                    }}>{busyPlugin === plugin.id ? "Working…" : plugin.enabled ? "Uninstall" : "Install"}</button>
                  </div>
                  <span>{plugin.enabled ? "Installed" : "Not installed"}</span>
                </article>
              ))}
            </div>
            {plugins.some(plugin => plugin.id === "source-links" && plugin.enabled) && (
              <div className="plugin-workspace">
                <label htmlFor="source-links-input">Text containing source links</label>
                <textarea id="source-links-input" value={pluginText} maxLength={10000}
                  onChange={event => setPluginText(event.target.value)} placeholder="Paste text with web links to inspect" />
                <button className="soft-button" disabled={!pluginText.trim() || busyPlugin !== null} onClick={async () => {
                  setBusyPlugin("source-links");
                  setError(null);
                  try { setPluginLinks((await invokePlugin("source-links", pluginText)).output.links); }
                  catch (e) { setError(e instanceof Error ? e.message : "Could not extract links."); }
                  finally { setBusyPlugin(null); }
                }}>Extract links</button>
                {pluginLinks && <div role="status">
                  <p>{pluginLinks.length ? `${pluginLinks.length} source links found` : "No web links found."}</p>
                  {pluginLinks.map(link => <p key={link}><a href={link} target="_blank" rel="noopener noreferrer">{link}</a></p>)}
                </div>}
              </div>
            )}
          </Panel>
        )}

        {surface === "artifacts" && <ArtifactWorkspace onRegisterLeaveCheck={onRegisterDeliverableLeaveCheck} />}

        {false && surface === "artifacts" && (
          <Panel
            title="Artifact library"
            desc="Files generated by Falcon are listed here and remain isolated to your account."
          >
            {artifacts.length ? (
              <div className="artifact-grid">
                {artifacts.map((artifact, index) => (
                  <article
                    className="artifact-card"
                    key={artifact.artifact_id || index}
                  >
                    <div className="artifact-preview">
                      <span>
                        {String(
                          artifact.type || "FILE",
                        ).toUpperCase()}
                      </span>
                    </div>

                    <div className="artifact-info">
                      <strong>{artifact.name}</strong>

                      <small>
                        {Math.max(
                          1,
                          Math.round(
                            Number(
                              artifact.size_bytes || 0,
                            ) / 1024,
                          ),
                        )}{" "}
                        KB · generated by Falcon
                      </small>

                      <a
                        className="ghost-button"
                        href={`${
                          (import.meta as any).env
                            ?.VITE_API_URL || "/api/v1"
                        }${artifact.download}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open
                      </a>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <Empty
                title="No artifacts yet"
                text="Generate a presentation, image, spreadsheet or other deliverable and it will appear here."
              />
            )}
          </Panel>
        )}

        {(surface === "business" ||
          surface === "intelligence" ||
          surface === "multimodal") && (
          <>
            <Panel
              title={
                surface === "business"
                  ? "Business analysis"
                  : surface === "intelligence"
                    ? "Reasoning run"
                    : "Media studio"
              }
              desc="Describe the goal and use Falcon's existing runtime."
            >
              <textarea
                className="large-input"
                rows={7}
                value={input}
                onChange={(e) =>
                  setInput(e.target.value)
                }
                placeholder={
                  surface === "business"
                    ? "Analyze pricing, competition, sales or finance…"
                    : surface === "intelligence"
                      ? "What should Falcon reason through and verify?"
                      : "Describe the image, audio, video or vision task…"
                }
              />

              <div className="panel-actions">
                <button
                  className="primary-button"
                  disabled={loading || !input.trim()}
                  onClick={() => void run()}
                >
                  {loading ? "Running…" : "Run Falcon"}{" "}
                  <span>→</span>
                </button>
              </div>
            </Panel>

            {Boolean(result) && (
              <Panel title="Result">
                <Output value={result} />
              </Panel>
            )}
          </>
        )}

        {surface === "notifications" && <NotificationInbox onReviewMissions={() => onNavigate("missions")} onReviewRun={reviewNotifiedRun} />}

        {surface === "settings" && (
          <div className="settings-layout">
            <aside className="settings-nav">
              <div className="settings-nav-label">
                Settings
              </div>

              {[
                "General",
                "Account",
                "Personalization",
                "Models",
                "Memory & Context",
                "Appearance",
                "Voice",
                "Notifications",
                "Privacy & Data",
                "Security",
                "Apps & Connectors",
                "Developer",
              ].map((section) => (
                <button
                  key={section}
                  className={
                    settingsSection === section
                      ? "active"
                      : ""
                  }
                  onClick={() =>
                    setSettingsSection(section)
                  }
                >
                  {section}
                  <span>›</span>
                </button>
              ))}

              <button onClick={() => onNavigate("billing")}>
                Plans & billing
                <span>›</span>
              </button>
            </aside>

            <div className="settings-content">
              <Panel
                title={settingsSection}
                desc={({
                  General: "Navigate your Falcon workspace and use quick commands.",
                  Account: "Your identity, sign-in and subscription entry points.",
                  Personalization: "Manage the user context Falcon can actually remember.",
                  Models: "Inspect available providers and understand model routing.",
                  "Memory & Context": "Review saved memory and temporary-chat options.",
                  Appearance: "Choose your Falcon theme.",
                  Voice: "Voice input availability and browser requirements.",
                  Notifications: "Current notification availability for Work activity.",
                  "Privacy & Data": "Export your data and manage retention or deletion.",
                  Security: "Protect your account and review active sessions.",
                  "Apps & Connectors": "Manage Falcon integrations and reusable skills.",
                  Developer: "Manage API access and developer capabilities.",
                } as Record<string, string>)[settingsSection] || "Falcon workspace settings."}
              >
                {settingsSection === "General" && (
                  <div className="settings-list">
                    <div className="settings-row">
                      <span>
                        <strong>Workspace navigation</strong>
                        <small>
                          Switch products from the Falcon logo menu. Falcon, Code, Work, Finance, News and Maps each open their own workspace.
                        </small>
                      </span>
                    </div>

                    <div className="settings-row">
                      <span>
                        <strong>
                          Command palette
                        </strong>
                        <small>
                          Quick navigation and actions
                        </small>
                      </span>
                      <span>Ctrl/Cmd + K</span>
                    </div>
                  </div>
                )}

                {settingsSection === "Account" && (
                  <div className="account-settings-stack">
                    <div className="account-profile-block">
                      <div className="account-profile-avatar">{(typeof window !== "undefined" ? (localStorage.getItem("falcon_display_name") || "U") : "U").slice(0,1).toUpperCase()}</div>
                      <div>
                        <strong>{typeof window !== "undefined" ? localStorage.getItem("falcon_display_name") || "Your Falcon account" : "Your Falcon account"}</strong>
                        <small>Personal workspace · Account profile</small>
                      </div>
                    </div>
                    <div className="settings-list">
                      <button className="settings-row" onClick={() => onNavigate("workspace")}><span><strong>Profile & workspace</strong><small>Username, organization and membership</small></span><span>Open →</span></button>
                      <button className="settings-row" onClick={() => onNavigate("security")}><span><strong>Sign-in & access</strong><small>Review authentication and active sessions.</small></span><span>Open →</span></button>
                      <button className="settings-row" onClick={() => onNavigate("billing")}><span><strong>Payment & plans</strong><small>Subscription, invoices and payment methods.</small></span><span>Open →</span></button>
                      <button className="settings-row" onClick={() => onNavigate("security")}><span><strong>Security</strong><small>Sessions, authentication and account protection.</small></span><span>Open →</span></button>
                    </div>
                  </div>
                )}

                {settingsSection === "Models" && (
                  <>
                    <p className="settings-explainer">Falcon selects a model for each request. Account-wide routing preferences are not configurable yet; the model selector in Chat applies to individual conversations.</p>

                    <div className="panel-actions">
                      <button
                        className="primary-button"
                        onClick={async () =>
                          setResult(await getProviders())
                        }
                      >
                        Inspect providers <span>→</span>
                      </button>
                    </div>
                  </>
                )}

                {settingsSection === "Personalization" && (
                  <div className="settings-list">
                    <button className="settings-row" onClick={() => onNavigate("memory")}><span><strong>Saved memory</strong><small>Review context Falcon can reuse across conversations.</small></span><span>Open →</span></button>
                    <button className="settings-row" onClick={() => { onNavigate("skills"); setCustomizeSection("Instructions"); }}>
                      <span><strong>Custom instructions</strong><small>Account-wide guidance Falcon applies to ordinary chat requests.</small></span>
                      <span>Open →</span>
                    </button>
                    {customInstructionsLoading && <p role="status">Loading custom instructions…</p>}
                    {customInstructionsError && <p role="alert">{customInstructionsError}</p>}
                    {customInstructionsNotice && <p role="status">{customInstructionsNotice}</p>}
                    <label>Custom instructions
                      <textarea
                        className="large-input"
                        rows={6}
                        maxLength={4000}
                        value={customInstructions}
                        disabled={customInstructionsLoading || customInstructionsBusy}
                        onChange={(event) => {
                          setCustomInstructions(event.target.value);
                          setCustomInstructionsNotice(null);
                        }}
                        placeholder="How Falcon should respond by default across your chats…"
                      />
                    </label>
                    <small>{customInstructions.length}/4000</small>
                    <div className="panel-actions">
                      <button
                        className="primary-button"
                        type="button"
                        disabled={
                          customInstructionsLoading
                          || customInstructionsBusy
                          || customInstructions === customInstructionsSaved
                        }
                        onClick={async () => {
                          setCustomInstructionsBusy(true);
                          setCustomInstructionsError(null);
                          setCustomInstructionsNotice(null);
                          try {
                            const saved = await setPreferences(customInstructions);
                            setCustomInstructions(saved.custom_instructions || "");
                            setCustomInstructionsSaved(saved.custom_instructions || "");
                            setCustomInstructionsNotice("Custom instructions saved.");
                          } catch (cause) {
                            setCustomInstructionsError(
                              cause instanceof Error ? cause.message : "Could not save custom instructions.",
                            );
                          } finally {
                            setCustomInstructionsBusy(false);
                          }
                        }}
                      >
                        {customInstructionsBusy ? "Saving…" : "Save instructions"}
                      </button>
                    </div>
                  </div>
                )}

                {settingsSection === "Memory & Context" && (
                  <div className="settings-list">
                    <button className="settings-row" onClick={() => onNavigate("memory")}><span><strong>Memory</strong><small>Review, edit or remove saved memories.</small></span><span>Open →</span></button>
                    <div className="settings-row"><span><strong>Temporary conversations</strong><small>Use the temporary-chat control in Chat when a conversation should not update memory.</small></span></div>
                  </div>
                )}

                {settingsSection === "Voice" && (
                  <div className="settings-list">
                    <div className="settings-row"><span><strong>Voice input</strong><small>When supported by your browser, use the microphone control in Chat. Browser permission is requested there.</small></span></div>
                  </div>
                )}

                {settingsSection === "Appearance" && (
                  <div className="settings-list">
                    <button
                      className="settings-row"
                      onClick={() =>
                        onThemeChange(
                          theme === "dark"
                            ? "light"
                            : "dark",
                        )
                      }
                    >
                      <span>
                        <strong>Theme</strong>
                        <small>
                          Switch between dark and light mode
                        </small>
                      </span>

                      <span>
                        {theme === "dark"
                          ? "Dark"
                          : "Light"}{" "}
                        →
                      </span>
                    </button>

                    <div className="appearance-preview">
                      <div className="preview-window">
                        <span />
                        <span />
                        <span />
                      </div>

                      <div>
                        <strong>
                          Falcon premium workspace
                        </strong>
                        <small>
                          Focused typography, restrained surfaces
                          and high-signal controls.
                        </small>
                      </div>
                    </div>
                  </div>
                )}

                {settingsSection === "Privacy & Data" && (
                  <div className="settings-list">
                    <button
                      className="settings-row"
                      onClick={() =>
                        onNavigate("memory")
                      }
                    >
                      <span>
                        <strong>
                          Memory controls
                        </strong>
                        <small>
                          Review and manage what Falcon remembers
                        </small>
                      </span>
                      <span>Open →</span>
                    </button>

                    <button
                      className="settings-row"
                      onClick={async () => {
                        await downloadAccountData();
                        setResult({
                          message:
                            "Your Falcon account export was downloaded.",
                        });
                      }}
                    >
                      <span>
                        <strong>
                          Download your data
                        </strong>
                        <small>
                          Export your account and workspace records
                          without credentials or secret keys
                        </small>
                      </span>
                      <span>Export JSON ↓</span>
                    </button>

                    <div className="settings-row">
                      <span>
                        <strong>Delete account</strong>
                        <small>
                          Permanently erase your Falcon account and
                          workspace data. Paid plans must be cancelled
                          first.
                        </small>
                      </span>
                    </div>
                    <div className="inline-form">
                      <input
                        type="password"
                        autoComplete="current-password"
                        value={deleteAccountPassword}
                        onChange={(event) =>
                          setDeleteAccountPassword(event.target.value)
                        }
                        placeholder="Current password"
                      />
                      <input
                        value={deleteAccountConfirmation}
                        onChange={(event) =>
                          setDeleteAccountConfirmation(event.target.value)
                        }
                        placeholder={"Type " + (getUsernameFromToken() || "your username")}
                      />
                      <button
                        className="ghost-button"
                        disabled={
                          !deleteAccountPassword ||
                          deleteAccountConfirmation !== getUsernameFromToken()
                        }
                        onClick={async () => {
                          if (!window.confirm("Permanently delete this Falcon account? This cannot be undone.")) {
                            return;
                          }
                          try {
                            await deleteAccount(deleteAccountPassword, deleteAccountConfirmation);
                            logout();
                            window.location.reload();
                          } catch (caught) {
                            setError(caught instanceof Error ? caught.message : "Account deletion failed.");
                          }
                        }}
                      >
                        Permanently delete
                      </button>
                    </div>
                  </div>
                )}

                {settingsSection === "Notifications" && (
                  <NotificationInbox onReviewMissions={()=>onNavigate("missions")} onReviewRun={reviewNotifiedRun} />
                )}

                {settingsSection === "Apps & Connectors" && (
                  <div className="settings-list">
                    <button className="settings-row" onClick={() => onNavigate("connectors")}><span><strong>Connected apps</strong><small>Connect services Falcon can work with.</small></span><span>Open →</span></button>
                    <button className="settings-row" onClick={() => onNavigate("skills")}><span><strong>Skills & tools</strong><small>Manage reusable capabilities and workflows.</small></span><span>Open →</span></button>
                  </div>
                )}

                {settingsSection === "Developer" && (
                  <div className="settings-list">
                    <button className="settings-row" onClick={() => onNavigate("api")}><span><strong>API keys</strong><small>Create and revoke developer access keys.</small></span><span>Open →</span></button>
                    <div className="settings-row"><span><strong>Developer diagnostics</strong><small>Advanced workspace diagnostics are not available yet.</small></span></div>
                  </div>
                )}

                {settingsSection === "Security" && (
                  <div className="settings-list">
                    <button
                      className="settings-row"
                      onClick={() =>
                        onNavigate("security")
                      }
                    >
                      <span>
                        <strong>
                          Sessions & access
                        </strong>
                        <small>
                          Review browsers and revoke access
                        </small>
                      </span>
                      <span>Open →</span>
                    </button>

                    <div className="settings-row">
                      <span>
                        <strong>
                          Transport security
                        </strong>
                        <small>
                          Use HTTPS for deployed Falcon environments.
                        </small>
                      </span>
                    </div>
                  </div>
                )}
              </Panel>

              {Boolean(result) && (
                <Panel title="System data">
                  <Output value={result} />
                </Panel>
              )}
            </div>
          </div>
        )}

        {surface === "billing" && (
          <>
            {billingReturn && <div className="billing-return-notice" role="status"><div><strong>{billingReturn === "returned" ? "Returned from checkout" : "Checkout was cancelled"}</strong><p>{billingReturn === "returned" ? "Payment is not confirmed by the redirect alone. Your plan below updates when Falcon receives and verifies the provider event." : "No new plan was selected. Your current plan remains shown below."}</p></div><button className="soft-button" onClick={dismissBillingReturn}>Dismiss</button></div>}
            <div className="billing-hero-card">
              <div>
                <div className="billing-kicker">
                  CURRENT PLAN
                </div>

                <h2>
                  {subscription?.plan ||
                    org?.plan ||
                    "Personal"}
                </h2>

                <p>
                  {subscription?.status
                    ? `Subscription ${subscription.status}.`
                    : "Subscription details are unavailable."}
                </p>
              </div>

              <div className="billing-status">
                <span className="status-dot" />
                {subscription?.status ||
                  "Unavailable"}
              </div>
            </div>

            <Stats
              items={[
                [
                  subscription?.plan ||
                    org?.plan ||
                    "Personal",
                  "Plan",
                ],
                [
                  usage
                    ? String(usage.limit)
                    : "—",
                  "Monthly limit",
                ],
                [
                  usage
                    ? String(usage.remaining)
                    : "—",
                  "Remaining",
                ],
                [
                  subscription?.status || "—",
                  "Subscription",
                ],
              ]}
            />

            <Panel
              title="Plans"
              desc="Choose the capacity and collaboration level that matches your work."
            >
              <div className="plan-grid">
                {Object.entries(plans).length ? (
                  Object.entries(plans).map(
                    ([name, plan]) => {
                      const currentPlan = String(
                        subscription?.plan ||
                          org?.plan ||
                          "",
                      );

                      const isCurrent =
                        currentPlan.toLowerCase() ===
                        name.toLowerCase();

                      return (
                        <article
                          className={`plan-card ${
                            isCurrent ? "current" : ""
                          }`}
                          key={name}
                        >
                          <div className="plan-card-head">
                            <div>
                              <span className="plan-eyebrow">
                                FALCON
                              </span>
                              <h3>{name}</h3>
                            </div>

                            {isCurrent && (
                              <span className="mini-badge">
                                Current
                              </span>
                            )}
                          </div>

                          <strong>
                            {(() => {
                              const value = plan?.price ?? plan?.monthly_price;
                              if (value === undefined || value === null || value === "") return "Custom";
                              if (name.toLowerCase() === "enterprise") return "Custom";
                              return Number(value) === 0 ? "Free" : `$${value}/mo`;
                            })()}
                          </strong>

                          <p>
                            {String(
                              plan?.description ??
                                "Falcon workspace plan.",
                            )}
                          </p>

                          <ul>
                            {typeof plan?.monthly_requests === "number" && <li>{plan.monthly_requests.toLocaleString()} monthly requests</li>}
                            {typeof plan?.members === "number" && <li>Up to {plan.members.toLocaleString()} member{plan.members === 1 ? "" : "s"}</li>}
                          </ul>

                          <button
                            className={
                              isCurrent
                                ? "soft-button"
                                : "primary-button"
                            }
                            disabled={isCurrent || billingBusy || !billingProviderConfigured || name.toLowerCase() === "free"}
                            onClick={() => void chooseBillingPlan(name)}
                          >
                            {isCurrent
                              ? "Current plan"
                              : !billingProviderConfigured ? "Checkout unavailable" : name.toLowerCase() === "free" ? "Free plan" : billingBusy ? "Opening checkout…" : "Choose plan"}
                          </button>
                        </article>
                      );
                    },
                  )
                ) : (
                  <Empty
                    title="Plans will appear here"
                    text="Connect the production billing provider to publish plan pricing and checkout."
                  />
                )}
              </div>
            </Panel>

            <Panel
              title="Billing status"
              desc="Production checkout and invoices are handled by the configured billing provider."
            >
              <div className="billing-row">
                <div>
                  <strong>Customer</strong>
                  <small>
                    {subscription?.provider_customer_id ||
                      "Not linked yet"}
                  </small>
                </div>

                <span className="mini-badge">
                  {subscription?.provider_customer_id
                    ? "Linked"
                    : "Pending"}
                </span>
              </div>

              {subscription?.provider_customer_id && <div className="billing-row"><div><strong>Manage subscription</strong><small>Open your payment provider's secure billing portal.</small></div><button className="soft-button" disabled={billingBusy || !billingProviderConfigured} onClick={() => void manageBilling()}>{billingBusy ? "Opening…" : "Manage billing"}</button></div>}

              <div className="billing-row">
                <div>
                  <strong>Usage</strong>
                  <small>
                    Review current usage before changing
                    capacity.
                  </small>
                </div>

                <button
                  className="ghost-button"
                  onClick={() =>
                    onNavigate("usage")
                  }
                >
                  View usage →
                </button>
              </div>
            </Panel>
          </>
        )}

        {surface === "usage" && (
          <>
            <Stats
              items={[
                [
                  usage ? `${usage.used}` : "—",
                  "Usage",
                ],
                [
                  usage
                    ? `${usage.remaining}`
                    : "—",
                  "Remaining",
                ],
                [
                  usage?.plan || "—",
                  "Plan",
                ],
                [
                  usage
                    ? `${usage.limit}`
                    : "—",
                  "Limit",
                ],
              ]}
            />

            <Panel
              title="Usage overview"
              desc="Live organization usage from the Falcon API."
            >
              <div className="usage-meter">
                <span
                  style={{
                    width: usage?.limit
                      ? `${Math.min(
                          100,
                          (usage.used /
                            usage.limit) *
                            100,
                        )}%`
                      : "0%",
                  }}
                />
              </div>

              <p className="muted-copy">
                {usage
                  ? `${usage.used} used of ${usage.limit}. ${usage.remaining} remaining.`
                  : "Usage information is not available yet."}
              </p>
            </Panel>
          </>
        )}

        {surface === "security" && (
          <>
            <Stats
              items={[
                [
                  sessions.length
                    ? "Good"
                    : "—",
                  "Account",
                ],
                [
                  String(sessions.length),
                  "Active sessions",
                ],
                ["On", "Secure transport"],
                ["On", "Access controls"],
              ]}
            />

            <Panel
              title="Multi-factor authentication"
              desc="Protect sign-in with an authenticator app and single-use recovery codes."
            >
              <div className="settings-list">
                <div className="settings-row">
                  <span>
                    <strong>{mfaStatus?.enabled ? "MFA enabled" : "MFA not enabled"}</strong>
                    <small>
                      {mfaStatus?.enabled
                        ? String(mfaStatus.recovery_codes_remaining) + " unused recovery codes remain."
                        : "Add a TOTP authenticator before relying on this account for sensitive work."}
                    </small>
                  </span>
                  {!mfaStatus?.enabled && (
                    <button
                      className="ghost-button"
                      onClick={async () => {
                        const setup = await setupMfa();
                        setMfaSetupSecret(setup.secret);
                        setMfaRecoveryCodes([]);
                      }}
                    >
                      Set up
                    </button>
                  )}
                </div>

                {mfaSetupSecret && !mfaStatus?.enabled && (
                  <>
                    <div className="secret-box">
                      <strong>Authenticator secret</strong>
                      <code>{mfaSetupSecret}</code>
                      <small>Add this secret to your authenticator, then enter its current code.</small>
                    </div>
                    <div className="inline-form">
                      <input value={mfaCode} onChange={(event) => setMfaCode(event.target.value)} inputMode="numeric" placeholder="6-digit code" />
                      <button
                        className="primary-button"
                        disabled={mfaCode.length < 6}
                        onClick={async () => {
                          const enabled = await enableMfa(mfaCode);
                          setMfaRecoveryCodes(enabled.recovery_codes || []);
                          setMfaStatus(await getMfaStatus());
                          setMfaSetupSecret("");
                          setMfaCode("");
                        }}
                      >
                        Verify and enable
                      </button>
                    </div>
                  </>
                )}

                {mfaStatus?.enabled && (
                  <div className="inline-form">
                    <input value={mfaCode} onChange={(event) => setMfaCode(event.target.value)} inputMode="numeric" placeholder="Current authenticator code" />
                    <button
                      className="ghost-button"
                      disabled={mfaCode.length < 6}
                      onClick={async () => {
                        const rotated = await rotateMfaRecoveryCodes(mfaCode);
                        setMfaRecoveryCodes(rotated.recovery_codes);
                        setMfaStatus(await getMfaStatus());
                        setMfaCode("");
                      }}
                    >
                      Replace recovery codes
                    </button>
                    <button
                      className="ghost-button"
                      disabled={mfaCode.length < 6}
                      onClick={async () => {
                        await disableMfa(mfaCode);
                        setMfaStatus(await getMfaStatus());
                        setMfaRecoveryCodes([]);
                        setMfaCode("");
                      }}
                    >
                      Disable MFA
                    </button>
                  </div>
                )}

                {mfaRecoveryCodes.length > 0 && (
                  <div className="secret-box">
                    <strong>Save these recovery codes now</strong>
                    <code>{mfaRecoveryCodes.join("\n")}</code>
                    <small>Each code works once. Falcon will not show this set again.</small>
                  </div>
                )}
              </div>
            </Panel>

            <Panel title="Connected sign-in methods" desc="Link a provider you control to this Falcon account.">
              {socialNotice && <p>{socialNotice}</p>}
              <div className="settings-list">
                {(["google", "github"] as const).map((provider) => {
                  const linked = socialIdentities.filter((identity) => identity.provider === provider);
                  return <div className="settings-row" key={provider}>
                    <span><strong>{provider === "google" ? "Google" : "GitHub"}</strong><small>{linked.length ? linked.map((identity) => identity.email).join(", ") : socialProviders[provider] ? "Available to link" : "Not configured"}</small></span>
                    {socialProviders[provider] && <button className="ghost-button" onClick={async () => {
                      try { window.location.assign(await getSocialLinkAuthorizationUrl(provider)); }
                      catch (err) { setError(err instanceof Error ? err.message : "Could not start provider link."); }
                    }}>Link</button>}
                  </div>;
                })}
              </div>
              {socialIdentities.length > 0 && <div className="settings-list">
                <label>Current Falcon password<input type="password" value={socialPassword} onChange={(event) => setSocialPassword(event.target.value)} autoComplete="current-password" placeholder="Required to unlink" /></label>
                {socialIdentities.map((identity) => <div className="settings-row" key={identity.id}>
                  <span><strong>{identity.provider === "google" ? "Google" : "GitHub"}</strong><small>{identity.email}</small></span>
                  <button className="ghost-button" disabled={!socialPassword} onClick={async () => {
                    try { await unlinkSocialIdentity(identity.id, socialPassword); setSocialIdentities(await listSocialIdentities()); setSocialPassword(""); setSocialNotice("Sign-in method unlinked."); }
                    catch (err) { setError(err instanceof Error ? err.message : "Could not unlink provider."); }
                  }}>Unlink</button>
                </div>)}
              </div>}
            </Panel>

            <Panel
              title="Sessions"
              desc="Revoke sessions you no longer recognize."
            >
              {sessions.some((session: any) => session.active && !session.current) && (
                <div className="settings-actions">
                  <button className="ghost-button" onClick={async () => {
                    await revokeOtherSessions();
                    setSessions(await getSessions());
                  }}>Revoke all other sessions</button>
                </div>
              )}
              {sessions.length ? (
                <div className="session-list">
                  {sessions.map((session: any, index) => (
                    <div
                      className="session-row"
                      key={session.id || index}
                    >
                      <span className="session-icon">
                        PC
                      </span>

                      <div>
                        <strong>
                          {session.user_agent ||
                            session.device ||
                            "Browser session"}
                        </strong>

                        <small>
                          {session.current
                            ? "Current session"
                            : session.revoked
                              ? "Revoked"
                              : session.active
                                ? `Active${session.ip_address ? ` · ${session.ip_address}` : ""}`
                                : "Expired"}
                        </small>
                      </div>

                      {session.current ? (
                        <span className="mini-badge">
                          {session.new_environment ? "Current · New sign-in" : "Current"}
                        </span>
                      ) : session.active ? (
                        <button
                          className="ghost-button"
                          onClick={async () => {
                            if (session.id) {
                              await revokeSession(
                                session.id,
                              );
                              setSessions(
                                await getSessions(),
                              );
                            }
                          }}
                        >
                          Revoke
                        </button>
                      ) : <span className="mini-badge">Inactive</span>}
                    </div>
                  ))}
                </div>
              ) : (
                <Empty
                  title="No session data"
                  text="Your account session list will appear here."
                />
              )}
            </Panel>
          </>
        )}

        {surface === "api" && (
          <>
            <Panel
              title="API access"
              desc="Create a developer key for your own Falcon integrations."
            >
              <div className="inline-form">
                <input
                  value={apiKeyName}
                  onChange={(e) =>
                    setApiKeyName(e.target.value)
                  }
                  placeholder="Key name, e.g. Production app"
                />

                <button
                  className="primary-button"
                  disabled={!apiKeyName.trim()}
                  onClick={async () => {
                    const created = await createApiKey(
                      apiKeyName.trim(),
                    );

                    setNewKey(created.api_key);
                    setApiKeyName("");
                    setApiKeys(await listApiKeys());
                  }}
                >
                  Create key
                </button>
              </div>

              {newKey && (
                <div className="secret-box">
                  <strong>Copy this key now</strong>
                  <code>{newKey}</code>
                  <small>
                    For security, Falcon may not show it
                    again.
                  </small>
                </div>
              )}

              <div className="api-key-list">
                {apiKeys.map((key) => (
                  <div
                    className="api-key-row"
                    key={key.id}
                  >
                    <div>
                      <strong>{key.name}</strong>
                      <small>
                        {key.prefix} ·{" "}
                        {key.revoked
                          ? "revoked"
                          : "active"}
                      </small>
                    </div>

                    {!key.revoked && (
                      <button
                        className="danger-button"
                        onClick={async () => {
                          await revokeApiKey(
                            key.id,
                          );
                          setApiKeys(
                            await listApiKeys(),
                          );
                        }}
                      >
                        Revoke
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </Panel>
          </>
        )}

        {surface === "workspace" && (
          <Panel
            title="Workspace"
            desc="Organization and membership information."
          >
            <div className="workspace-summary">
              <div>
                <span>Organization</span>
                <strong>
                  {org?.name ||
                    "Personal workspace"}
                </strong>
              </div>

              <div>
                <span>Plan</span>
                <strong>
                  {org?.plan || "Personal"}
                </strong>
              </div>

              <div>
                <span>Owner</span>
                <strong>
                  {org?.owner_username ||
                    "You"}
                </strong>
              </div>
            </div>

            <div className="member-list">
              {(org?.members || []).map(
                (member: any) => (
                  <div
                    className="member-row"
                    key={member.username}
                  >
                    <span className="avatar-small">
                      {String(
                        member.username || "?",
                      )
                        .slice(0, 1)
                        .toUpperCase()}
                    </span>

                    <div>
                      <strong>
                        {member.username}
                      </strong>
                      <small>
                        Workspace member
                      </small>
                    </div>

                    <span className="mini-badge">
                      {member.role}
                    </span>
                  </div>
                ),
              )}
            </div>
          </Panel>
        )}

        {error && (
          <div className="error-banner">
            {error}
            <button
              onClick={() => setError(null)}
              aria-label="Dismiss error"
            >
              ×
            </button>
          </div>
        )}

      </div>
    </section>
  );
}
