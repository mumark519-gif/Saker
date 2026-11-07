import React, { useEffect, useState } from "react";
import {
  getConnectors,
  getSkills,
  validateAutomation,
  installConnector,
  disconnectConnector,
  runSkill,
  type FalconConnector,
  type FalconSkill,
} from "../lib/api";
import type { PlatformMode } from "../app/App";

type ModeMeta = {
  title: string;
  eyebrow: string;
  description: string;
};

const MODES: Record<PlatformMode, ModeMeta> = {
  overview: {
    title: "Platform",
    eyebrow: "FALCON PLATFORM",
    description:
      "Your unified control center for Falcon capabilities, integrations, agents and developer tools.",
  },

  models: {
    title: "Models",
    eyebrow: "INTELLIGENCE",
    description:
      "Manage the models and reasoning capabilities Falcon can use across your workspace.",
  },

  integrations: {
    title: "Integrations",
    eyebrow: "ECOSYSTEM",
    description:
      "Connect Falcon to the services, applications and data sources your work already lives in.",
  },

  connectors: {
    title: "Connectors",
    eyebrow: "INTEGRATIONS",
    description:
      "Connect Falcon to the tools and data your work already lives in.",
  },

  skills: {
    title: "Skills",
    eyebrow: "CAPABILITIES",
    description:
      "Reusable capabilities Falcon can equip agents with for focused work.",
  },

  automations: {
    title: "Automations",
    eyebrow: "BACKGROUND WORK",
    description:
      "Turn instructions into repeatable workflows with schedules and approvals.",
  },

  computer: {
    title: "Computer",
    eyebrow: "AGENT CONTROL",
    description:
      "Prepare browser and computer-use tasks with explicit approval boundaries.",
  },

  developer: {
    title: "Developer",
    eyebrow: "PLATFORM",
    description:
      "Build on Falcon with APIs, SDKs, webhooks and connector-aware agents.",
  },

  workspace: {
    title: "Workspace",
    eyebrow: "ORGANIZATION",
    description:
      "Manage shared resources, members, permissions and workspace-level capabilities.",
  },

  admin: {
    title: "Admin",
    eyebrow: "ADMINISTRATION",
    description:
      "Manage organization controls, policies, access and platform administration.",
  },
};

export default function PlatformHub({
  mode,
  onMenuClick,
}: {
  mode: PlatformMode;
  onMenuClick: () => void;
}) {
  const [connectors, setConnectors] = useState<FalconConnector[]>([]);
  const [skills, setSkills] = useState<FalconSkill[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [automation, setAutomation] = useState({
    name: "",
    instruction: "",
    schedule: "",
  });

  const [validated, setValidated] = useState(false);
  const [runningSkill, setRunningSkill] = useState<string | null>(null);
  const [skillOutput, setSkillOutput] = useState<string>("");

  useEffect(() => {
    Promise.all([getConnectors(), getSkills()])
      .then(([c, s]) => {
        setConnectors(c);
        setSkills(s);
      })
      .catch((e) =>
        setError(
          e instanceof Error
            ? e.message
            : "Could not load Falcon capabilities."
        )
      )
      .finally(() => setLoading(false));
  }, []);

  const meta = MODES[mode];

  const refreshConnectors = async () => {
    try {
      const fresh = await getConnectors();
      setConnectors(fresh);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Could not refresh connectors."
      );
    }
  };

  const handleConnector = async (connector: FalconConnector) => {
    try {
      setError(null);

      if (connector.installed) {
        await disconnectConnector(connector.id);
      } else {
        const raw = prompt(
          `Configuration JSON for ${connector.name} (leave blank for metadata-only connection):`,
          "{}"
        );

        if (raw === null) {
          return;
        }

        let config: Record<string, unknown> = {};

        try {
          config = raw.trim() ? JSON.parse(raw) : {};
        } catch {
          setError("Invalid JSON configuration.");
          return;
        }

        await installConnector(connector.id, config);
      }

      await refreshConnectors();
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Connector operation could not be completed."
      );
    }
  };

  const handleRunSkill = async (skill: FalconSkill) => {
    const instruction = prompt(
      `Run ${skill.name}: what should Falcon do?`
    );

    if (!instruction) {
      return;
    }

    setRunningSkill(skill.id);
    setSkillOutput("");
    setError(null);

    try {
      const result = await runSkill(skill.id, instruction);

      setSkillOutput(
        JSON.stringify(result.result ?? result, null, 2)
      );
    } catch (e) {
      setSkillOutput(
        e instanceof Error ? e.message : "Skill execution failed."
      );
    } finally {
      setRunningSkill(null);
    }
  };

  const handleValidateAutomation = async () => {
    if (!automation.name || !automation.instruction) {
      return;
    }

    setError(null);

    try {
      await validateAutomation({
        ...automation,
        enabled: true,
      });

      setValidated(true);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Automation validation failed."
      );
    }
  };

  return (
    <section className="platform-hub">
      <header className="top-bar">
        <button
          className="mobile-menu-btn"
          onClick={onMenuClick}
          aria-label="Open sidebar"
        >
          ☰
        </button>

        <div className="top-bar-title">
          <span className="eyebrow">{meta.eyebrow}</span>
          <strong>{meta.title}</strong>
        </div>

        <span className="status-pill">Falcon Platform</span>
      </header>

      <div className="platform-hero">
        <span className="platform-kicker">FALCON PLATFORM</span>

        <h1>{meta.title}</h1>

        <p>{meta.description}</p>
      </div>

      {error && <div className="workspace-error">{error}</div>}

      {loading && (
        <div className="platform-card">
          <p>Loading Falcon platform capabilities…</p>
        </div>
      )}

      {/* OVERVIEW */}

      {mode === "overview" && (
        <div className="platform-grid">
          <article className="platform-card">
            <span className="platform-icon">✦</span>

            <h2>AI Models</h2>

            <p>
              Manage the intelligence layer powering Falcon conversations,
              reasoning and agents.
            </p>

            <button className="platform-primary">
              Open models
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">⌘</span>

            <h2>Integrations</h2>

            <p>
              Connect Falcon with external applications, services and
              enterprise data.
            </p>

            <button className="platform-primary">
              Open integrations
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">⚡</span>

            <h2>Skills</h2>

            <p>
              Equip agents with reusable capabilities for specialized
              workflows.
            </p>

            <button className="platform-primary">
              Open skills
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">↗</span>

            <h2>Automations</h2>

            <p>
              Let Falcon perform recurring work with schedules,
              approvals and background execution.
            </p>

            <button className="platform-primary">
              Open automations
            </button>
          </article>
        </div>
      )}

      {/* MODELS */}

      {mode === "models" && (
        <div className="platform-grid">
          {[
            {
              name: "Auto",
              description:
                "Let Falcon select the best available model for the task.",
              status: "Recommended",
            },
            {
              name: "Reasoning",
              description:
                "Use deeper reasoning for complex analysis, planning and verification.",
              status: "Available",
            },
            {
              name: "Fast",
              description:
                "Optimized for quick everyday conversations and lightweight tasks.",
              status: "Available",
            },
          ].map((model) => (
            <article className="platform-card" key={model.name}>
              <div className="platform-card-top">
                <span className="platform-icon">✦</span>

                <span className="platform-status">
                  {model.status}
                </span>
              </div>

              <h2>{model.name}</h2>

              <p>{model.description}</p>

              <button className="platform-primary">
                Configure
              </button>
            </article>
          ))}
        </div>
      )}

      {/* INTEGRATIONS */}

      {mode === "integrations" && (
        <div className="platform-grid">
          <article className="platform-card">
            <span className="platform-icon">⌘</span>

            <h2>Connectors</h2>

            <p>
              Give Falcon controlled access to external applications and
              data sources.
            </p>

            <button className="platform-primary">
              Manage connectors
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">⚡</span>

            <h2>Skills</h2>

            <p>
              Add specialized capabilities to agents and workflows.
            </p>

            <button className="platform-primary">
              Browse skills
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">↗</span>

            <h2>Automations</h2>

            <p>
              Connect tools together through approved background
              workflows.
            </p>

            <button className="platform-primary">
              Manage automations
            </button>
          </article>
        </div>
      )}

      {/* CONNECTORS */}

      {mode === "connectors" && (
        <div className="platform-grid">
          {connectors.map((connector) => (
            <article
              className="platform-card"
              key={connector.id}
            >
              <div className="platform-card-top">
                <span className="platform-icon">
                  {connector.name.slice(0, 1)}
                </span>

                <span className="platform-status">
                  {connector.status}
                </span>
              </div>

              <h2>{connector.name}</h2>

              <p>{connector.description}</p>

              <div className="platform-card-foot">
                <span>{connector.category}</span>

                <button
                  onClick={() => handleConnector(connector)}
                >
                  {connector.installed
                    ? "Disconnect"
                    : "Connect"}
                </button>
              </div>
            </article>
          ))}

          {!loading && connectors.length === 0 && (
            <article className="platform-card">
              <span className="platform-icon">+</span>

              <h2>No connectors available</h2>

              <p>
                Falcon does not currently have any connector definitions
                available from the backend.
              </p>
            </article>
          )}
        </div>
      )}

      {/* SKILLS */}

      {mode === "skills" && (
        <>
          <div className="platform-grid">
            {skills.map((skill) => (
              <article
                className="platform-card"
                key={skill.id}
              >
                <div className="platform-card-top">
                  <span className="platform-icon">✦</span>

                  <span className="platform-status">
                    {skill.status}
                  </span>
                </div>

                <h2>{skill.name}</h2>

                <p>{skill.description}</p>

                <div className="skill-tools">
                  {skill.tools.map((tool) => (
                    <span key={tool}>{tool}</span>
                  ))}
                </div>

                <button
                  className="platform-primary"
                  disabled={runningSkill !== null}
                  onClick={() => handleRunSkill(skill)}
                >
                  {runningSkill === skill.id
                    ? "Running…"
                    : "Run skill"}
                </button>
              </article>
            ))}
          </div>

          {skillOutput && (
            <pre className="platform-output">
              {skillOutput}
            </pre>
          )}
        </>
      )}

      {/* AUTOMATIONS */}

      {mode === "automations" && (
        <div className="platform-card automation-card">
          <h2>Create an automation</h2>

          <p>
            Draft first. Falcon requires approval before a workflow is
            persisted or scheduled.
          </p>

          <input
            placeholder="Automation name"
            value={automation.name}
            onChange={(e) =>
              setAutomation({
                ...automation,
                name: e.target.value,
              })
            }
          />

          <textarea
            rows={7}
            placeholder="What should Falcon do?"
            value={automation.instruction}
            onChange={(e) =>
              setAutomation({
                ...automation,
                instruction: e.target.value,
              })
            }
          />

          <input
            placeholder="Schedule (optional, e.g. every weekday at 09:00)"
            value={automation.schedule}
            onChange={(e) =>
              setAutomation({
                ...automation,
                schedule: e.target.value,
              })
            }
          />

          <button
            className="platform-primary"
            disabled={
              !automation.name ||
              !automation.instruction ||
              loading
            }
            onClick={handleValidateAutomation}
          >
            {validated
              ? "Validated — approval required"
              : "Validate workflow"}
          </button>
        </div>
      )}

      {/* COMPUTER */}

      {mode === "computer" && (
        <div className="platform-grid">
          <article className="platform-card">
            <span className="platform-icon">⌘</span>

            <h2>Browser operator</h2>

            <p>
              Navigate approved websites, collect information and
              complete multi-step tasks with user-controlled approvals.
            </p>

            <button className="platform-primary">
              Configure task
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">▣</span>

            <h2>Computer use</h2>

            <p>
              Prepare screen-based actions with explicit confirmation
              for sensitive or irreversible operations.
            </p>

            <button className="platform-primary">
              Open computer workspace
            </button>
          </article>
        </div>
      )}

      {/* DEVELOPER */}

      {mode === "developer" && (
        <div className="platform-grid">
          {[
            "REST API",
            "SDKs",
            "Webhooks",
            "MCP server",
            "API keys",
            "Usage & limits",
          ].map((item) => (
            <article
              className="platform-card"
              key={item}
            >
              <span className="platform-icon">⌘</span>

              <h2>{item}</h2>

              <p>
                Production-ready developer surface for building
                applications and agent workflows on Falcon.
              </p>

              <button className="platform-primary">
                Open
              </button>
            </article>
          ))}
        </div>
      )}

      {/* WORKSPACE */}

      {mode === "workspace" && (
        <div className="platform-grid">
          <article className="platform-card">
            <span className="platform-icon">⌂</span>

            <h2>Workspace settings</h2>

            <p>
              Configure shared workspace behavior, resources and
              organization preferences.
            </p>

            <button className="platform-primary">
              Configure
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">◎</span>

            <h2>Members & roles</h2>

            <p>
              Manage workspace members, roles and access permissions.
            </p>

            <button className="platform-primary">
              Manage members
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">▣</span>

            <h2>Shared resources</h2>

            <p>
              Control projects, knowledge, files, agents and other
              resources shared across the workspace.
            </p>

            <button className="platform-primary">
              Manage resources
            </button>
          </article>
        </div>
      )}

      {/* ADMIN */}

      {mode === "admin" && (
        <div className="platform-grid">
          <article className="platform-card">
            <span className="platform-icon">⚙</span>

            <h2>Administration</h2>

            <p>
              Organization-wide controls for security, access,
              policies and platform configuration.
            </p>

            <button className="platform-primary">
              Open administration
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">✓</span>

            <h2>Access policies</h2>

            <p>
              Control who can use models, tools, connectors, agents and
              other Falcon capabilities.
            </p>

            <button className="platform-primary">
              Manage policies
            </button>
          </article>

          <article className="platform-card">
            <span className="platform-icon">◉</span>

            <h2>Security controls</h2>

            <p>
              Review organization security settings, sessions and
              administrative protections.
            </p>

            <button className="platform-primary">
              Security center
            </button>
          </article>
        </div>
      )}
    </section>
  );
}