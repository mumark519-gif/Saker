import { useEffect, useState } from "react";

// Editor preferences, kept per browser.
export type IdePrefs = {
  colorTheme: string; // "auto" follows the app theme
  fontSize: number;
  tabSize: number;
  wordWrap: boolean;
  minimap: boolean;
  ligatures: boolean;
  formatOnSave: boolean;
  autoSave: boolean;
  inlineSuggestions: boolean;
};

export const DEFAULT_PREFS: IdePrefs = {
  colorTheme: "auto",
  fontSize: 13,
  tabSize: 2,
  wordWrap: false,
  minimap: false,
  ligatures: true,
  formatOnSave: false,
  autoSave: false,
  inlineSuggestions: true,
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

export function useIdePrefs() {
  const [prefs, setPrefs] = useState<IdePrefs>(load);
  useEffect(() => {
    try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch { /* storage unavailable */ }
  }, [prefs]);
  const update = (patch: Partial<IdePrefs>) => setPrefs((p) => ({ ...p, ...patch }));
  return { prefs, update, reset: () => setPrefs(DEFAULT_PREFS) };
}
