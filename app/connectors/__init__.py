"""Falcon connector framework."""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Connector:
    id: str
    name: str
    description: str
    category: str
    status: str = "available"
    auth: str = "oauth"
    implementation_status: str = "catalog_only"


BUILTIN_CONNECTORS = [
    Connector(
        "github",
        "GitHub",
        "Repositories, issues, pull requests and code workflows.",
        "developer",
        auth="token",
        implementation_status="live_pat",
    ),
    Connector("google-drive", "Google Drive", "Search and use documents from Google Drive.", "files"),
    Connector("slack", "Slack", "Search messages and collaborate with workspace context.", "communication"),
    Connector("notion", "Notion", "Use pages, databases and workspace knowledge.", "knowledge"),
    Connector("google-calendar", "Google Calendar", "Read and manage calendar context.", "productivity"),
    Connector("gmail", "Gmail", "Search and draft email with explicit user approval.", "communication"),
    Connector("linear", "Linear", "Issues, projects and engineering workflow context.", "developer"),
    Connector("postgres", "PostgreSQL", "Secure scoped database access.", "data", auth="connection"),
    Connector("shopify", "Shopify", "Store, orders, and catalog context. Catalog only until an operator enables it.", "commerce"),
    Connector("vercel", "Vercel", "Projects, deployments, and preview URLs. Catalog only until an operator enables it.", "developer"),
    Connector("google-docs", "Google Docs", "Read and draft documents. Catalog only until an operator enables it.", "files"),
    Connector("outlook", "Outlook", "Mail and calendar context. Catalog only until an operator enables it.", "communication"),
    Connector("figma", "Figma", "Design files and comments. Catalog only until an operator enables it.", "design"),
    Connector("jira", "Jira", "Issues and project tracking. Catalog only until an operator enables it.", "developer"),
    Connector("asana", "Asana", "Tasks and project plans. Catalog only until an operator enables it.", "productivity"),
    Connector("dropbox", "Dropbox", "Files from Dropbox. Catalog only until an operator enables it.", "files"),
    Connector("stripe", "Stripe", "Payments and customer context. Catalog only until an operator enables it.", "commerce"),
    Connector("hubspot", "HubSpot", "Contacts and pipeline context. Catalog only until an operator enables it.", "commerce"),
    Connector("salesforce", "Salesforce", "CRM records. Catalog only until an operator enables it.", "commerce"),
    Connector("canva", "Canva", "Designs and brand templates. Catalog only until an operator enables it.", "design"),
    Connector("zoom", "Zoom", "Meetings and transcripts. Catalog only until an operator enables it.", "communication"),
    Connector("box", "Box", "Enterprise files. Catalog only until an operator enables it.", "files"),
    Connector(
        "booking",
        "Hotel booking",
        "Search authorized hotel inventory and confirm reservations only after explicit approval. "
        "Catalog only until a licensed provider is connected; Falcon never invents a confirmation.",
        "travel",
        auth="api_key",
        implementation_status="catalog_only",
    ),
]


def list_connectors() -> list[dict[str, Any]]:
    return [asdict(x) for x in BUILTIN_CONNECTORS]
