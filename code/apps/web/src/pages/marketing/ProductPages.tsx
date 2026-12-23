import { Link } from "react-router-dom";
import {
  BadgeCheck, Bot, Building2, ClipboardList, Fingerprint, Gauge, Lock, ServerCog, Users, CalendarClock, Check, Code2, FileText, GitPullRequest, Hand, KeyRound, ListChecks, Mail, MessageSquare,
  Film, HeartHandshake, Laptop, MonitorSmartphone, MousePointerClick, PanelRight, Plug, Puzzle, RotateCcw, ShieldCheck, Terminal, Workflow,
} from "lucide-react";
import { BRAND } from "../../brand";
import { AgentRun } from "./AgentRun";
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

const WORK_CAPABILITIES: { title: string; items: string[] }[] = [
  { title: "Get it done", items: ["Research with sources", "Documents, spreadsheets and decks", "Websites and landing pages", "Photo and video edits"] },
  { title: "Use the web", items: ["Its own browser, live beside the chat", "Fills in forms and updates your store", "Tabs, copy and paste, like your browser", "You take over any time"] },
  { title: "Many at once", items: ["Run several tasks side by side", "Helpers that split a big job in parallel", "Scheduled tasks that run on their own", "Saker Care looks after your projects"] },
  { title: "Your apps", items: ["Gmail, Calendar and Drive", "Tool servers you connect", "Files and images you share", "Memory of how you like to work"] },
  { title: "Stay in control", items: ["Nothing sends, posts, pays or deletes without your OK", "Passwords go straight to the site", "Your work is never used to train models", "Stop any task with one tap"] },
  { title: "Work where you are", items: ["On the web and on your phone", "The same plan as Saker Code", "Share a task with a link", "Pick Claude, GPT or Gemini, or leave it on Auto"] },
];

const WORK_FAQ: [string, string][] = [
  ["What kinds of tasks can Saker do?", "Research and reports, documents, spreadsheets and decks, websites, updating websites and online stores, email and calendar with your approval, photo and video edits, and recurring checks. If a task is software, Saker Code is built for it."],
  ["Can Saker sign in to my accounts?", "Yes, with you. When a site needs a password or a code, you type it into a secure box that goes straight to the site. The sign-in is kept for that project, encrypted, and you can sign Saker out of every site at any time."],
  ["Can it do several things at once?", "Yes. Start as many tasks as your plan allows and they run side by side. Inside a big task, Saker can also send helpers to work on parts in parallel, then bring the results together."],
  ["What is Saker Care?", "Turn it on for a website, shop, social page or business. Saker checks on it every day, tells you when something breaks, and brings ideas with sources and an example. Approve one and Saker does it, then measures whether it helped."],
  ["What does Saker need access to?", "Nothing by default. If you connect Google, Saker asks only to send email you approve, manage calendar events, and use Drive files it created or you opened with it."],
  ["Which models can Saker use?", "Claude Fable, Opus, Sonnet and Haiku, GPT-6.3 Astra and GPT-6.2 Sol, and Gemini 4 Carbon, Neon and Hydrogen, the same as Saker Code. Auto picks the most efficient one for each task. Claude Fable 5.2 and GPT-6.3 Astra are on Max and above."],
  ["Is Saker free?", "Chatting with Saker is free. Pro ($20 a month) lets Saker do the work for you with its own computer and browser; Max and Ultra add much more usage and the most capable models."],
];

export function WorkProduct() {
  return (
    <div className="mk-page lp hx">
      <section className="mk-hero mk-hero-product">
        <div className="mk-hero-copy">
          <span className="mk-product-tag"><Workflow size={15} /> {BRAND.ai}</span>
          <h1 className="lp-display hx-title-sm">Give Saker the whole task.</h1>
          <p className="mk-lead">Hand it a task, not just a question. Saker plans the steps, does them on its own computer while you watch, and hands back the finished result.</p>
          <div className="mk-cta-row">
            <a href={BRAND.workUrl} className="mk-btn mk-btn-primary mk-btn-lg">Try {BRAND.ai}</a>
            <Link to="/pricing" className="mk-btn mk-btn-secondary mk-btn-lg">See plans</Link>
          </div>
        </div>
      </section>
      <section className="mk-showcase">
        <Frame src="/screens/work-computer.webp" alt="A Saker task with its browser open beside the chat" url="saker.llc" />
      </section>

      <section className="hx-section">
        <ol className="hx-points">
          <li><span className="hx-n">01</span><h2>Take tasks off your desk</h2><p>"Find hotels in Lahore for two nights under $120 and shortlist three." Plain words, no prompt tricks.</p></li>
          <li><span className="hx-n">02</span><h2>Turn ideas into something real</h2><p>A website, a deck, a spreadsheet, an updated store. Real files you can open, not text to copy.</p></li>
          <li><span className="hx-n">03</span><h2>Keep it going</h2><p>Several tasks at once, schedules that run on their own, and Saker Care looking after your projects.</p></li>
        </ol>
      </section>

      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>You have the final say.</h2>
          <p>When a step would publish, post, send, pay or delete, Saker stops and shows you exactly what it's about to do, with a screenshot of the page. Approve it, or decline and tell it why.</p>
          <ul className="mk-checks">
            <li><Check size={16} />The approval is tied to the exact button you saw</li>
            <li><Check size={16} />Emails shown in full before sending</li>
            <li><Check size={16} />Take over the browser any time</li>
          </ul>
        </div>
        <Frame src="/screens/work-approval.webp" alt="Saker asking before it clicks Publish on a store admin page" width={1440} height={1000} />
      </section>

      <section className="mk-section mk-split mk-split-reverse" id="care">
        <div className="mk-split-copy">
          <h2>Saker Care keeps looking after it.</h2>
          <p>Turn on Saker Care for a website, a shop, a social page or a business. Every day Saker checks it is up, fast and working, and tells you when something breaks. It keeps finding what works for others like you, brings ideas with sources and an example, and measures whether each change helped.</p>
          <ul className="mk-checks">
            <li><Check size={16} />Daily health checks with alerts</li>
            <li><Check size={16} />Ideas with sources and an example: do it, change it, or not now</li>
            <li><Check size={16} />Results measured after every change</li>
          </ul>
        </div>
        <Frame src="/screens/work-care.webp" alt="Saker Care ideas for a bakery website, waiting for approval" width={1440} height={1000} />
      </section>

      <section className="hx-section">
        <header className="hx-head"><h2 className="lp-h2">See what Saker can do</h2></header>
        <div className="hx-caps">
          {WORK_CAPABILITIES.map((g) => (
            <div key={g.title} className="hx-cap">
              <h3>{g.title}</h3>
              <ul>{g.items.map((i) => <li key={i}>{i}</li>)}</ul>
            </div>
          ))}
        </div>
      </section>

      <section className="mk-section mk-section-narrow">
        <div className="mk-section-head"><h2>Questions</h2></div>
        <Faq items={WORK_FAQ} />
      </section>
      <section className="hx-final">
        <h2 className="lp-h2">Don't know where to start? Ask Saker.</h2>
        <a className="mk-btn mk-btn-primary mk-btn-lg" href={BRAND.workUrl}>Ask Saker</a>
      </section>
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
  { icon: KeyRound, title: "Bring your own key", text: "Add your Anthropic, OpenAI or Google key. Those requests use your account and don't count toward your limits." },
  { icon: Puzzle, title: "Skills and MCP", text: "Teach Saker your team's workflows with skills, and connect tools like Linear, Notion or Sentry through MCP servers with one-click sign-in." },
  { icon: GitPullRequest, title: "GitHub", text: "Import repositories and open pull requests with the test results attached." },
];

const CODE_FAQ: [string, string][] = [
  ["Which models can I use?", "The same models as Saker: Claude Fable, Opus, Sonnet and Haiku, GPT-6.3 Astra and GPT-6.2 Sol, and Gemini 4 Carbon, Neon and Hydrogen. Pick per chat or leave it on Auto. Claude Fable 5.2 and GPT-6.3 Astra are on Max and above, or on any plan with your own API key for that provider."],
  ["Where does Saker Code run?", "In your browser: chat, background agents and projects, with the same account and plan as Saker. Your code is never used to train models."],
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
          <p className="mk-hero-note">Claude, GPT and Gemini models, or your own key.</p>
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
          <h1>Saker for your whole company.</h1>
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
            <div><dt><ShieldCheck size={26} /></dt><dd>Your work is never used to train models</dd></div>
          </dl>
        </div>
      </section>
      <section className="mk-section">
        <div className="mk-section-head"><h2>How rollout works</h2></div>
        <Steps items={[
          ["Pilot with one team", "Start with the people who'll use Saker most and measure the time it saves on real work."],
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
    title: "Desktop 1.4 and a new Chrome side panel",
    date: "December 2026",
    items: [
      "Saker for Windows installs in one step: open the file and Saker opens when it's ready.",
      "Signing in to the desktop app through your browser finishes by itself.",
      "Saker for Chrome has a new side panel, with the page you're on, the model and how Saker works in the message box.",
      "In Chrome, sign in with one button, and press Try again when a task doesn't work out.",
    ],
  },
  {
    title: "Saker Editor, rebuilt",
    date: "December 2026",
    items: [
      "Split view, tabs that come back when you reopen, and unsaved work kept until you save it.",
      "Search and replace across the whole project, and rename or jump to a definition in any file.",
      "Git in the editor: see changes side by side, stage, commit, switch branches, fix merge conflicts and look back through history.",
      "A real debugger with breakpoints, variables and a call stack, and live error checking. These need Saker for desktop 1.4 or later.",
      "The agent runs beside your code, shows each change, and can undo them.",
      "Bring your settings, shortcuts and snippets from VS Code. Vim keys and Prettier are built in.",
    ],
  },
  {
    title: "One model lineup, with GPT-6.3 Astra",
    date: "December 2026",
    items: [
      "The same models in Saker and Saker Code: Claude Fable 5.2, Opus 5.6, Sonnet 5.6 and Haiku 5.5, GPT-6.3 Astra and GPT-6.2 Sol, and Gemini 4 Carbon, Neon and Hydrogen.",
      "GPT-6.3 Astra replaces GPT-6.2 Astra. Tasks set to the old model move to the new one.",
      "Claude Fable 5.2 now works in Saker Work tasks too, and Claude Haiku 5.5 in Saker Code.",
      "Claude Fable 5.2 and GPT-6.3 Astra are on Max, Ultra and Enterprise. In Saker Code they also work on any plan with your own API key.",
      "Every model shows its logo again in the model picker.",
    ],
  },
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
      "Bring your own Anthropic, OpenAI or Google key; those requests don't use credits.",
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
