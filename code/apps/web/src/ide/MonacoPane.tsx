import { useEffect, useMemo, useRef, useState } from "react";
import type * as Monaco from "monaco-editor";
import * as monaco from "monaco-editor";
import { Check, X } from "lucide-react";
import { modelOf } from "./models";
import { findConflicts, lineDiff, resolveConflict, type LineHunk } from "./lineDiff";
import type { Breakpoint } from "./dap";
import type { IdePrefs } from "./useIdePrefs";
import type { GitBlame } from "../lib/api";
import { showKeys } from "./commands";

type Ed = Monaco.editor.IStandaloneCodeEditor;
export type Proposal = { path: string; before: string; after: string };

type Props = {
  path: string;
  theme: string;
  prefs: IdePrefs;
  breakpoints: Breakpoint[];
  /** The line the debugger is stopped at, in this file. */
  stoppedAt?: number;
  /** The committed text, for change marks beside the line numbers. */
  committed?: string | null;
  blame?: GitBlame | null;
  proposal?: Proposal | null;
  onDecide: (accept: boolean) => void;
  onEditor: (ed: Ed) => void;
  onFocus: () => void;
  onCursor: (c: { line: number; col: number; selected: number; text: string }) => void;
  onBreakpoint: (line: number, how: "toggle" | "menu") => void;
  onShowChange: () => void;
};

// Where the cursor and scroll were in each file, per side of the editor.
const views = new WeakMap<Ed, Map<string, Monaco.editor.ICodeEditorViewState | null>>();

export function editorOptions(p: IdePrefs): Monaco.editor.IStandaloneEditorConstructionOptions {
  return {
    fontFamily: `${p.fontFamily ? `${p.fontFamily}, ` : ""}'JetBrains Mono Variable', 'JetBrains Mono', 'Cascadia Code', 'SF Mono', ui-monospace, monospace`,
    fontLigatures: p.ligatures, fontSize: p.fontSize, lineHeight: Math.round(p.fontSize * 1.6), wordWrap: p.wordWrap ? "on" : "off",
    minimap: { enabled: p.minimap, renderCharacters: false, scale: 1, side: "right", showSlider: "mouseover" },
    lineNumbers: p.lineNumbers, renderWhitespace: p.whitespace, cursorStyle: p.cursorStyle,
    rulers: p.rulers.split(",").map((n) => Number(n.trim())).filter((n) => n > 0 && n < 500),
    bracketPairColorization: { enabled: p.bracketColors }, guides: { bracketPairs: "active", indentation: true }, stickyScroll: { enabled: p.stickyScroll },
    inlineSuggest: { enabled: p.inlineSuggestions }, automaticLayout: true, smoothScrolling: true, cursorBlinking: "smooth", cursorSmoothCaretAnimation: "on",
    padding: { top: 10, bottom: 10 }, renderLineHighlight: "all", scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10, useShadows: false },
    overviewRulerBorder: false, hideCursorInOverviewRuler: true, linkedEditing: true, formatOnPaste: false, dragAndDrop: true, mouseWheelZoom: true,
    suggest: { preview: true, showStatusBar: true }, quickSuggestions: { other: true, comments: false, strings: true }, fixedOverflowWidgets: true, glyphMargin: true,
  };
}

const ago = (seconds: number) => {
  const d = Math.max(0, Date.now() / 1000 - seconds);
  const [n, u] = d < 3600 ? [d / 60, "minute"] : d < 86400 ? [d / 3600, "hour"] : d < 2592000 ? [d / 86400, "day"] : d < 31536000 ? [d / 2592000, "month"] : [d / 31536000, "year"];
  const k = Math.max(1, Math.floor(n as number));
  return `${k} ${u}${k === 1 ? "" : "s"} ago`;
};

export default function MonacoPane(p: Props) {
  const host = useRef<HTMLDivElement>(null);
  const ed = useRef<Ed | null>(null);
  const latest = useRef(p);
  latest.current = p;
  const marks = useRef<Record<string, Monaco.editor.IEditorDecorationsCollection>>({});
  const [ready, setReady] = useState(false);
  const [version, setVersion] = useState(0); // goes up a moment after the text changes
  const [line, setLine] = useState(1);
  const vimBar = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const e = monaco.editor.create(host.current!, { ...editorOptions(latest.current.prefs), model: null, theme: latest.current.theme });
    ed.current = e;
    views.set(e, new Map());
    for (const k of ["breakpoints", "stopped", "git", "blame", "lens", "proposal", "conflict", "hover"]) marks.current[k] = e.createDecorationsCollection();
    const report = () => {
      const m = e.getModel(), s = e.getSelection();
      if (!m || !s) return;
      const text = s.isEmpty() ? "" : m.getValueInRange(s);
      const pos = e.getPosition()!;
      setLine(pos.lineNumber);
      latest.current.onCursor({ line: pos.lineNumber, col: pos.column, selected: text.length, text });
    };
    let timer = 0;
    const G = monaco.editor.MouseTargetType;
    const subs = [
      e.onDidChangeCursorSelection(report), e.onDidChangeModel(report), e.onDidFocusEditorText(() => latest.current.onFocus()),
      e.onDidChangeModelContent(() => { window.clearTimeout(timer); timer = window.setTimeout(() => setVersion((v) => v + 1), 200); }),
      e.onMouseDown((ev) => {
        const at = ev.target.position?.lineNumber;
        if (!at) return;
        if (ev.target.type === G.GUTTER_GLYPH_MARGIN || ev.target.type === G.GUTTER_LINE_NUMBERS && ev.event.detail === 2) {
          latest.current.onBreakpoint(at, ev.event.rightButton ? "menu" : "toggle");
        } else if (ev.target.type === G.GUTTER_LINE_DECORATIONS && /kgit-/.test(ev.target.element?.className || "")) latest.current.onShowChange();
      }),
      // A faint dot shows where a click adds a breakpoint.
      e.onMouseMove((ev) => {
        const at = ev.target.type === G.GUTTER_GLYPH_MARGIN ? ev.target.position?.lineNumber : 0;
        marks.current.hover.set(at && !latest.current.breakpoints.some((b) => b.line === at) ? [{ range: new monaco.Range(at, 1, at, 1), options: { glyphMarginClassName: "kbp kbp-hint" } }] : []);
      }),
      e.onMouseLeave(() => marks.current.hover.clear()),
    ];
    latest.current.onEditor(e);
    setReady(true);
    return () => { window.clearTimeout(timer); subs.forEach((s) => s.dispose()); e.dispose(); ed.current = null; };
  }, []);

  // Show this file, where it was left.
  useEffect(() => {
    const e = ed.current, m = modelOf(monaco, p.path);
    if (!e || !m) return;
    const seen = views.get(e)!;
    const old = e.getModel();
    if (old === m) return;
    if (old && !old.isDisposed()) seen.set(old.uri.toString(), e.saveViewState());
    e.setModel(m);
    const back = seen.get(m.uri.toString());
    if (back) e.restoreViewState(back);
    latest.current.onEditor(e);
  }, [p.path, ready]);

  useEffect(() => { ed.current?.updateOptions(editorOptions(p.prefs)); }, [p.prefs, ready]);
  useEffect(() => { ed.current?.getModel()?.updateOptions({ tabSize: p.prefs.tabSize, insertSpaces: p.prefs.insertSpaces }); if (ed.current?.getModel()?.getValueLength()) ed.current.getModel()!.detectIndentation(p.prefs.insertSpaces, p.prefs.tabSize); }, [p.path, p.prefs.tabSize, p.prefs.insertSpaces, ready]);
  useEffect(() => { monaco.editor.setTheme(p.theme); }, [p.theme]);

  // Vim keys, loaded only for people who use them.
  useEffect(() => {
    if (p.prefs.keys !== "vim" || !ed.current) return;
    let vim: { dispose: () => void } | null = null, gone = false;
    void import("monaco-vim").then(({ initVimMode }) => { if (!gone && ed.current) vim = initVimMode(ed.current as never, vimBar.current); });
    return () => { gone = true; vim?.dispose(); };
  }, [p.prefs.keys, ready]);

  const at = (l: number, options: Monaco.editor.IModelDecorationOptions) => ({ range: new monaco.Range(l, 1, l, 1), options });

  useEffect(() => {
    marks.current.breakpoints?.set(p.breakpoints.map((b) => at(b.line, {
      stickiness: 1, glyphMarginClassName: `kbp ${b.off ? "kbp-off" : b.verified === false ? "kbp-pending" : b.logMessage ? "kbp-log" : b.condition ? "kbp-if" : ""}`,
      glyphMarginHoverMessage: { value: b.off ? "Breakpoint, turned off" : b.logMessage ? `Prints: ${b.logMessage}` : b.condition ? `Stops when: ${b.condition}` : b.verified === false ? "Breakpoint, waiting for this code to load" : "Breakpoint" },
    })));
  }, [p.breakpoints, p.path, ready]);

  useEffect(() => {
    marks.current.stopped?.set(p.stoppedAt ? [at(p.stoppedAt, { isWholeLine: true, className: "kstop-line", glyphMarginClassName: "kstop" })] : []);
    if (p.stoppedAt) ed.current?.revealLineInCenterIfOutsideViewport(p.stoppedAt);
  }, [p.stoppedAt, p.path, ready]);

  // Lines added, changed and deleted since the last commit.
  useEffect(() => {
    const m = ed.current?.getModel();
    if (!m || p.committed == null || p.proposal) { marks.current.git?.clear(); return; }
    const color = { add: "#4fbf8a", mod: "#4b9fe0", del: "#e06c5a" };
    marks.current.git.set(lineDiff(p.committed, m.getValue()).map((h: LineHunk) => {
      const kind = h.bEnd === h.bStart ? "del" : h.aEnd === h.aStart ? "add" : "mod";
      const from = Math.min(m.getLineCount(), kind === "del" ? Math.max(1, h.bStart) : h.bStart + 1), to = kind === "del" ? from : Math.min(m.getLineCount(), h.bEnd);
      return { range: new monaco.Range(from, 1, to, 1), options: { isWholeLine: true, linesDecorationsClassName: `kgit-${kind}`, overviewRuler: { color: color[kind], position: 1 }, minimap: { color: color[kind], position: 2 } } };
    }));
  }, [p.committed, p.path, version, ready, p.proposal]);

  // Who changed this line last, in grey after it.
  useEffect(() => {
    const m = ed.current?.getModel();
    const c = p.prefs.blame && p.blame ? p.blame.commits[p.blame.lines[line - 1]] : null;
    if (!m || !c || line > m.getLineCount()) { marks.current.blame?.clear(); return; }
    const text = /^0+$/.test(c.sha) ? "Not committed yet" : `${c.author}, ${c.time ? ago(c.time) : ""} · ${c.subject || ""}`.slice(0, 120);
    const end = m.getLineMaxColumn(line);
    marks.current.blame.set([{ range: new monaco.Range(line, end, line, end), options: { after: { content: `    ${text}`, inlineClassName: "kblame", cursorStops: 0 }, showIfCollapsed: true } }]);
  }, [p.blame, p.prefs.blame, line, p.path, ready]);

  // Error messages at the end of the line they're on.
  useEffect(() => {
    if (!p.prefs.errorLens) { marks.current.lens?.clear(); return; }
    const draw = () => {
      const m = ed.current?.getModel();
      if (!m) return;
      const first = new Map<number, Monaco.editor.IMarker>();
      for (const k of monaco.editor.getModelMarkers({ resource: m.uri })) if (k.severity >= 4 && (first.get(k.startLineNumber)?.severity || 0) < k.severity) first.set(k.startLineNumber, k);
      marks.current.lens.set([...first.values()].filter((k) => k.startLineNumber <= m.getLineCount()).map((k) => {
        const end = m.getLineMaxColumn(k.startLineNumber);
        return { range: new monaco.Range(k.startLineNumber, end, k.startLineNumber, end), options: { after: { content: `   ${k.message.split("\n")[0].slice(0, 160)}`, inlineClassName: k.severity === 8 ? "klens-error" : "klens-warning", cursorStops: 0 }, showIfCollapsed: true } };
      }));
    };
    draw();
    const sub = monaco.editor.onDidChangeMarkers(draw);
    return () => sub.dispose();
  }, [p.prefs.errorLens, p.path, ready]);

  // An AI edit, shown in place: new lines in green, the old ones above them in red, until it's kept or undone.
  const proposal = p.proposal?.path === p.path ? p.proposal : null;
  const hunks = useMemo(() => (proposal ? lineDiff(proposal.before, proposal.after) : []), [proposal]);
  useEffect(() => {
    const e = ed.current;
    if (!e || !proposal) return;
    const old = proposal.before.split(/\r?\n/);
    marks.current.proposal.set(hunks.filter((h) => h.bEnd > h.bStart).map((h) => ({ range: new monaco.Range(h.bStart + 1, 1, h.bEnd, 1), options: { isWholeLine: true, className: "kprop-add", linesDecorationsClassName: "kgit-add" } })));
    const zones: string[] = [];
    e.changeViewZones((z) => hunks.filter((h) => h.aEnd > h.aStart).forEach((h) => {
      const dom = document.createElement("div");
      dom.className = "kprop-del";
      const lines = old.slice(h.aStart, h.aEnd);
      dom.textContent = lines.join("\n");
      dom.style.cssText = `font: ${latest.current.prefs.fontSize}px ${e.getOption(monaco.editor.EditorOption.fontFamily)}; line-height: ${e.getOption(monaco.editor.EditorOption.lineHeight)}px; tab-size: ${e.getModel()?.getOptions().tabSize}`;
      zones.push(z.addZone({ afterLineNumber: h.bStart, heightInLines: lines.length, domNode: dom }));
    }));
    if (hunks[0]) e.revealLineInCenterIfOutsideViewport(hunks[0].bStart + 1);
    return () => { marks.current.proposal.clear(); if (ed.current) e.changeViewZones((z) => zones.forEach((id) => z.removeZone(id))); };
  }, [proposal, hunks, ready]);

  // Merge conflicts: choose a side with one click.
  useEffect(() => {
    const e = ed.current, m = e?.getModel();
    if (!e || !m || proposal) return;
    const list = m.getValueLength() < 2_000_000 && m.getValue().includes("<<<<<<< ") ? findConflicts(m.getValue()) : [];
    marks.current.conflict.set(list.flatMap((c) => [
      { range: new monaco.Range(c.start, 1, (c.base || c.middle) - 1, 1), options: { isWholeLine: true, className: "kconf-ours" } },
      { range: new monaco.Range(c.middle + 1, 1, c.end, 1), options: { isWholeLine: true, className: "kconf-theirs" } },
    ]));
    const zones: string[] = [];
    e.changeViewZones((z) => list.forEach((c) => {
      const dom = document.createElement("div");
      dom.className = "kconf-bar";
      ([["Keep current", "ours"], ["Keep incoming", "theirs"], ["Keep both", "both"]] as const).forEach(([label, keep]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = label;
        b.onmousedown = (ev) => {
          ev.preventDefault(); ev.stopPropagation();
          m.pushStackElement();
          m.pushEditOperations([], [{ range: m.getFullModelRange(), text: resolveConflict(m.getValue().replace(/\r\n/g, "\n"), c, keep) }], () => null);
          m.pushStackElement();
        };
        dom.append(b);
      });
      zones.push(z.addZone({ afterLineNumber: c.start - 1, heightInPx: 26, domNode: dom, suppressMouseDown: true }));
    }));
    return () => { if (ed.current) e.changeViewZones((z) => zones.forEach((id) => z.removeZone(id))); };
  }, [version, p.path, ready, proposal]);

  return (
    <div className="kpane">
      <div ref={host} className="kpane-code" />
      <div ref={vimBar} className="kpane-vim" hidden={p.prefs.keys !== "vim"} />
      {proposal && (
        <div className="kprop-bar" role="toolbar" aria-label="AI edit">
          <span>{hunks.length === 0 ? "No changes" : `${hunks.length} change${hunks.length === 1 ? "" : "s"}`}</span>
          <button type="button" className="kbtn kbtn-sm" onClick={() => p.onDecide(false)}><X size={12} />Undo<kbd>{showKeys("Mod+Backspace")}</kbd></button>
          <button type="button" className="kbtn kbtn-primary kbtn-sm" onClick={() => p.onDecide(true)}><Check size={12} />Keep<kbd>{showKeys("Mod+Enter")}</kbd></button>
        </div>
      )}
    </div>
  );
}
