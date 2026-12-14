import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Cloud, Laptop, Plus } from "lucide-react";
import type { Project } from "../lib/api";

/** Where the agent works, like Claude Code's environment switch: Saker's cloud computer, or a folder on your
 *  own computer through Saker Connect. Picking "Your computer" with no folder connected opens Connect a folder. */
export default function RunsOnMenu({ projects, projectId, onSelect }: { projects: Project[]; projectId: string; onSelect: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const current = projects.find((p) => p.id === projectId);
  const local = projects.filter((p) => p.local_path);
  const onComputer = Boolean(current?.local_path);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  const connect = () => { setOpen(false); window.dispatchEvent(new Event("saker:connect-computer")); };
  const cloud = () => {
    setOpen(false);
    if (!onComputer) return;
    const next = projects.find((p) => !p.local_path && !p.parent_project_id);
    onSelect(next ? next.id : "");
  };

  return (
    <div className="sk-menu-anchor" ref={root}>
      <button type="button" className="sk-mode sk-env" aria-haspopup="menu" aria-expanded={open}
              title={onComputer ? "Runs in a folder on your computer" : "Runs on Saker's cloud computer"}
              onClick={() => setOpen((v) => !v)}>
        {onComputer ? <Laptop size={14} /> : <Cloud size={14} />}<span>{onComputer ? "Your computer" : "Cloud"}</span><ChevronDown size={13} />
      </button>
      {open && (
        <div className="sk-menu" role="menu" aria-label="Runs on">
          <p className="sk-menu-head">Runs on</p>
          <button type="button" role="menuitemradio" aria-checked={!onComputer} onClick={cloud}>
            <Cloud size={15} /><span>Cloud<small>Saker's computer. Keeps working when yours is off</small></span>
            {!onComputer && <Check size={14} className="sk-trail sk-model-on" />}
          </button>
          {local.length === 0 ? (
            <button type="button" role="menuitemradio" aria-checked={false} onClick={connect}>
              <Laptop size={15} /><span>Your computer<small>Work in a folder on your own computer</small></span>
            </button>
          ) : (
            <>
              <p className="sk-menu-head">Your computer</p>
              {local.map((p) => (
                <button key={p.id} type="button" role="menuitemradio" aria-checked={p.id === projectId}
                        onClick={() => { setOpen(false); onSelect(p.id); }}>
                  <Laptop size={15} /><span>{p.name}</span>
                  {p.id === projectId && <Check size={14} className="sk-trail sk-model-on" />}
                </button>
              ))}
              <button type="button" role="menuitem" onClick={connect}><Plus size={15} /><span>Connect another folder</span></button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
