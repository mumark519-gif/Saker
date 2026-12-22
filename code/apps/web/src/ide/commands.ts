// Every command in the editor and its keys: VS Code's and Cursor's defaults, all of them changeable.
export type Command = { id: string; label: string; keys?: string; run: () => void; /** Leave the keys to the code editor when it has focus. */ inEditor?: boolean };

const MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
const CODE: Record<string, string> = { Backquote: "`", Minus: "-", Equal: "=", BracketLeft: "[", BracketRight: "]", Backslash: "\\", Semicolon: ";", Quote: "'", Comma: ",", Period: ".", Slash: "/" };

/** "Mod+Shift+P" for a key press; "" while only modifiers are down. Mod is Cmd on a Mac and Ctrl elsewhere. */
export function pressed(e: KeyboardEvent, mac = MAC): string {
  if (["Control", "Shift", "Alt", "Meta", "AltGraph", "Dead"].includes(e.key)) return "";
  // The physical key for letters, digits and symbols, so shortcuts are the same with Shift or Alt held.
  let key = /^Key[A-Z]$/.test(e.code) ? e.key.length === 1 && /[a-z]/i.test(e.key) ? e.key.toUpperCase() : e.code.slice(3) : /^Digit\d$/.test(e.code) ? e.code.slice(5) : CODE[e.code] || e.key;
  if (key === " ") key = "Space";
  if (key.length === 1) key = key.toUpperCase();
  const mod = mac ? e.metaKey : e.ctrlKey, ctrl = mac && e.ctrlKey;
  return [mod && "Mod", ctrl && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", key].filter(Boolean).join("+");
}

export function showKeys(keys: string, mac = MAC): string {
  if (!keys) return "";
  const names: Record<string, string> = mac
    ? { Mod: "⌘", Ctrl: "⌃", Alt: "⌥", Shift: "⇧", Enter: "↩", Backspace: "⌫", ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→" }
    : { Mod: "Ctrl", ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right" };
  return keys.split(/\+(?!$)/).map((k) => names[k] || k).join(mac ? "" : "+");
}

const KEY = "saker_ide_keys";
export type KeyMap = Record<string, string>; // command id -> keys ("" = none), only what the person changed
export function loadKeys(): KeyMap {
  try { return JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch { return {}; }
}
export function saveKeys(map: KeyMap) { try { localStorage.setItem(KEY, JSON.stringify(map)); } catch { /* not kept */ } }
export const keysOf = (c: Command, map: KeyMap) => map[c.id] ?? c.keys ?? "";

export function findByKeys(commands: Command[], map: KeyMap, keys: string): Command | undefined {
  // What the person set themselves wins over a default that uses the same keys.
  return commands.find((c) => map[c.id] && map[c.id] === keys) || commands.find((c) => !(c.id in map) && c.keys === keys);
}

/** What the code editor does by itself, for the shortcuts page. */
export const EDITOR_KEYS: [string, string][] = [
  ["Add next match to selection", "Mod+D"], ["Select all matches", "Mod+Shift+L"], ["Add cursor above", "Mod+Alt+ArrowUp"], ["Add cursor below", "Mod+Alt+ArrowDown"],
  ["Move line up", "Alt+ArrowUp"], ["Move line down", "Alt+ArrowDown"], ["Copy line down", "Alt+Shift+ArrowDown"], ["Delete line", "Mod+Shift+K"],
  ["Comment line", "Mod+/"], ["Block comment", "Alt+Shift+A"], ["Indent", "Mod+]"], ["Outdent", "Mod+["], ["Find", "Mod+F"], ["Replace", MAC ? "Mod+Alt+F" : "Mod+H"],
  ["Go to definition", "F12"], ["Peek definition", "Alt+F12"], ["Find all references", "Shift+F12"], ["Quick fix", "Mod+."], ["Rename symbol", "F2"],
  ["Show suggestions", MAC ? "Ctrl+Space" : "Mod+Space"], ["Accept AI suggestion", "Tab"], ["Accept one word of it", "Mod+ArrowRight"], ["Fold", "Mod+Shift+["], ["Unfold", "Mod+Shift+]"], ["Undo", "Mod+Z"],
];

/** keybindings.json from VS Code or Cursor, for the commands Saker has too. */
const VSCODE_COMMANDS: Record<string, string> = {
  "workbench.action.quickOpen": "go-file", "workbench.action.showCommands": "palette", "workbench.action.files.save": "save", "workbench.action.files.saveAll": "save-all",
  "workbench.action.closeActiveEditor": "close-tab", "workbench.action.reopenClosedEditor": "reopen-tab", "workbench.action.splitEditor": "split", "workbench.action.toggleSidebarVisibility": "toggle-sidebar",
  "workbench.action.togglePanel": "toggle-panel", "workbench.action.terminal.toggleTerminal": "terminal", "workbench.action.findInFiles": "search", "workbench.view.explorer": "explorer", "workbench.view.scm": "git",
  "workbench.view.extensions": "extensions", "workbench.view.debug": "debug-view", "workbench.action.gotoSymbol": "go-symbol", "workbench.action.gotoLine": "go-line", "workbench.action.nextEditor": "next-tab",
  "workbench.action.previousEditor": "prev-tab", "workbench.action.debug.start": "debug", "editor.action.formatDocument": "format", "workbench.action.openSettings": "settings", "editor.debug.action.toggleBreakpoint": "breakpoint",
  "workbench.action.files.newUntitledFile": "new-file", "workbench.action.toggleZenMode": "zen", "aipopup.action.modal.generate": "inline",
};
export function importKeybindings(list: { key?: string; command?: string }[]): KeyMap {
  const out: KeyMap = {};
  for (const b of Array.isArray(list) ? list : []) {
    const id = VSCODE_COMMANDS[(b.command || "").replace(/^-/, "")];
    if (!id || !b.key || b.key.includes(" ")) continue; // two-step shortcuts aren't supported
    if (b.command!.startsWith("-")) { out[id] ??= ""; continue; }
    const parts = b.key.toLowerCase().split("+");
    const key = parts.pop() || "";
    const names: Record<string, string> = { up: "ArrowUp", down: "ArrowDown", left: "ArrowLeft", right: "ArrowRight", escape: "Escape", enter: "Enter", tab: "Tab", space: "Space", backspace: "Backspace", delete: "Delete", pageup: "PageUp", pagedown: "PageDown" };
    const has = (k: string) => parts.includes(k);
    const mod = MAC ? has("cmd") || has("meta") : has("ctrl");
    out[id] = [mod && "Mod", MAC && has("ctrl") && "Ctrl", has("alt") && "Alt", has("shift") && "Shift", names[key] || (/^f\d+$/.test(key) ? key.toUpperCase() : key.length === 1 ? key.toUpperCase() : key)].filter(Boolean).join("+");
  }
  return out;
}
