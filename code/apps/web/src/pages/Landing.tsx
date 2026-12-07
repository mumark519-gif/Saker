import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, ArrowUp, BadgeCheck, Briefcase, CalendarClock, Check, Code2, Eye, FileCheck2, Film, GitPullRequest, Github, Globe, Hand,
  HeartHandshake, KeyRound, LineChart, Lock, MonitorSmartphone, MousePointerClick, Receipt, Search, ShieldCheck, SquareTerminal, Workflow, Wrench,
} from "lucide-react";
import { BRAND } from "../brand";
import { useThemeOptional } from "../lib/theme";
import { Faq, FinalCta, Frame } from "./marketing/parts";

/* ------------------------------------------------------------------ */
/* Saker home: one idea — AI that gets it done — told calmly.          */
/* ------------------------------------------------------------------ */

type Demo = { mode: "Research" | "On the web" | "Care" | "Code"; icon: typeof Workflow; prompt: string; steps: string[]; done: string };

const DEMOS: Demo[] = [
  {
    mode: "Research", icon: Search,
    prompt: "Compare the five best CRMs for a 10-person sales team and write a one-page recommendation.",
    steps: ["Read pricing pages for 5 tools", "Checked 14 claims against sources", "Wrote the recommendation"],
    done: "Done · sources and proof attached",
  },
  {
    mode: "On the web", icon: MousePointerClick,
    prompt: "Update the prices on our store and post the new menu to Instagram. Ask me before anything goes live.",
    steps: ["Signed in to your store (you typed the password)", "Updated 12 prices in the store admin", "Drafted the Instagram post"],
    done: "Ready to publish when you say",
  },
  {
    mode: "Care", icon: HeartHandshake,
    prompt: "Look after our bakery's website and Instagram. Bring me ideas every week.",
    steps: ["Checked 5 competing bakeries", "Tested the site on a phone", "Found 3 ideas, each with an example"],
    done: "3 ideas waiting for your OK",
  },
  {
    mode: "Code", icon: Code2,
    prompt: "Fix the flaky login test in acme/shop and open a pull request.",
    steps: ["Cloned acme/shop", "Found a race in session setup", "Fixed it · 212 tests pass"],
    done: "Pull request #418 opened",
  },
];

const STEPS = [
  { n: "01", title: "Hand it off", text: "Describe the outcome in plain words, or point Saker at a GitHub repo. Add files, links or a deadline if you like." },
  { n: "02", title: "Saker does the work", text: "It plans, then works on its own cloud computer, with a browser, a terminal and your connected apps, while you do something else." },
  { n: "03", title: "Get it back finished", text: "A report, a sent email, a pull request. Every step comes with evidence, and anything that acts for you waits for your OK." },
];

const CONTROL = [
  { icon: Hand, title: "Nothing goes out without you", text: "Publishing, posting, sending, paying and deleting wait for you to approve exactly what will happen." },
  { icon: Eye, title: "Watch every step", text: "Saker's browser, terminal and files sit beside the chat, live, and every step's evidence is kept." },
  { icon: KeyRound, title: "Passwords stay yours", text: "When a site needs a password or a code, you type it into a secure box. It goes straight to the site; Saker never sees or keeps it." },
  { icon: Lock, title: "Your work stays yours", text: "Saker never trains models on your tasks, files or code. Connected accounts use the narrowest permissions." },
  { icon: ShieldCheck, title: "Hard limits on every task", text: "Each task has a cap on time, model calls and cost, so nothing runs away overnight." },
  { icon: Receipt, title: "Receipts you can share", text: "Send a link that shows what was checked, never your files. Turn it off and every copy stops working." },
];

const ROLES = [
  { icon: Briefcase, role: "Founders and operators", tasks: ["Compare vendors and recommend one", "Turn meeting notes into a project brief", "Draft the weekly investor update"] },
  { icon: LineChart, role: "Sales and marketing", tasks: ["Research 20 target accounts, with sources", "Write follow-ups and book the next call", "Summarize what customers asked for"] },
  { icon: CalendarClock, role: "Assistants and teams", tasks: ["Shortlist three hotels near the venue", "Schedule a meeting across three calendars", "Run the Monday status report"] },
  { icon: Wrench, role: "Engineers", tasks: ["Fix a bug and open a pull request", "Refactor a module, keep tests green", "Review a pull request against your rules"] },
];

const FAQ: [string, string][] = [
  ["What can I hand to Saker?", "Anything you'd give a capable assistant or engineer with a computer: research and reports, updates to your website or store, email and calendar work, photo and video editing, and code changes in your repos. Saker works on its own computer with a real browser and a terminal, so it actually does the steps, not just describes them."],
  ["Can Saker use websites for me?", "Yes. It opens sites, clicks, types and uploads in its own browser, and you can watch every step beside the chat. When a site needs a password or a sign-in code, you type it into a secure box that goes straight to the site. Anything that publishes, sends, pays or deletes waits for your OK."],
  ["What is Saker Care?", "Turn it on for a project, such as a website, a shop, a social page or a business, and Saker keeps checking what's working for others like you. It brings back a few ideas with sources and an example. Approve one and Saker does it. Safe, reversible fixes can run on their own if you allow it."],
  ["What does “with proof” mean?", "Every step keeps its evidence, such as sources, files or sent-email IDs, and an independent check confirms the result matches what you asked. If something's missing, Saker fixes it first. If a task can't be proven, it isn't charged."],
  ["How does Saker Code work with GitHub?", "Pick a repo from the message bar, or paste any public repo link. Saker clones it, makes the change, runs your tests, and opens a pull request for you to review. Connect GitHub once to use private repos."],
  ["Does Saker ask before it acts?", "In Auto, Saker works on its own and asks before anything that publishes, sends, pays or changes your accounts. In Ask first, it checks with you before every change. Switch from the message bar at any time."],
  ["Which AI models does Saker use?", "Leading models from Anthropic, OpenAI, Google and xAI. In Saker Code you choose the model, or add your own API key so those requests use no credits."],
  ["Do you train on my data?", "No. Your tasks, files and code are never used to train models, by us or by our model providers."],
  ["How does pricing work?", "Start free, no card needed. Paid plans start at $20 a month. Like Claude and ChatGPT, usage resets every 5 hours with a weekly limit, and one plan covers both Saker Work and Saker Code."],
];

export default function Landing() {
  const theme = useThemeOptional();
  return (
    <div className="mk-page lp">
      {/* Hero */}
      <section className="lp-hero">
        <Link to="/work" className="lp-eyebrow"><span className="lp-eyebrow-new">New</span> Saker Care keeps looking after your projects <ArrowRight size={14} /></Link>
        <h1 className="lp-display">AI that gets it <em>done</em>.</h1>
        <p className="lp-lead">
          Hand Saker the task: research, a website to update, your inbox, a video to edit, a code change. It works on its
          own computer, where you can watch it, checks its work and hands it back finished.
        </p>
        <div className="lp-cta">
          <Link to="/signup" className="mk-btn mk-btn-primary mk-btn-lg">Start free</Link>
          <a href="#how" className="mk-btn mk-btn-secondary mk-btn-lg">See how it works</a>
        </div>
        <p className="lp-fine">Free to start, no card needed. One plan for {BRAND.workName} and {BRAND.name}.</p>
        <TaskDemo />
        <p className="lp-models">Runs on leading models from <strong>Anthropic</strong>, <strong>OpenAI</strong>, <strong>Google</strong> and <strong>xAI</strong></p>
      </section>

      {/* How it works */}
      <section className="lp-section" id="how">
        <header className="lp-head">
          <span className="lp-kicker">How it works</span>
          <h2 className="lp-h2">You decide what. Saker handles how.</h2>
        </header>
        <ol className="lp-steps">
          {STEPS.map((s) => (
            <li key={s.n}>
              <span className="lp-step-n">{s.n}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </li>
          ))}
        </ol>
        <div className="lp-shot">
          <Frame src={theme === "dark" ? "/screens/work-home-dark.webp" : "/screens/work-home.webp"} alt="Saker home, ready for a task" url="saker.llc" />
        </div>
      </section>

      {/* Work */}
      <section className="lp-section lp-feature">
        <div className="lp-feature-copy">
          <span className="lp-kicker"><Workflow size={14} /> {BRAND.workName}</span>
          <h2 className="lp-h2">Watch it work, on its own computer.</h2>
          <p>Saker opens websites, signs in with you, fills in forms and edits your pages in a real browser. Its browser, terminal and files sit beside the chat, live, so you see every step it takes.</p>
          <ul className="lp-checks">
            <li><MousePointerClick size={16} />Works on any website, and asks before it publishes, sends or pays</li>
            <li><KeyRound size={16} />You type passwords into a secure box. Saker never sees them</li>
            <li><Film size={16} />Photos and video edited like a pro, from cuts to captions</li>
          </ul>
          <Link to="/work" className="lp-more">Explore {BRAND.workName} <ArrowRight size={15} /></Link>
        </div>
        <Frame src="/screens/work-computer.webp" alt="A Saker task with its browser open beside the chat" url="work.saker.llc" />
      </section>

      {/* Care */}
      <section className="lp-section lp-feature lp-feature-flip">
        <div className="lp-feature-copy">
          <span className="lp-kicker"><HeartHandshake size={14} /> Saker Care</span>
          <h2 className="lp-h2">The work doesn't stop when the task does.</h2>
          <p>Turn on Saker Care for a website, a shop, a social page or a business. Saker keeps researching what's working for others like you, and brings back ideas with the evidence and an example. Say yes, change it, or pass.</p>
          <ul className="lp-checks">
            <li><Check size={16} />Daily, weekly or monthly check-ups</li>
            <li><Check size={16} />Every idea comes with sources and a ready example</li>
            <li><Check size={16} />Nothing changes without your OK, unless you allow safe fixes</li>
          </ul>
          <Link to="/work#care" className="lp-more">How Saker Care works <ArrowRight size={15} /></Link>
        </div>
        <Frame src="/screens/work-care.webp" alt="Saker Care ideas for a bakery, waiting for approval" url="work.saker.llc" width={1440} height={1000} />
      </section>

      {/* Code */}
      <section className="lp-section lp-feature lp-feature-flip">
        <div className="lp-feature-copy">
          <span className="lp-kicker"><Code2 size={14} /> {BRAND.name}</span>
          <h2 className="lp-h2">From issue to pull request, without babysitting.</h2>
          <p>Pick a repo or a folder on your computer, describe the change, close the tab. Saker writes the code, runs your tests, looks at the app on a phone and a laptop, and opens a pull request you can review from anywhere.</p>
          <ul className="lp-checks">
            <li><Github size={16} />Any GitHub repo, or a folder on your own computer</li>
            <li><MonitorSmartphone size={16} />Sees the app it builds, and fixes what looks wrong</li>
            <li><GitPullRequest size={16} />Every change lands as a reviewable pull request</li>
          </ul>
          <Link to="/code" className="lp-more">Explore {BRAND.name} <ArrowRight size={15} /></Link>
        </div>
        <Frame src="/screens/code-computer.webp" alt="Saker Code fixing a checkout page and checking it on a phone" url="code.saker.llc" />
      </section>

      {/* Pricing promise */}
      <section className="lp-band">
        <div className="lp-band-inner">
          <h2 className="lp-display lp-display-sm">Pay for work that's done.<br />Not for attempts.</h2>
          <div className="lp-band-grid">
            <div><strong>$0</strong><span>for tasks that can't be proven</span></div>
            <div><strong>1 price</strong><span>everywhere in the world</span></div>
            <div><strong>0 credits</strong><span>when you bring your own model key</span></div>
          </div>
          <Link to="/pricing" className="mk-btn mk-btn-gold mk-btn-lg">See plans</Link>
        </div>
      </section>

      {/* Control */}
      <section className="lp-section">
        <header className="lp-head">
          <span className="lp-kicker">Trust</span>
          <h2 className="lp-h2">Autonomous, never out of your hands.</h2>
        </header>
        <div className="lp-grid">
          {CONTROL.map(({ icon: Icon, title, text }) => (
            <div key={title} className="lp-card">
              <Icon size={18} />
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Proof */}
      <section className="lp-section lp-feature">
        <div className="lp-feature-copy">
          <span className="lp-kicker"><BadgeCheck size={14} /> Proof</span>
          <h2 className="lp-h2">Proof you can forward.</h2>
          <p>Every finished task comes with a receipt: the steps, the evidence behind each one, and the independent check. Share it as a link anyone can open.</p>
          <ul className="lp-checks">
            <li><FileCheck2 size={16} />Shows what was checked, never your files</li>
            <li><Globe size={16} />Opens without an account</li>
            <li><Lock size={16} />Turn a link off and every copy stops working</li>
          </ul>
        </div>
        <Frame src={`/screens/work-receipt-${theme}.webp`} alt="A shared Saker proof receipt" url="saker.llc/receipt" width={1220} height={1210} />
      </section>

      {/* Use cases */}
      <section className="lp-section">
        <header className="lp-head">
          <span className="lp-kicker">Use cases</span>
          <h2 className="lp-h2">What people hand to Saker.</h2>
        </header>
        <div className="lp-roles">
          {ROLES.map(({ icon: Icon, role, tasks }) => (
            <div key={role} className="lp-role">
              <h3><Icon size={16} />{role}</h3>
              <ul>{tasks.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
          ))}
        </div>
      </section>

      <section className="lp-section lp-narrow">
        <header className="lp-head"><h2 className="lp-h2">Questions</h2></header>
        <Faq items={FAQ} />
      </section>

      <FinalCta />
    </div>
  );
}

/** The hero: a message bar that types real tasks and shows them getting done. */
function TaskDemo() {
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [i, setI] = useState(0);
  const [typed, setTyped] = useState(reduce ? DEMOS[0].prompt.length : 0);
  const [step, setStep] = useState(reduce ? DEMOS[0].steps.length + 1 : 0);
  const [paused, setPaused] = useState(false);
  const demo = DEMOS[i];

  useEffect(() => {
    if (reduce || paused) return;
    let t: number;
    if (typed < demo.prompt.length) t = window.setTimeout(() => setTyped((n) => Math.min(demo.prompt.length, n + 2)), 22);
    else if (step <= demo.steps.length) t = window.setTimeout(() => setStep((s) => s + 1), step === 0 ? 500 : 750);
    else t = window.setTimeout(() => { setI((n) => (n + 1) % DEMOS.length); setTyped(0); setStep(0); }, 2600);
    return () => window.clearTimeout(t);
  }, [typed, step, demo, reduce, paused]);

  function pick(n: number) {
    setI(n);
    setTyped(reduce ? DEMOS[n].prompt.length : 0);
    setStep(reduce ? DEMOS[n].steps.length + 1 : 0);
  }

  const finished = step > demo.steps.length;
  return (
    <div className="lp-demo" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
      <div className="lp-demo-tabs" role="tablist" aria-label="Ways to work">
        {DEMOS.map((d, n) => (
          <button key={d.mode} type="button" role="tab" aria-selected={n === i} onClick={() => pick(n)}>
            <d.icon size={14} />{d.mode}
          </button>
        ))}
      </div>
      <div className="lp-demo-box">
        <p className="lp-demo-prompt" aria-live="polite">
          {demo.prompt.slice(0, typed)}<span className="lp-caret" data-on={typed < demo.prompt.length || undefined} aria-hidden />
        </p>
        <div className="lp-demo-bar">
          <span className="lp-demo-chip">{demo.mode === "Code" ? <><Github size={13} /> acme/shop</> : <><demo.icon size={13} /> {demo.mode}</>}</span>
          <span className="lp-demo-send" data-on={typed >= demo.prompt.length || undefined}><ArrowUp size={16} /></span>
        </div>
      </div>
      <div className="lp-demo-run" data-show={typed >= demo.prompt.length || undefined}>
        {demo.steps.map((s, n) => (
          <div key={s} className="lp-demo-step" data-state={n < step ? "done" : n === step ? "active" : "todo"}>
            <span className="lp-demo-dot">{n < step && <Check size={11} strokeWidth={3} />}</span>{s}
          </div>
        ))}
        <div className="lp-demo-done" data-on={finished || undefined}>
          {demo.mode === "Code" ? <GitPullRequest size={15} /> : <BadgeCheck size={15} />}{demo.done}
        </div>
      </div>
    </div>
  );
}

/** A Saker Code run, drawn in the page: clone, change, tests, pull request. */
export function AgentRun() {
  return (
    <div className="mk-agent" aria-label="Example Saker Code agent run">
      <div className="mk-agent-head"><span>fix: session expires too early</span><span className="mk-agent-branch">saker/fix-session-ttl</span></div>
      <pre className="mk-agent-diff">
        <span className="mk-del">-SESSION_TTL = timedelta(hours=8)</span>
        <span className="mk-add">+SESSION_TTL = timedelta(hours=24)</span>
        <span className="mk-add">+start = start.astimezone(timezone.utc)</span>
      </pre>
      <ol className="mk-agent-log">
        <li><span>Clone</span><code>acme/shop · main</code><em /></li>
        <li><span>Edit</span><code>auth/session.py</code><em className="mk-pass">2 lines</em></li>
        <li><span>Test</span><code>pytest · 212 passed</code><em className="mk-pass">pass</em></li>
      </ol>
      <div className="mk-agent-proof"><GitPullRequest size={16} /><span><strong>Pull request #418 opened.</strong> The change, the test run and why it was made — ready for your review.</span></div>
    </div>
  );
}
