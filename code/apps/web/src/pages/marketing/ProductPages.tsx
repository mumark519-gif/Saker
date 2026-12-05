import { Link } from "react-router-dom";
import {
  BadgeCheck, Bot, Building2, ClipboardList, Fingerprint, Gauge, Lock, ServerCog, Users, CalendarClock, Check, Code2, FileText, FolderOpen, GitPullRequest, Hand, KeyRound, ListChecks, Mail, MessageSquare,
  Laptop, Plug, Puzzle, RotateCcw, ShieldCheck, Sparkles, Terminal, Workflow,
} from "lucide-react";
import { BRAND } from "../../brand";
import { useThemeOptional } from "../../lib/theme";
import { AgentRun } from "../Landing";
import { Faq, FinalCta, Frame } from "./parts";

type Feature = { icon: typeof Check; title: string; text: string };

function FeatureGrid({ items }: { items: Feature[] }) {
  return (
    <div className="mk-grid-3">
      {items.map(({ icon: Icon, title, text }) => (
        <div key={title} className="mk-feature">
          <span className="mk-icon-tile"><Icon size={18} /></span>
          <h3>{title}</h3>
          <p>{text}</p>
        </div>
      ))}
    </div>
  );
}

function Steps({ items }: { items: [string, string][] }) {
  return (
    <ol className="mk-steps">
      {items.map(([title, text]) => (
        <li key={title}><h3>{title}</h3><p>{text}</p></li>
      ))}
    </ol>
  );
}

const WORK_FEATURES: Feature[] = [
  { icon: Hand, title: "Work or Cowork, mid-task", text: "Start hands-off and switch to step-by-step the moment you want a closer look, or the other way round." },
  { icon: MessageSquare, title: "Steer as it runs", text: "Add a note like “only official sources” and it applies to every remaining step." },
  { icon: Mail, title: "Email and calendar", text: "Connect Google and Saker drafts emails and invites. Nothing is sent until you approve the exact text." },
  { icon: CalendarClock, title: "Routines", text: "Run the Monday report or the monthly vendor check on a schedule, with a receipt for every run." },
  { icon: FolderOpen, title: "Your files", text: "Give Saker notes and documents to work from inside a project." },
  { icon: Sparkles, title: "Standing instructions", text: "Tell Saker once how you like work done. It applies that to every task, without ever gaining extra permissions." },
  { icon: Puzzle, title: "Notion, Linear, Jira and more", text: "Use the tool servers you connected in Saker Code. Lookups run as part of the task; changes wait for your approval." },
  { icon: RotateCcw, title: "Checked against your request", text: "A separate reviewer compares the result with what you asked. Gaps get fixed before it reaches you, and you can still reject it." },
  { icon: ListChecks, title: "Thinks before it acts", text: "Saker turns your request into a checklist of everything the result must include, shows you its assumptions, and ticks each item off when the work is checked." },
];

const WORK_FAQ: [string, string][] = [
  ["What kinds of tasks can Saker Work do?", "Research with sources, comparisons and recommendations, reports and briefs, drafting and sending approved emails, scheduling events, and recurring checks. If a task is software, Saker Code is built for it."],
  ["What does Saker need access to?", "Nothing by default. If you connect Google, Saker asks only to send email you approve, manage calendar events, and use Drive files it created or you opened with it."],
  ["What happens if a step fails?", "Saker retries within the task's limits, then either finishes with proof or tells you it's done but not proven, with the reason. Unproven tasks don't count against your plan."],
  ["What if the result isn't what I asked for?", "A separate reviewer checks every finished task against your request and Saker fixes what's missing first. If it still misses, or you mark it as not what you asked within three days, it isn't charged."],
  ["Can my team use it?", "Yes. The Team plan gives your team one workspace with admin controls, an audit log and shared routines."],
];

export function WorkProduct() {
  const theme = useThemeOptional();
  return (
    <div className="mk-page">
      <section className="mk-hero mk-hero-product">
        <div className="mk-hero-copy">
          <span className="mk-product-tag"><Workflow size={15} /> {BRAND.workName}</span>
          <h1>Your work, done and proven.</h1>
          <p className="mk-lead">Give {BRAND.ai} an outcome. It plans the steps, does them, checks every one, and hands back the result with a receipt you can forward.</p>
          <div className="mk-cta-row">
            <a href={BRAND.workUrl} className="mk-btn mk-btn-primary mk-btn-lg">Open {BRAND.workName}</a>
            <Link to="/pricing" className="mk-btn mk-btn-secondary mk-btn-lg">See pricing</Link>
          </div>
        </div>
      </section>
      <section className="mk-showcase">
        <Frame src={theme === "dark" ? "/screens/work-home-dark.webp" : "/screens/work-home.webp"} alt="Saker Work home" url="work.saker.llc" />
      </section>

      <section className="mk-section">
        <div className="mk-section-head"><h2>How it works</h2></div>
        <Steps items={[
          ["Describe the outcome", "“Find hotels in Lahore for two nights under $120 and shortlist three.” Plain language, no prompt tricks."],
          ["Choose how involved you are", "Work runs on its own and stops only for decisions. Cowork shows each step for you to approve or steer."],
          ["Get it back with proof", "Every step has evidence, an independent check runs, and a reviewer confirms the result matches what you asked before Saker calls it done."],
        ]} />
      </section>

      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>Approve exactly what goes out.</h2>
          <p>When a step would send an email or create an event, Saker shows you the exact recipients, subject and text first. Approve it, steer it, or stop the task there.</p>
          <ul className="mk-checks">
            <li><Check size={16} />Drafts shown in full before sending</li>
            <li><Check size={16} />One click to approve or stop</li>
            <li><Check size={16} />Every action recorded in the task's activity</li>
          </ul>
        </div>
        <Frame src="/screens/work-approval.webp" alt="An email drafted by Saker waiting for approval" />
      </section>

      <section className="mk-section mk-split mk-split-reverse">
        <div className="mk-split-copy">
          <h2>Cowork when it matters.</h2>
          <p>Some decisions should be yours. In Cowork, Saker lays out the plan and asks before each step, so you can compare options, add guidance, or take over.</p>
        </div>
        <Frame src="/screens/work-cowork.webp" alt="A Cowork task asking for a decision before continuing" />
      </section>

      <section className="mk-section">
        <div className="mk-section-head"><h2>Everything you need for real work</h2></div>
        <FeatureGrid items={WORK_FEATURES} />
      </section>

      <section className="mk-band">
        <div className="mk-band-inner">
          <div className="mk-band-copy">
            <h2>A receipt for every finished task.</h2>
            <p>See the steps, the evidence and the final check. Share it as a link that never exposes your files, and turn it off whenever you like.</p>
            <Link to="/signup" className="mk-btn mk-btn-gold">Try it free</Link>
          </div>
          <dl className="mk-band-facts">
            <div><dt><ListChecks size={26} /></dt><dd>Every step backed by evidence</dd></div>
            <div><dt><BadgeCheck size={26} /></dt><dd>An independent check Saker didn't write</dd></div>
            <div><dt><ShieldCheck size={26} /></dt><dd>Only proven tasks count against your plan</dd></div>
          </dl>
        </div>
      </section>

      <section className="mk-section mk-section-narrow">
        <div className="mk-section-head"><h2>Questions about {BRAND.workName}</h2></div>
        <Faq items={WORK_FAQ} />
      </section>
      <FinalCta title={`Hand ${BRAND.ai} your next task.`} />
    </div>
  );
}

const CODE_FEATURES: Feature[] = [
  { icon: Bot, title: "Background agents", text: "Hand an agent a task and close the tab. It keeps working in the cloud and asks before risky steps." },
  { icon: Terminal, title: "Tests run in a sandbox", text: "Every change is checked by running your test command in an isolated environment, never on our servers." },
  { icon: RotateCcw, title: "Repairs, not excuses", text: "When tests fail, the agent fixes the change and runs them again. Deleting or skipping tests fails the proof, and new code needs a new test." },
  { icon: Laptop, title: "Desktop IDE", text: "The full editor with your local folders, a real terminal and Git, for Windows, macOS and Linux." },
  { icon: KeyRound, title: "Bring your own key", text: "Add your Anthropic, OpenAI, Google or xAI key. Those requests use your account and don't use credits." },
  { icon: Puzzle, title: "Skills and MCP", text: "Teach Saker your team's workflows with skills, and connect tools like Linear, Notion or Sentry through MCP servers with one-click sign-in." },
  { icon: GitPullRequest, title: "GitHub", text: "Import repositories and open pull requests with the test results attached." },
];

const CODE_FAQ: [string, string][] = [
  ["Which models can I use?", "Frontier models from Anthropic, OpenAI, Google and xAI. Pick per chat or let Saker route by task, or add your own API key to use your account with that provider."],
  ["Where does my code run?", "Agent changes are tested in isolated sandboxes, separate from our application servers. Your code is never used to train models."],
  ["Is the IDE in the browser?", "No. The IDE is the desktop app for Windows, macOS and Linux, because it needs your local folders, a terminal and Git. Chat, background agents and projects work in the browser."],
  ["How do credits work?", "Each plan includes monthly credits for model usage. Requests made with your own API key don't use credits."],
];

export function CodeProduct() {
  return (
    <div className="mk-page">
      <section className="mk-hero">
        <div className="mk-hero-copy">
          <span className="mk-product-tag"><Code2 size={15} /> {BRAND.name}</span>
          <h1>Code changes that prove they work.</h1>
          <p className="mk-lead">Chat and background agents in the browser, and the full IDE in the desktop app. Every agent change runs your tests in a sandbox, and failing tests get repaired before the change reaches you.</p>
          <div className="mk-cta-row">
            <Link to="/signup" className="mk-btn mk-btn-primary mk-btn-lg">Start coding free</Link>
            <Link to="/pricing" className="mk-btn mk-btn-secondary mk-btn-lg">See pricing</Link>
          </div>
          <p className="mk-hero-note">Models from Anthropic, OpenAI, Google and xAI, or your own key.</p>
        </div>
        <div className="mk-hero-visual"><AgentRun /></div>
      </section>

      <section className="mk-section">
        <div className="mk-section-head"><h2>From request to proven change</h2></div>
        <Steps items={[
          ["Describe the change", "In chat or as a background agent, in plain language. Point at files with @ or plan first with /plan."],
          ["Saker edits and tests", "The agent makes the change and runs your test command in an isolated sandbox."],
          ["Repair until proven", "Failures are fixed and re-run. A final independent run decides whether the change is proven, and tests can't be removed or skipped to get there."],
        ]} />
      </section>

      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>Your models, your keys.</h2>
          <p>Use Saker's models with monthly credits, or add your own provider key in Settings. Requests on your key go to your account and don't use credits. Keys are encrypted and never shown again.</p>
        </div>
        <Frame src="/screens/code-keys.webp" alt="Saker Code settings with your own API keys" url="code.saker.llc" width={1220} height={520} />
      </section>

      <section className="mk-section">
        <div className="mk-section-head"><h2>Built for how teams ship</h2></div>
        <FeatureGrid items={CODE_FEATURES} />
      </section>

      <section className="mk-band">
        <div className="mk-band-inner">
          <div className="mk-band-copy">
            <h2>Need more than code?</h2>
            <p>{BRAND.workName} is included in the same plan, for research, reports, email and calendar work, with the same proof on every task.</p>
            <Link to="/work" className="mk-btn mk-btn-gold">Explore {BRAND.workName}</Link>
          </div>
          <dl className="mk-band-facts">
            <div><dt><Plug size={26} /></dt><dd>One plan, both products</dd></div>
            <div><dt><FileText size={26} /></dt><dd>Receipts for every finished task</dd></div>
            <div><dt><ShieldCheck size={26} /></dt><dd>Approval before anything leaves your accounts</dd></div>
          </dl>
        </div>
      </section>

      <section className="mk-section mk-section-narrow">
        <div className="mk-section-head"><h2>Questions about {BRAND.name}</h2></div>
        <Faq items={CODE_FAQ} />
      </section>
      <FinalCta title="Ship changes you can trust." lead="Start free with monthly credits, or bring your own key." />
    </div>
  );
}

const ENTERPRISE_FEATURES: Feature[] = [
  { icon: Users, title: "One workspace for your team", text: "Shared projects, routines and receipts, with roles for admins and members." },
  { icon: Fingerprint, title: "Single sign-on", text: "Sign in with your identity provider over SAML or OIDC, and provision users automatically." },
  { icon: ClipboardList, title: "Audit log", text: "Every task, approval, connection and sign-in is recorded and exportable." },
  { icon: Gauge, title: "Limits and spend controls", text: "Pooled usage, per-person limits and hard caps, so costs stay predictable." },
  { icon: ServerCog, title: "Control models and tools", text: "Choose which models, repositories, connectors and MCP servers your team may use." },
  { icon: Lock, title: "Your data, your rules", text: "No training on your data, custom retention, and a data processing agreement." },
];

export function EnterprisePage() {
  return (
    <div className="mk-page">
      <section className="mk-hero mk-hero-product">
        <div className="mk-hero-copy">
          <span className="mk-product-tag"><Building2 size={15} /> Enterprise</span>
          <h1>Proven AI work, across your whole company.</h1>
          <p className="mk-lead">Give every team {BRAND.workName} and {BRAND.name} with the controls your security team expects: single sign-on, audit logs, spend limits and a receipt for every finished task.</p>
          <div className="mk-cta-row">
            <Link to="/contact" className="mk-btn mk-btn-primary mk-btn-lg">Talk to us</Link>
            <Link to="/security" className="mk-btn mk-btn-secondary mk-btn-lg">Read about security</Link>
          </div>
        </div>
      </section>
      <section className="mk-section">
        <div className="mk-section-head"><h2>Built for security reviews</h2><p>Everything an admin needs to roll {BRAND.ai} out with confidence.</p></div>
        <FeatureGrid items={ENTERPRISE_FEATURES} />
      </section>
      <section className="mk-band">
        <div className="mk-band-inner">
          <div className="mk-band-copy">
            <h2>Audit what AI did, not just what it said.</h2>
            <p>Every finished task has a receipt with the steps, the evidence and the independent check. Your team can review, share and keep them as a record of the work.</p>
            <Link to="/contact" className="mk-btn mk-btn-gold">Book a walkthrough</Link>
          </div>
          <dl className="mk-band-facts">
            <div><dt><BadgeCheck size={26} /></dt><dd>Receipts for every finished task</dd></div>
            <div><dt><Hand size={26} /></dt><dd>Approval before anything leaves your accounts</dd></div>
            <div><dt><ShieldCheck size={26} /></dt><dd>Only proven work counts against your plan</dd></div>
          </dl>
        </div>
      </section>
      <section className="mk-section">
        <div className="mk-section-head"><h2>How rollout works</h2></div>
        <Steps items={[
          ["Pilot with one team", "Start with the people who'll use Saker most and measure the proven success rate on real work."],
          ["Connect your systems", "Set up single sign-on, choose allowed models and connectors, and set spend limits."],
          ["Roll out with confidence", "Invite teams, share routines, and keep receipts as your record of AI work."],
        ]} />
      </section>
      <FinalCta title="Bring Saker to your company." lead="Tell us about your team and your security requirements." />
    </div>
  );
}

const CHANGES: { title: string; date: string; items: string[] }[] = [
  {
    title: "Saker preview",
    date: "December 2026",
    items: [
      "Saker Work: Work and Cowork modes you can switch mid-task, with a proof receipt for every finished task.",
      "Share receipts as signed links that show what was checked, never your files. Turn a link off at any time.",
      "Only verified tasks count against your monthly allowance; tasks that fail verification are free.",
      "Google connections for sending approved email, creating events and working with your Drive files.",
      "Saker Code: background agents that run your tests in a sandbox and repair failing changes.",
      "Bring your own Anthropic, OpenAI, Google or xAI key; those requests don't use credits.",
      "Settings, two-step verification, session control, data export and account deletion in both apps.",
      "An independent reviewer checks every Saker Work result against your request, and Saker fixes gaps before handing work back. Accept or reject any result for three days.",
      "Saker Code proofs fail if tests are deleted or skipped, and new code needs a new test.",
      "Tool servers (MCP) with one-click sign-in, usable from both products: Notion, Linear, Jira and more.",
      "New pricing: credits match real model cost, a $9 Key plan for your own model key, and yearly plans with two months free.",
      "Saker thinks first: every task starts with what Saker understood, a requirements checklist and its assumptions, shown on the task and ticked off by the review. Coding agents start with a checklist too.",
    ],
  },
];

export function ChangelogPage() {
  return (
    <div className="mk-page">
      <section className="mk-section mk-section-narrow mk-changelog">
        <header className="mk-changelog-head">
          <h1>Changelog</h1>
          <p className="mk-lead">What's new in {BRAND.workName} and {BRAND.name}.</p>
        </header>
        {CHANGES.map((c) => (
          <article key={c.title} className="mk-change">
            <p className="mk-change-date">{c.date}</p>
            <h2>{c.title}</h2>
            <ul className="mk-checks">{c.items.map((i) => <li key={i}><Check size={16} />{i}</li>)}</ul>
          </article>
        ))}
      </section>
    </div>
  );
}
