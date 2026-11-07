from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services.platform_search import search_platform

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def search(q: str = Query(min_length=2, max_length=200),
           limit: int = Query(default=5, ge=1, le=25),
           offset: int = Query(default=0, ge=0, le=10000),
           group: Literal["chats", "projects", "files", "artifacts", "agents", "tasks",
                          "finance", "news", "skills", "plugins", "connectors"] | None = None,
           current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    query = q.strip()
    if len(query) < 2:
        return {"groups": [], "offset": offset, "limit": limit,
                "scope": "owned_content_and_public_catalogs"}
    return search_platform(db, current_user, query, limit, offset, group)
