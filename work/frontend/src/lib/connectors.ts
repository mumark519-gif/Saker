// Apps Saker can connect to with one click. Each is the vendor's own hosted MCP
// server, signed in with OAuth through Saker Code's tool-server sign-in.
// Keep this list the same in Saker (work/frontend) and Saker Code (code/apps/web).
export type ConnectorApp = {
  id: string; name: string; brand: string; url: string; transport: "http" | "sse"; blurb: string;
};

export const CONNECTOR_APPS: ConnectorApp[] = [
  { id: "notion", name: "Notion", brand: "notion", url: "https://mcp.notion.com/mcp", transport: "http",
    blurb: "Search, read and update pages and databases" },
  { id: "linear", name: "Linear", brand: "linear", url: "https://mcp.linear.app/mcp", transport: "http",
    blurb: "Find, create and update issues and projects" },
  { id: "atlassian", name: "Jira and Confluence", brand: "jira", url: "https://mcp.atlassian.com/v2/mcp", transport: "http",
    blurb: "Work with Jira issues and Confluence pages" },
  { id: "asana", name: "Asana", brand: "asana", url: "https://mcp.asana.com/sse", transport: "sse",
    blurb: "Track tasks and projects in your workspace" },
  { id: "airtable", name: "Airtable", brand: "airtable", url: "https://mcp.airtable.com/mcp", transport: "http",
    blurb: "Read and update bases and records" },
  { id: "sentry", name: "Sentry", brand: "sentry", url: "https://mcp.sentry.dev/mcp", transport: "http",
    blurb: "Look into errors and performance issues" },
  { id: "stripe", name: "Stripe", brand: "stripe", url: "https://mcp.stripe.com", transport: "http",
    blurb: "Look up customers, payments and subscriptions" },
];

export const connectorApp = (id: string) => CONNECTOR_APPS.find(app => app.id === id);
