import { useEffect, useMemo, useState } from "react";

// Editor preferences, kept on this device. A project's .vscode/settings.json is applied on top, as in VS Code.
export type IdePrefs = {
  colorTheme: string; // "auto" follows the app theme
  fontSize: number;
  fontFamily: string;
  tabSize: number;
  insertSpaces: boolean;
  wordWrap: boolean;
  minimap: boolean;
  ligatures: boolean;
  lineNumbers: "on" | "relative" | "off";
  whitespace: "none" | "selection" | "all";
  cursorStyle: "line" | "block" | "underline";
  stickyScroll: boolean;
  bracketColors: boolean;
  rulers: string;
  keys: "standard" | "vim";
  formatOnSave: boolean;
  trimOnSave: boolean;
  finalNewline: boolean;
  autoSave: boolean;
  inlineSuggestions: boolean;
  errorLens: boolean;
  blame: boolean;
};

export const DEFAULT_PREFS: IdePrefs = {
  colorTheme: "auto", fontSize: 13, fontFamily: "", tabSize: 2, insertSpaces: true, wordWrap: false, minimap: false, ligatures: true, lineNumbers: "on",
  whitespace: "selection", cursorStyle: "line", stickyScroll: true, bracketColors: true, rulers: "", keys: "standard", formatOnSave: false, trimOnSave: false,
  finalNewline: false, autoSave: false, inlineSuggestions: true, errorLens: false, blame: true,
};

const KEY = "saker_ide_prefs";

function load(): IdePrefs {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...DEFAULT_PREFS, ...(JSON.parse(raw) as Partial<IdePrefs>) } : DEFAULT_PREFS;
  } catch {
    return DEFAULT_PREFS;
  }
}

/** settings.json from VS Code or Cursor: the settings that mean the same here. */
export function fromVsCode(s: Record<string, unknown>): Partial<IdePrefs> {
  const out: Partial<IdePrefs> = {};
  const num = (v: unknown, lo: number, hi: number) => (typeof v === "number" && v >= lo && v <= hi ? v : undefined);
  const set = <K extends keyof IdePrefs>(k: K, v: IdePrefs[K] | undefined) => { if (v !== undefined) out[k] = v; };
  const bool = (v: unknown) => (typeof v === "boolean" ? v : undefined);
  set("fontSize", num(s["editor.fontSize"], 8, 32));
  if (typeof s["editor.fontFamily"] === "string") set("fontFamily", (s["editor.fontFamily"] as string).slice(0, 200));
  set("tabSize", num(s["editor.tabSize"], 1, 8));
  set("insertSpaces", bool(s["editor.insertSpaces"]));
  if (typeof s["editor.wordWrap"] === "string") set("wordWrap", s["editor.wordWrap"] !== "off");
  set("minimap", bool(s["editor.minimap.enabled"]));
  if (s["editor.fontLigatures"] !== undefined) set("ligatures", !!s["editor.fontLigatures"]);
  if (["on", "off", "relative"].includes(String(s["editor.lineNumbers"]))) set("lineNumbers", s["editor.lineNumbers"] as IdePrefs["lineNumbers"]);
  if (typeof s["editor.renderWhitespace"] === "string") set("whitespace", s["editor.renderWhitespace"] === "all" || s["editor.renderWhitespace"] === "boundary" ? "all" : s["editor.renderWhitespace"] === "none" ? "none" : "selection");
  if (["line", "block", "underline"].includes(String(s["editor.cursorStyle"]))) set("cursorStyle", s["editor.cursorStyle"] as IdePrefs["cursorStyle"]);
  set("stickyScroll", bool(s["editor.stickyScroll.enabled"]));
  set("bracketColors", bool(s["editor.bracketPairColorization.enabled"]));
  if (Array.isArray(s["editor.rulers"])) set("rulers", (s["editor.rulers"] as unknown[]).map((r) => (typeof r === "number" ? r : (r as { column?: number })?.column)).filter((n) => typeof n === "number").join(", "));
  set("formatOnSave", bool(s["editor.formatOnSave"]));
  set("trimOnSave", bool(s["files.trimTrailingWhitespace"]));
  set("finalNewline", bool(s["files.insertFinalNewline"]));
  if (typeof s["files.autoSave"] === "string") set("autoSave", s["files.autoSave"] !== "off");
  set("inlineSuggestions", bool(s["editor.inlineSuggest.enabled"]));
  if (Object.keys(s).some((k) => k.startsWith("vim."))) set("keys", "vim");
  return out;
}

export function useIdePrefs() {
  const [own, setOwn] = useState<IdePrefs>(load);
  const [project, setProject] = useState<Partial<IdePrefs>>({});
  useEffect(() => {
    try { localStorage.setItem(KEY, JSON.stringify(own)); } catch { /* storage unavailable */ }
  }, [own]);
  const prefs = useMemo(() => ({ ...own, ...project }), [own, project]);
  const update = (patch: Partial<IdePrefs>) => {
    setOwn((p) => ({ ...p, ...patch }));
    // Changing something by hand here means now, whatever the project says.
    setProject((p) => Object.fromEntries(Object.entries(p).filter(([k]) => !(k in patch))));
  };
  return { prefs, update, reset: () => { setOwn(DEFAULT_PREFS); setProject({}); }, setProject, fromProject: Object.keys(project) as (keyof IdePrefs)[] };
}
