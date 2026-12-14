// Models write math as \( ... \) and \[ ... \] (LaTeX style). Markdown treats "\(" as an escaped "(",
// so the backslashes vanish and the formula shows as raw text. Turn them into $...$ and $$...$$,
// which the KaTeX extension renders, but leave code blocks and inline code untouched.
// Keep in sync with work/frontend/src/work/texDelimiters.ts.
export function normalizeTexDelimiters(text: string): string {
  if (!text.includes("\\(") && !text.includes("\\[")) return text;
  // Split out fenced code blocks and inline code so they stay exactly as written.
  const parts = text.split(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]+`)/g);
  return parts
    .map((part, i) => {
      if (i % 2 === 1) return part; // code
      return part
        .replace(/\\\[([\s\S]+?)\\\]/g, (_m, inner: string) => `$$${inner.trim().replace(/\s*\n\s*/g, " ")}$$`)
        .replace(/\\\(([\s\S]+?)\\\)/g, (_m, inner: string) => `$${inner.trim()}$`);
    })
    .join("");
}
