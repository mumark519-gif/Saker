import { useEffect, useRef, useState } from "react";
import { workApi, type FileEntry, type Project } from "./api";

const MAX_BYTES = 1_000_000;

export default function FilesView({ project, embedded = false }: { project: Project; embedded?: boolean }) {
  const [files, setFiles] = useState<FileEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  const load = () => workApi.files(project.id).then(setFiles).catch(e => { setFiles((f) => f ?? []); setError(e instanceof Error ? e.message : "Could not load files."); });
  useEffect(() => { void load(); }, [project.id]);

  async function add(list: FileList | null) {
    if (!list?.length) return;
    setError(null); setNotice(null);
    for (const file of Array.from(list)) {
      if (file.size > MAX_BYTES) { setError(`${file.name} is larger than 1 MB. Add a smaller text file.`); continue; }
      try {
        await workApi.writeFile(project.id, file.name.replace(/[^\w.\- ]+/g, "_"), await file.text());
        setNotice(`Added ${file.name}.`);
      } catch (e) { setError(`${file.name}: ${e instanceof Error ? e.message : "upload failed"}`); }
    }
    void load();
  }

  const shown = (files ?? []).filter(f => f.type === "file");
  return (
    <div className={embedded ? "sk-embedded" : "fw-page"}>
      <header className={embedded ? "sk-section-head" : "fw-page-head"}>
        {embedded ? <h2 className="fw-section-title">Files in {project.name}</h2> : <h1>Files</h1>}
        <button className="fw-btn fw-btn-primary" onClick={() => picker.current?.click()}>Add files</button>
        <input ref={picker} type="file" multiple hidden accept=".txt,.md,.csv,.json,.html,.xml,.yaml,.yml"
               onChange={e => { void add(e.target.files); e.target.value = ""; }} />
      </header>
      <p className="fw-lede">Saker can read, edit and upload these files while it works in <strong>{project.name}</strong>. Text files up to 1 MB.</p>
      {notice && <p className="fw-banner" role="status">{notice}</p>}
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      <div className="fw-drop" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); void add(e.dataTransfer.files); }}>
        {files === null ? "Loading files…" : shown.length === 0 ? "Drop text files here, or use Add files." : (
          <ul className="fw-files">{shown.map(f => (
            <li key={f.path}><span>{f.path}</span><span>{formatBytes(f.size_bytes)}</span></li>))}
          </ul>)}
      </div>
    </div>
  );
}

function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
