import { useEffect, useLayoutEffect, useRef, useState } from "react";
import * as monaco from "monaco-editor";
import { ArrowDown, ArrowUp, Columns2, FileText, Rows2 } from "lucide-react";
import { editorOptions } from "./MonacoPane";
import { languageFor, modelOf } from "./models";
import type { IdePrefs } from "./useIdePrefs";

export type DiffDoc = { file: string; left: string; right: string | null; leftLabel: string; rightLabel: string };

/** Two versions side by side. With `right` null, the right side is the open file itself and can be edited. */
export default function DiffPane({ doc, theme, prefs, onOpenFile }: { doc: DiffDoc; theme: string; prefs: IdePrefs; onOpenFile: () => void }) {
  const host = useRef<HTMLDivElement>(null);
  const ed = useRef<monaco.editor.IStandaloneDiffEditor | null>(null);
  const [inline, setInline] = useState(() => window.innerWidth < 1100);
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    const e = monaco.editor.createDiffEditor(host.current!, { ...editorOptions(prefs), theme, originalEditable: false, readOnly: doc.right !== null, renderSideBySide: !inline, useInlineViewWhenSpaceIsLimited: false, ignoreTrimWhitespace: false, minimap: { enabled: false }, hideUnchangedRegions: { enabled: true, contextLineCount: 4, minimumLineCount: 6 } });
    const lang = languageFor(monaco, doc.file);
    const left = monaco.editor.createModel(doc.left, lang);
    const own = doc.right !== null ? monaco.editor.createModel(doc.right, lang) : null;
    const right = own || modelOf(monaco, doc.file);
    if (right) e.setModel({ original: left, modified: right });
    const sub = e.onDidUpdateDiff(() => setCount(e.getLineChanges()?.length ?? 0));
    ed.current = e;
    return () => { sub.dispose(); e.setModel(null); e.dispose(); window.setTimeout(() => { left.dispose(); own?.dispose(); }, 3000); /* it may still be comparing them */ };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.file, doc.left, doc.right, inline]);
  // In a narrow split, two columns are too thin to read: start in one.
  useLayoutEffect(() => { if ((host.current?.clientWidth ?? 999) < 620) setInline(true); }, []);
  useEffect(() => { monaco.editor.setTheme(theme); }, [theme]);
  return (
    <div className="kpane">
      <div className="kdiff-bar">
        <span className="kdiff-side">{doc.leftLabel}</span><span aria-hidden>→</span><span className="kdiff-side">{doc.rightLabel}</span>
        <span className="grow" />
        {count !== null && <span className="muted" style={{ whiteSpace: "nowrap" }}>{count === 0 ? "No differences" : `${count} change${count === 1 ? "" : "s"}`}</span>}
        <button type="button" className="kicon" title="Previous change (Shift+F7)" aria-label="Previous change" onClick={() => ed.current?.goToDiff("previous")}><ArrowUp size={14} /></button>
        <button type="button" className="kicon" title="Next change (F7)" aria-label="Next change" onClick={() => ed.current?.goToDiff("next")}><ArrowDown size={14} /></button>
        <button type="button" className="kicon" title={inline ? "Side by side" : "In one column"} aria-label={inline ? "Side by side" : "In one column"} onClick={() => setInline((v) => !v)}>{inline ? <Columns2 size={14} /> : <Rows2 size={14} />}</button>
        <button type="button" className="kicon" title="Open the file" aria-label="Open the file" onClick={onOpenFile}><FileText size={14} /></button>
      </div>
      <div ref={host} className="kpane-code" />
    </div>
  );
}

/** A small read-only comparison in one column, for the review list. */
export function MiniDiff({ path, before, after, theme }: { path: string; before: string; after: string; theme: string }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const lang = languageFor(monaco, path);
    const original = monaco.editor.createModel(before, lang), modified = monaco.editor.createModel(after, lang);
    const e = monaco.editor.createDiffEditor(host.current!, { theme, readOnly: true, renderSideBySide: false, minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 12, lineNumbers: "off", renderOverviewRuler: false, automaticLayout: true, glyphMargin: false, folding: false,
      hideUnchangedRegions: { enabled: true, contextLineCount: 2, minimumLineCount: 4 }, scrollbar: { alwaysConsumeMouseWheel: false } });
    e.setModel({ original, modified });
    // As tall as the change, up to a limit.
    const fit = () => { if (host.current) host.current.style.height = `${Math.min(260, Math.max(48, e.getModifiedEditor().getContentHeight() + 4))}px`; };
    const subs = [e.onDidUpdateDiff(fit), e.getModifiedEditor().onDidContentSizeChange(fit)];
    return () => { subs.forEach((x) => x.dispose()); e.setModel(null); e.dispose(); window.setTimeout(() => { original.dispose(); modified.dispose(); }, 3000); };
  }, [path, before, after, theme]);
  return <div ref={host} className="kch-diff" style={{ height: 120 }} />;
}
