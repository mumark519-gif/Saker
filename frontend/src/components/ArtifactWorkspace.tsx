import { useEffect, useRef, useState } from "react";
import {
  createEditableArtifact,
  deleteEditableArtifact,
  downloadGeneratedArtifact,
  downloadEditableArtifact,
  getArtifacts,
  generateImageArtifact,
  listEditableArtifacts,
  listEditableArtifactVersions,
  restoreEditableArtifact,
  saveEditableArtifact,
  type EditableArtifact,
  type EditableArtifactVersion,
} from "../lib/api";
import { loadArtifactWorkspace } from "../lib/artifactWorkspaceData";
import { createArtifactActionGate } from "../lib/artifactActions";
import { protectDraftUnload } from "../lib/draftUnload";

const emptyDraft = { title:"Untitled document", kind:"document" as EditableArtifact["kind"], content:"# Untitled document\n\nStart writing…" };

export default function ArtifactWorkspace({ initialArtifactId, onRegisterLeaveCheck }: { initialArtifactId?: string; onRegisterLeaveCheck?: (check: (() => Promise<boolean>) | null) => void } = {}) {
  const [items,setItems]=useState<EditableArtifact[]>([]);
  const [generated,setGenerated]=useState<any[]>([]);
  const [selected,setSelected]=useState<EditableArtifact|null>(null);
  const [versions,setVersions]=useState<EditableArtifactVersion[]>([]);
  const [draft,setDraft]=useState(emptyDraft);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const [reload,setReload]=useState(0);
  const [creating,setCreating]=useState(false);
  const [newTitle,setNewTitle]=useState("");
  const [newKind,setNewKind]=useState<EditableArtifact["kind"]>("document");
  const [imagePrompt,setImagePrompt]=useState("");
  const [imageSize,setImageSize]=useState<"1024x1024"|"1536x1024"|"1024x1536">("1024x1024");
  const [imageQuality,setImageQuality]=useState<"auto"|"low"|"medium"|"high">("auto");
  const gate = useRef<ReturnType<typeof createArtifactActionGate>>();
  if (!gate.current) gate.current = createArtifactActionGate(setBusy, setError);
  const perform = gate.current;
  const dirty = Boolean(selected && (draft.title !== selected.title || draft.content !== selected.content));
  const [discardOpen,setDiscardOpen]=useState(false);
  const discardResolver=useRef<((value:boolean)=>void)|null>(null);
  const keepButton=useRef<HTMLButtonElement>(null);
  const discardButton=useRef<HTMLButtonElement>(null);
  const discardTrigger=useRef<HTMLElement|null>(null);
  const allowDiscard = async () => {
    if (!dirty) return true;
    if (discardResolver.current) return false;
    discardTrigger.current=document.activeElement instanceof HTMLElement?document.activeElement:null;
    setDiscardOpen(true);
    return new Promise<boolean>(resolve=>{discardResolver.current=resolve;});
  };
  const resolveDiscard=(discard:boolean)=>{
    const resolve=discardResolver.current;discardResolver.current=null;setDiscardOpen(false);resolve?.(discard);
    if(!discard)requestAnimationFrame(()=>discardTrigger.current?.focus());
  };
  useEffect(()=>{if(discardOpen)keepButton.current?.focus();},[discardOpen]);
  useEffect(()=>()=>{discardResolver.current?.(false);discardResolver.current=null;},[]);
  const leaveCheck = useRef(allowDiscard);
  leaveCheck.current = allowDiscard;
  useEffect(() => {
    onRegisterLeaveCheck?.(dirty ? () => leaveCheck.current() : null);
    return () => onRegisterLeaveCheck?.(null);
  }, [onRegisterLeaveCheck,dirty]);
  useEffect(() => {
    if (dirty) return protectDraftUnload(window);
  }, [dirty]);

  async function refresh() { const [editable,files]=await Promise.all([listEditableArtifacts(),getArtifacts()]); setItems(editable); setGenerated(files); return editable; }
  useEffect(()=>{
    let cancelled = false;
    setBusy(true);
    setError(null);
    void loadArtifactWorkspace(initialArtifactId || selected?.id).then(data => {
      if (cancelled) return;
      setItems(data.items); setGenerated(data.generated);
      if (data.selected) {
        const item = data.selected;
        setSelected(item); setDraft({title:item.title,kind:item.kind,content:item.content}); setVersions(data.versions);
      }
    }).catch(err=>{if (!cancelled) setError(err instanceof Error?err.message:"Could not load artifacts");})
      .finally(()=>{if (!cancelled) setBusy(false);});
    return () => { cancelled = true; };
  },[initialArtifactId,reload]);
  async function open(item:EditableArtifact) {
    const history = await listEditableArtifactVersions(item.id);
    setSelected(item); setDraft({title:item.title,kind:item.kind,content:item.content}); setVersions(history);
  }
  async function create() {
    if (!await allowDiscard()) return;
    const title=newTitle.trim(); if(!title)return;
    await perform(async () => { const item=await createEditableArtifact({title,kind:newKind,content:`# ${title}\n\nStart writing…`,project_id:null}); await open(item); setCreating(false); setNewTitle(""); await refresh(); });
  }
  async function save() { if(!selected)return; await perform(async () => { const item=await saveEditableArtifact(selected.id,{title:draft.title,content:draft.content,project_id:selected.project_id,expected_version:selected.current_version}); await open(item); await refresh(); }); }
  async function generateImage() {
    const prompt=imagePrompt.trim(); if(!prompt)return;
    await perform(async()=>{ await generateImageArtifact(prompt,imageSize,imageQuality); setImagePrompt(""); await refresh(); });
  }

  return <div className="artifact-workspace">
    {error&&<div className="research-error" role="alert">{error}</div>}
    {busy&&<p role="status">Working on Deliverables…</p>}
    {discardOpen&&<div className="command-overlay"><div className="command-palette" role="alertdialog" aria-modal="true" aria-label="Unsaved Deliverable edits" onKeyDown={event=>{
      if(event.key==="Escape"){event.preventDefault();resolveDiscard(false);}
      if(event.key==="Tab"){event.preventDefault();(document.activeElement===keepButton.current?discardButton:keepButton).current?.focus();}
    }}><h2>Unsaved Deliverable edits</h2><p>Discard your unsaved edits and continue? Your saved versions will remain unchanged.</p><div className="panel-actions"><button ref={keepButton} onClick={()=>resolveDiscard(false)}>Keep editing</button><button ref={discardButton} className="danger-button" onClick={()=>resolveDiscard(true)}>Discard edits</button></div></div></div>}
    <div className="panel-actions"><button className="primary-button" disabled={busy} onClick={()=>setCreating(true)}>New editable artifact</button><button disabled={busy} onClick={()=>{void(async()=>{if(await allowDiscard())setReload(value=>value+1);})();}}>Reload Deliverables</button></div>
    {creating && <form aria-label="Create Deliverable" onSubmit={event=>{event.preventDefault();void create();}}>
      <fieldset disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}>
        <label>Deliverable title<input autoFocus required maxLength={200} value={newTitle} onChange={event=>setNewTitle(event.target.value)}/></label>
        <label>Deliverable type<select value={newKind} onChange={event=>setNewKind(event.target.value as EditableArtifact["kind"])}>{(["document","report","memo","code","website"] as const).map(kind=><option key={kind} value={kind}>{kind}</option>)}</select></label>
        <div className="panel-actions"><button className="primary-button" type="submit" disabled={!newTitle.trim()}>Create Deliverable</button><button type="button" onClick={()=>setCreating(false)}>Cancel creation</button></div>
      </fieldset>
    </form>}
    <form aria-label="Generate image" onSubmit={event=>{event.preventDefault();void generateImage();}}>
      <fieldset disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}>
        <label>Image prompt<textarea rows={3} maxLength={10000} value={imagePrompt} onChange={event=>setImagePrompt(event.target.value)} placeholder="Describe the image Falcon should create" /></label>
        <div className="panel-actions">
          <label>Canvas<select aria-label="Image canvas" value={imageSize} onChange={event=>setImageSize(event.target.value as typeof imageSize)}><option value="1024x1024">Square</option><option value="1536x1024">Landscape</option><option value="1024x1536">Portrait</option></select></label>
          <label>Quality<select aria-label="Image quality" value={imageQuality} onChange={event=>setImageQuality(event.target.value as typeof imageQuality)}><option value="auto">Automatic</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
          <button className="primary-button" type="submit" disabled={!imagePrompt.trim()}>{busy?"Generating…":"Generate image"}</button>
        </div>
        <small>Requires a configured image provider. Falcon saves a generated file only after the provider returns successfully.</small>
      </fieldset>
    </form>
    <fieldset disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}>
    <div className="builder-grid">
      <div className="source-list">
        {items.map(item=><button className={`source-row${selected?.id===item.id?" active":""}`} key={item.id} onClick={()=>{void(async()=>{if(await allowDiscard())await perform(()=>open(item));})();}}><span className="source-icon">{item.current_version}</span><div><strong>{item.title}</strong><small>{item.kind} · version {item.current_version}</small></div></button>)}
        {!busy&&!error&&!items.length&&<small>No editable artifacts yet.</small>}
      </div>
      {selected?<div className="wide-field">
        <label>Title<input value={draft.title} onChange={event=>setDraft(current=>({...current,title:event.target.value}))}/><small>{selected.kind} · current version {selected.current_version}</small></label>
        <label>Content<textarea className="large-input" rows={18} value={draft.content} onChange={event=>setDraft(current=>({...current,content:event.target.value}))}/></label>
        <div className="panel-actions"><button className="primary-button" disabled={busy||!draft.title.trim()} onClick={()=>void save()}>{busy?"Saving…":`Save version ${selected.current_version+1}`}</button>{(["md","html","docx"] as const).map(format=><button className="soft-button" key={format} onClick={()=>void perform(()=>downloadEditableArtifact(selected.id,format,selected.title))}>Export {format.toUpperCase()}</button>)}<button className="danger-button" onClick={()=>{if(window.confirm("Delete this Deliverable and its saved versions?"))void perform(async()=>{await deleteEditableArtifact(selected.id);setSelected(null);setVersions([]);setDraft(emptyDraft);await refresh();});}}>Delete</button></div>
        <div className="source-list">{versions.map(version=><div className="source-row" key={version.version}><span className="source-icon">v{version.version}</span><div><strong>Version {version.version}</strong><small>{version.created_at||"Saved"}</small></div>{version.version!==selected.current_version&&<button className="ghost-button" onClick={()=>{void(async()=>{if(await allowDiscard())await perform(async()=>{const restored=await restoreEditableArtifact(selected.id,version.version,selected.current_version);await open(restored);await refresh();});})();}}>Restore as new version</button>}</div>)}</div>
      </div>:<div><strong>Select or create an artifact</strong><p>Edit documents, reports, memos, code or websites with immutable version history.</p></div>}
    </div>
    <div className="artifact-grid">{generated.map((artifact,index)=><article className="artifact-card" key={artifact.artifact_id||index}><div className="artifact-preview"><span>{String(artifact.type||"FILE").toUpperCase()}</span></div><div className="artifact-info"><strong>{artifact.name}</strong><small>{Math.max(1,Math.round(Number(artifact.size_bytes||0)/1024))} KB · generated file</small><button className="ghost-button" onClick={()=>void perform(()=>downloadGeneratedArtifact(String(artifact.name)))}>Download</button></div></article>)}</div>
    </fieldset>
  </div>;
}
