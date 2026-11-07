from __future__ import annotations

import math
import re
from contextlib import contextmanager
from typing import Any

from app.database import SessionLocal
from app.documents.text_splitter import split_text
from app.models import DocumentEmbedding
from app.services.embedding_provider import EmbeddingProvider
from app.services.reranker import rerank_results

_embedding_provider = EmbeddingProvider()


@contextmanager
def _session_scope(session=None):
    if session is not None:
        yield session
        return
    with SessionLocal() as owned_session:
        yield owned_session
        owned_session.commit()


class SearchResults(list):
    """List-compatible search result with convenient text semantics."""

    def text(self) -> str:
        return "\n\n".join(str(item.get("text", "")) if isinstance(item, dict) else str(item) for item in self)

    def lower(self) -> str:
        return self.text().lower()

    def __contains__(self, item) -> bool:
        if isinstance(item, str):
            return item in self.text()
        return super().__contains__(item)


class _DatabaseCollection:
    """Small durable vector index using Falcon's authoritative database.

    It intentionally favors a dependency-free, tenant-scoped correctness
    baseline over an unpatched embedded vector server. A dedicated managed
    vector provider can replace this adapter when scale requires it.
    """

    def count(self):
        with SessionLocal() as db:
            return db.query(DocumentEmbedding).count()

    def add(self, *, ids, embeddings, documents, metadatas, session=None):
        with _session_scope(session) as db:
            for identifier, document, metadata, embedding in zip(ids, documents, metadatas, embeddings):
                row = db.get(DocumentEmbedding, identifier)
                if row is None:
                    row = DocumentEmbedding(id=identifier)
                    db.add(row)
                row.username = str(metadata["username"])
                row.document_id = str(metadata["document"])
                row.chunk_index = int(metadata["chunk"])
                row.text_content = str(document)
                row.metadata_json = dict(metadata)
                row.embedding = [float(value) for value in embedding]

    def get(self, where=None):
        with SessionLocal() as db:
            query = db.query(DocumentEmbedding)
            if where and "username" in where:
                query = query.filter(DocumentEmbedding.username == str(where["username"]))
            if where and "document" in where:
                query = query.filter(DocumentEmbedding.document_id == str(where["document"]))
            rows = query.order_by(DocumentEmbedding.id).all()
            return {
                "documents": [row.text_content for row in rows],
                "metadatas": [row.metadata_json for row in rows],
            }

    def delete(self, *, where=None, session=None):
        if not where:
            return
        with _session_scope(session) as db:
            query = db.query(DocumentEmbedding)
            if "username" in where:
                query = query.filter(DocumentEmbedding.username == str(where["username"]))
            if "document" in where:
                query = query.filter(DocumentEmbedding.document_id == str(where["document"]))
            query.delete(synchronize_session=False)

    def query(self, *, query_embeddings, n_results=8, where=None):
        with SessionLocal() as db:
            query = db.query(DocumentEmbedding)
            if where and "username" in where:
                query = query.filter(DocumentEmbedding.username == str(where["username"]))
            if where and "document" in where:
                query = query.filter(DocumentEmbedding.document_id == str(where["document"]))
            rows = query.all()
        q = query_embeddings[0] if query_embeddings else []

        def cosine(a, b):
            if not a or not b:
                return 0.0
            n = min(len(a), len(b))
            dot = sum(a[i] * b[i] for i in range(n))
            na = math.sqrt(sum(x * x for x in a[:n]))
            nb = math.sqrt(sum(x * x for x in b[:n]))
            return dot / (na * nb) if na and nb else 0.0

        ranked = sorted(rows, key=lambda row: cosine(q, row.embedding), reverse=True)[:n_results]
        return {
            "documents": [[row.text_content for row in ranked]],
            "metadatas": [[row.metadata_json for row in ranked]],
            "distances": [[1 - cosine(q, row.embedding) for row in ranked]],
        }


collection = _DatabaseCollection()


def _normalize_document(document: Any) -> dict:
    if isinstance(document, str):
        return {"type": "text", "content": document, "metadata": {}}
    if not isinstance(document, dict):
        raise TypeError("Document must be a string or dictionary.")
    document_type = str(document.get("type", "text") or "text").lower()
    metadata = document.get("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}
    if document_type == "pdf":
        text = "\n\n".join(page.get("text", "") for page in document.get("pages", []) if isinstance(page, dict))
    elif document_type == "docx":
        text = "\n\n".join(p.get("text", "") for p in document.get("paragraphs", []) if isinstance(p, dict))
    else:
        text = document.get("content", "")
    return {"type": document_type, "content": text or "", "metadata": metadata}


def _document_units(document: Any) -> tuple[str, dict, list[dict]]:
    normalized = _normalize_document(document)
    document_type = normalized["type"]
    metadata = normalized["metadata"]
    if not isinstance(document, dict):
        return document_type, metadata, [{"text": normalized["content"], "page": 0, "section": ""}]
    if document_type == "pdf":
        return document_type, metadata, [
            {"text": str(page.get("text", "")), "page": page.get("page", 0), "section": ""}
            for page in document.get("pages", [])
            if isinstance(page, dict)
        ]
    if document_type == "docx":
        return document_type, metadata, [
            {
                "text": str(paragraph.get("text", "")),
                "page": 0,
                "section": f"paragraph {paragraph.get('paragraph', index)}",
            }
            for index, paragraph in enumerate(document.get("paragraphs", []), start=1)
            if isinstance(paragraph, dict)
        ]
    if document_type == "csv":
        return document_type, metadata, [
            {
                "text": str(row.get("text", "")),
                "page": 0,
                "section": f"row {row.get('row', index)}",
            }
            for index, row in enumerate(document.get("rows", []), start=1)
            if isinstance(row, dict)
        ]
    return document_type, metadata, [{"text": normalized["content"], "page": 0, "section": ""}]


def add_document(username: str, document_id: str, document: Any, *, session=None):
    document_type, metadata, units = _document_units(document)
    if not any(unit["text"].strip() for unit in units):
        return {"success": False, "document_id": document_id, "chunks": 0, "error": "Document contains no text."}
    title = metadata.get("title") or document_id
    added = 0
    ids = []
    embeddings = []
    documents = []
    metadatas = []
    for unit in units:
        for chunk in split_text(unit["text"]):
            if not chunk.strip():
                continue
            embedding = _embedding_provider.embed(chunk)
            ids.append(f"{username}_{document_id}_{added}")
            embeddings.append(embedding)
            documents.append(chunk)
            metadatas.append({
                "username": username,
                "document": document_id,
                "chunk": added,
                "title": title,
                "type": document_type,
                "source": "upload",
                "page": unit.get("page", 0),
                "section": unit.get("section", ""),
            })
            added += 1
    if not added:
        return {"success": False, "document_id": document_id, "chunks": 0, "error": "Document produced no chunks."}
    collection.delete(where={"username": username, "document": document_id}, session=session)
    collection.add(
        ids=ids,
        embeddings=embeddings,
        documents=documents,
        metadatas=metadatas,
        session=session,
    )
    return {"success": True, "document_id": document_id, "chunks": added}


def delete_document_index(username: str, document_id: str, *, session=None) -> None:
    collection.delete(where={"username": username, "document": document_id}, session=session)


def search_documents(
    username: str,
    query: str,
    n_results: int = 8,
    document_ids: list[str] | tuple[str, ...] | None = None,
) -> SearchResults:
    if not str(query or "").strip():
        return SearchResults()
    if document_ids is not None and not any(str(item).strip() for item in document_ids):
        return SearchResults()
    embedding = _embedding_provider.embed(query)
    selected = {str(item) for item in (document_ids or []) if str(item).strip()}
    results = collection.query(
        query_embeddings=[embedding],
        n_results=max(n_results, 100) if selected else n_results,
        where={"username": username},
    )
    docs = (results.get("documents") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    output = SearchResults()
    for doc, distance, metadata in zip(docs, distances, metas):
        if selected and str((metadata or {}).get("document")) not in selected:
            continue
        score = max(0.0, round((1 - float(distance) / 2) * 100, 2))
        output.append(
            {
                "text": doc,
                "metadata": metadata or {},
                "distance": float(distance),
                "score": score,
            }
        )
    return SearchResults(output[:n_results])


def keyword_search(
    username: str,
    query: str,
    document_ids: list[str] | tuple[str, ...] | None = None,
):
    query = str(query or "").strip().lower()
    if not query:
        return []
    if document_ids is not None and not any(str(item).strip() for item in document_ids):
        return []
    results = collection.get(where={"username": username})
    docs = results.get("documents", [])
    metas = results.get("metadatas", [])
    selected = {str(item) for item in (document_ids or []) if str(item).strip()}
    words = [w for w in re.split(r"\W+", query) if w]
    matches = []
    for doc, meta in zip(docs, metas):
        if selected and str((meta or {}).get("document")) not in selected:
            continue
        text = doc.lower()
        score = sum(1 for w in words if w in text)
        if score:
            matches.append({"text": doc, "metadata": meta or {}, "keyword_score": score})
    return sorted(matches, key=lambda x: x["keyword_score"], reverse=True)[:8]


def hybrid_search(
    username: str,
    query: str,
    document_ids: list[str] | tuple[str, ...] | None = None,
):
    if not str(query or "").strip():
        return []
    vector_results = search_documents(username, query, document_ids=document_ids)
    keyword_results = keyword_search(username, query, document_ids=document_ids)
    merged = {}
    for result in vector_results:
        merged[result["text"]] = {**result, "final_score": result.get("score", 0) * 0.7}
    for result in keyword_results:
        text = result["text"]
        bonus = result.get("keyword_score", 0) * 3
        if text in merged:
            merged[text]["final_score"] += bonus
        else:
            merged[text] = {**result, "final_score": bonus}
    return rerank_results(query, sorted(merged.values(), key=lambda x: x.get("final_score", 0), reverse=True))
