import { useEffect, useState } from "react";
import { Import, RotateCcw, Search } from "lucide-react";
import { EDITOR_KEYS, keysOf, pressed, showKeys, type Command, type KeyMap } from "../commands";

/** Every command with its keys. Click the keys to press new ones. */
export default function ShortcutsView({ commands, map, setMap, onImport }: { commands: Command[]; map: KeyMap; setMap: (m: KeyMap) => void; onImport: () => void }) {
  const [q, setQ] = useState("");
  const [recording, setRecording] = useState<string | null>(null);
  useEffect(() => {
    if (!recording) return;
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault(); e.stopPropagation();
      if (e.key === "Escape") { setRecording(null); return; }
      const keys = e.key === "Backspace" && !e.ctrlKey && !e.metaKey ? "" : pressed(e);
      if (!keys && e.key !== "Backspace") return;
      const plain = keys.length === 1 || /^Shift\+.$/.test(keys);
      if (plain) return; // that would stop the letter from being typed
      const next = { ...map };
      if (commands.find((c) => c.id === recording)?.keys === keys) delete next[recording]; else next[recording] = keys;
      setMap(next);
      setRecording(null);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [recording, map, commands, setMap]);
  const used = new Map<string, number>();
  for (const c of commands) { const k = keysOf(c, map); if (k) used.set(k, (used.get(k) || 0) + 1); }
  const match = (label: string, keys: string) => !q || `${label} ${showKeys(keys)}`.toLowerCase().includes(q.toLowerCase());
  const mine = commands.filter((c) => match(c.label, keysOf(c, map)));
  const theirs = EDITOR_KEYS.filter(([l, k]) => match(l, k));
  return (
    <div className="kkeys"><div className="kkeys-page">
      <header><h2>Keyboard shortcuts</h2>
        <button type="button" className="kbtn kbtn-sm" onClick={onImport}><Import size={13} />Import from VS Code or Cursor</button>
        {Object.keys(map).length > 0 && <button type="button" className="kbtn kbtn-sm" onClick={() => setMap({})}><RotateCcw size={13} />Reset all</button>}
      </header>
      <label className="kx-search"><Search size={14} aria-hidden /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search shortcuts" aria-label="Search shortcuts" /></label>
      <table><tbody>
        {mine.map((c) => {
          const keys = keysOf(c, map);
          return (
            <tr key={c.id}><td>{c.label}</td><td>
              <button type="button" className={`kkeys-key ${recording === c.id ? "on" : ""}`} onClick={() => setRecording(c.id)} title="Click, then press the new keys. Backspace removes them.">
                {recording === c.id ? "Press the new keys…" : keys ? <kbd>{showKeys(keys)}</kbd> : <span className="muted">None</span>}
              </button>
              {(used.get(keys) || 0) > 1 && <span className="kkeys-warn">Used twice</span>}
              {c.id in map && recording !== c.id && <button type="button" className="kicon" aria-label={`Reset ${c.label}`} title="Back to the default" onClick={() => { const n = { ...map }; delete n[c.id]; setMap(n); }}><RotateCcw size={12} /></button>}
            </td></tr>
          );
        })}
      </tbody></table>
      {theirs.length > 0 && <><h3>While editing</h3><table><tbody>{theirs.map(([l, k]) => <tr key={l}><td>{l}</td><td><kbd>{showKeys(k)}</kbd></td></tr>)}</tbody></table></>}
      {!mine.length && !theirs.length && <p className="muted">No shortcuts match “{q}”.</p>}
    </div></div>
  );
}
