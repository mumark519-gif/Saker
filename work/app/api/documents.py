from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import DocumentFile
from app.services.document_service import (
    attach_document_to_chat,
    delete_user_document,
    get_user_document,
    list_chat_documents,
    list_user_documents,
    reindex_user_document,
    update_document_scope,
    upload_document_file,
)
from app.services.vector_service import hybrid_search

router = APIRouter()


class DocumentResponse(BaseModel):
    id: str
    project_id: str | None = None
    folder: str = ""
    filename: str
    content_type: str | None = None
    extension: str
    size_bytes: int
    status: str
    error: str | None = None
    extracted_characters: int
    page_count: int | None = None
    metadata: dict[str, Any]
    index_revision: int = 1
    indexed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AttachDocumentRequest(BaseModel):
    document_id: str


class AttachDocumentResponse(BaseModel):
    chat_id: int
    document_id: str
    attached: bool = True


class DocumentScopeRequest(BaseModel):
    project_id: str | None = None
    folder: str = Field(default="", max_length=200)


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2_000)
    project_id: str | None = None
    folder: str | None = Field(default=None, max_length=200)
    document_ids: list[str] | None = Field(default=None, max_length=100)


def serialize_document(document: DocumentFile) -> DocumentResponse:
    return DocumentResponse(
        id=document.id,
        project_id=document.project_id,
        folder=document.folder or "",
        filename=document.original_filename,
        content_type=document.content_type,
        extension=document.extension,
        size_bytes=int(document.size_bytes or 0),
        status=document.status,
        error=document.error,
        extracted_characters=int(document.extracted_characters or 0),
        page_count=document.page_count,
        metadata=document.metadata_json or {},
        index_revision=int(document.index_revision or 1),
        indexed_at=document.indexed_at,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


@router.post("/files", response_model=DocumentResponse)
def upload_file(
    file: UploadFile = File(...),
    project_id: str | None = Query(default=None),
    folder: str = Query(default="", max_length=200),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = upload_document_file(db=db, username=current_user, file=file, project_id=project_id, folder=folder)
    return serialize_document(document)


@router.post("/upload")
def upload_document(
    file: UploadFile = File(...),
    project_id: str | None = Query(default=None),
    folder: str = Query(default="", max_length=200),
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = upload_document_file(db=db, username=current_user, file=file, project_id=project_id, folder=folder)
    return {
        "message": "File uploaded and indexed successfully",
        "id": document.id,
        "filename": document.original_filename,
        "characters": document.extracted_characters,
        "status": document.status,
    }


@router.get("/files", response_model=list[DocumentResponse])
def list_files(
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return [serialize_document(document) for document in list_user_documents(db, current_user)]


@router.get("/files/{document_id}", response_model=DocumentResponse)
def get_file(
    document_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_document(get_user_document(db, current_user, document_id))


@router.patch("/files/{document_id}/scope", response_model=DocumentResponse)
def update_file_scope(
    document_id: str,
    request: DocumentScopeRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_document(
        update_document_scope(
            db,
            current_user,
            document_id,
            project_id=request.project_id,
            folder=request.folder,
        )
    )


@router.post("/files/{document_id}/reindex", response_model=DocumentResponse)
def reindex_file(
    document_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return serialize_document(reindex_user_document(db, current_user, document_id))


@router.post("/knowledge/search")
def search_knowledge(
    request: KnowledgeSearchRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(DocumentFile).filter(
        DocumentFile.username == current_user,
        DocumentFile.status == "processed",
    )
    if request.project_id is not None:
        query = query.filter(DocumentFile.project_id == request.project_id)
    if request.folder is not None:
        query = query.filter(DocumentFile.folder == request.folder.strip().strip("/"))
    if request.document_ids is not None:
        query = query.filter(DocumentFile.id.in_(request.document_ids))
    documents = query.all()
    document_map = {document.id: document for document in documents}
    matches = hybrid_search(current_user, request.query, document_ids=list(document_map))
    results = []
    for match in matches:
        metadata = match.get("metadata") or {}
        document = document_map.get(str(metadata.get("document")))
        if not document:
            continue
        results.append(
            {
                "text": match.get("text", ""),
                "score": max(0, min(100, float(match.get("final_score", match.get("score", 0)) or 0))),
                "citation": {
                    "document_id": document.id,
                    "filename": document.original_filename,
                    "page": metadata.get("page"),
                    "section": metadata.get("section"),
                    "chunk": metadata.get("chunk"),
                    "index_revision": document.index_revision,
                },
            }
        )
    return {"query": request.query, "scope_count": len(document_map), "results": results}


@router.delete("/files/{document_id}")
def delete_file(
    document_id: str,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delete_user_document(db, current_user, document_id)
    return {"message": "File deleted successfully"}


@router.post("/chats/{chat_id}/files", response_model=AttachDocumentResponse)
def attach_file_to_chat(
    chat_id: int,
    request: AttachDocumentRequest,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    attach_document_to_chat(
        db=db,
        username=current_user,
        chat_id=chat_id,
        document_id=request.document_id,
    )
    return AttachDocumentResponse(chat_id=chat_id, document_id=request.document_id)


@router.get("/chats/{chat_id}/files", response_model=list[DocumentResponse])
def get_chat_files(
    chat_id: int,
    current_user: str = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return [serialize_document(document) for document in list_chat_documents(db, current_user, chat_id)]
