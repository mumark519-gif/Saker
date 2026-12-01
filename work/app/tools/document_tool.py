from __future__ import annotations

from app.services.vector_service import (
    hybrid_search,
)


def document_search_tool(
    username: str,
    query: str,
    document_ids: list[str] | tuple[str, ...] | None = None,
):

    if not username:
        return []

    if not query or not query.strip():
        return []

    return hybrid_search(
        username,
        query,
        document_ids=document_ids,
    )
