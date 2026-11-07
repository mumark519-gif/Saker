import React, { useMemo, useState } from "react";
import type { ProductSurface, ThemeMode, WorkspaceMode } from "../app/App";
import {
  analyzeBusiness,
  getMemories,
  getMultimodalRequirements,
  getPlugins,
  planResearch,
  runAgent,
  runIntelligence,
  saveMemory,
  uploadDocument,
} from "../lib/api";

const iconPaths: Record<string, string> = {
  chat: "M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v7a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 3v-3.2a2.5 2.5 0 0 1-1.5-2.3v-7Z",
  projects:
    "M3.5 6.5A2.5 2.5 0 0 1 6 4h4l2 2h6.5A2.5 2.5 0 0 1 21 8.5v8A2.5 2.5 0 0 1 18.5 19h-12A2.5 2.5 0 0 1 4 16.5l-.5-10Z",
  research:
    "m21 21-4.4-4.4m2.4-5.1a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Z",
  agents:
    "M12 3v3m0 12v3M3 12h3m12 0h3M5.6 5.6l2.1 2.1m8.6 8.6 2.1 2.1m0-12.8-2.1 2.1M7.7 16.3l-2.1 2.1M12 8a4 4 0 1 0 0 8 4 4 0 0 0-0-8Z",
  tasks: "M5 6.5h14M5 12h10M5 17.5h7M18 15.5l2 2 4-4",
  code: "m8 9-3 3 3 3m8-6 3 3-3 3m-3-9-2 12",
  files:
    "M7 3h7l4 4v14H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm7 0v5h5",
  documents:
    "M7 3h7l4 4v14H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm3 9h5m-5 4h5",
  knowledge:
    "M9 5.5a3 3 0 0 0-5.5 1.6A3.2 3.2 0 0 0 5 13a3.2 3.2 0 0 0 2.5 5.5A3 3 0 0 0 13 18V7a3 3 0 0 0-4-1.5ZM15 5.5a3 3 0 0 1 5.5 1.6A3.2 3.2 0 0 1 19 13a3.2 3.2 0 0 1-2.5 5.5A3 3 0 0 1 11 18V7a3 3 0 0 1 4-1.5Z",
  memory:
    "M12 3a9 9 0 1 0 9 9M12 7v5l3 2",
  intelligence:
    "M12 3v4m0 10v4M3 12h4m10 0h4M5.6 5.6l2.8 2.8m7.2 7.2 2.8 2.8m0-12.8-2.8 2.8M8.4 15.6l-2.8 2.8M12 8a4 4 0 1 0 0 8 4 4 0 0 0-0-8Z",
  multimodal:
    "M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v13a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 18.5v-13ZM7 16l3-3 2.5 2 2-2 3.5 3",
  connectors:
    "M8 12h8m-5-9v4m6-4v4M7 8h10v5a5 5 0 0 1-10 0V8Z",
  plugins:
    "M12 2v5m0 10v5M2 12h5m10 0h5M4.9 4.9l3.5 3.5m7.2 7.2 3.5 3.5m0-14.2-3.5 3.5m-7.2 7.2-3.5 3.5",
  skills:
    "m12 3 1.5 5.5L19 10l-5.5 1.5L12 17l-1.5-5.5L5 10l5.5-1.5L12 3Z",
  artifacts:
    "M6 3h9l4 4v14H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm9 0v5h5",
  business:
    "M4 19V9m5 10V5m6 14v-7m5 7V3",
  settings:
    "M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Zm0-5v2m0 13v2M3 12h2m14 0h2",
  usage:
    "M4 19V9m5 10V5m6 14v-7m5 7V3",
  security:
    "M12 3 20 6v6c0 5-3.3 8-8 9-4.7-1-8-4-8-9V6l8-3Zm-3 9 2 2 4-4",
  api:
    "m8 9-3 3 3 3m8-6 3 3-3 3m-3-9-2 12",
  workspace:
    "M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v11a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 17.5v-11ZM8 9h8m-8 4h5",
  billing:
    "M4 7.5A2.5 2.5 0 0 1 6.5 5h11A2.5 2.5 0 0 1 20 7.5v9A2.5 2.5 0 0 1 17.5 19h-11A2.5 2.5 0 0 1 4 16.5v-9Zm0 4h16",
  notifications:
    "M12 3a5 5 0 0 1 5 5v2.5l2 3.5v2H5v-2l2-3.5V8a5 5 0 0 1 5-5Zm-1 16h2",
  finance:
    "M5 18V7m7 11V5m7 13V9M4 18h16",
  news:
    "M6 5h12a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm0 5h12M8 9v7m8-7v7",
  maps:
    "M9 18 3 20V6l6-2 6 2 6-2v14l-6 2-6-2Zm0-14v14m6-12v14",
  work:
    "M7 6.5A2.5 2.5 0 0 1 9.5 4h5A2.5 2.5 0 0 1 17 6.5V8h1.5A2.5 2.5 0 0 1 21 10.5v7A2.5 2.5 0 0 1 18.5 20h-13A2.5 2.5 0 0 1 3 17.5v-7A2.5 2.5 0 0 1 5.5 8H7V6.5Zm2 1.5h6",
  missions:
    "M12 3v4m0 14v4M3 12h4m14 0h4M5.6 5.6l2.8 2.8m7.2 7.2 2.8 2.8m0-12.8-2.8 2.8M8.4 15.6l-2.8 2.8",
  runs:
    "M4 12a8 8 0 1 1 16 0 8 8 0 0 1-16 0Zm8-5v5l3 2",
  "live-view":
    "M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v7a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 3v-3.2A2.5 2.5 0 0 1 4 12.5v-7Z",
  decisions:
    "M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm2 8 2.5 2.5L16 7",
  proof:
    "M7 4.5h10a2.5 2.5 0 0 1 2.5 2.5V13a5 5 0 0 1-5 5H10a5 5 0 0 1-5-5V7A2.5 2.5 0 0 1 7 4.5Zm4 4h5m-5 4h5",
  routines:
    "M7 7h10M7 12h10M7 17h6M18 4v2m0 12v2m-12-2v2M6 4v2",
};

function Icon({
  name,
  size = 18,
}: {
  name: string;
  size?: number;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={iconPaths[name] ?? iconPaths.skills} />
    </svg>
  );
}

const titles: Record<WorkspaceMode, string> = {
  chat: "Chat",
  projects: "Projects",
  research: "Research",
  agents: "Agents",
  tasks: "Tasks",
  code: "Code",
  files: "Files",
  documents: "Documents",
  knowledge: "Knowledge",
  memory: "Memory",
  connectors: "Connectors",
  plugins: "Plugins",
  skills: "Skills",
  multimodal: "Media Studio",
  artifacts: "Artifacts",
  business: "Business",
  intelligence: "Intelligence",
  settings: "Settings",
  usage: "Usage & Billing",
  security: "Security",
  api: "API & Developer",
  workspace: "Workspace",
  admin: "Platform administration",
  billing: "Billing",
  notifications: "Notifications",
  finance: "Finance",
  news: "News",
  maps: "Maps",
  work: "Work",
  missions: "Missions",
  runs: "Runs",
  "live-view": "Live View",
  decisions: "Decisions",
  proof: "Proof",
  routines: "Routines",
};

const descriptions: Record<WorkspaceMode, string> = {
  chat: "Talk with Falcon and work with your files, tools and context.",
  projects: "Persistent spaces for conversations, files, knowledge and work.",
  research: "Investigate questions with structured plans, evidence and sources.",
  agents: "Build and run reusable autonomous AI workers.",
  tasks: "Run and schedule background workflows and automations.",
  code: "Build, inspect, test and review software with Falcon.",
  files: "Upload and organize documents for Falcon to use.",
  documents: "Create, inspect and work with documents.",
  knowledge: "Persistent sources Falcon can retrieve from.",
  memory: "Review and manage information Falcon remembers.",
  connectors: "Connect Falcon to external tools and data.",
  plugins: "Extend Falcon with external capabilities.",
  skills: "Reusable capabilities for specialized workflows.",
  multimodal: "Work with images, audio, video and other media.",
  artifacts: "View and manage deliverables created by Falcon.",
  business: "Analyze business questions and turn evidence into action.",
  intelligence:
    "Run Falcon's unified cognition pipeline: understand, plan, execute, reflect and verify.",
  settings: "Configure Falcon and your account.",
  usage: "Monitor usage, limits and billing.",
  security: "Manage account security and data controls.",
  api: "Manage API access and developer workflows.",
  workspace: "Manage your shared Falcon workspace.",
  admin: "Requires explicit server-enforced platform administrator permission.",
  billing: "Track plans, invoices and subscription entitlements.",
  notifications: "Review alerts, updates and operational status changes.",
  finance: "Analyze markets, statements and investment decisions with evidence.",
  news: "Monitor company, market and industry developments in context.",
  maps: "Explore geospatial context for operations, locations and travel.",
  work: "Coordinate durable jobs, milestones and execution outcomes.",
  missions: "Manage larger multi-step objectives and worker handoffs.",
  runs: "Inspect execution history, diagnostics and proofs of work.",
  "live-view": "Monitor active work as it progresses in real time.",
  decisions: "Review the decisions Falcon made and the reasoning behind them.",
  proof: "Validate evidence, artifacts and completion claims.",
  routines: "Repeat trusted operational playbooks and templates.",
};

const prompts: Record<WorkspaceMode, string> = {
  chat: "What can I help you with?",
  projects: "What are you working on?",
  research: "What should Falcon investigate?",
  agents: "What should your agent accomplish?",
  tasks: "What should Falcon automate?",
  code: "What should Falcon build or fix?",
  files: "What would you like to do with your files?",
  documents: "What document should Falcon help you create?",
  knowledge: "What would you like to find in your knowledge?",
  memory: "What should Falcon remember?",
  connectors: "What tools should Falcon connect to?",
  plugins: "What capability would you like to add?",
  skills: "What skill should Falcon use?",
  multimodal: "What would you like to create or analyze?",
  artifacts: "What deliverable would you like to open?",
  business: "What business problem should Falcon analyze?",
  intelligence: "What should Falcon reason through?",
  settings: "What would you like to configure?",
  usage: "What would you like to review?",
  security: "What security setting would you like to manage?",
  api: "What would you like to build with Falcon?",
  workspace: "What would you like to manage?",
  admin: "Which platform diagnostics should you review?",
  billing: "What subscription or billing question should Falcon review?",
  notifications: "What updates do you want to check?",
  finance: "What market or investment question should Falcon analyze?",
  news: "What market developments should Falcon evaluate?",
  maps: "What location or route should Falcon inspect?",
  work: "What outcome should Falcon execute?",
  missions: "What larger objective should Falcon coordinate?",
  runs: "What execution should Falcon inspect?",
  "live-view": "What active work would you like to monitor?",
  decisions: "What decision should Falcon revisit?",
  proof: "What evidence do you want Falcon to verify?",
  routines: "What repeatable workflow should Falcon prepare?",
};

const modeOrder: WorkspaceMode[] = [
  "chat",
  "projects",
  "research",
  "agents",
  "tasks",
  "code",
  "files",
  "documents",
  "knowledge",
  "memory",
  "connectors",
  "plugins",
  "skills",
  "multimodal",
  "artifacts",
  "business",
  "intelligence",
  "settings",
  "usage",
  "security",
  "api",
  "workspace",
  "billing",
  "notifications",
  "finance",
  "news",
  "maps",
  "work",
  "missions",
  "runs",
  "live-view",
  "decisions",
  "proof",
  "routines",
];

function Panel({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="product-panel">
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

function Output({ value }: { value: unknown }) {
  if (value == null) return null;

  return (
    <div className="result-shell">
      <div className="result-head">
        <span>Falcon output</span>
        <button
          className="ghost-button"
          onClick={() => {
            const text =
              typeof value === "string"
                ? value
                : JSON.stringify(value, null, 2);

            void navigator.clipboard?.writeText(text);
          }}
        >
          Copy
        </button>
      </div>

      <pre>
        {typeof value === "string"
          ? value
          : JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
}

function Stats({
  items,
}: {
  items: Array<[string, string]>;
}) {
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

export default function Workspace({
  mode,
  onNavigate,
  onMenuClick,
  theme,
  onThemeChange,
}: {
  mode: WorkspaceMode;
  onNavigate: (surface: ProductSurface) => void;
  onMenuClick?: () => void;
  theme?: ThemeMode;
  onThemeChange?: (theme: ThemeMode) => void;
}) {
  const [input, setInput] = useState("");
  const [result, setResult] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [memoryKey, setMemoryKey] = useState("");
  const [memoryValue, setMemoryValue] = useState("");
  const [selectedTab, setSelectedTab] = useState("Overview");
  const [search, setSearch] = useState("");
  const [connected, setConnected] = useState<Record<string, boolean>>({});
  const [uploading, setUploading] = useState(false);

  const tabs = useMemo(() => {
    switch (mode) {
      case "projects":
        return ["Overview", "Chats", "Files", "Knowledge", "Tasks"];
      case "agents":
        return ["Overview", "Builder", "Runs"];
      case "research":
        return ["Overview", "Sources", "Reports"];
      case "code":
        return ["Overview", "Repository", "Changes", "Tests"];
      case "settings":
        return ["General", "Models", "Appearance", "Privacy"];
      default:
        return ["Overview"];
    }
  }, [mode]);

  const run = async () => {
    if (!input.trim()) return;

    setLoading(true);
    setError(null);

    try {
      if (mode === "agents") {
        setResult(await runAgent(input));
      } else if (mode === "research") {
        setResult(await planResearch(input));
      } else if (mode === "business") {
        setResult(await analyzeBusiness(input));
      } else if (mode === "intelligence") {
        setResult(await runIntelligence(input));
      } else if (mode === "multimodal") {
        setResult(await getMultimodalRequirements(input));
      } else {
        setResult({
          status: "ready",
          message: `Falcon workspace action prepared for ${titles[mode]}.`,
          instruction: input,
        });
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Falcon could not complete the request.",
      );
    } finally {
      setLoading(false);
    }
  };

  const upload = async (file: File) => {
    setUploading(true);
    setError(null);

    try {
      setResult(await uploadDocument(file));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const navigate = (surface: WorkspaceMode) => {
    if (surface === "chat") {
      onNavigate("chat");
      return;
    }

    onNavigate(surface as ProductSurface);
  };

  const filteredModes = modeOrder.filter((item) =>
    titles[item].toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <section className="workspace-page">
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
          <strong>{titles[mode]}</strong>
        </div>

        <div className="topbar-actions">
          <input
            className="workspace-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search workspace"
          />

          <button
            className="soft-button"
            onClick={() => onNavigate("settings")}
          >
            Settings
          </button>
        </div>
      </header>

      <div className="workspace-scroll">
        <div className="workspace-layout">
          <aside className="workspace-rail">
            <div className="workspace-rail-title">Workspace</div>

            <nav>
              {filteredModes.map((item) => (
                <button
                  key={item}
                  className={item === mode ? "active" : ""}
                  onClick={() => navigate(item)}
                >
                  <Icon name={item} size={17} />
                  <span>{titles[item]}</span>
                </button>
              ))}
            </nav>
          </aside>

          <main className="workspace-main">
            <div className="workspace-hero">
              <div className="hero-icon">
                <Icon name={mode} size={22} />
              </div>

              <div>
                <div className="product-eyebrow">
                  FALCON WORKSPACE
                </div>

                <h1>{titles[mode]}</h1>

                <p>{descriptions[mode]}</p>
              </div>

              {mode === "chat" && (
                <button
                  className="primary-button"
                  onClick={() => onNavigate("chat")}
                >
                  New chat <span>+</span>
                </button>
              )}

              {mode === "projects" && (
                <button
                  className="primary-button"
                  onClick={() => onNavigate("projects")}
                >
                  New project <span>+</span>
                </button>
              )}
            </div>

            {tabs.length > 1 && (
              <div className="page-tabs">
                {tabs.map((tab) => (
                  <button
                    key={tab}
                    className={selectedTab === tab ? "active" : ""}
                    onClick={() => setSelectedTab(tab)}
                  >
                    {tab}
                  </button>
                ))}
              </div>
            )}

            {mode === "chat" && (
              <>
                <Panel
                  title={prompts.chat}
                  description="Start a conversation or jump directly into a specialized Falcon workflow."
                >
                  <textarea
                    className="large-input"
                    rows={6}
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    placeholder="Ask Falcon anything..."
                  />

                  <div className="choice-row">
                    <button className="choice active">Auto</button>
                    <button className="choice">Thinking</button>
                    <button className="choice">Research</button>
                    <button className="choice">Agent</button>
                    <button className="choice">Code</button>
                  </div>

                  <div className="panel-actions">
                    <button
                      className="primary-button"
                      disabled={!input.trim()}
                      onClick={() => onNavigate("chat")}
                    >
                      Open conversation <span>→</span>
                    </button>
                  </div>
                </Panel>

                <Panel
                  title="Start with a workflow"
                  description="Choose the kind of work Falcon should perform."
                >
                  <div className="workspace-card-grid">
                    {[
                      ["research", "Deep research", "Investigate a question with evidence."],
                      ["code", "Software engineering", "Build, debug and review software."],
                      ["business", "Business strategy", "Turn business data into decisions."],
                      ["agents", "Autonomous agent", "Give Falcon a multi-step objective."],
                      ["files", "Data analysis", "Analyze documents and datasets."],
                      ["multimodal", "Create with media", "Work with images, audio and video."],
                    ].map(([target, title, description]) => (
                      <button
                        className="workspace-card"
                        key={title}
                        onClick={() => navigate(target as WorkspaceMode)}
                      >
                        <span className="workspace-card-icon">
                          <Icon name={target} size={18} />
                        </span>
                        <strong>{title}</strong>
                        <p>{description}</p>
                        <span className="workspace-card-arrow">→</span>
                      </button>
                    ))}
                  </div>
                </Panel>
              </>
            )}

            {mode === "projects" && (
              <>
                <Stats
                  items={[
                    ["3", "Projects"],
                    ["18", "Conversations"],
                    ["26", "Files"],
                    ["5", "Active tasks"],
                  ]}
                />

                <Panel
                  title="Your projects"
                  description="Persistent context keeps work organized across sessions."
                >
                  <div className="project-grid">
                    {[
                      ["Falcon launch", "Product strategy · 18 chats · 26 files"],
                      ["Research lab", "Deep research · 7 reports · 14 sources"],
                      ["Personal workspace", "Notes · ideas · planning"],
                    ].map(([name, description], index) => (
                      <button className="project-card" key={name}>
                        <span className="project-mark">
                          {name.slice(0, 2).toUpperCase()}
                        </span>

                        <div>
                          <strong>{name}</strong>
                          <p>{description}</p>
                        </div>

                        <span className="mini-badge">
                          {index === 2 ? "Personal" : "Active"}
                        </span>
                      </button>
                    ))}
                  </div>
                </Panel>
              </>
            )}

            {mode === "research" && (
              <>
                <Panel
                  title="Start a research run"
                  description="Plan first, then inspect evidence and sources before a final report."
                >
                  <textarea
                    className="large-input"
                    rows={6}
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    placeholder={prompts.research}
                  />

                  <div className="choice-row">
                    <button className="choice active">Deep research</button>
                    <button className="choice">Quick</button>
                    <button className="choice">Academic</button>
                    <button className="choice">Market</button>
                  </div>

                  <div className="panel-actions">
                    <button
                      className="primary-button"
                      disabled={loading || !input.trim()}
                      onClick={run}
                    >
                      {loading ? "Planning…" : "Build research plan"}
                      <span>→</span>
                    </button>
                  </div>
                </Panel>

                <Panel
                  title="Research pipeline"
                  description="Every research run should be inspectable."
                >
                  <div className="workflow">
                    {[
                      "Define the question",
                      "Search and collect sources",
                      "Compare evidence",
                      "Write cited report",
                    ].map((step, index) => (
                      <div
                        className={`workflow-step ${
                          index === 0 ? "done" : ""
                        }`}
                        key={step}
                      >
                        <b>0{index + 1}</b>
                        <span>{step}</span>
                        <em>
                          {index === 0
                            ? "Ready"
                            : index === 1
                              ? "Next"
                              : "Queued"}
                        </em>
                      </div>
                    ))}
                  </div>
                </Panel>
              </>
            )}

            {mode === "agents" && (
              <>
                {selectedTab === "Builder" ? (
                  <Panel
                    title="Agent builder"
                    description="Create an agent with a role, instructions, tools, knowledge and approval policy."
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
                          placeholder="You are a rigorous research analyst..."
                        />
                      </label>

                      <div className="builder-block wide-field">
                        <span>Tools</span>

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
                        onClick={() => setSelectedTab("Overview")}
                      >
                        Cancel
                      </button>

                      <button
                        className="primary-button"
                        onClick={() => setSelectedTab("Overview")}
                      >
                        Save agent <span>→</span>
                      </button>
                    </div>
                  </Panel>
                ) : (
                  <Panel
                    title="Agent library"
                    description="Reusable workers for specialized jobs."
                  >
                    <div className="agent-grid">
                      {[
                        ["Deep research", "Investigate topics and produce cited reports."],
                        ["Software engineer", "Implement, test and review software."],
                        ["Business analyst", "Turn business questions into decisions."],
                        ["Personal assistant", "Handle planning and recurring workflows."],
                        ["Data analyst", "Explore datasets and explain findings."],
                        ["Custom agent", "Build a specialized worker."],
                      ].map(([name, description], index) => (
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
                          <p>{description}</p>

                          <button
                            onClick={() => {
                              setInput(
                                `Run the ${name} agent on my current goal.`,
                              );
                              setSelectedTab("Runs");
                            }}
                          >
                            Run agent <span>→</span>
                          </button>
                        </article>
                      ))}
                    </div>
                  </Panel>
                )}
              </>
            )}

            {mode === "tasks" && (
              <>
                <Stats
                  items={[
                    ["2", "Running"],
                    ["4", "Scheduled"],
                    ["18", "Completed"],
                    ["0", "Needs approval"],
                  ]}
                />

                <Panel
                  title="Automation queue"
                  description="Background work, approvals and recurring jobs."
                >
                  <div className="task-list">
                    {[
                      "Weekly competitor brief",
                      "Repository health check",
                      "Customer feedback digest",
                      "Launch research report",
                    ].map((task, index) => (
                      <div className="task-row" key={task}>
                        <span
                          className={`task-state ${
                            index === 1 ? "running" : ""
                          }`}
                        />

                        <div>
                          <strong>{task}</strong>
                          <small>
                            {index === 1
                              ? "Running now"
                              : "Every week · 08:00"}
                          </small>
                        </div>

                        <span className="task-label">
                          {index === 1 ? "Running" : "Scheduled"}
                        </span>

                        <button className="ghost-button">•••</button>
                      </div>
                    ))}
                  </div>
                </Panel>
              </>
            )}

            {mode === "files" && (
              <>
                <Panel
                  title="File library"
                  description="Source material ready for chats and projects."
                >
                  <div className="panel-actions">
                    <label className="primary-button upload-button">
                      {uploading ? "Uploading…" : "Upload file"}
                      <input
                        type="file"
                        hidden
                        disabled={uploading}
                        onChange={(event) => {
                          const file = event.target.files?.[0];
                          if (file) void upload(file);
                        }}
                      />
                    </label>
                  </div>

                  <div className="file-table">
                    <div className="file-head">
                      <span>Name</span>
                      <span>Type</span>
                      <span>Updated</span>
                      <span>Status</span>
                    </div>

                    {[
                      "Product strategy.pdf",
                      "Financial model.csv",
                      "Architecture notes.docx",
                      "Research sources.txt",
                    ].map((file, index) => (
                      <div className="file-row" key={file}>
                        <span>
                          <Icon name="files" size={16} />
                          <strong>{file}</strong>
                        </span>
                        <span>
                          {file.split(".").pop()?.toUpperCase()}
                        </span>
                        <span>{index + 1}d ago</span>
                        <span>
                          <span className="mini-badge">Indexed</span>
                        </span>
                      </div>
                    ))}
                  </div>
                </Panel>
              </>
            )}

            {mode === "documents" && (
              <Panel
                title="Documents"
                description="Create, review and transform structured documents."
              >
                <div className="workspace-card-grid">
                  {[
                    ["New document", "Create a document from an instruction."],
                    ["Summarize", "Turn long source material into a concise brief."],
                    ["Rewrite", "Improve structure, clarity and tone."],
                    ["Compare", "Compare multiple documents and surface differences."],
                  ].map(([title, description]) => (
                    <button className="workspace-card" key={title}>
                      <span className="workspace-card-icon">
                        <Icon name="documents" size={18} />
                      </span>
                      <strong>{title}</strong>
                      <p>{description}</p>
                      <span className="workspace-card-arrow">→</span>
                    </button>
                  ))}
                </div>
              </Panel>
            )}

            {mode === "knowledge" && (
              <Panel
                title="Knowledge sources"
                description="Persistent retrieval sources Falcon can use when relevant."
              >
                <div className="source-list">
                  {[
                    "Falcon launch project",
                    "Product strategy.pdf",
                    "GitHub repositories",
                    "Research library",
                  ].map((source, index) => (
                    <div className="source-row" key={source}>
                      <span className="source-icon">
                        <Icon
                          name={index === 2 ? "code" : "files"}
                          size={17}
                        />
                      </span>

                      <div>
                        <strong>{source}</strong>
                        <small>
                          Indexed · available to projects
                        </small>
                      </div>

                      <button className="ghost-button">Manage</button>
                    </div>
                  ))}
                </div>
              </Panel>
            )}

            {mode === "memory" && (
              <Panel
                title="Saved memory"
                description="Memory is user-controlled. Add, review or remove information."
              >
                <div className="memory-editor">
                  <input
                    value={memoryKey}
                    onChange={(event) =>
                      setMemoryKey(event.target.value)
                    }
                    placeholder="Memory key"
                  />

                  <textarea
                    rows={4}
                    value={memoryValue}
                    onChange={(event) =>
                      setMemoryValue(event.target.value)
                    }
                    placeholder="What should Falcon remember?"
                  />

                  <div className="panel-actions">
                    <button
                      className="soft-button"
                      onClick={async () =>
                        setResult(await getMemories())
                      }
                    >
                      Refresh
                    </button>

                    <button
                      className="primary-button"
                      disabled={!memoryKey || !memoryValue}
                      onClick={async () => {
                        setResult(
                          await saveMemory(memoryKey, memoryValue),
                        );
                        setMemoryKey("");
                        setMemoryValue("");
                      }}
                    >
                      Save memory <span>→</span>
                    </button>
                  </div>
                </div>
              </Panel>
            )}

            {(mode === "connectors" || mode === "plugins") && (
              <Panel
                title={
                  mode === "connectors"
                    ? "Connected apps"
                    : "Falcon extensions"
                }
                description={
                  mode === "connectors"
                    ? "Connect the tools and data sources your work already lives in."
                    : "Extend Falcon with external capabilities."
                }
              >
                <div className="connector-grid">
                  {[
                    "Google Drive",
                    "GitHub",
                    "Gmail",
                    "Slack",
                    "Microsoft 365",
                    "Notion",
                    "Linear",
                    "Jira",
                  ].map((app) => (
                    <article className="connector-card" key={app}>
                      <div className="connector-logo">
                        {app[0]}
                      </div>

                      <div>
                        <strong>{app}</strong>
                        <p>
                          {connected[app]
                            ? "Connected · read access"
                            : "Not connected"}
                        </p>
                      </div>

                      <button
                        className={
                          connected[app]
                            ? "connected-button"
                            : "soft-button"
                        }
                        onClick={async () => {
                          setConnected((current) => ({
                            ...current,
                            [app]: !current[app],
                          }));

                          if (mode === "plugins") {
                            try {
                              await getPlugins();
                            } catch {
                              // Keep UI state independent from optional plugin discovery.
                            }
                          }
                        }}
                      >
                        {connected[app] ? "Connected" : "Connect"}
                      </button>
                    </article>
                  ))}
                </div>
              </Panel>
            )}

            {mode === "skills" && (
              <Panel
                title="Skill library"
                description="Reusable capabilities that attach to agents and workflows."
              >
                <div className="skill-grid">
                  {[
                    "Deep research",
                    "Financial analysis",
                    "Software engineering",
                    "Data analysis",
                    "SEO strategy",
                    "Document review",
                  ].map((skill, index) => (
                    <article className="skill-card" key={skill}>
                      <div className="skill-number">
                        0{index + 1}
                      </div>

                      <h3>{skill}</h3>

                      <p>
                        Specialized Falcon capability for
                        repeatable workflows.
                      </p>

                      <button className="soft-button">
                        Add skill
                      </button>
                    </article>
                  ))}
                </div>
              </Panel>
            )}

            {mode === "artifacts" && (
              <div className="artifact-grid">
                {[
                  "Market research report",
                  "Launch dashboard",
                  "Pricing analysis",
                  "Landing page",
                  "Architecture review",
                  "Financial model",
                ].map((artifact, index) => (
                  <article className="artifact-card" key={artifact}>
                    <div className="artifact-preview">
                      <span>
                        {
                          ["REPORT", "DASH", "MODEL", "WEB", "CODE", "DATA"][
                            index
                          ]
                        }
                      </span>
                    </div>

                    <div className="artifact-info">
                      <strong>{artifact}</strong>
                      <small>Created by Falcon · recently</small>
                      <button className="ghost-button">
                        Open
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}

            {(mode === "business" ||
              mode === "intelligence" ||
              mode === "multimodal") && (
              <>
                <Panel
                  title={
                    mode === "business"
                      ? "Business analysis"
                      : mode === "intelligence"
                        ? "Reasoning run"
                        : "Media workspace"
                  }
                  description={
                    mode === "business"
                      ? "Describe a business question and let Falcon analyze it."
                      : mode === "intelligence"
                        ? "Use Falcon's reasoning pipeline to plan, execute and verify."
                        : "Work with images, audio, video and multimodal inputs."
                  }
                >
                  <textarea
                    className="large-input"
                    rows={6}
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    placeholder={prompts[mode]}
                  />

                  <div className="panel-actions">
                    <button
                      className="primary-button"
                      disabled={loading || !input.trim()}
                      onClick={run}
                    >
                      {loading ? "Running…" : "Run Falcon"}
                      <span>→</span>
                    </button>
                  </div>
                </Panel>
              </>
            )}

            {mode === "code" && (
              <Panel
                title="Developer workspace"
                description="Repository, editor, terminal, tests and agent review."
              >
                <div className="code-workspace">
                  <aside className="repo-tree">
                    <strong>falcon-ai</strong>

                    {[
                      "frontend",
                      "app",
                      "infra",
                      "tests",
                      "README.md",
                    ].map((item) => (
                      <button key={item}>{item}</button>
                    ))}
                  </aside>

                  <div className="editor">
                    <div className="editor-tabs">
                      <span>ChatView.tsx</span>
                      <span>App.tsx</span>
                      <span>api.ts</span>
                    </div>

                    <pre>
                      <code>{`function streamChat(chatId, message) {
  return api.chatStream(chatId, message);
}

// route + stream metadata stay visible
// while Falcon generates the response.`}</code>
                    </pre>

                    <div className="terminal">
                      <span>$</span> npm run build
                      <div className="terminal-ok">
                        Build pipeline ready · tests available
                      </div>
                    </div>
                  </div>

                  <aside className="code-agent">
                    <strong>Falcon Code</strong>
                    <p>
                      Ask the coding agent to inspect, implement,
                      test or review a change.
                    </p>

                    <button
                      className="primary-button"
                      onClick={() => onNavigate("chat")}
                    >
                      Open coding chat <span>→</span>
                    </button>
                  </aside>
                </div>
              </Panel>
            )}

            {mode === "settings" && (
              <Panel
                title="Settings"
                description="Control Falcon's behavior, appearance and account."
              >
                <div className="settings-list">
                  {[
                    [
                      "Appearance",
                      "Theme, density and interface behavior",
                    ],
                    [
                      "Models",
                      "Routing defaults and reasoning preferences",
                    ],
                    ["Privacy", "Data controls and memory"],
                    [
                      "Notifications",
                      "Tasks, approvals and updates",
                    ],
                  ].map(([title, description], index) => (
                    <button
                      className="settings-row"
                      key={title}
                      onClick={() => {
                        if (index === 0 && onThemeChange && theme) {
                          onThemeChange(
                            theme === "dark" ? "light" : "dark",
                          );
                        }
                      }}
                    >
                      <span>
                        <strong>{title}</strong>
                        <small>{description}</small>
                      </span>

                      <span>
                        {index === 0
                          ? theme === "dark"
                            ? "Dark"
                            : "Light"
                          : "Configure"}{" "}
                        →
                      </span>
                    </button>
                  ))}
                </div>
              </Panel>
            )}

            {mode === "usage" && (
              <>
                <Stats
                  items={[
                    ["38%", "Monthly usage"],
                    ["12.4k", "Messages"],
                    ["146", "Tool runs"],
                    ["3.2 GB", "Files"],
                  ]}
                />

                <Panel title="Activity">
                  <div className="usage-chart">
                    <div className="chart-bars">
                      {[32, 48, 41, 66, 54, 82, 72, 90, 61, 76, 84, 58].map(
                        (height, index) => (
                          <span
                            key={index}
                            style={{ height: `${height}%` }}
                          />
                        ),
                      )}
                    </div>

                    <div className="chart-labels">
                      <span>Mon</span>
                      <span>Wed</span>
                      <span>Fri</span>
                      <span>Sun</span>
                    </div>
                  </div>
                </Panel>
              </>
            )}

            {mode === "security" && (
              <>
                <Stats
                  items={[
                    ["Good", "Account status"],
                    ["2", "Active sessions"],
                    ["On", "Memory controls"],
                    ["On", "Secure transport"],
                  ]}
                />

                <Panel title="Sessions">
                  <div className="session-row">
                    <span className="session-icon">PC</span>

                    <div>
                      <strong>Windows · Chrome</strong>
                      <small>Current session · Active now</small>
                    </div>

                    <span className="mini-badge">Current</span>
                  </div>

                  <div className="session-row">
                    <span className="session-icon">MB</span>

                    <div>
                      <strong>Mobile browser</strong>
                      <small>Last active recently</small>
                    </div>

                    <button className="ghost-button">
                      Revoke
                    </button>
                  </div>
                </Panel>
              </>
            )}

            {mode === "api" && (
              <Panel
                title="API access"
                description="Developer access is separate from normal chat settings."
              >
                <div className="api-key-row">
                  <div>
                    <strong>Production key</strong>
                    <small>•••••••••••• · active</small>
                  </div>

                  <button className="soft-button">Rotate</button>
                  <button className="danger-button">Revoke</button>
                </div>

                <div className="api-doc-card">
                  <div>
                    <strong>Build with Falcon</strong>
                    <p>
                      Bring routing, agents and workspace
                      primitives into your applications.
                    </p>
                  </div>

                  <button className="primary-button">
                    Developer docs <span>→</span>
                  </button>
                </div>
              </Panel>
            )}

            {mode === "workspace" && (
              <Panel
                title="Workspace members"
                description="Shared projects, agents and knowledge can be managed by role."
              >
                <div className="member-list">
                  {[
                    ["You", "Owner"],
                    ["Product team", "Member"],
                    ["Engineering", "Member"],
                  ].map(([name, role]) => (
                    <div className="member-row" key={name}>
                      <span className="avatar-small">
                        {name[0]}
                      </span>

                      <div>
                        <strong>{name}</strong>
                        <small>Workspace member</small>
                      </div>

                      <span className="mini-badge">{role}</span>
                    </div>
                  ))}
                </div>
              </Panel>
            )}

            {result != null && (
              <Panel title="Falcon result">
                <Output value={result} />
              </Panel>
            )}

            {error && (
              <div className="error-banner" role="alert">
                {error}
              </div>
            )}
          </main>
        </div>
      </div>
    </section>
  );
}
