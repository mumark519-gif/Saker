import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, ArrowUp, Check, Code2, Github, HeartHandshake, Mail, Monitor, Chrome, Smartphone, MousePointerClick, Search } from "lucide-react";
import { BRAND } from "../brand";
import { api } from "../lib/api";
import { useOptionalUser } from "../lib/auth";
import { displayName } from "../lib/greeting";
import { ModelLineup } from "./marketing/ModelLineup";
import { Faq } from "./marketing/parts";

/* ------------------------------------------------------------------ */
/* Saker home. Calm, like claude.com: one promise, a way in, the plans. */
/* ------------------------------------------------------------------ */

const WORK = BRAND.workUrl.replace(/\/$/, "");
/** A link into Saker Work that signs you in (Google, or an email) and/or puts a task in the message box. */
export function workLink(params: Record<string, string>) {
  return `${WORK}/#/?${new URLSearchParams(params).toString()}`;
}

type Demo = { mode: string; icon: typeof Search; prompt: string; steps: string[]; done: string };
const DEMOS: Demo[] = [
  { mode: "Research", icon: Search, prompt: "Compare the five best CRMs for a 10-person sales team and write a one-page recommendation.",
    steps: ["Read the pricing pages of 5 tools", "Checked every claim against its source", "Wrote the recommendation"], done: "Recommendation ready, with sources" },
  { mode: "On the web", icon: MousePointerClick, prompt: "Update the prices on our store and draft the new menu post. Ask me before anything goes live.",
    steps: ["Opened your store (you typed the password)", "Updated 12 prices", "Drafted the post"], done: "Ready to publish when you say" },
  { mode: "Care", icon: HeartHandshake, prompt: "Look after our bakery's website and bring me ideas every week.",
    steps: ["Checked the site on a phone", "Looked at 5 bakeries nearby", "Found 3 ideas, each with an example"], done: "3 ideas waiting for your OK" },
  { mode: "Code", icon: Code2, prompt: "Fix the flaky login test in acme/shop and open a pull request.",
    steps: ["Cloned acme/shop", "Found a race in session setup", "Fixed it, all 212 tests pass"], done: "Pull request #418 opened" },
];

const POINTS = [
  { n: "01", title: "Take tasks off your plate", text: "Ask for the result, not the steps. Saker researches, writes, builds files and websites, and fills in forms on the web." },
  { n: "02", title: "Watch it work, take over any time", text: "Saker has its own computer and browser, live beside the chat. Anything that sends, posts, pays or deletes waits for your OK." },
  { n: "03", title: "Many things at once, and it keeps going", text: "Run several tasks side by side. Scheduled tasks and Saker Care keep working after you close the tab." },
];

type Role = { role: string; tasks: { prompt: string; steps: string[] }[] };
const ROLES: Role[] = [
  { role: "Everyone", tasks: [
    { prompt: "Plan a 3-day trip to Istanbul for two in March, under $1,500, with a day-by-day itinerary.", steps: ["Compares flights and hotels", "Builds the itinerary", "Saves it as a document"] },
    { prompt: "Find the best phone under $500 for photos and battery life, and explain the trade-offs.", steps: ["Reads reviews and specs", "Builds a comparison table", "Recommends one"] },
    { prompt: "Every morning at 8, send me the top 10 news stories with a one-line summary each.", steps: ["Sets up a daily schedule", "Reads the news each morning", "Sends you the digest"] },
  ] },
  { role: "Business", tasks: [
    { prompt: "Build a one-page website for my bakery with our menu, opening hours and a contact form.", steps: ["Designs and writes the page", "Checks it on a phone", "Hands you a page you can open"] },
    { prompt: "Research 20 cafés in Lahore that could stock our cakes, with contacts and why each fits.", steps: ["Searches and reads each café", "Collects contacts", "Builds a spreadsheet"] },
    { prompt: "Turn this month's sales file into a summary with charts I can send to my partner.", steps: ["Reads your file", "Makes the charts", "Writes the summary"] },
  ] },
  { role: "Marketing", tasks: [
    { prompt: "Look at our top 3 competitors' Instagram and suggest 10 post ideas for next month.", steps: ["Reviews their recent posts", "Finds what worked", "Drafts 10 ideas with captions"] },
    { prompt: "Write a launch email for our new product and three subject lines to test.", steps: ["Reads your product page", "Drafts the email", "Suggests subject lines"] },
    { prompt: "Check our website for slow pages and broken links, and fix what you can.", steps: ["Tests every page", "Lists what's wrong", "Fixes it, with your OK"] },
  ] },
  { role: "Engineering", tasks: [
    { prompt: "Fix the failing tests in my repo and open a pull request.", steps: ["Clones the repo", "Finds and fixes the cause", "Opens a pull request"] },
    { prompt: "Add dark mode to my React app and check it on a phone and a laptop.", steps: ["Makes the change", "Looks at both screens", "Opens a pull request"] },
    { prompt: "Review this pull request for bugs and security problems.", steps: ["Reads the change", "Runs the tests", "Leaves clear comments"] },
  ] },
];

const FAQ: [string, string][] = [
  ["What is Saker?", "Saker is an AI that does the work for you. Ask it for a result (a report, a website, an updated store, a fixed bug) and it plans the steps, uses its own computer and browser, checks its work and hands it back. Saker Code is the same Saker for software."],
  ["What can I use Saker for?", "Research and reports, documents, spreadsheets and decks, websites, work on any website (with your OK before anything goes live), email and calendar, photo and video edits, and code changes in your repos. You can run several tasks at once."],
  ["Is it safe to let Saker use websites for me?", "Yes. You see its browser live and can take over any time. Passwords go into a secure box straight to the site; Saker never sees them. Anything that sends, posts, pays or deletes waits for your OK. Your work is never used to train models."],
  ["Which AI models does Saker use?", "The best from Anthropic, OpenAI and Google: Claude Fable, Opus, Sonnet and Haiku, GPT-6.3 Astra and GPT-6.2 Sol, and Gemini 4. Leave it on Auto and Saker picks the most efficient model for each task, or choose one yourself. Claude Fable 5.2 and GPT-6.3 Astra are on Max and above."],
  ["How much does it cost?", "Chatting with Saker is free. Pro is $20 a month and lets Saker do the work for you; Max ($100) and Ultra ($200) add much more usage and the most capable models. One plan covers Saker and Saker Code."],
];

export default function Landing() {
  return (
    <div className="mk-page lp hx">
      <Hero />

      <section className="hx-section">
        <ol className="hx-points">
          {POINTS.map((p) => (
            <li key={p.n}><span className="hx-n">{p.n}</span><h2>{p.title}</h2><p>{p.text}</p></li>
          ))}
        </ol>
      </section>

      <PutToWork />

      <section className="hx-section hx-products">
        <header className="hx-head"><h2 className="lp-h2">One Saker, for every kind of work</h2></header>
        <div className="hx-product-grid">
          <Link to="/work" className="hx-product">
            <span className="hx-product-kicker"><HeartHandshake size={15} /> {BRAND.ai}</span>
            <h3>Hand off a task. Get it back done.</h3>
            <p>Research, documents, websites, the web, email and calendar, with Saker Care looking after your projects.</p>
            <img src="/screens/work-computer.webp" alt="A Saker task with its browser open beside the chat" loading="lazy" width={1440} height={900} />
            <span className="hx-more">Explore {BRAND.ai} <ArrowRight size={15} /></span>
          </Link>
          <Link to="/code" className="hx-product">
            <span className="hx-product-kicker"><Code2 size={15} /> {BRAND.name}</span>
            <h3>From issue to pull request.</h3>
            <p>Agents that write the code, run your tests, look at the app and open a pull request, from GitHub or your own computer.</p>
            <img src="/screens/code-computer.webp" alt="Saker Code fixing a page and checking it on a phone" loading="lazy" width={1440} height={900} />
            <span className="hx-more">Explore {BRAND.name} <ArrowRight size={15} /></span>
          </Link>
        </div>
      </section>

      <Everywhere />

      <ModelLineup />

      <Plans />

      <section className="hx-section hx-narrow">
        <header className="hx-head"><h2 className="lp-h2">Questions</h2></header>
        <Faq items={FAQ} />
      </section>

      <section className="hx-final">
        <h2 className="lp-h2">Don't know where to start? Ask Saker.</h2>
        <a className="mk-btn mk-btn-primary mk-btn-lg" href={WORK}>Ask Saker</a>
      </section>
    </div>
  );
}

/* ---------- Saker wherever you work, like Claude's apps section ---------- */
const CHROME_STORE = "https://chromewebstore.google.com/detail/saker-for-chrome/gfdbjblacfkgmodfknkgecoldkeepibl";
function Everywhere() {
  return (
    <section className="hx-section">
      <header className="hx-head"><h2 className="lp-h2">Saker, wherever you work</h2></header>
      <div className="hx-apps">
        {BRAND.desktopApp && (
          <Link to="/download" className="hx-app">
            <span className="hx-app-ico" aria-hidden><Monitor size={22} /></span>
            <h3>Saker for desktop</h3>
            <p>Saker and Saker Code in one app, with the editor, your folders, a real terminal and Quick Entry from any app.</p>
            <span className="hx-more">Download for Windows, macOS or Linux <ArrowRight size={15} /></span>
          </Link>
        )}
        <a href={CHROME_STORE} className="hx-app" target="_blank" rel="noreferrer">
          <span className="hx-app-ico" aria-hidden><Chrome size={22} /></span>
          <h3>Saker for Chrome</h3>
          <p>Saker in a side panel: it works on the page you're on, in your own Chrome, and asks before each new site.</p>
          <span className="hx-more">Add to Chrome <ArrowRight size={15} /></span>
        </a>
        <a href={BRAND.workUrl} className="hx-app">
          <span className="hx-app-ico" aria-hidden><Smartphone size={22} /></span>
          <h3>On the web and your phone</h3>
          <p>Start a task on your computer and check on it from your phone. Your chats and tasks follow you.</p>
          <span className="hx-more">Open Saker <ArrowRight size={15} /></span>
        </a>
      </div>
    </section>
  );
}

/* ---------- Hero: the promise on the left, a way in, Saker working on the right ---------- */
function Hero() {
  const user = useOptionalUser();
  const [email, setEmail] = useState("");
  const emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());
  return (
    <section className="hx-hero">
      <div className="hx-hero-copy">
        <h1 className="lp-display hx-title">Hand it off.<br /><em>Get it done.</em></h1>
        <p className="hx-lead">Saker is the AI that does the work for you, on its own computer you can watch.</p>
        {user ? (
          // Signed in already: no sign-up form, just the way back in (like claude.com).
          <div className="hx-join hx-join-back">
            <p className="hx-welcome">Welcome back, {displayName(user.name || user.email)}.</p>
            <a className="mk-btn mk-btn-primary" href={BRAND.workUrl}>Open {BRAND.ai} <ArrowRight size={16} aria-hidden /></a>
            <Link className="mk-btn" to="/app/chat"><Code2 size={16} aria-hidden /> Open {BRAND.name}</Link>
          </div>
        ) : (
        <div className="hx-join">
          <a className="hx-google" href={workLink({ start: "google", signup: "1" })}>
            <GoogleLogo /> Continue with Google
          </a>
          <div className="hx-or" aria-hidden><span>or</span></div>
          <form className="hx-email" onSubmit={(e) => { e.preventDefault(); if (emailOk) window.location.assign(workLink({ email: email.trim(), signup: "1" })); }}>
            <label className="mk-sr" htmlFor="hx-email">Your email</label>
            <input id="hx-email" type="email" inputMode="email" autoComplete="email" placeholder="Enter your email"
                   value={email} onChange={(e) => setEmail(e.target.value)} />
            <button type="submit" className="mk-btn mk-btn-primary" disabled={!emailOk}><Mail size={16} aria-hidden /> Continue with email</button>
          </form>
          <p className="hx-fine">Free to start. By continuing, you agree to the <Link to="/terms">Terms</Link> and <Link to="/privacy">Privacy Policy</Link>.</p>
        </div>
        )}
      </div>
      <div className="hx-hero-art"><TaskDemo /></div>
    </section>
  );
}

function GoogleLogo() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}

/* ---------- Put Saker to work: real tasks by role, each one a click away ---------- */
function PutToWork() {
  const [role, setRole] = useState(0);
  return (
    <section className="hx-section">
      <header className="hx-head">
        <h2 className="lp-h2">Put Saker to work</h2>
        <div className="hx-tabs" role="tablist" aria-label="Examples by role">
          {ROLES.map((r, i) => (
            <button key={r.role} type="button" role="tab" aria-selected={i === role} onClick={() => setRole(i)}>{r.role}</button>
          ))}
        </div>
      </header>
      <div className="hx-tasks" role="tabpanel">
        {ROLES[role].tasks.map((t) => (
          <article key={t.prompt} className="hx-task">
            <p className="hx-task-prompt">{t.prompt}</p>
            <ol>{t.steps.map((s) => <li key={s}><Check size={13} aria-hidden />{s}</li>)}</ol>
            <a className="hx-more" href={workLink({ q: t.prompt })}>Try it in Saker <ArrowRight size={15} /></a>
          </article>
        ))}
      </div>
    </section>
  );
}

/* ---------- Plans, like claude.com: Individual or Team & Enterprise ---------- */
type Plan = { code: string; name: string; tagline: string; highlights: string[]; price_month_cents: number | null; price_year_cents: number | null;
  audience: string; recommended?: boolean; contact_sales?: boolean; per_seat?: boolean };

function Plans() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [team, setTeam] = useState(false);
  useEffect(() => { void api.plans().then((r) => setPlans((r.plans || []) as unknown as Plan[])).catch(() => undefined); }, []);
  const shown = useMemo(() => plans.filter((p) => (team ? p.audience === "business" : p.audience === "individual")), [plans, team]);
  if (!plans.length) return null;
  return (
    <section className="hx-section" id="plans">
      <header className="hx-head">
        <h2 className="lp-h2">Explore plans</h2>
        <div className="hx-tabs" role="tablist" aria-label="Plan type">
          <button type="button" role="tab" aria-selected={!team} onClick={() => setTeam(false)}>Individual</button>
          <button type="button" role="tab" aria-selected={team} onClick={() => setTeam(true)}>Team &amp; Enterprise</button>
        </div>
      </header>
      <div className={`hx-plans hx-plans-${shown.length}`}>
        {shown.map((p) => {
          const cents = p.price_month_cents;
          const price = p.contact_sales ? "Custom" : cents ? `$${Math.round(cents / 100)}` : "$0";
          const href = p.code === "free" ? WORK : workLink({ buy: p.code === "team" ? "business" : p.code });
          return (
            <article key={p.code} className={`hx-plan ${p.recommended ? "is-featured" : ""}`}>
              <h3>{p.name}</h3>
              <p className="hx-plan-line">{p.tagline}</p>
              <p className="hx-plan-price">{price}{cents ? <span>{p.per_seat ? " / seat" : ""} / month</span> : null}</p>
              {p.contact_sales
                ? <Link className="mk-btn mk-btn-secondary" to="/contact">Contact sales</Link>
                : <a className={`mk-btn ${p.recommended ? "mk-btn-primary" : "mk-btn-secondary"}`}
                     href={p.code === "free" ? href : href.replace("#/?", "#/plan?")}>{p.code === "free" ? "Try Saker" : `Get ${p.name}`}</a>}
              <ul>{p.highlights.slice(0, 5).map((h) => <li key={h}><Check size={14} aria-hidden />{h}</li>)}</ul>
            </article>
          );
        })}
      </div>
      <p className="hx-plans-foot">Prices exclude tax. <Link to="/pricing">Compare all plans</Link></p>
    </section>
  );
}

/** The hero art: a message bar that types real tasks and shows them getting done. */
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
    <div className="lp-demo hx-demo" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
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
        <div className="lp-demo-done" data-on={finished || undefined}><Check size={15} />{demo.done}</div>
      </div>
    </div>
  );
}

export { AgentRun } from "./marketing/AgentRun";
