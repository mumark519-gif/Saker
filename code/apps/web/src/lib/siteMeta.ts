// What each public page is called and how it's described: in the browser tab, in search results and in link
// previews on X, LinkedIn, WhatsApp and Slack (which don't run JavaScript). The build writes a copy of the app
// shell for each page with these tags already in it (see vite.config.ts), so every shared link shows its own page.
// No browser APIs here: vite.config.ts imports this file at build time.

export const SITE_ORIGIN = "https://saker.llc";

export interface PageMeta {
  /** Browser tab and search result title. */
  title: string;
  /** One or two sentences for search results and link previews (about 150 characters). */
  description: string;
  /** The page's headline, for people and crawlers that see the page without JavaScript. */
  heading: string;
}

const HOME_DESCRIPTION =
  "Saker is the AI that does the work for you: research, documents, websites, browsing and code, on its own computer you can watch. Free to start.";

/** Public pages that belong in search results (keep in step with public/sitemap.xml). */
export const PUBLIC_PAGES: Record<string, PageMeta> = {
  "/": { title: "Saker: the AI that does the work for you", heading: "Hand it off. Get it done.", description: HOME_DESCRIPTION },
  "/work": {
    title: "Saker Work",
    heading: "Give Saker the whole task.",
    description: "Hand Saker a task, not just a question. It plans the steps, does them on its own computer while you watch, and hands back the finished result.",
  },
  "/code": {
    title: "Saker Code",
    heading: "Describe the change. Review the diff.",
    description: "Chat and background agents for your repos and your own computer. Saker edits the code, runs the tests and hands it back as a pull request.",
  },
  "/pricing": {
    title: "Pricing · Saker",
    heading: "Plans for every kind of work.",
    description: "One plan covers Saker Work and Saker Code. Free to start; Pro $20, Max $100 and Ultra $200 a month, with one price worldwide.",
  },
  "/download": {
    title: "Download · Saker Code",
    heading: "Saker for desktop.",
    description: "Saker for Windows, macOS and Linux: the full IDE with Saker built in, your local folders, a terminal, Git, and agents that check their changes with your tests.",
  },
  "/enterprise": {
    title: "Enterprise · Saker",
    heading: "Saker for your whole company.",
    description: "Give every team Saker Work and Saker Code with single sign-on, audit logs, spend limits and a receipt for every finished task.",
  },
  "/security": {
    title: "Security · Saker",
    heading: "Security",
    description: "How Saker protects your account and data: encryption in transit and at rest, your approval before outside actions, isolated sandboxes, and how to report a vulnerability.",
  },
  "/privacy": { title: "Privacy policy · Saker", heading: "Privacy policy", description: "What Saker collects, why, how long it keeps it, and how to see, export or delete your data." },
  "/terms": { title: "Terms of service · Saker", heading: "Terms of service", description: "The terms for using Saker Work, Saker Code and the Saker apps." },
  "/refunds": { title: "Refund policy · Saker", heading: "Refund policy", description: "How refunds and cancellations work for Saker plans and extra usage." },
  "/acceptable-use": { title: "Acceptable use · Saker", heading: "Acceptable use policy", description: "What Saker can and can't be used for." },
  "/subprocessors": { title: "Subprocessors · Saker", heading: "Subprocessors", description: "The companies that help Saker run its service, and what each one does." },
  "/documentation": {
    title: "Documentation · Saker",
    heading: "Documentation",
    description: "How to get work done with Saker Work and Saker Code: your first task, Saker Care, routines, GitHub, MCP and usage limits.",
  },
  "/changelog": { title: "Changelog · Saker", heading: "Changelog", description: "What's new in Saker Work and Saker Code." },
  "/status": { title: "Status · Saker", heading: "Saker status", description: "Whether Saker's services are up right now." },
  "/contact": { title: "Contact · Saker", heading: "Contact us", description: "Questions about Saker, sales or support. A person reads every message, usually within one business day." },
};

/** Pages that have a title but stay out of search (sign-in, checkout). */
export const PRIVATE_TITLES: Record<string, string> = {
  "/checkout": "Checkout · Saker",
  "/login": "Sign in · Saker",
  "/signup": "Create your account · Saker",
  "/reset-password": "Reset your password · Saker",
  "/verify-email": "Verify your email · Saker",
};

export const DEFAULT_DESCRIPTION = HOME_DESCRIPTION;

export function normalizePath(pathname: string): string {
  return pathname.length > 1 ? pathname.replace(/\/+$/, "") || "/" : pathname;
}

const escape = (text: string) =>
  text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** The links every page's no-JavaScript fallback shows, so crawlers can reach the whole site. */
const FALLBACK_LINKS: [string, string][] = [
  ["/work", "Saker Work"], ["/code", "Saker Code"], ["/pricing", "Pricing"], ["/download", "Download"],
  ["/documentation", "Documentation"], ["/enterprise", "Enterprise"], ["/security", "Security"], ["/contact", "Contact"],
];

/**
 * Writes a page's own title, description, canonical address and link-preview tags into the app shell, and replaces
 * the bare "needs JavaScript" note with the page's headline, description and links. Used at build time.
 */
export function renderPageShell(shell: string, path: string): string {
  const page = PUBLIC_PAGES[path];
  if (!page) throw new Error(`No page meta for ${path}`);
  const url = SITE_ORIGIN + path;
  const set = (html: string, pattern: RegExp, tag: string) => {
    if (!pattern.test(html)) throw new Error(`index.html is missing ${pattern}`);
    return html.replace(pattern, tag);
  };
  let html = shell;
  html = set(html, /<title>[^<]*<\/title>/, `<title>${escape(page.title)}</title>`);
  html = set(html, /<meta name="description" content="[^"]*" \/>/, `<meta name="description" content="${escape(page.description)}" />`);
  html = set(html, /<meta property="og:title" content="[^"]*" \/>/, `<meta property="og:title" content="${escape(page.title)}" />`);
  html = set(html, /<meta property="og:description" content="[^"]*" \/>/, `<meta property="og:description" content="${escape(page.description)}" />`);
  html = html.replace(/\s*<link rel="canonical"[^>]*>|\s*<meta property="og:url"[^>]*>/g, "");
  // The home page's shell (index.html) is also what every other address gets (the app, unknown pages), so it carries
  // no canonical address; the app sets the right one, or "noindex", once it starts.
  if (path !== "/") {
    html = set(html, /<\/head>/, `  <link rel="canonical" href="${url}" />\n    <meta property="og:url" content="${url}" />\n  </head>`);
  }
  const links = FALLBACK_LINKS.filter(([href]) => href !== path)
    .map(([href, label]) => `<a href="${href}">${escape(label)}</a>`).join(" · ");
  html = set(html, /<noscript>[\s\S]*?<\/noscript>/,
    `<noscript><main style="max-width:640px;margin:48px auto;padding:0 16px;font:16px/1.6 system-ui,sans-serif">`
    + `<h1>${escape(page.heading)}</h1><p>${escape(page.description)}</p>`
    + `<p>Saker needs JavaScript to run. Turn it on to use the app.</p><nav>${links}</nav></main></noscript>`);
  return html;
}
