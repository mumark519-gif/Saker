import type React from "react";
import { Link } from "react-router-dom";
import { BRAND } from "../brand";

type Section = { id: string; title: string; body: React.ReactNode };
type Group = { title: string; sections: Section[] };

const GROUPS: Group[] = [
  {
    title: "Getting started",
    sections: [
      {
        id: "account",
        title: "Create your account",
        body: (
          <>
            <p><Link to="/signup">Sign up</Link> with your email, Google or GitHub. One {BRAND.ai} plan covers {BRAND.workName} and {BRAND.name}; sign in to each with the same email so your plan applies to both. Switch between them with the <strong>Saker | Code</strong> switch at the top of the sidebar.</p>
            <p>Turn on two-step verification in <strong>Settings → Security</strong> before you connect other accounts.</p>
          </>
        ),
      },
      {
        id: "first-task",
        title: "Your first task",
        body: (
          <>
            <p>In {BRAND.workName}, describe the outcome you want in plain language, for example “Compare three CRM tools for a 10-person sales team and recommend one.” Saker plans the steps, does them and checks the result. Use <strong>+</strong> to add files or photos, or the microphone to speak.</p>
            <p>In {BRAND.name}, create a project, then ask a question in chat or hand a change to a background agent.</p>
          </>
        ),
      },
    ],
  },
  {
    title: BRAND.workName,
    sections: [
      {
        id: "modes",
        title: "Work and Cowork",
        body: (
          <>
            <p><strong>Work</strong>: Saker plans the task and finishes it, stopping only for decisions that need you.</p>
            <p><strong>Cowork</strong>: Saker shows each step before it runs so you can approve it, steer it or take over.</p>
            <p>Use the switch at the top center to change modes at any point; the change applies from the next step. Use <strong>Steer Saker</strong> on a task to add guidance, such as “only official sources”, which applies to every remaining step.</p>
          </>
        ),
      },
      {
        id: "proof",
        title: "Proof and receipts",
        body: (
          <>
            <p>A task is <strong>proven</strong> when every step has evidence and an independent check that Saker didn't write passes. In {BRAND.workName}, a separate reviewer also checks the result against what you asked, and you can accept it or mark it as not what you asked; only accepted or reviewer-passed work counts toward your plan. In {BRAND.name}, your tests must pass, no test may be removed or skipped, and changed code must come with a test. If a check fails, Saker says the task is done but not proven and shows why.</p>
            <p>Every proven task has a receipt. Choose <strong>Share receipt</strong> to create a link anyone can open without an account. It shows the steps, evidence counts and a fingerprint of the proof, never your files or results. <strong>Turn off link</strong> disables every copy.</p>
            <p>“Proven” means the work was done as described and checked. It doesn't guarantee an answer is correct, so review important work.</p>
          </>
        ),
      },
      {
        id: "connections",
        title: "Google and approvals",
        body: (
          <>
            <p>Connect Google in <strong>Connections</strong> to let Saker send email, create calendar events and work with Drive files it created or you opened with it.</p>
            <p>Anything that sends or creates something is drafted first. You see the exact recipients, subject, text or event details and approve them before anything happens. Disconnecting Google deletes the stored access.</p>
          </>
        ),
      },
      {
        id: "routines",
        title: "Routines",
        body: <p>Turn a task into a routine to run it on a schedule, such as every Monday morning. Each run gets its own receipt, and you're notified if a run needs you.</p>,
      },
      {
        id: "allowance",
        title: "Plans and verified tasks",
        body: <p>One plan covers both products: a monthly number of verified tasks in {BRAND.workName} and monthly credits in {BRAND.name}, on one bill. In {BRAND.workName}, only tasks that finish with proof count; tasks that fail verification, fail or are cancelled are free. Each task also has a hard limit on time and compute. The usage dial in the message bar shows what's left this month; select it for details.</p>,
      },
      {
        id: "instructions",
        title: "Personal instructions",
        body: <p>In <strong>Settings → Personalization</strong>, tell Saker about your role and how you like work done. It applies those instructions to every task. Instructions never give Saker extra permissions.</p>,
      },
    ],
  },
  {
    title: BRAND.name,
    sections: [
      {
        id: "chat-agents",
        title: "Chat and background agents",
        body: (
          <>
            <p>Use <strong>Chat</strong> to ask about your code, plan changes and review diffs. Choose a mode: Ask, Plan, Agent, Debug or Review. Use <strong>+</strong> in the message bar to add files, photos, skills and tools, type <code>@</code> to mention a project file, or select the microphone to speak.</p>
            <p><strong>Background agents</strong> work on a project in the cloud and keep going after you close the tab. They ask before risky steps, and you can pause, resume or cancel them.</p>
          </>
        ),
      },
      {
        id: "tests",
        title: "Proof with your tests",
        body: <p>When an agent finishes a change, {BRAND.name} runs your project's tests in an isolated sandbox as an independent final check. It detects common commands (<code>npm test</code>, <code>pytest</code>, <code>go test</code>, <code>cargo test</code>), or you can set one per task. If tests fail, the agent repairs the change, up to two cycles, and is never allowed to weaken or delete tests.</p>,
      },
      {
        id: "keys",
        title: "Models and your own keys",
        body: <p>Pick a model per chat or let Saker choose by task. To use your own account with Anthropic, OpenAI, Google or xAI, add a key in <strong>Settings → Models</strong>. Requests on your key don't use credits. Keys are encrypted and only the last four characters are ever shown.</p>,
      },
      {
        id: "projects",
        title: "Projects and GitHub",
        body: <p>Create projects in <strong>Projects</strong>, or connect GitHub in <strong>Settings → GitHub</strong> to import repositories. Project rules and skills teach Saker how your team works.</p>,
      },
      {
        id: "skills-mcp",
        title: "Skills, extensions and MCP",
        body: <p>Skills are reusable instructions for your workflows. Extensions add reviewed capabilities. MCP servers connect tools such as databases and issue trackers; their credentials stay on the server.</p>,
      },
      {
        id: "desktop-cli",
        title: "Desktop app and terminal",
        body: <p>The desktop IDE adds your local folders, a terminal and Git; see <Link to="/download">Download</Link>. To run agents from a terminal, use the Saker Code CLI: <code>python -m saker_cli login</code>, then <code>python -m saker_cli agent "your goal" -p PROJECT_ID</code>.</p>,
      },
    ],
  },
  {
    title: "Account and security",
    sections: [
      {
        id: "security",
        title: "Security and privacy",
        body: <p>Your tasks, files and code are never used to train models. Manage two-step verification, signed-in devices and sign-in methods in <strong>Settings → Security</strong>. Export or delete your data in <strong>Settings → Privacy and data</strong>. More on our <Link to="/security">Security</Link> and <Link to="/privacy">Privacy</Link> pages.</p>,
      },
      {
        id: "support",
        title: "Getting help",
        body: <p>Email <a href={`mailto:${BRAND.supportEmail}`}>{BRAND.supportEmail}</a>. Check <Link to="/status">Status</Link> if something seems down. Report security issues to <a href={`mailto:${BRAND.securityEmail}`}>{BRAND.securityEmail}</a>.</p>,
      },
    ],
  },
];

export default function Docs() {
  return (
    <div className="mk-page mk-docs">
      <aside className="mk-docs-nav" aria-label="Documentation">
        {GROUPS.map((g) => (
          <div key={g.title}>
            <h2>{g.title}</h2>
            {g.sections.map((s) => <a key={s.id} href={`#${s.id}`}>{s.title}</a>)}
          </div>
        ))}
      </aside>
      <div className="mk-docs-body">
        <h1>Documentation</h1>
        <p className="mk-lead">How to get work done, and proven, with {BRAND.workName} and {BRAND.name}.</p>
        {GROUPS.map((g) => (
          <section key={g.title} className="mk-docs-group">
            <h2 className="mk-docs-group-title">{g.title}</h2>
            {g.sections.map((s) => (
              <article key={s.id} id={s.id} className="mk-docs-section">
                <h3>{s.title}</h3>
                {s.body}
              </article>
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
