import { Link } from "react-router-dom";
import {
  BadgeCheck, Bot, Building2, ClipboardList, Fingerprint, Gauge, Lock, ServerCog, Users, CalendarClock, Check, Code2, FileText, GitPullRequest, Hand, KeyRound, ListChecks, Mail, MessageSquare,
  Film, HeartHandshake, Laptop, MonitorSmartphone, MousePointerClick, PanelRight, Plug, Puzzle, RotateCcw, ShieldCheck, Terminal, Workflow,
} from "lucide-react";
import { BRAND } from "../../brand";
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
  { icon: MousePointerClick, title: "Its own browser", text: "Saker opens sites, signs in with you, fills in forms, uploads files and edits pages, like a person at a computer." },
  { icon: PanelRight, title: "Watch it live", text: "Its browser, terminal and files sit beside the chat. Step back through every page it opened, or go full screen." },
  { icon: KeyRound, title: "Passwords stay yours", text: "Sign-in passwords, codes and card details go from a secure box straight into the site. Saker never sees them." },
  { icon: HeartHandshake, title: "Saker Care", text: "Saker keeps researching for your website, shop or page and brings ideas with sources and examples to approve." },
  { icon: Film, title: "Photos and video", text: "Upload a clip and say what you want: cuts, captions, sizes for every platform, color and sound, done like an editor." },
  { icon: Hand, title: "Auto or Ask first", text: "Let Saker work on its own and ask before anything goes out, or have it check with you before every change." },
  { icon: Mail, title: "Email and calendar", text: "Connect Google and Saker drafts emails and invites. Nothing is sent until you approve the exact text." },
  { icon: CalendarClock, title: "Routines", text: "Run the Monday report or the monthly vendor check on a schedule, with a receipt for every run." },
  { icon: RotateCcw, title: "Checked against your request", text: "A separate reviewer compares the result with what you asked. Gaps get fixed before it reaches you, and you can still reject it." },
];

const WORK_FAQ: [string, string][] = [
  ["What kinds of tasks can Saker Work do?", "Research with sources, reports and briefs, updating websites and online stores, posting with your approval, editing photos and video, drafting and sending approved emails, scheduling events, and recurring checks. If a task is software, Saker Code is built for it."],
  ["Can Saker sign in to my accounts?", "Yes, with you. Saker fills in what it knows, and when a site needs a password or a code you type it into a secure box that goes straight to the site. The sign-in is kept for that project, encrypted, and you can sign Saker out of every site at any time."],
  ["What does Saker need access to?", "Nothing by default. If you connect Google, Saker asks only to send email you approve, manage calendar events, and use Drive files it created or you opened with it."],
  ["What happens if a step fails?", "Saker retries within the task's limits, then either finishes with proof or tells you it's done but not proven, with the reason. Unproven tasks don't count against your plan."],
  ["What if the result isn't what I asked for?", "A separate reviewer checks every finished task against your request and Saker fixes what's missing first. If it still misses, or you mark it as not what you asked within three days, it isn't charged."],
  ["Can my team use it?", "Yes. The Team plan gives your team one workspace with admin controls, an audit log and shared routines."],
];

export function WorkProduct() {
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
        <Frame src="/screens/work-computer.webp" alt="A Saker Work task with its browser open beside the chat" url="work.saker.llc" />
      </section>

      <section className="mk-section">
        <div className="mk-section-head"><h2>How it works</h2></div>
        <Steps items={[
          ["Describe the outcome", "“Find hotels in Lahore for two nights under $120 and shortlist three.” Plain language, no prompt tricks."],
          ["Watch it work", "Saker plans, then works in its own browser and terminal, right beside the chat. In Auto it asks before anything goes out; in Ask first, before every change."],
          ["Get it back with proof", "Every step has evidence, an independent check runs, and a reviewer confirms the result matches what you asked before Saker calls it done."],
        ]} />
      </section>

      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>Approve exactly what goes out.</h2>
          <p>When a step would publish, post, send, pay or delete, on a website or in your email, Saker stops and shows you exactly what it's about to do, with a screenshot of the page. Approve it, or decline and tell it why.</p>
          <ul className="mk-checks">
            <li><Check size={16} />The approval is tied to the exact button you saw</li>
            <li><Check size={16} />Emails shown in full before sending</li>
            <li><Check size={16} />Every step kept, with its screenshot</li>
          </ul>
        </div>
        <Frame src="/screens/work-approval.webp" alt="Saker asking before it clicks Publish on a store admin page" width={1440} height={1000} />
      </section>

      <section className="mk-section mk-split mk-split-reverse" id="care">
        <div className="mk-split-copy">
          <h2>Saker Care keeps looking after it.</h2>
          <p>Finished isn't the end. Turn on Saker Care for a website, a shop, a social page or a business, and Saker keeps checking what's working for others like you. It brings back a few ideas, each with the reason, the sources and an example you can see.</p>
          <ul className="mk-checks">
            <li><Check size={16} />Do it, change it, or not now</li>
            <li><Check size={16} />Learns from the ideas you pass on</li>
            <li><Check size={16} />Safe fixes on their own only if you allow it; publishing always waits for you</li>
          </ul>
        </div>
        <Frame src="/screens/work-care.webp" alt="Saker Care ideas for a bakery website, waiting for approval" width={1440} height={1000} />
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
            <Link to="/signup" className="mk-btn mk-btn-gold">Start free</Link>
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
  { icon: PanelRight, title: "Its computer, beside the chat", text: "Watch the commands it runs, the app it opens and every change, live. Open your own terminal there too." },
  { icon: MonitorSmartphone, title: "Sees the app it builds", text: "Saker runs your app and looks at it on a laptop and a phone, then fixes what looks wrong, console errors included." },
  { icon: Laptop, title: "Works on your computer", text: "Connect a folder with Saker Connect and Saker edits it, runs commands and opens a terminal there, after you trust it." },
  { icon: RotateCcw, title: "Plan before it edits", text: "Each agent starts with a checklist of what it understood and what it will change, so you can correct it early." },
  { icon: Terminal, title: "Diffs you review", text: "Every change comes back as a diff with a plain explanation. Nothing is merged without you." },
  { icon: KeyRound, title: "Bring your own key", text: "Add your Anthropic, OpenAI, Google or xAI key. Those requests use your account and don't use credits." },
  { icon: Puzzle, title: "Skills and MCP", text: "Teach Saker your team's workflows with skills, and connect tools like Linear, Notion or Sentry through MCP servers with one-click sign-in." },
  { icon: GitPullRequest, title: "GitHub", text: "Import repositories and open pull requests with the test results attached." },
];

const CODE_FAQ: [string, string][] = [
  ["Which models can I use?", "Frontier models from Anthropic, OpenAI, Google and xAI. Pick per chat or let Saker route by task, or add your own API key to use your account with that provider."],
  ["Where does Saker Code run?", "In your browser: chat, background agents and projects, with the same account and plan as Saker Work. Your code is never used to train models."],
  ["How does usage work?", "Every plan has a limit that resets every 5 hours and a weekly limit, shared with Saker Work. Requests made with your own API key don't count."],
];

export function CodeProduct() {
  return (
    <div className="mk-page">
      <section className="mk-hero">
        <div className="mk-hero-copy">
          <span className="mk-product-tag"><Code2 size={15} /> {BRAND.name}</span>
          <h1>Describe the change. Review the diff.</h1>
          <p className="mk-lead">Chat and background agents for your repos and your own computer. Saker plans the change, edits the code, runs the tests, looks at the result on a laptop and a phone, and hands it back as a pull request.</p>
          <div className="mk-cta-row">
            <Link to="/signup" className="mk-btn mk-btn-primary mk-btn-lg">Start coding free</Link>
            <Link to="/pricing" className="mk-btn mk-btn-secondary mk-btn-lg">See pricing</Link>
          </div>
          <p className="mk-hero-note">Models from Anthropic, OpenAI, Google and xAI, or your own key.</p>
        </div>
        <div className="mk-hero-visual"><AgentRun /></div>
      </section>

      <section className="mk-section">
        <div className="mk-section-head"><h2>From request to reviewed change</h2></div>
        <Steps items={[
          ["Describe the change", "In chat or as a background agent, in plain language. Point at files with @ or plan first with /plan."],
          ["Saker plans and edits", "The agent writes a short checklist of what it will change, then makes the edits."],
          ["You review the diff", "See every changed line with an explanation. Accept it, ask for changes, or open a pull request."],
        ]} />
      </section>

      <section className="mk-section mk-split mk-split-reverse">
        <div className="mk-split-copy">
          <h2>A terminal you can watch, and use.</h2>
          <p>Every command Saker runs shows up beside the chat with its output, along with the pages it looked at and the changes it made. Switch to your own terminal in the same project, on the cloud computer or on your own machine.</p>
          <ul className="mk-checks">
            <li><Check size={16} />Tests, builds and installs, live</li>
            <li><Check size={16} />Screenshots of your app on desktop and phone</li>
            <li><Check size={16} />Every change as a diff you can read</li>
          </ul>
        </div>
        <Frame src="/screens/code-terminal.webp" alt="Saker Code's terminal beside the chat, after the tests passed" url="code.saker.llc" />
      </section>

      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>Your models, your keys.</h2>
          <p>Use Saker's models within your plan's limits, or add your own provider key in Settings. Requests on your key go to your account and don't count toward your limits. Keys are encrypted and never shown again.</p>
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
      <FinalCta title="Ship your next change faster." lead="Start free, or bring your own key." />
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
    title: "Saker's computer and Saker Care",
    date: "December 2026",
    items: [
      "Saker's computer: a side panel next to the chat with its browser, terminal and files, live. Step back through every page, resize it, or go full screen.",
      "A real browser in every Saker Work task: Saker opens sites, clicks, types, uploads and edits pages, and asks before anything publishes, sends, pays or deletes.",
      "Secure sign-in: passwords, codes and card details go from a secure box straight into the site. Saker never sees them. Sign-ins are kept per project and can be removed at any time.",
      "Saker Care: Saker keeps researching for your website, shop, page or business and brings ideas with sources and examples to approve.",
      "Photo and video editing: upload clips up to 500 MB and get back a professional edit, sized for every platform.",
      "Saker Code sees the app it builds, on desktop and phone, and its terminal opens on your own computer for connected folders.",
      "Tasks start instantly, and prices like “$3 to $5” no longer turn into math.",
    ],
  },
  {
    title: "Saker preview",
    date: "November 2026",
    items: [
      "Saker Work: hand off a task and get it back with a proof receipt for every finished task.",
      "Share receipts as signed links that show what was checked, never your files. Turn a link off at any time.",
      "Only verified tasks count against your monthly allowance; tasks that fail verification are free.",
      "Google connections for sending approved email, creating events and working with your Drive files.",
      "Saker Code: chat and background agents in the browser that hand back reviewable diffs.",
      "Bring your own Anthropic, OpenAI, Google or xAI key; those requests don't use credits.",
      "Settings, two-step verification, session control, data export and account deletion in both apps.",
      "An independent reviewer checks every Saker Work result against your request, and Saker fixes gaps before handing work back. Accept or reject any result for three days.",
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
