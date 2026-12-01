/** Saker Code slash invokes parsed from composer text. */

const SLASH_RE = /(?:^|\s)\/([a-z0-9][a-z0-9\-_]{1,63})\b/gi;

export function parseSlashInvokes(text: string): string[] {
  const out: string[] = [];
  for (const m of text.matchAll(SLASH_RE)) {
    const name = m[1].toLowerCase();
    if (!out.includes(name)) out.push(name);
  }
  return out;
}

export function modeFromSlash(text: string): "plan" | "debug" | "review" | "ask" | null {
  const invokes = parseSlashInvokes(text);
  if (invokes.includes("plan")) return "plan";
  if (invokes.includes("debug")) return "debug";
  if (invokes.includes("code-review") || invokes.includes("review")) return "review";
  if (invokes.includes("ask")) return "ask";
  return null;
}

export const SLASH_HINTS = [
  { id: "plan", label: "/plan", hint: "Plan without edits" },
  { id: "ask", label: "/ask", hint: "Read-only Q&A" },
  { id: "debug", label: "/debug", hint: "Diagnose & fix" },
  { id: "code-review", label: "/code-review", hint: "Review changes" },
  { id: "test-gen", label: "/test-gen", hint: "Generate tests" },
  { id: "fix", label: "/fix", hint: "Explain selection or file" },
];
