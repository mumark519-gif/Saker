import { Link } from "react-router-dom";
import { BRAND } from "../../brand";

// Public legal and trust pages for Saker Work and Saker Code. They describe what
// the products actually do. Have counsel review them before launch, and keep
// the subprocessor list in step with production.

const SUBPROCESSORS: { name: string; purpose: string }[] = [
  { name: "Anthropic", purpose: "AI model processing for prompts and task steps" },
  { name: "OpenAI", purpose: "AI model processing for prompts and task steps" },
  { name: "Google (Gemini API)", purpose: "AI model processing for prompts and task steps" },
  { name: "xAI (Grok API)", purpose: "AI model processing for task steps when you pick Grok 4.7" },
  { name: "Railway", purpose: "Application servers, databases and backups" },
  { name: "E2B", purpose: "Isolated cloud computers that run code, browsing and tests for tasks" },
  { name: "Tavily", purpose: "Web search for tasks that look things up online" },
  { name: "Paddle (merchant of record)", purpose: "Checkout, invoices, sales tax and VAT" },
  { name: "Resend", purpose: "Account and notification email" },
  { name: "Zoho Mail", purpose: "Mail you send to our support, privacy and security addresses" },
  { name: "Google Ads", purpose: "Measures which of our ads lead to sign-ups (cookies on saker.llc and the sign-in page)" },
];

function LegalLayout({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <article className="page marketing-page legal-page">
      <h1>{title}</h1>
      <p className="legal-updated">Last updated {BRAND.legalUpdated}</p>
      <nav className="legal-nav" aria-label="Legal">
        <Link to="/terms">Terms</Link>
        <Link to="/privacy">Privacy</Link>
        <Link to="/refunds">Refunds</Link>
        <Link to="/acceptable-use">Acceptable use</Link>
        <Link to="/subprocessors">Subprocessors</Link>
        <Link to="/security">Security</Link>
      </nav>
      <div className="legal-body">{children}</div>
    </article>
  );
}

export function PrivacyPage() {
  return (
    <LegalLayout title="Privacy Policy">
      <p>
        This policy explains what {BRAND.legalName} ("we") collects when you use {BRAND.workName} and {BRAND.name}{" "}
        (together, "Saker"), how we use it, and the choices you have.
      </p>

      <h2>What we collect</h2>
      <ul>
        <li><strong>Account details:</strong> your name, email address, password hash, sign-in methods and two-step verification settings.</li>
        <li><strong>Your content:</strong> the tasks, prompts, files, code, projects and instructions you give Saker, and the results, receipts and evidence Saker produces for you.</li>
        <li><strong>Connected accounts:</strong> if you connect Google or GitHub, the access tokens needed to act for you. Tokens are encrypted and never shown in the browser.</li>
        <li><strong>Usage and billing:</strong> which features you use, task counts, model usage and plan. Card details are handled by our payments provider; we never see full card numbers.</li>
        <li><strong>Technical data:</strong> IP address, browser and device type, and security logs used to protect your account.</li>
      </ul>

      <h2>How we use it</h2>
      <ul>
        <li>To run the tasks and code changes you ask for, verify them, and show you the results.</li>
        <li>To keep your account secure, prevent abuse and enforce plan limits.</li>
        <li>To bill you, provide support and tell you about changes to the service.</li>
      </ul>
      <p><strong>We don't sell your data, and we don't use your content to train AI models.</strong></p>

      <h2>AI model providers</h2>
      <p>
        To answer a task, Saker sends the relevant part of your content to an AI model provider listed on
        our <Link to="/subprocessors">subprocessors</Link> page. We use their business APIs, under which providers don't train on
        API data by default. In {BRAND.name}, if you add your own provider key, those requests go to that provider under
        your own agreement with them.
      </p>

      <h2>Google user data</h2>
      <p>
        If you connect Google, Saker asks only for the permissions you see on Google's consent screen: sending email you
        approve, creating and viewing calendar events, and using Drive files that Saker created or that you opened with Saker.
        If Google's screen also lists reading your email and Drive files, and you allow it, Saker can open the emails,
        attachments and files a task needs, such as a conversation you ask it to answer. Without that permission, it can't.
        Saker uses this data only to carry out the tasks you ask for or schedule, and every email or event it sends or
        creates waits for your approval first. Reading never changes, moves or deletes anything in your account.
      </p>
      <p>
        To do the work, the parts a task needs are sent to the AI model provider that runs it (see above), and what Saker read
        is kept with that task so you can carry on with it, until the task or your account is deleted.
      </p>
      <p>
        Saker's use and transfer of information received from Google APIs to any other app adheres to
        the <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">Google API Services User Data Policy</a>,
        including the Limited Use requirements. We don't use Google user data to train AI models, don't sell it, don't use
        it for advertising, and don't let people read it except with your consent, for security, or where the law requires.
        You can disconnect Google at any time in Connections, which deletes the stored tokens.
      </p>

      <h2>Advertising and cookies</h2>
      <p>
        We advertise Saker with Google Ads. To learn which ads lead to sign-ups, saker.llc and the Saker sign-in page load
        Google's tag, which sets cookies that note the ad you came from and tells Google when an account is created. Google
        gets your browser and device details and the page address, never your tasks, files or Google account data. The tag
        doesn't run anywhere else in Saker once you're signed in.
      </p>
      <p>
        If your browser sends Global Privacy Control or Do Not Track, the tag doesn't load. In the EEA, the UK and Switzerland,
        ad cookies stay off. You can also manage Google's ad settings at{" "}
        <a href="https://adssettings.google.com" target="_blank" rel="noreferrer">adssettings.google.com</a>.
      </p>

      <h2>Saker for Chrome</h2>
      <p>
        The Saker for Chrome extension works only when you give it a task or run one of your shortcuts. While a task runs, it
        reads the text and layout of the pages the task needs and takes screenshots of those tabs, and sends them to Saker so
        it can decide the next step and show you the result. It asks for your approval before it submits a form, sends a
        message or buys anything.
      </p>
      <p>
        The extension doesn't read your browsing history, cookies or saved passwords, and it doesn't collect anything when no
        task is running. Your shortcuts and preferences are stored in Chrome on your computer. Page content from a task is
        kept with that task in your account, like any other task, and is never sold, used for advertising or used to train
        AI models. You can sign the extension out or remove it at any time.
      </p>

      <h2>Saker for Android</h2>
      <p>
        The Android app opens Saker Work in a full-screen window and collects nothing beyond what this policy already
        describes for Saker on the web.
      </p>

      <h2>Shared receipts</h2>
      <p>
        If you share a proof receipt, anyone with the link can see the task title, the steps checked, evidence counts and the
        proof fingerprint. Receipts never include your files or results. Turning the link off disables it immediately.
      </p>

      <h2>How long we keep data</h2>
      <p>
        We keep your content while your account is active. When you delete your account, we delete your account data and
        content within 30 days, except records we must keep for billing, tax or legal reasons. Backups roll off within 35 days.
      </p>

      <h2>Your choices and rights</h2>
      <ul>
        <li>Export your data from Settings, Privacy and data.</li>
        <li>Delete your account from the same page.</li>
        <li>Disconnect Google or GitHub at any time.</li>
        <li>
          Depending on where you live (for example under the GDPR or the CCPA), you may have rights to access, correct, delete
          or port your data, and to object to some processing. Email <a href={`mailto:${BRAND.privacyEmail}`}>{BRAND.privacyEmail}</a> and
          we'll respond within 30 days.
        </li>
      </ul>

      <h2>Security</h2>
      <p>See our <Link to="/security">Security</Link> page for how we protect your data.</p>

      <h2>Children</h2>
      <p>Saker isn't for anyone under 18, and we don't knowingly collect data from children.</p>

      <h2>Changes</h2>
      <p>We'll post changes here and email account owners before material changes take effect.</p>

      <h2>Contact</h2>
      <p>{BRAND.legalName}. Privacy questions: <a href={`mailto:${BRAND.privacyEmail}`}>{BRAND.privacyEmail}</a>.</p>
    </LegalLayout>
  );
}

export function TermsPage() {
  return (
    <LegalLayout title="Terms of Service">
      <p>
        These terms are an agreement between you and {BRAND.legalName} for your use of {BRAND.workName} and {BRAND.name}.
        By creating an account you agree to them. If you use Saker for an organization, you accept them for that organization.
      </p>

      <h2>Your account</h2>
      <p>You must be 18 or older. Keep your sign-in details safe; you're responsible for activity on your account.</p>

      <h2>Your content</h2>
      <p>
        You own what you put into Saker and what Saker produces for you. You give us permission to process it only to provide
        and secure the service. You're responsible for having the rights to the content and accounts you connect.
      </p>

      <h2>What Saker does, and its limits</h2>
      <ul>
        <li>Saker acts on your instructions, including in connected accounts. Actions that send or create something wait for your approval.</li>
        <li>
          "Verified" and "proven" mean every step has evidence and an independent check passed. That shows the work was done as
          described; it doesn't guarantee the result is correct or fit for your purpose. Review important work before relying on it.
        </li>
        <li>AI output can be wrong. Don't use Saker as your only source for legal, medical, financial or safety decisions.</li>
      </ul>

      <h2>Plans, billing and usage limits</h2>
      <ul>
        <li>Paid plans renew monthly or yearly until you cancel. Cancelling stops the next renewal; you keep access until the period ends.</li>
        <li>Each plan includes usage of {BRAND.workName} and {BRAND.name} up to a limit per 5-hour session and a limit per week. Usage is measured by what the work costs at the model provider's list price. Requests made with your own provider key don't count.</li>
        <li>
          Our order process is conducted by our online reseller Paddle.com. Paddle.com is the merchant of record for all our
          orders. Paddle provides all customer service inquiries and handles returns, and charges applicable sales tax and VAT.
        </li>
        <li>Refunds follow our <Link to="/refunds">Refund Policy</Link>.</li>
      </ul>

      <h2>Acceptable use</h2>
      <p>You agree to follow our <Link to="/acceptable-use">Acceptable Use Policy</Link>.</p>

      <h2>Third-party services</h2>
      <p>Connected services such as Google, GitHub and AI model providers have their own terms, which also apply to your use of them.</p>

      <h2>Suspension and termination</h2>
      <p>
        You can delete your account at any time. We may suspend or end access if you break these terms, put others at risk,
        or if the law requires it. Where reasonable, we'll tell you first and give you a chance to export your data.
      </p>

      <h2>Disclaimers and liability</h2>
      <p>
        Saker is provided "as is" without warranties of any kind, to the extent the law allows. Our total liability for any
        claim is limited to the amount you paid us in the 12 months before the claim. We aren't liable for indirect or
        consequential losses. Some places don't allow these limits, so they may not apply to you.
      </p>

      <h2>Changes</h2>
      <p>We may update these terms. We'll email account owners about material changes at least 14 days before they take effect.</p>

      <h2>Governing law</h2>
      <p>These terms are governed by the laws of the State of Delaware, USA, without regard to conflict-of-law rules.</p>

      <h2>Contact</h2>
      <p><a href={`mailto:${BRAND.supportEmail}`}>{BRAND.supportEmail}</a></p>
    </LegalLayout>
  );
}

export function RefundPage() {
  return (
    <LegalLayout title="Refund Policy">
      <p>
        We want you to be happy with Saker. If a paid plan isn't right for you, you can get your money back as described
        below.
      </p>

      <h2>14-day money-back guarantee</h2>
      <ul>
        <li>
          If you're not satisfied, ask for a refund within 14 days of your first payment for a plan, or within 14 days of a
          renewal payment, and we'll refund that payment in full.
        </li>
        <li>This applies to monthly and yearly plans, including {BRAND.workName} and {BRAND.name} on the same plan.</li>
        <li>Refunds go back to the payment method you used. Your bank may take 5 to 10 business days to show it.</li>
      </ul>

      <h2>How to ask for a refund</h2>
      <p>
        Email <a href={`mailto:${BRAND.supportEmail}`}>{BRAND.supportEmail}</a> from the email address on your account, or
        reply to your receipt email from Paddle. You don't need to give a reason.
      </p>

      <h2>Cancelling</h2>
      <p>
        You can cancel at any time from Settings → Billing. Cancelling stops the next renewal and you keep access until the end
        of the period you paid for. Cancelling on its own doesn't refund the current period; ask us within the 14 days above
        if you also want a refund.
      </p>

      <h2>Who processes refunds</h2>
      <p>
        Our order process is conducted by our online reseller Paddle.com, which is the merchant of record for all orders and
        issues refunds on our behalf. Where the law in your country gives you more rights, those rights apply.
      </p>
    </LegalLayout>
  );
}

export function AcceptableUsePage() {
  return (
    <LegalLayout title="Acceptable Use Policy">
      <p>Don't use Saker to:</p>
      <ul>
        <li>Break the law, or help anyone else break it.</li>
        <li>Send spam, phishing or bulk unsolicited email, or impersonate someone.</li>
        <li>Access accounts, systems or data you aren't authorized to use, or test security without permission.</li>
        <li>Create or spread malware, or attack, overload or disrupt any service, including Saker.</li>
        <li>Harass, threaten or exploit anyone, or create content that sexualizes minors.</li>
        <li>Develop weapons capable of mass harm, or other uses prohibited by our AI model providers' usage policies.</li>
        <li>Get around plan limits, share accounts outside your plan, or resell Saker without permission.</li>
      </ul>
      <p>
        We may remove content or suspend accounts that break this policy. Report abuse
        to <a href={`mailto:${BRAND.securityEmail}`}>{BRAND.securityEmail}</a>.
      </p>
    </LegalLayout>
  );
}

export function SubprocessorsPage() {
  return (
    <LegalLayout title="Subprocessors">
      <p>These companies process customer data on our behalf to run Saker.</p>
      <table className="legal-table">
        <thead><tr><th scope="col">Subprocessor</th><th scope="col">Purpose</th></tr></thead>
        <tbody>{SUBPROCESSORS.map((s) => <tr key={s.name}><td>{s.name}</td><td>{s.purpose}</td></tr>)}</tbody>
      </table>
      <p>We'll update this page before adding a new subprocessor. Business customers can ask to be notified by email.</p>
    </LegalLayout>
  );
}

export function SecurityPage() {
  return (
    <LegalLayout title="Security">
      <h2>Accounts</h2>
      <ul>
        <li>Passwords are hashed and never stored in plain text. Two-step verification with an authenticator app and recovery codes.</li>
        <li>Session cookies are http-only and secure, with CSRF protection. You can see and sign out every session from Settings.</li>
      </ul>
      <h2>Your data</h2>
      <ul>
        <li>Data is encrypted in transit with TLS and at rest by our hosting provider.</li>
        <li>Connected-account tokens and provider keys are additionally encrypted by the application and never sent to the browser.</li>
        <li>We don't use your content to train models.</li>
      </ul>
      <h2>Agents and actions</h2>
      <ul>
        <li>Sending email, creating events and other outside actions wait for your approval of the exact content.</li>
        <li>Saker Code runs tests in isolated sandboxes, never on our application servers.</li>
        <li>Every task has a hard limit on time, model calls and cost.</li>
        <li>Proof receipts record what was checked; shared receipts never include your files or results.</li>
      </ul>
      <h2>Operations</h2>
      <ul>
        <li>Production access is limited to the people who run the service, with audit logging.</li>
        <li>Rate limits, dependency updates and automated tests on every change.</li>
      </ul>
      <h2>Report a vulnerability</h2>
      <p>
        Email <a href={`mailto:${BRAND.securityEmail}`}>{BRAND.securityEmail}</a> with steps to reproduce. We'll acknowledge
        within 3 business days. Please don't access other people's data or disrupt the service while testing.
      </p>
    </LegalLayout>
  );
}

export function ContactPage() {
  const cards = [
    { title: "Help with your account", body: "Billing, sign-in, or something not working as it should.", email: BRAND.supportEmail, cta: "Email support" },
    { title: "Sales and Enterprise", body: "Team plans, security reviews, custom limits and invoicing.", email: BRAND.supportEmail, cta: "Talk to sales", subject: "Saker Enterprise" },
    { title: "Privacy requests", body: "Access, export or delete your data, or ask how we handle it.", email: BRAND.privacyEmail, cta: "Email privacy" },
    { title: "Report a security issue", body: "Found a vulnerability? Tell us privately and we'll respond quickly.", email: BRAND.securityEmail, cta: "Email security" },
  ];
  return (
    <div className="mk-page">
      <section className="mk-section mk-section-narrow mk-contact">
        <header className="mk-changelog-head">
          <h1>Contact us</h1>
          <p className="mk-lead">A person reads every message. We usually reply within one business day.</p>
        </header>
        <div className="mk-contact-grid">
          {cards.map((c) => (
            <article key={c.title} className="mk-contact-card">
              <h2>{c.title}</h2>
              <p>{c.body}</p>
              <a className="mk-btn mk-btn-secondary" href={`mailto:${c.email}${c.subject ? `?subject=${encodeURIComponent(c.subject)}` : ""}`}>{c.cta}</a>
              <span className="mk-contact-email">{c.email}</span>
            </article>
          ))}
        </div>
        <p className="mk-contact-foot">
          Checking whether something is down? See the <Link to="/status">status page</Link>. Looking for how something works? Read the <Link to="/documentation">docs</Link>.
        </p>
      </section>
    </div>
  );
}
