import { useEffect, useState } from "react";
import * as monaco from "monaco-editor";
import { FileWarning, Loader2, Minus, Plus } from "lucide-react";
import ChatMarkdown from "../components/ChatMarkdown";
import { api } from "../lib/api";
import { modelOf } from "./models";

/** A Markdown file as people will read it, following what's typed. */
export function MarkdownPreview({ path }: { path: string }) {
  const [text, setText] = useState(() => modelOf(monaco, path)?.getValue() || "");
  useEffect(() => {
    const m = modelOf(monaco, path);
    if (!m) return;
    setText(m.getValue());
    let timer = 0;
    const sub = m.onDidChangeContent(() => { window.clearTimeout(timer); timer = window.setTimeout(() => setText(m.getValue()), 150); });
    return () => { window.clearTimeout(timer); sub.dispose(); };
  }, [path]);
  return <div className="kmd"><div className="kmd-page"><ChatMarkdown text={text.replace(/^---\n[\s\S]*?\n---\n/, "")} /></div></div>;
}

export const IMAGE = /\.(png|jpe?g|gif|webp|ico|bmp|avif)$/i;
export const BINARY = /\.(pdf|zip|gz|tar|7z|rar|exe|dll|so|dylib|bin|wasm|woff2?|ttf|otf|eot|mp[34]|mov|avi|mkv|webm|wav|ogg|flac|psd|sqlite|db|class|jar|pyc|o|a|docx?|xlsx?|pptx?)$/i;

export function ImagePreview({ projectId, path }: { projectId: string; path: string }) {
  const [src, setSrc] = useState("");
  const [error, setError] = useState("");
  const [size, setSize] = useState("");
  const [zoom, setZoom] = useState(0); // 0 fits the pane
  useEffect(() => {
    let url = "", gone = false;
    setSrc(""); setError("");
    void api.rawFile(projectId, path).then((blob) => {
      if (gone) return;
      url = URL.createObjectURL(blob);
      setSrc(url);
      setSize(blob.size > 1e6 ? `${(blob.size / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(blob.size / 1000))} KB`);
    }).catch((e) => setError(e instanceof Error ? e.message : "Couldn't open this picture."));
    return () => { gone = true; if (url) URL.revokeObjectURL(url); };
  }, [projectId, path]);
  const [dims, setDims] = useState("");
  if (error) return <div className="kimg-none"><FileWarning size={20} />{error}</div>;
  return (
    <div className="kimg">
      <div className="kimg-stage" data-fit={zoom === 0 || undefined}>
        {src ? <img src={src} alt={path.split("/").pop()} style={zoom ? { width: `${zoom * 100}%`, maxWidth: "none" } : undefined} onLoad={(e) => setDims(`${e.currentTarget.naturalWidth} × ${e.currentTarget.naturalHeight}`)} /> : <Loader2 className="kx-spin" size={18} />}
      </div>
      <div className="kimg-bar">
        <span>{[dims, size].filter(Boolean).join(" · ")}</span><span className="grow" />
        <button type="button" className="kicon" aria-label="Smaller" onClick={() => setZoom((z) => Math.max(0.1, (z || 1) / 1.25))}><Minus size={13} /></button>
        <button type="button" className="ksc-link" onClick={() => setZoom(0)}>{zoom ? `${Math.round(zoom * 100)}%` : "Fit"}</button>
        <button type="button" className="kicon" aria-label="Larger" onClick={() => setZoom((z) => Math.min(10, (z || 1) * 1.25))}><Plus size={13} /></button>
      </div>
    </div>
  );
}
