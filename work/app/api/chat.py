from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

import app.services.chat_service as chat_service
from app.auth import get_current_user
from app.database import get_db
from app.models import Chat, Conversation
from app.services.conversation_context import apply_request_context, owned_chat, serialize_context, update_context

router = APIRouter()


class RenameChatRequest(BaseModel):
    chat_id: int
    title: str


class ChatRequest(BaseModel):
    chat_id: int
    message: str
    incognito: bool = False
    provider: str | None = None
    model: str | None = None
    mode: Literal["chat", "work"] = "chat"
    web_enabled: bool = False
    finance_symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")
    news_story_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    actions: list[Literal["Research", "Analyze", "Create"]] = Field(
        default_factory=list,
        max_length=3,
    )


class CreateChatRequest(BaseModel):
    title: str


def require_owned_chat(request: ChatRequest, username: str, db: Session):
    apply_request_context(db, username, request)


class ConversationContextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finance_symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")
    news_story_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

    @model_validator(mode="after")
    def require_reference(self):
        if not self.model_fields_set:
            raise ValueError("Supply at least one context reference")
        return self


class ConversationWorkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=128)
    goal: str = Field(min_length=1, max_length=20_000)
    finance_symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")
    news_story_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class AutomaticConversationWorkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=20_000)
    project_id: str | None = Field(default=None, min_length=1, max_length=128)
    finance_symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")
    news_story_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


@router.post("/chat/{chat_id}/work", status_code=201)
def create_conversation_work(chat_id: int, body: ConversationWorkRequest,
                             current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.chat_work import create_from_chat
    return create_from_chat(db, current_user, chat_id, body)


@router.post("/chat/{chat_id}/work/auto")
def automatically_route_conversation_work(
    chat_id: int,
    body: AutomaticConversationWorkRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.services.chat_work import auto_admit_from_chat
    return auto_admit_from_chat(db, current_user, chat_id, body)


@router.get("/chat/{chat_id}/work")
def list_conversation_work(chat_id: int, limit: int = Query(5, ge=1, le=25),
                           offset: int = Query(0, ge=0, le=10_000),
                           current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.chat_work import list_from_chat
    return list_from_chat(db, current_user, chat_id, limit=limit, offset=offset)


@router.get("/chat/{chat_id}/context")
def get_conversation_context(chat_id: int, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return serialize_context(owned_chat(db, current_user, chat_id))


@router.put("/chat/{chat_id}/context")
def update_conversation_context(chat_id: int, body: ConversationContextUpdate,
                                current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return update_context(db, current_user, owned_chat(db, current_user, chat_id), body.model_dump(exclude_unset=True))


@router.put("/rename-chat")
def rename_chat(
    request: RenameChatRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    chat = (
        db.query(Chat)
        .filter(
            Chat.id == request.chat_id,
            Chat.username == current_user,
        )
        .first()
    )

    if not chat:
        return {
            "error": "Chat not found"
        }

    chat.title = request.title

    db.commit()
    db.refresh(chat)

    return {
        "message": "Chat renamed successfully",
        "chat": chat,
    }


@router.post("/chat")
def chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    require_owned_chat(request, current_user, db)
    return chat_service.chat(
        request,
        current_user,
        db,
        background_tasks=background_tasks,
    )


@router.delete("/chat/{chat_id}")
def delete_chat(
    chat_id: int,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    # Delete all messages
    db.query(Conversation).filter(
        Conversation.chat_id == chat_id,
        Conversation.username == current_user,
    ).delete()

    # Delete the chat
    db.query(Chat).filter(
        Chat.id == chat_id,
        Chat.username == current_user,
    ).delete()

    db.commit()

    return {
        "message": "Chat deleted successfully"
    }


@router.get("/search-chats")
def search_chats(
    q: str = Query(...),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    chats = (
        db.query(Chat)
        .filter(
            Chat.username == current_user,
            Chat.title.ilike(f"%{q}%"),
        )
        .order_by(Chat.created_at.desc())
        .all()
    )

    return chats


@router.post("/create_chat")
def create_chat(
    request: CreateChatRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    chat = Chat(
        username=current_user,
        title=request.title,
    )

    db.add(chat)
    db.commit()
    db.refresh(chat)

    return {
        "chat_id": chat.id,
        "title": chat.title,
    }


@router.get("/chats")
def get_chats(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    chats = (
        db.query(Chat)
        .filter(
            Chat.username == current_user,
        )
        .order_by(Chat.created_at.desc())
        .all()
    )

    return chats


@router.get("/chat/{chat_id}")
def get_chat_messages(
    chat_id: int,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    messages = (
        db.query(Conversation)
        .filter(
            Conversation.username == current_user,
            Conversation.chat_id == chat_id,
        )
        .order_by(Conversation.id)
        .all()
    )

    return messages

@router.post("/chat-stream")
def chat_stream(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Real token-by-token streaming: setup (memory/plan/document retrieval)
    # runs first, then the final answer streams as it's generated by
    # whichever provider the model router selects.
    require_owned_chat(request, current_user, db)
    generator = chat_service.chat_stream(request, current_user, db, background_tasks=background_tasks)
    return StreamingResponse(generator, media_type="text/plain")

@router.post("/chat/{chat_id}/project/{project_id}")
def assign_chat_project(chat_id:int, project_id:str, current_user:str=Depends(get_current_user), db:Session=Depends(get_db)):
    from app.models import Project
    chat=db.query(Chat).filter(Chat.id==chat_id,Chat.username==current_user).first()
    project=db.query(Project).filter(Project.id==project_id,Project.username==current_user).first()
    if not chat or not project:
        from fastapi import HTTPException
        raise HTTPException(404,"Chat or project not found")
    chat.project_id = project_id
    db.commit()
    return {"chat_id": chat_id, "project_id": project_id}
