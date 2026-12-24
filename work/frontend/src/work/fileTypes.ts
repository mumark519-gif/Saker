// What you can attach to a message, in one place: the picker's accept list, the check before uploading,
// and the icon each file gets. Keep in step with SUPPORTED_EXTENSIONS in app/services/document_service.py.

export const DOCUMENT_TYPES = [".pdf", ".docx", ".xlsx", ".pptx", ".csv", ".tsv"];
export const TEXT_TYPES = [
  ".txt", ".md", ".json", ".html", ".htm", ".xml", ".yaml", ".yml", ".log", ".ini", ".toml", ".rtf",
  ".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".scss", ".sql", ".sh", ".java", ".kt", ".swift", ".go", ".rs",
  ".rb", ".php", ".c", ".h", ".cpp", ".hpp", ".cs", ".r", ".ipynb", ".svg",
];
export const PHOTO_TYPES = [".png", ".jpg", ".jpeg", ".webp"];
export const MEDIA_TYPES = [".gif", ".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"];

export const ACCEPT = [...DOCUMENT_TYPES, ...TEXT_TYPES, ...PHOTO_TYPES, ...MEDIA_TYPES].join(",");

export type FileLook = "pdf" | "sheet" | "slides" | "code" | "doc";

export function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
}

export function canAttach(name: string): boolean {
  const ext = extensionOf(name);
  return !!ext && ACCEPT.split(",").includes(ext);
}

/** A short, plain reason shown on the file's chip when Saker can't open it, before any upload starts. */
export function cantAttachReason(name: string): string {
  const ext = extensionOf(name);
  if (ext === ".doc" || ext === ".xls" || ext === ".ppt") {
    return `Save it as ${ext === ".doc" ? ".docx" : ext === ".xls" ? ".xlsx" : ".pptx"} and attach it again`;
  }
  if (ext === ".zip" || ext === ".rar" || ext === ".7z") return "Unzip it and attach the files inside";
  if (ext === ".heic") return "Save the photo as JPEG and attach it again";
  return ext ? `Saker can't open ${ext} files yet` : "Saker can't tell what kind of file this is";
}

export function fileLook(name: string): FileLook {
  const ext = extensionOf(name);
  if (ext === ".pdf") return "pdf";
  if ([".xlsx", ".csv", ".tsv"].includes(ext)) return "sheet";
  if (ext === ".pptx") return "slides";
  if (TEXT_TYPES.includes(ext) && ![".txt", ".md", ".rtf", ".log"].includes(ext)) return "code";
  return "doc";
}
