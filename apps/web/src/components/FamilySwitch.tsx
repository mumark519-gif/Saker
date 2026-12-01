import { Moon, Sun } from "lucide-react";
import { BRAND } from "../brand";
import { useTheme } from "../lib/theme";

// The same top switcher as Saker Work, like Chat | Cowork | Code in Claude.
// Work and Cowork open Saker Work in that mode; Code is where you are.
export default function FamilySwitch() {
  const { theme, toggle } = useTheme();
  const work = (mode: "autonomous" | "together") => `${BRAND.workUrl.replace(/\/$/, "")}/#/?mode=${mode}`;
  return (
    <header className="app-topbar">
      <nav className="family-switch" aria-label={`Switch between ${BRAND.ai} Work, Cowork and Code`}>
        <span className="family-thumb" aria-hidden />
        <a href={work("autonomous")} title={`${BRAND.ai} plans the task and finishes it`}>Work</a>
        <a href={work("together")} title={`${BRAND.ai} works with you step by step`}>Cowork</a>
        <span className="family-current" aria-current="page">Code</span>
      </nav>
      <button type="button" className="topbar-theme" onClick={toggle}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
        {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
      </button>
    </header>
  );
}
