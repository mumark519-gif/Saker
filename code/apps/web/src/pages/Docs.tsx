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
        title: "Auto and Ask first",
        body: (
          <>
            <p><strong>Auto</strong>: Saker works on its own and asks before anything that publishes, posts, sends, pays, deletes or changes your connected apps.</p>
            <p><strong>Ask first</strong>: Saker checks with you before every change, including saving files and every click on a website.</p>
            <p>Choose from the menu in the message bar, on a new task or while one is running. While Saker works you can keep typing to steer it, for example “only official sources”.</p>
          </>
        ),
      },
      {
        id: "computer",
        title: "Saker's computer and browser",
        body: (
          <>
            <p>Saker works on its own computer with a real browser. The side panel next to the chat shows it live: every page it opened (step back through them), the code it ran with its output, and the files it made. Drag its edge to resize it, open it full screen, or close it with Esc.</p>
            <p>When a site needs a password, a sign-in code or card details, Saker asks and you type them into a secure box. They go straight into the site; Saker never sees or stores them. Sign-ins are kept per project, encrypted, so later tasks stay signed in. Use <strong>Sign out of all</strong> on the project page to remove them.</p>
            <p>Anything that publishes, posts, sends, pays, books or deletes on a website waits for your approval, which shows exactly what Saker is about to click.</p>
          </>
        ),
      },
      {
        id: "care",
        title: "Saker Care",
        body: (
          <>
            <p>Turn on Saker Care on a project and describe it, such as a website, a shop, social pages or a business, and what better means to you. Saker checks daily, weekly or monthly, researches what's working for others, and brings up to five ideas, each with the reason, sources and an example.</p>
            <p>Choose <strong>Do it</strong>, <strong>Change it</strong> or <strong>Not now</strong>. Approved ideas run as normal tasks. If you turn on <strong>Do safe improvements automatically</strong>, ideas that can be undone and stay inside the project start on their own; anything that publishes, posts, sends or spends always waits for you.</p>
          </>
        ),
      },
      {
        id: "proof",
        title: "Proof and receipts",
        body: (
          <>
            <p>A task is <strong>proven</strong> when every step has evidence and an independent check that Saker didn't write passes. In {BRAND.workName}, a separate reviewer also checks the result against what you asked, and you can accept it or mark it as not what you asked; only accepted or reviewer-passed work counts toward your plan. If a check fails, Saker says the task is done but not proven and shows why.</p>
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
        title: "Plans and usage limits",
        body: <p>One plan covers both products, with one pool of usage. Like Claude and ChatGPT, it has a limit for each 5-hour session (which starts with your first message) and a limit for the week. Usage follows what the work really costs, so lighter models go further, and requests on your own API key don't count. The usage dial below the message bar shows what's left and when it resets; select it for details.</p>,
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
        body: <p>Pick a model per chat or let Saker choose by task. To use your own account with Anthropic, OpenAI or Google, add a key in <strong>Settings → Models</strong>. Requests on your key don't use credits. Keys are encrypted and only the last four characters are ever shown.</p>,
      },
      {
        id: "projects",
        title: "Projects and GitHub",
        body: <p>Create projects in <strong>Projects</strong>, or connect GitHub in <strong>Settings → GitHub</strong> to import repositories. Project rules and skills teach Saker how your team works.</p>,
      },
      {
        id: "saker-editor",
        title: "Saker Editor",
        body: (
          <>
            <p>Saker Editor is part of <Link to="/download">Saker for desktop</Link>. Open a folder, clone a repository or start a project, and work with the agent beside your code.</p>
            <p>Press <code>Ctrl P</code> to open a file and <code>Ctrl Shift P</code> for every command (<code>Cmd</code> on a Mac). You get split view, search and replace across files, Git with side-by-side changes and history, a terminal, and a debugger for JavaScript, Python, Go, Rust and C++. <code>Ctrl K</code> edits the selected code, and suggestions appear as you type.</p>
            <p>Language help and debugging need Saker for desktop 1.4 or later, and use the tools on your computer. If one is missing, the editor tells you what to install. You can bring settings, shortcuts and snippets over from VS Code. Themes, snippets and file types from extensions work here; extensions that run their own code don't.</p>
          </>
        ),
      },
      {
        id: "skills-mcp",
        title: "Skills, extensions and MCP",
        body: <p>Skills are reusable instructions for your workflows. Extensions add reviewed capabilities. MCP servers connect tools such as databases and issue trackers; their credentials stay on the server.</p>,
      },
      {
        id: "desktop-cli",
        title: "Terminal (CLI)",
        body: <p>To run agents from a terminal, use the Saker Code CLI: <code>python -m saker_cli login</code>, then <code>python -m saker_cli agent "your goal" -p PROJECT_ID</code>.</p>,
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
        <p className="mk-lead">How to get work done with {BRAND.workName} and {BRAND.name}.</p>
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
