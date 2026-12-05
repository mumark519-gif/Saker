import { Link } from "react-router-dom";
import {
  BadgeCheck, Briefcase, CalendarClock, Check, Code2, Eye, FileCheck2, Hand, KeyRound, LineChart, Lock, Minus, Receipt, ShieldCheck,
  Users, Workflow, Wrench,
} from "lucide-react";
import { BRAND } from "../brand";
import { useThemeOptional } from "../lib/theme";
import { Faq, FinalCta, Frame, LiveReceipt } from "./marketing/parts";

const MODES = [
  { name: "Work", icon: Workflow, text: "Describe the outcome. Saker plans it, does it, and only stops for decisions that need you." },
  { name: "Cowork", icon: Hand, text: "See each step before it runs. Approve it, steer it, or take over, even halfway through." },
  { name: "Code", icon: Code2, text: "Background agents in the browser and a full IDE in the desktop app. Changes count as done only when your tests prove them." },
];

const CONTROL = [
  { icon: Hand, title: "Nothing sends without you", text: "Emails, calendar invites and anything that acts on your accounts wait for you to approve the exact content." },
  { icon: Eye, title: "See every step", text: "The plan, the evidence behind each step and the final check are on the page, not hidden in a log." },
  { icon: Lock, title: "Your data stays yours", text: "Saker never trains models on your work. Connected accounts use the narrowest Google permissions." },
  { icon: ShieldCheck, title: "Hard limits on every task", text: "Each task has a cap on time, model calls and cost, so nothing runs away overnight." },
  { icon: KeyRound, title: "Secure sign-in", text: "Two-step verification, session control, and encrypted tokens and keys that never reach the browser." },
  { icon: Receipt, title: "Receipts you can share", text: "Send anyone a link that shows what was checked, never your files or results. Turn it off any time." },
];

const COMPARE: [string, boolean | string, boolean | string][] = [
  ["Marks a task done only after an independent check", true, false],
  ["Shareable proof receipt for every finished task", true, false],
  ["Tasks that fail verification don't count against your plan", true, false],
  ["Switch between hands-off and step-by-step mid-task", true, "Rarely"],
  ["Approval before sending email or creating events", true, "Varies"],
  ["Checks the result against what you asked and fixes gaps first", true, false],
  ["Reject a result that isn't what you asked, and don't pay for it", true, false],
  ["Coding agents can't delete or skip tests to pass", true, false],
  ["Use your own model API key for coding", true, "Some"],
];

const ROLES = [
  { icon: Briefcase, role: "Founders and operators", tasks: ["Compare vendors and recommend one", "Turn meeting notes into a project brief", "Draft and send the weekly investor update"] },
  { icon: LineChart, role: "Sales and marketing", tasks: ["Research 20 target accounts with sources", "Write follow-ups and book the next call", "Summarize what customers asked for this week"] },
  { icon: CalendarClock, role: "Assistants and teams", tasks: ["Find hotels and shortlist three", "Schedule a meeting across three calendars", "Run the Monday status report every week"] },
  { icon: Wrench, role: "Engineers", tasks: ["Fix a failing test and prove it passes", "Refactor a module with the suite green", "Review a pull request against your rules"] },
];

const FAQ: [string, string][] = [
  ["What does “proven” mean?", "Every step has evidence, such as sources, files, sent-email IDs or test results, and an independent check confirms it. Then a separate reviewer compares the result with what you asked. If something's missing, Saker fixes it before handing the work back. You still have the last word: accept the result, or mark it as not what you asked and it isn't charged."],
  ["What happens when a task can't be proven?", "Saker tells you plainly that it's done but not proven, shows which check failed, and doesn't count the task against your monthly allowance."],
  ["Can Saker use Notion, Linear or Jira?", "Yes. Connect them once in Saker Code under Skills and tools, using each service's sign-in. Both products can then use them: name the tool in your task. Anything that changes something waits for you to approve the exact call."],
  ["Is the IDE in the browser?", "No. The Saker Code IDE is a desktop app for Windows, macOS and Linux, because it needs your local folders, a real terminal and Git. Chat, background agents, projects and Saker Work all run in the browser."],
  ["What's the difference between Work and Cowork?", "In Work, Saker plans and finishes on its own and only stops for decisions. In Cowork, you see each step before it runs and can approve, steer or take over. You can switch at any point in a task."],
  ["Can Saker send email or create events for me?", "Yes, once you connect Google. Saker drafts the exact email or event and waits for you to approve it before anything is sent."],
  ["Which AI models does Saker use?", "Saker routes each step to leading models from Anthropic, OpenAI, Google and xAI. In Saker Code you can pick the model, or add your own API key so those requests don't use credits."],
  ["Do you train on my data?", "No. Your tasks, files and code are never used to train models, by us or by our model providers."],
  ["Is there a team plan?", "Yes. Team gives your team one shared workspace with admin controls and an audit log. Enterprise adds custom limits and a security review."],
];

export default function Landing() {
  const theme = useThemeOptional();
  return (
    <div className="mk-page">
      <section className="mk-hero">
        <div className="mk-hero-copy">
          <h1>Hand it to Saker.<br />Get it back done, with proof.</h1>
          <p className="mk-lead">
            Saker does real tasks and real code changes, then checks its own work before it tells you it's finished.
            You only pay for work that passes.
          </p>
          <div className="mk-cta-row">
            <Link to="/signup" className="mk-btn mk-btn-primary mk-btn-lg">Sign up free</Link>
            <a href="#how" className="mk-btn mk-btn-secondary mk-btn-lg">See how it works</a>
          </div>
          <p className="mk-hero-note">Works with Gmail, Google Calendar, Google Drive and GitHub, plus Notion, Linear, Jira and more through tool servers.</p>
        </div>
        <div className="mk-hero-visual"><LiveReceipt /></div>
      </section>

      <section className="mk-showcase" aria-label="Saker Work">
        <Frame src={theme === "dark" ? "/screens/work-home-dark.webp" : "/screens/work-home.webp"} alt="Saker Work home, with the Work and Cowork switch and recent proven tasks" url="work.saker.llc" />
      </section>

      <section className="mk-section" id="how">
        <div className="mk-section-head">
          <h2>One AI, three ways to work.</h2>
          <p>Let Saker run on its own, work through it step by step together, or hand it your code. Switch whenever you like.</p>
        </div>
        <div className="mk-modes">
          {MODES.map(({ name, icon: Icon, text }) => (
            <div key={name} className="mk-mode">
              <span className="mk-icon-tile"><Icon size={20} /></span>
              <strong>{name}</strong>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mk-section mk-products">
        <article className="mk-product-card">
          <div className="mk-product-copy">
            <span className="mk-product-tag"><Workflow size={15} /> For everyday work</span>
            <h2>{BRAND.workName}</h2>
            <p>Research, reports, documents, email and calendar work. Saker plans it, does it, and hands it back with a receipt.</p>
            <ul className="mk-checks">
              <li><Check size={16} />Work and Cowork, switchable mid-task</li>
              <li><Check size={16} />An independent review checks the result matches your request, and Saker fixes gaps first</li>
              <li><Check size={16} />Approve every email and event before it goes</li>
              <li><Check size={16} />Routines that run on a schedule, with proof each time</li>
            </ul>
            <div className="mk-cta-row">
              <a href={BRAND.workUrl} className="mk-btn mk-btn-primary">Open {BRAND.workName}</a>
              <Link to="/work" className="mk-btn mk-btn-text">Learn more</Link>
            </div>
          </div>
          <Frame src="/screens/work-proven.webp" alt="A finished Saker Work task with every step checked and its proof receipt" />
        </article>

        <article className="mk-product-card mk-product-card-code">
          <div className="mk-product-copy">
            <span className="mk-product-tag"><Code2 size={15} /> For software</span>
            <h2>{BRAND.name}</h2>
            <p>Chat and background agents in the browser, and the full IDE in the desktop app. Every agent change runs your tests in an isolated sandbox before it reaches you.</p>
            <ul className="mk-checks">
              <li><Check size={16} />Agents that keep working after you close the tab</li>
              <li><Check size={16} />Failing tests get repaired, never deleted or skipped</li>
              <li><Check size={16} />New code needs a new test before it counts as proven</li>
              <li><Check size={16} />Models from Anthropic, OpenAI, Google and xAI, or your own key</li>
            </ul>
            <div className="mk-cta-row">
              <Link to="/signup" className="mk-btn mk-btn-primary">Start coding</Link>
              <Link to="/code" className="mk-btn mk-btn-text">Learn more</Link>
            </div>
          </div>
          <AgentRun />
        </article>
      </section>

      <section className="mk-band">
        <div className="mk-band-inner">
          <div className="mk-band-copy">
            <h2>Only pay for verified work.</h2>
            <p>
              Your plan counts only tasks that finished with proof and do what you asked. If a task can't be verified, or you mark it as not what you asked, it's free.
              Credits match what models really cost, and your own API key uses none.
            </p>
            <Link to="/pricing" className="mk-btn mk-btn-gold">See pricing</Link>
          </div>
          <dl className="mk-band-facts">
            <div><dt>0</dt><dd>charged for tasks that fail verification</dd></div>
            <div><dt>60</dt><dd>verified tasks a month on Pro, for $20</dd></div>
            <div><dt>$9</dt><dd>Key plan: bring your own model key, zero credits</dd></div>
          </dl>
        </div>
      </section>

      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>Proof you can forward.</h2>
          <p>
            Every finished task comes with a receipt: the steps Saker took, the evidence behind each one, and the independent check.
            Share it with your manager or a client as a link they can open without an account.
          </p>
          <ul className="mk-checks">
            <li><FileCheck2 size={16} />Shows what was checked, never your files</li>
            <li><BadgeCheck size={16} />A fingerprint ties the receipt to the exact proof</li>
            <li><Lock size={16} />Turn a link off and every copy stops working</li>
          </ul>
        </div>
        <Frame src={`/screens/work-receipt-${theme}.webp`} alt="A shared Saker proof receipt opened without an account" url="saker.llc/receipt" width={1220} height={1210} />
      </section>

      <section className="mk-section">
        <div className="mk-section-head">
          <h2>You stay in control.</h2>
          <p>Saker does the work. You decide what leaves your accounts.</p>
        </div>
        <div className="mk-grid-3">
          {CONTROL.map(({ icon: Icon, title, text }) => (
            <div key={title} className="mk-feature">
              <span className="mk-icon-tile"><Icon size={18} /></span>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mk-section">
        <div className="mk-section-head">
          <h2>How Saker compares.</h2>
          <p>Most AI agents tell you they're done. Saker shows you.</p>
        </div>
        <div className="mk-compare-wrap">
          <table className="mk-compare">
            <thead><tr><th scope="col"><span className="mk-sr">Feature</span></th><th scope="col">{BRAND.ai}</th><th scope="col">Typical AI agents</th></tr></thead>
            <tbody>
              {COMPARE.map(([row, ours, theirs]) => (
                <tr key={row}>
                  <th scope="row">{row}</th>
                  <td><Cell value={ours} /></td>
                  <td><Cell value={theirs} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mk-section">
        <div className="mk-section-head">
          <h2>What people hand to Saker.</h2>
        </div>
        <div className="mk-roles">
          {ROLES.map(({ icon: Icon, role, tasks }) => (
            <div key={role} className="mk-role">
              <h3><Icon size={17} />{role}</h3>
              <ul>{tasks.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
          ))}
        </div>
        <p className="mk-roles-note"><Users size={15} /> Teams share one workspace on the Business plan.</p>
      </section>

      <section className="mk-section mk-section-narrow">
        <div className="mk-section-head"><h2>Questions</h2></div>
        <Faq items={FAQ} />
      </section>

      <FinalCta />
    </div>
  );
}

function Cell({ value }: { value: boolean | string }) {
  if (value === true) return <span className="mk-yes"><Check size={16} strokeWidth={2.6} /><span className="mk-sr">Yes</span></span>;
  if (value === false) return <span className="mk-no"><Minus size={16} /><span className="mk-sr">No</span></span>;
  return <span className="mk-partial">{value}</span>;
}

// A Saker Code agent run, drawn in the page: edit, failing test, repair, passing test, proven.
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
        <li><span>Run tests</span><code>pytest -q</code><em className="mk-fail">1 failed</em></li>
        <li><span>Repair</span><code>handle timezone-aware expiry</code><em /></li>
        <li><span>Run tests</span><code>pytest -q</code><em className="mk-pass">42 passed</em></li>
      </ol>
      <div className="mk-agent-proof"><BadgeCheck size={16} /><span><strong>Proven.</strong> Independent final run passed; source unchanged during the check.</span></div>
    </div>
  );
}
