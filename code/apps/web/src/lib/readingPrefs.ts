// How answers read, like Claude's chat font setting: font and text size, kept on this device.
// The same file lives in Saker Work (work/frontend/src/work/readingPrefs.ts and code/apps/web/src/lib/readingPrefs.ts); the styles are in conversation.css.
export type ChatFont = "default" | "system" | "serif" | "mono";
export type TextSize = "small" | "default" | "large";

export function readingPrefs(): { font: ChatFont; size: TextSize } {
  try {
    const font = localStorage.getItem("saker_chat_font");
    const size = localStorage.getItem("saker_text_size");
    return {
      font: font === "system" || font === "serif" || font === "mono" ? font : "default",
      size: size === "small" || size === "large" ? size : "default",
    };
  } catch {
    return { font: "default", size: "default" };
  }
}

export function applyReadingPrefs(next?: Partial<{ font: ChatFont; size: TextSize }>): void {
  const prefs = { ...readingPrefs(), ...next };
  try {
    localStorage.setItem("saker_chat_font", prefs.font);
    localStorage.setItem("saker_text_size", prefs.size);
  } catch { /* not kept */ }
  document.documentElement.dataset.chatFont = prefs.font;
  document.documentElement.dataset.textSize = prefs.size;
}
