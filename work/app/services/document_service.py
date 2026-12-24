from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.documents.csv_loader import load_csv
from app.documents.docx_loader import load_docx
from app.documents.pdf_loader import load_pdf
from app.documents.pptx_loader import load_pptx
from app.documents.txt_loader import load_txt
from app.documents.xlsx_loader import load_xlsx
from app.models import AuditLogRecord, Chat, ChatDocumentAttachment, DocumentFile, Project
from app.services.vector_service import add_document, delete_document_index

log = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
# Videos, audio and GIFs are kept as they are (no text to index); Saker edits them on its cloud computer.
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | {".gif"}
# Plain-text files read as they are: notes, data, web pages and code.
TEXT_EXTENSIONS = {
    ".txt", ".md", ".json", ".html", ".htm", ".xml", ".yaml", ".yml", ".log", ".ini", ".toml", ".rtf",
    ".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".scss", ".sql", ".sh", ".java", ".kt", ".swift", ".go", ".rs",
    ".rb", ".php", ".c", ".h", ".cpp", ".hpp", ".cs", ".r", ".ipynb", ".svg",
}
TABLE_EXTENSIONS = {".csv", ".tsv"}
OFFICE_EXTENSIONS = {".docx", ".xlsx", ".pptx"}
SUPPORTED_EXTENSIONS = ({".pdf"} | OFFICE_EXTENSIONS | TABLE_EXTENSIONS | TEXT_EXTENSIONS | IMAGE_EXTENSIONS
                        | MEDIA_EXTENSIONS)
SUPPORTED_CONTENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/json", "application/xml", "application/x-yaml", "application/yaml", "application/javascript",
    "application/x-javascript", "application/typescript", "application/x-sh", "application/sql", "application/rtf",
    "application/x-ipynb+json", "application/toml", "image/svg+xml", "text/tab-separated-values",
    "text/plain",
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/markdown",
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "video/mp4", "video/quicktime", "video/x-m4v", "video/webm", "video/x-matroska", "video/x-msvideo", "video/avi",
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/wave", "audio/mp4", "audio/x-m4a", "audio/aac",
    "audio/ogg", "audio/flac", "audio/x-flac",
    "application/octet-stream",
}


def media_kind(extension: str) -> str | None:
    ext = (extension or "").lower()
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext == ".gif":
        return "gif"
    return None


def _upload_limit(filename: str) -> int:
    """Videos and audio may be much larger than documents."""
    return int(settings.max_media_upload_bytes if media_kind(Path(filename).suffix) else settings.max_upload_bytes)


@dataclass(frozen=True)
class StoredObject:
    key: str
    filename: str
    path: str
    size_bytes: int
    sha256: str


class FileStorage:
    def save_upload(self, *, upload: UploadFile, key: str, filename: str) -> StoredObject:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def path_for(self, key: str) -> str:
        raise NotImplementedError

    def local_path(self, key: str) -> str:
        """A file on this server's disk with the stored bytes (downloaded first when storage is remote)."""
        return self.path_for(key)


class LocalFileStorage(FileStorage):
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        root = self.root.resolve()
        if root not in candidate.parents and candidate != root:
            raise ValueError("Invalid storage key.")
        return candidate

    def save_upload(self, *, upload: UploadFile, key: str, filename: str) -> StoredObject:
        # Saved at <key>/<filename>, exactly where the returned key says (files from before this fix sit one level up).
        target_dir = self._resolve(key)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / filename
        max_bytes = _upload_limit(filename)
        size = 0
        digest = hashlib.sha256()

        with open(target, "wb") as buffer:
            while True:
                chunk = upload.file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    buffer.close()
                    target.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail=f"That file is too large. The limit is {max_bytes // (1024 * 1024)} MB.",
                    )
                digest.update(chunk)
                buffer.write(chunk)

        return StoredObject(
            key=str(Path(key) / filename).replace("\\", "/"),
            filename=filename,
            path=str(target),
            size_bytes=size,
            sha256=digest.hexdigest(),
        )

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        path.unlink(missing_ok=True)
        (path.parent.parent / path.name).unlink(missing_ok=True)  # where uploads were saved before the storage-key fix

    def path_for(self, key: str) -> str:
        return str(self._resolve(key))

    def local_path(self, key: str) -> str:
        path = self._resolve(key)
        if not path.exists():
            legacy = path.parent.parent / path.name  # uploads saved before the storage-key fix
            if legacy.exists():
                return str(legacy)
        return str(path)


class S3FileStorage(FileStorage):
    def __init__(self, bucket: str, prefix: str = "falcon", region: str = "us-east-1"):
        import boto3

        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.client = boto3.client("s3", region_name=region)

    def _key(self, key):
        return f"{self.prefix}/{key}".strip("/")

    def save_upload(self, *, upload: UploadFile, key: str, filename: str) -> StoredObject:
        import hashlib
        import tempfile

        raw = upload.file.read()
        max_bytes = _upload_limit(filename)
        if len(raw) > max_bytes:
            raise HTTPException(413, f"That file is too large. The limit is {max_bytes // (1024 * 1024)} MB.")
        digest = hashlib.sha256(raw).hexdigest()
        object_key = self._key(f"{key}/{filename}")
        self.client.put_object(
            Bucket=self.bucket, Key=object_key, Body=raw, ContentType=upload.content_type or "application/octet-stream"
        )
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=Path(filename).suffix)
        tmp.write(raw)
        tmp.close()
        return StoredObject(key=object_key, filename=filename, path=tmp.name, size_bytes=len(raw), sha256=digest)

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def path_for(self, key):
        return key

    def local_path(self, key: str) -> str:
        import tempfile

        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=Path(key).suffix)
        tmp.close()
        self.client.download_file(self.bucket, key, tmp.name)
        return tmp.name


def get_storage() -> FileStorage:
    backend = str(settings.file_storage_backend).lower()
    if backend == "local":
        return LocalFileStorage(settings.file_storage_path)
    if backend == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("FALCON_S3_BUCKET is required for S3 storage")
        return S3FileStorage(settings.s3_bucket, settings.s3_prefix, settings.aws_region)
    raise RuntimeError(f"Unsupported file storage backend: {backend}")


def _extension(filename: str) -> str:
    return Path(filename or "").suffix.lower()


def validate_upload(file: UploadFile) -> str:
    extension = _extension(file.filename or "")
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=("Saker can't open that kind of file yet. Attach a document (PDF, Word, Excel, PowerPoint, CSV, "
                    "text, Markdown, JSON, HTML or code), a photo (PNG, JPEG, WebP, GIF), a video (MP4, MOV, WebM, MKV) "
                    "or audio (MP3, WAV, M4A)."),
        )

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if extension in TEXT_EXTENSIONS | TABLE_EXTENSIONS and content_type.startswith("text/"):
        return extension  # browsers label code and data files many ways (text/x-python, text/x-go, ...)
    if content_type and content_type not in SUPPORTED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported content type for this file.",
        )

    return extension


def _describe_image(filepath: str) -> str:
    """Photos become searchable text: a vision model describes them, including any visible text."""
    from app.capabilities.vision import VisionCapability

    try:
        return VisionCapability().describe(
            filepath,
            prompt="Describe this image in detail for someone who can't see it. Transcribe all visible text exactly.",
        )
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Saker couldn't read this photo. Photos need a vision-capable model to be configured.") from exc


def _extract(filepath: str, extension: str) -> Any:
    if extension in IMAGE_EXTENSIONS:
        return _describe_image(filepath)
    if extension in TEXT_EXTENSIONS:
        return load_txt(filepath)
    loaders = {
        ".pdf": load_pdf,
        ".docx": load_docx,
        ".xlsx": load_xlsx,
        ".pptx": load_pptx,
        ".csv": load_csv,
        ".tsv": load_csv,
    }
    return loaders[extension](filepath)


def normalize_document_text(document: Any) -> str:
    if isinstance(document, str):
        return document
    if not isinstance(document, dict):
        return ""

    document_type = str(document.get("type", "text") or "text").lower()
    if document_type == "pdf":
        return "\n\n".join(str(page.get("text", "")) for page in document.get("pages", []) if isinstance(page, dict))
    if document_type == "docx":
        return "\n\n".join(
            str(paragraph.get("text", ""))
            for paragraph in document.get("paragraphs", [])
            if isinstance(paragraph, dict)
        )
    if document_type == "csv":
        return "\n".join(str(row.get("text", "")) for row in document.get("rows", []) if isinstance(row, dict))
    return str(document.get("content", ""))


def load_document(filepath: str):
    extension = _extension(filepath)
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {extension or 'unknown'}")
    return _extract(filepath, extension)


def _metadata(document: dict[str, Any], *, sha256: str) -> dict[str, Any]:
    metadata = document.get("metadata") if isinstance(document, dict) else {}
    if not isinstance(metadata, dict):
        metadata = {}
    metadata = dict(metadata)
    metadata["sha256"] = sha256
    return metadata


def _page_count(document: dict[str, Any]) -> int | None:
    if document.get("type") == "pdf":
        return int(document.get("page_count") or 0)
    if document.get("type") == "docx":
        return int(document.get("paragraph_count") or 0)
    if document.get("type") == "pptx":
        return int(document.get("page_count") or 0)
    if document.get("type") == "csv":
        metadata = document.get("metadata") or {}
        return int(metadata.get("row_count") or 0)
    return None


def upload_document_file(
    *,
    db: Session,
    username: str,
    file: UploadFile,
    project_id: str | None = None,
    folder: str = "",
) -> DocumentFile:
    folder = normalize_folder(folder)
    if project_id and not (db.query(Project).filter(Project.id == project_id, Project.username == username).first()):
        raise HTTPException(status_code=404, detail="Project not found.")
    extension = validate_upload(file)
    document_id = uuid.uuid4().hex
    original = Path(file.filename or f"upload{extension}").name
    stored_filename = f"{document_id}{extension}"
    storage_prefix = f"{username}/{document_id}"
    storage = get_storage()

    record = DocumentFile(
        id=document_id,
        username=username,
        project_id=project_id,
        folder=folder,
        original_filename=original,
        stored_filename=stored_filename,
        storage_key=f"{storage_prefix}/{stored_filename}",
        content_type=file.content_type,
        extension=extension,
        size_bytes=0,
        status="processing",
        metadata_json={},
    )
    db.add(record)
    db.commit()

    try:
        stored = storage.save_upload(
            upload=file,
            key=storage_prefix,
            filename=stored_filename,
        )
        kind = media_kind(extension)
        if kind:
            # Nothing to read or index: Saker opens the file itself on its cloud computer when a task needs it.
            record.storage_key = stored.key
            record.size_bytes = stored.size_bytes
            record.text_content = f"[{kind}: {original}]"
            record.extracted_characters = 0
            record.metadata_json = {"media": kind, "sha256": stored.sha256}
            record.status = "processed"
            record.indexed_at = datetime.now(timezone.utc)
            record.error = None
            db.commit()
            db.refresh(record)
            return record
        if extension in IMAGE_EXTENSIONS:
            # The agent looks at the photo itself; a description only makes it findable in search. Without a
            # vision model (or if it fails) the photo is still attached.
            try:
                description = _describe_image(stored.path)
            except Exception:  # noqa: BLE001
                log.info("no description for photo %s; attaching it anyway", document_id, exc_info=True)
                description = ""
            indexed = bool(description.strip()) and add_document(
                username=username, document_id=document_id, document=description, session=db).get("success")
            record.storage_key = stored.key
            record.size_bytes = stored.size_bytes
            record.text_content = description.strip() or f"[photo: {original}]"
            record.extracted_characters = len(description.strip())
            record.metadata_json = {"photo": True, "sha256": stored.sha256, "described": bool(indexed)}
            record.status = "processed"
            record.indexed_at = datetime.now(timezone.utc)
            record.error = None
            db.commit()
            db.refresh(record)
            return record
        extracted = _extract(stored.path, extension)
        text = normalize_document_text(extracted)

        if not text.strip() and extension == ".pdf" and int(extracted.get("page_count") or 0) > 0:
            # A scanned PDF (photos of pages, no text layer): keep it; Saker reads its pages as pictures in a task.
            pages = int(extracted.get("page_count") or 0)
            record.storage_key = stored.key
            record.size_bytes = stored.size_bytes
            record.text_content = f"[scanned PDF, {pages} page{'s' if pages != 1 else ''}: {original}]"
            record.extracted_characters = 0
            record.page_count = pages
            record.metadata_json = {**_metadata(extracted, sha256=stored.sha256), "scanned": True}
            record.status = "processed"
            record.indexed_at = datetime.now(timezone.utc)
            record.error = None
            db.commit()
            db.refresh(record)
            return record
        if not text.strip():
            raise ValueError("This file has no text Saker can read.")

        index_result = add_document(
            username=username,
            document_id=document_id,
            document=extracted,
            session=db,
        )
        if not index_result.get("success"):
            raise ValueError(str(index_result.get("error") or "Document indexing failed."))

        record.storage_key = stored.key
        record.size_bytes = stored.size_bytes
        record.text_content = text
        record.extracted_characters = len(text)
        record.page_count = _page_count(extracted)
        record.metadata_json = _metadata(extracted, sha256=stored.sha256)
        record.status = "processed"
        record.indexed_at = datetime.now(timezone.utc)
        record.error = None
        db.commit()
        db.refresh(record)
        return record

    except HTTPException:
        record.status = "failed"
        record.error = "Upload failed."
        db.commit()
        raise
    except Exception as exc:
        record.status = "failed"
        record.error = str(exc)
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def list_user_documents(db: Session, username: str) -> list[DocumentFile]:
    return (
        db.query(DocumentFile).filter(DocumentFile.username == username).order_by(DocumentFile.created_at.desc()).all()
    )


def get_user_document(db: Session, username: str, document_id: str) -> DocumentFile:
    document = (
        db.query(DocumentFile)
        .filter(
            DocumentFile.id == document_id,
            DocumentFile.username == username,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    return document


def delete_user_document(db: Session, username: str, document_id: str) -> None:
    document = get_user_document(db, username, document_id)
    db.query(ChatDocumentAttachment).filter(
        ChatDocumentAttachment.username == username,
        ChatDocumentAttachment.document_id == document_id,
    ).delete()
    delete_document_index(username, document_id, session=db)
    db.add(
        AuditLogRecord(
            username=username,
            event="knowledge.document.deleted",
            details={"document_id": document_id},
        )
    )
    db.delete(document)
    db.commit()
    try:
        get_storage().delete(document.storage_key)
    except Exception:
        pass


def normalize_folder(folder: str | None) -> str:
    value = str(folder or "").strip().replace("\\", "/").strip("/")
    if len(value) > 200 or any(part in {"", ".", ".."} for part in value.split("/") if value):
        raise HTTPException(status_code=422, detail="Folder must be a safe relative path.")
    if any(ord(character) < 32 for character in value):
        raise HTTPException(status_code=422, detail="Folder contains invalid characters.")
    return value


def update_document_scope(
    db: Session,
    username: str,
    document_id: str,
    *,
    project_id: str | None,
    folder: str,
) -> DocumentFile:
    document = get_user_document(db, username, document_id)
    if project_id and not (db.query(Project).filter(Project.id == project_id, Project.username == username).first()):
        raise HTTPException(status_code=404, detail="Project not found.")
    document.project_id = project_id
    document.folder = normalize_folder(folder)
    document.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLogRecord(
            username=username,
            event="knowledge.document.scope_updated",
            details={"document_id": document.id, "project_id": project_id, "folder": document.folder},
        )
    )
    db.commit()
    db.refresh(document)
    return document


def reindex_user_document(db: Session, username: str, document_id: str) -> DocumentFile:
    document = get_user_document(db, username, document_id)
    if not document.text_content or document.status != "processed":
        raise HTTPException(status_code=409, detail="Document has no processed text to index.")
    delete_document_index(username, document.id, session=db)
    result = add_document(
        username,
        document.id,
        {
            "type": "text",
            "content": document.text_content,
            "metadata": {"title": document.original_filename},
        },
        session=db,
    )
    if not result.get("success"):
        raise HTTPException(status_code=422, detail="Document re-indexing failed.")
    document.index_revision = int(document.index_revision or 0) + 1
    document.indexed_at = datetime.now(timezone.utc)
    document.updated_at = document.indexed_at
    db.add(
        AuditLogRecord(
            username=username,
            event="knowledge.document.reindexed",
            details={"document_id": document.id, "index_revision": document.index_revision},
        )
    )
    db.commit()
    db.refresh(document)
    return document


def attach_document_to_chat(
    *,
    db: Session,
    username: str,
    chat_id: int,
    document_id: str,
) -> ChatDocumentAttachment:
    chat = db.query(Chat).filter(Chat.id == chat_id, Chat.username == username).first()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")

    document = get_user_document(db, username, document_id)
    if document.status != "processed":
        raise HTTPException(status_code=409, detail="Document is not processed yet.")

    existing = (
        db.query(ChatDocumentAttachment)
        .filter(
            ChatDocumentAttachment.username == username,
            ChatDocumentAttachment.chat_id == chat_id,
            ChatDocumentAttachment.document_id == document_id,
        )
        .first()
    )
    if existing:
        return existing

    attachment = ChatDocumentAttachment(
        username=username,
        chat_id=chat_id,
        document_id=document_id,
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment


def list_chat_documents(db: Session, username: str, chat_id: int) -> list[DocumentFile]:
    chat = db.query(Chat).filter(Chat.id == chat_id, Chat.username == username).first()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")

    return (
        db.query(DocumentFile)
        .join(ChatDocumentAttachment, ChatDocumentAttachment.document_id == DocumentFile.id)
        .filter(
            ChatDocumentAttachment.username == username,
            ChatDocumentAttachment.chat_id == chat_id,
            DocumentFile.username == username,
        )
        .order_by(ChatDocumentAttachment.created_at.desc())
        .all()
    )


def attached_document_context(db: Session, username: str, chat_id: int) -> list[dict[str, Any]]:
    documents = list_chat_documents(db, username, chat_id)
    context: list[dict[str, Any]] = []

    for document in documents:
        if document.status != "processed" or not document.text_content:
            continue
        context.append(
            {
                "document_id": document.id,
                "filename": document.original_filename,
                "text": document.text_content[:12000],
                "characters": document.extracted_characters,
            }
        )

    return context
