// Apps Saker can connect to with one click. Each is the vendor's own hosted MCP
// server, signed in with OAuth through Saker Code's tool-server sign-in.
// Keep this list the same in Saker (work/frontend) and Saker Code (code/apps/web).
export type ConnectorCategory = "Build and deploy" | "Data and databases" | "Shops and payments" | "Sites and design"
  | "Projects and docs" | "Sales and support" | "Meetings" | "Research";

export type ConnectorApp = {
  id: string; name: string; brand: string; url: string; transport: "http" | "sse"; blurb: string;
  category: ConnectorCategory;
  /** Shown under the card when the vendor limits who can sign in. */
  note?: string;
};

export const CONNECTOR_CATEGORIES: ConnectorCategory[] = [
  "Build and deploy", "Data and databases", "Shops and payments", "Sites and design",
  "Projects and docs", "Sales and support", "Meetings", "Research",
];

const http = "http" as const;
const sse = "sse" as const;

export const CONNECTOR_APPS: ConnectorApp[] = [
  // Build and deploy
  { id: "vercel", name: "Vercel", brand: "vercel", url: "https://mcp.vercel.com", transport: http, category: "Build and deploy",
    blurb: "Deploy, check builds and read logs for your projects",
    note: "Vercel lets in approved apps only. If sign-in is refused, Saker isn't on their list yet." },
  { id: "railway", name: "Railway", brand: "railway", url: "https://mcp.railway.com", transport: http, category: "Build and deploy",
    blurb: "Deploy services, set variables and read logs" },
  { id: "netlify", name: "Netlify", brand: "netlify", url: "https://netlify-mcp.netlify.app/mcp", transport: http, category: "Build and deploy",
    blurb: "Create, deploy and manage sites" },
  { id: "cloudflare", name: "Cloudflare Workers", brand: "cloudflare", url: "https://bindings.mcp.cloudflare.com/sse", transport: sse, category: "Build and deploy",
    blurb: "Workers, KV, R2 and D1 in your account" },
  { id: "cloudflare-observability", name: "Cloudflare logs", brand: "cloudflare", url: "https://observability.mcp.cloudflare.com/sse", transport: sse, category: "Build and deploy",
    blurb: "Search Worker logs and errors" },
  { id: "sentry", name: "Sentry", brand: "sentry", url: "https://mcp.sentry.dev/mcp", transport: http, category: "Build and deploy",
    blurb: "Look into errors and performance issues" },
  { id: "buildkite", name: "Buildkite", brand: "buildkite", url: "https://mcp.buildkite.com/mcp", transport: http, category: "Build and deploy",
    blurb: "Pipelines, builds and test results" },
  { id: "linear", name: "Linear", brand: "linear", url: "https://mcp.linear.app/mcp", transport: http, category: "Build and deploy",
    blurb: "Find, create and update issues and projects" },
  { id: "atlassian", name: "Jira and Confluence", brand: "jira", url: "https://mcp.atlassian.com/v2/mcp", transport: http, category: "Build and deploy",
    blurb: "Work with Jira issues and Confluence pages" },

  // Data and databases
  { id: "supabase", name: "Supabase", brand: "supabase", url: "https://mcp.supabase.com/mcp", transport: http, category: "Data and databases",
    blurb: "Projects, tables, SQL and edge functions" },
  { id: "neon", name: "Neon", brand: "neon", url: "https://mcp.neon.tech/mcp", transport: http, category: "Data and databases",
    blurb: "Serverless Postgres: branches, queries and migrations" },
  { id: "prisma", name: "Prisma Postgres", brand: "prisma", url: "https://mcp.prisma.io/mcp", transport: http, category: "Data and databases",
    blurb: "Create and manage Prisma Postgres databases" },
  { id: "airtable", name: "Airtable", brand: "airtable", url: "https://mcp.airtable.com/mcp", transport: http, category: "Data and databases",
    blurb: "Read and update bases and records" },

  // Shops and payments
  { id: "shopify", name: "Shopify", brand: "shopify", url: "https://setup.shopify.com/mcp", transport: http, category: "Shops and payments",
    blurb: "Products, orders, customers, discounts and store setup",
    note: "Shopify is opening store sign-in gradually. If it's refused, your store isn't included yet." },
  { id: "stripe", name: "Stripe", brand: "stripe", url: "https://mcp.stripe.com", transport: http, category: "Shops and payments",
    blurb: "Look up customers, payments and subscriptions" },
  { id: "paypal", name: "PayPal", brand: "paypal", url: "https://mcp.paypal.com/mcp", transport: http, category: "Shops and payments",
    blurb: "Invoices, orders, payments and disputes" },
  { id: "square", name: "Square", brand: "square", url: "https://mcp.squareup.com/sse", transport: sse, category: "Shops and payments",
    blurb: "Payments, catalog, inventory and orders" },

  // Sites and design
  { id: "webflow", name: "Webflow", brand: "webflow", url: "https://mcp.webflow.com/sse", transport: sse, category: "Sites and design",
    blurb: "Edit sites, pages and CMS collections" },
  { id: "wix", name: "Wix", brand: "wix", url: "https://mcp.wix.com/sse", transport: sse, category: "Sites and design",
    blurb: "Build and manage Wix sites, stores and bookings" },
  { id: "figma", name: "Figma", brand: "figma", url: "https://mcp.figma.com/mcp", transport: http, category: "Sites and design",
    blurb: "Read designs, components and variables",
    note: "Figma lets in approved apps only. If sign-in is refused, Saker isn't on their list yet." },
  { id: "canva", name: "Canva", brand: "canva", url: "https://mcp.canva.com/mcp", transport: http, category: "Sites and design",
    blurb: "Create, find and export designs" },
  { id: "miro", name: "Miro", brand: "miro", url: "https://mcp.miro.com/", transport: http, category: "Sites and design",
    blurb: "Read and add to boards" },
  { id: "gamma", name: "Gamma", brand: "gamma", url: "https://mcp.gamma.app/mcp", transport: http, category: "Sites and design",
    blurb: "Make decks, docs and web pages" },
  { id: "cloudinary", name: "Cloudinary", brand: "cloudinary", url: "https://asset-management.mcp.cloudinary.com/sse", transport: sse, category: "Sites and design",
    blurb: "Upload, find and transform images and video" },

  // Projects and docs
  { id: "notion", name: "Notion", brand: "notion", url: "https://mcp.notion.com/mcp", transport: http, category: "Projects and docs",
    blurb: "Search, read and update pages and databases" },
  { id: "asana", name: "Asana", brand: "asana", url: "https://mcp.asana.com/sse", transport: sse, category: "Projects and docs",
    blurb: "Track tasks and projects in your workspace" },
  { id: "monday", name: "monday.com", brand: "monday", url: "https://mcp.monday.com/sse", transport: sse, category: "Projects and docs",
    blurb: "Boards, items and updates" },
  { id: "clickup", name: "ClickUp", brand: "clickup", url: "https://mcp.clickup.com/mcp", transport: http, category: "Projects and docs",
    blurb: "Tasks, lists, docs and time tracking" },
  { id: "todoist", name: "Todoist", brand: "todoist", url: "https://ai.todoist.net/mcp", transport: http, category: "Projects and docs",
    blurb: "Add, find and finish tasks" },
  { id: "box", name: "Box", brand: "box", url: "https://mcp.box.com", transport: http, category: "Projects and docs",
    blurb: "Search and read files in Box" },
  { id: "calendly", name: "Calendly", brand: "calendly", url: "https://mcp.calendly.com", transport: http, category: "Projects and docs",
    blurb: "Event types, bookings and availability" },

  // Sales and support
  { id: "intercom", name: "Intercom", brand: "intercom", url: "https://mcp.intercom.com/sse", transport: sse, category: "Sales and support",
    blurb: "Conversations, contacts and help articles" },
  { id: "attio", name: "Attio", brand: "attio", url: "https://mcp.attio.com/mcp", transport: http, category: "Sales and support",
    blurb: "CRM records, lists and notes" },
  { id: "close", name: "Close", brand: "close", url: "https://mcp.close.com/mcp", transport: http, category: "Sales and support",
    blurb: "Leads, deals and activities" },

  // Meetings
  { id: "zoom", name: "Zoom", brand: "zoom", url: "https://mcp.zoom.us/mcp/zoom/streamable", transport: http, category: "Meetings",
    blurb: "Meetings, recordings and transcripts" },
  { id: "fireflies", name: "Fireflies", brand: "fireflies", url: "https://api.fireflies.ai/mcp", transport: http, category: "Meetings",
    blurb: "Search meeting transcripts and summaries" },
  { id: "granola", name: "Granola", brand: "granola", url: "https://mcp.granola.ai/mcp", transport: http, category: "Meetings",
    blurb: "Meeting notes and transcripts" },
  { id: "fathom", name: "Fathom", brand: "fathom", url: "https://api.fathom.ai/mcp", transport: http, category: "Meetings",
    blurb: "Recorded calls, summaries and action items" },

  // Research
  { id: "huggingface", name: "Hugging Face", brand: "huggingface", url: "https://huggingface.co/mcp", transport: http, category: "Research",
    blurb: "Models, datasets, papers and Spaces" },
  { id: "stackoverflow", name: "Stack Overflow", brand: "stackoverflow", url: "https://mcp.stackoverflow.com", transport: http, category: "Research",
    blurb: "Search questions and answers" },
  { id: "deepwiki", name: "DeepWiki", brand: "deepwiki", url: "https://mcp.deepwiki.com/mcp", transport: http, category: "Research",
    blurb: "Ask questions about any public GitHub repo" },
];

export const connectorApp = (id: string) => CONNECTOR_APPS.find(app => app.id === id);

/** Apps matching a search, in category order. */
export function groupConnectorApps(query: string): { category: ConnectorCategory; apps: ConnectorApp[] }[] {
  const q = query.trim().toLowerCase();
  const hit = (a: ConnectorApp) => !q || `${a.name} ${a.blurb} ${a.category}`.toLowerCase().includes(q);
  return CONNECTOR_CATEGORIES
    .map(category => ({ category, apps: CONNECTOR_APPS.filter(a => a.category === category && hit(a)) }))
    .filter(group => group.apps.length > 0);
}
