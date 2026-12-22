import { useEffect, useState } from "react";
import * as monaco from "monaco-editor";
import { Box, Braces, Code2, Component, FunctionSquare, Hash, KeyRound, Package, Shapes, Variable, type LucideIcon } from "lucide-react";
// Monaco keeps the outline of a file to itself; this is the model its own "Go to symbol" uses.
import { OutlineModel } from "monaco-editor/editor/contrib/documentSymbols/browser/outlineModel";
import { StandaloneServices } from "monaco-editor/editor/standalone/browser/standaloneServices";
import { ILanguageFeaturesService } from "monaco-editor/editor/common/services/languageFeatures";
import { modelOf } from "./models";

type Item = { name: string; detail: string; kind: number; range: monaco.IRange; selectionRange: monaco.IRange; depth: number };
const ICON: Record<number, LucideIcon> = { 1: Package, 2: Package, 4: Component, 5: FunctionSquare, 8: FunctionSquare, 9: Shapes, 10: Shapes, 11: FunctionSquare, 6: KeyRound, 7: KeyRound, 12: Variable, 13: Hash, 18: Braces, 22: Box };

export async function symbolsOf(path: string): Promise<Item[]> {
  const model = modelOf(monaco, path);
  if (!model) return [];
  try {
    const registry = StandaloneServices.get(ILanguageFeaturesService).documentSymbolProvider;
    const outline = await OutlineModel.create(registry, model, { isCancellationRequested: false, onCancellationRequested: () => ({ dispose() { /* nothing */ } }) });
    const out: Item[] = [];
    const walk = (list: any[], depth: number) => { for (const s of list) { out.push({ ...s, depth }); if (s.children?.length && depth < 6) walk(s.children, depth + 1); } };
    walk(outline.getTopLevelSymbols(), 0);
    return out.slice(0, 1500);
  } catch { return []; }
}

export default function OutlineView({ path, line, onGo }: { path: string | null; line: number; onGo: (line: number) => void }) {
  const [items, setItems] = useState<Item[] | null>(null);
  useEffect(() => {
    if (!path) { setItems([]); return; }
    let gone = false, timer = 0;
    const load = () => void symbolsOf(path).then((r) => { if (!gone) setItems(r); });
    setItems(null);
    load();
    // Language servers take a moment to start: look again as they do.
    const later = [800, 3000, 9000].map((ms) => window.setTimeout(load, ms));
    const sub = modelOf(monaco, path)?.onDidChangeContent(() => { window.clearTimeout(timer); timer = window.setTimeout(load, 700); });
    return () => { gone = true; window.clearTimeout(timer); later.forEach((t) => window.clearTimeout(t)); sub?.dispose(); };
  }, [path]);
  if (!path) return <p className="ksc-none">Open a file to see its outline.</p>;
  if (!items) return <p className="ksc-none">Loading…</p>;
  if (!items.length) return <p className="ksc-none">Nothing to outline in this file.</p>;
  let here = -1;
  items.forEach((s, i) => { if (s.range.startLineNumber <= line && s.range.endLineNumber >= line) here = i; });
  return (
    <div className="kout" role="tree">
      {items.map((s, i) => {
        const Icon = ICON[s.kind] || Code2;
        return <button key={i} type="button" role="treeitem" aria-selected={i === here} className={i === here ? "active" : ""} style={{ paddingLeft: 12 + s.depth * 12 }} onClick={() => onGo(s.selectionRange.startLineNumber)}><Icon size={13} /><span>{s.name}</span>{s.detail && <em>{s.detail}</em>}</button>;
      })}
    </div>
  );
}
