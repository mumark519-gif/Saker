export type KernelExtension = {
  id: string;
  name: string;
  description: string;
  category: "language" | "theme" | "tools" | "ai";
  builtin: boolean;
};

export const EXTENSION_CATALOG: KernelExtension[] = [
  { id: "python", name: "Python", description: "Syntax highlighting and Python file helpers", category: "language", builtin: true },
  { id: "typescript", name: "TypeScript/JavaScript", description: "TS/JS language support via Monaco", category: "language", builtin: true },
  { id: "markdown", name: "Markdown", description: "Markdown editing support", category: "language", builtin: true },
  { id: "theme-kernel-dark", name: "Kernel Dark", description: "Default Kernel dark theme", category: "theme", builtin: true },
  { id: "theme-kernel-light", name: "Kernel Light", description: "Default Kernel light theme", category: "theme", builtin: true },
  { id: "git-basic", name: "Source Control", description: "Local change tracking and GitHub panel", category: "tools", builtin: true },
  { id: "terminal", name: "Integrated Terminal", description: "Sandboxed command runner", category: "tools", builtin: true },
  { id: "agent-ask", name: "Ask Mode", description: "Read-only AI questions about the codebase", category: "ai", builtin: true },
  { id: "agent-plan", name: "Plan Mode", description: "Multi-step plans without applying edits", category: "ai", builtin: true },
  { id: "agent-edit", name: "Agent Mode", description: "Shared Kernel agent with tools", category: "ai", builtin: true },
  { id: "agent-debug", name: "Debug Mode", description: "Error-focused diagnosis and repair guidance", category: "ai", builtin: true },
  { id: "voice-input", name: "Voice Input", description: "Browser speech recognition for prompts", category: "ai", builtin: true },
];

const KEY = "kernel_ide_extensions";

export function loadEnabledExtensions(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as Record<string, boolean>;
  } catch {
    /* ignore */
  }
  const defaults: Record<string, boolean> = {};
  for (const ext of EXTENSION_CATALOG) defaults[ext.id] = true;
  return defaults;
}

export function saveEnabledExtensions(map: Record<string, boolean>) {
  localStorage.setItem(KEY, JSON.stringify(map));
}
