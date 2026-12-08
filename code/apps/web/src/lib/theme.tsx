import React, { createContext, useContext, useEffect, useState } from "react";

type Theme = "dark" | "light";
export type ThemePref = Theme | "system";
type Ctx = { theme: Theme; pref: ThemePref; setPref: (p: ThemePref) => void; toggle: () => void };
const ThemeContext = createContext<Ctx | null>(null);

const KEY = "saker_theme";
const system = (): Theme => (window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark");

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [pref, setPref] = useState<ThemePref>(() => {
    const saved = localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" || saved === "system" ? saved : "system";  // follow the device, like Saker
  });
  const [theme, setTheme] = useState<Theme>(() => (pref === "system" ? system() : pref));
  useEffect(() => {
    const apply = () => {
      const next = pref === "system" ? system() : pref;
      setTheme(next);
      document.documentElement.setAttribute("data-theme", next);
    };
    apply();
    localStorage.setItem(KEY, pref);
    if (pref !== "system") return;
    const media = window.matchMedia?.("(prefers-color-scheme: light)");
    media?.addEventListener?.("change", apply);
    return () => media?.removeEventListener?.("change", apply);
  }, [pref]);
  return (
    <ThemeContext.Provider value={{ theme, pref, setPref, toggle: () => setPref(theme === "dark" ? "light" : "dark") }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("ThemeProvider missing");
  return ctx;
}

// For components that may render outside the provider (tests, embeds).
export function useThemeOptional(): Theme {
  return useContext(ThemeContext)?.theme ?? "light";
}
