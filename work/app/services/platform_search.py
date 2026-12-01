"""Bounded, read-only discovery; search results never grant execution permissions."""
from sqlalchemy import or_

from app.connectors import list_connectors
from app.models import (
    AgentDefinition,
    Chat,
    DocumentFile,
    EditableArtifact,
    FinanceCompanyEntity,
    NewsStory,
    Project,
    WorkJob,
)
from app.plugins.registry import list_plugins
from app.skills import BUILTIN_SKILLS


def search_platform(db, username: str, query: str, limit: int, offset: int, group: str | None = None) -> dict:
    # Escape LIKE metacharacters so a literal '%' cannot enumerate all data.
    pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    groups = []
    sources = [
        ("chats", "chat", Chat, Chat.title, [Chat.title], True),
        ("projects", "projects", Project, Project.name, [Project.name, Project.description], True),
        ("files", "files", DocumentFile, DocumentFile.original_filename, [DocumentFile.original_filename], True),
        ("artifacts", "artifacts", EditableArtifact, EditableArtifact.title, [EditableArtifact.title], True),
        ("agents", "agents", AgentDefinition, AgentDefinition.name, [AgentDefinition.name, AgentDefinition.description], True),
        ("tasks", "work", WorkJob, WorkJob.title, [WorkJob.title, WorkJob.goal], True),
        ("finance", "finance", FinanceCompanyEntity, FinanceCompanyEntity.name,
         [FinanceCompanyEntity.name, FinanceCompanyEntity.symbol], False),
        ("news", "news", NewsStory, NewsStory.title, [NewsStory.title, NewsStory.summary], False),
    ]
    for kind, surface, model, title, fields, private in sources:
        if group and group != kind:
            continue
        rows = db.query(model).filter(or_(*(field.ilike(pattern, escape="\\") for field in fields)))
        if private:
            rows = rows.filter(model.username == username)
        key = model.symbol if kind == "finance" else model.id
        matches = rows.order_by(title.asc(), key.asc()).offset(offset).limit(limit + 1).all()
        groups.append({"type": kind, "has_more": len(matches) > limit,
                       "items": [{"id": str(getattr(row, "symbol" if kind == "finance" else "id")),
                                  "title": getattr(row, title.key) or "Untitled", "surface": surface}
                                 for row in matches[:limit]]})
    catalogs = [
        ("skills", "skills", [{"id": s.id, "name": s.name, "description": s.description,
                               "status": s.status} for s in BUILTIN_SKILLS]),
        ("plugins", "plugins", list_plugins(db, username)),
        ("connectors", "connectors", list_connectors()),
    ]
    for kind, surface, entries in catalogs:
        if group and group != kind:
            continue
        matches = sorted((entry for entry in entries if query.casefold() in
                          f"{entry['name']} {entry.get('description', '')}".casefold()),
                         key=lambda entry: (entry["name"], entry["id"]))
        page = matches[offset:offset + limit]
        groups.append({"type": kind, "has_more": len(matches) > offset + limit,
                       "items": [{"id": entry["id"], "title": entry["name"], "surface": surface,
                                  "status": entry.get("implementation_status", entry.get("status", "catalog"))}
                                 for entry in page]})
    return {"groups": groups, "offset": offset, "limit": limit,
            "scope": "owned_content_and_public_catalogs"}
