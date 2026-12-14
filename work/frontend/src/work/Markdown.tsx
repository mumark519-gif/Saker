import { useEffect, useMemo, useRef } from "react";
import { marked } from "marked";
import DOMPurify from "dompurify";
import markedKatex from "marked-katex-extension";
import { highlightCode } from "./codeHighlight";
import { encodeSource, hydrateVisuals } from "./Visuals";
import { normalizeTexDelimiters } from "./texDelimiters";

marked.setOptions({ gfm: true, breaks: false });
// Math like Claude: $inline$ and $$display$$, rendered as native MathML. Standard rules, so prices like "$3 to $5" stay text.
marked.use(markedKatex({ throwOnError: false, output: "mathml", nonStandard: false }));
// MathML keeps the TeX source in an <annotation> for screen readers and copying; it must not show as text.
const withoutTexSource = (html: string) => html.replace(/<annotation\b[^>]*>[\s\S]*?<\/annotation>/g, "");
// Tables wrap their text to fit the chat like Claude's; only a table too wide to fit scrolls sideways, inside its own box.
const withTableWrap = (html: string) => html.replace(/<table>/g, '<div class="sk-table"><table>').replace(/<\/table>/g, "</table></div>");

const escapeHtml = (t: string) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
// Code blocks get a header with the language and a Copy button (same design as Saker Code).
marked.use({
  renderer: {
    code({ text, lang }: { text: string; lang?: string }) {
      const language = (lang || "").split(/\s/)[0];
      // Diagrams and charts are drawn after the answer renders (see Visuals.ts); until then the source shows.
      if (language === "mermaid") return `<div class="sk-diagram" data-mermaid="${encodeSource(text)}"><pre>${escapeHtml(text)}</pre></div>`;
      if (language === "chart") return `<div class="sk-chart" data-chart="${encodeSource(text)}"><pre>${escapeHtml(text)}</pre></div>`;
      return `<div class="sk-code"><div class="sk-code-head"><span>${escapeHtml(language || "code")}</span>`
        + `<button type="button" data-copy-code>Copy</button></div><pre><code class="hljs">${highlightCode(text, language)}</code></pre></div>`;
    },
  },
});

// One click handler for every Copy button inside rendered answers.
function onCopyClick(e: React.MouseEvent<HTMLDivElement>) {
  const button = (e.target as HTMLElement).closest("[data-copy-code]") as HTMLButtonElement | null;
  if (!button) return;
  const code = button.closest(".sk-code")?.querySelector("code")?.textContent ?? "";
  void navigator.clipboard?.writeText(code).then(() => {
    button.textContent = "Copied";
    window.setTimeout(() => { button.textContent = "Copy"; }, 1500);
  }).catch(() => undefined);
}

// Links in Saker's answers open in a new tab and never pass our page along.
DOMPurify.addHook("afterSanitizeAttributes", node => {
  if (node.tagName === "A") {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});

export function renderMarkdown(text: string): string {
  return DOMPurify.sanitize(withTableWrap(withoutTexSource(marked.parse(normalizeTexDelimiters(text), { async: false }) as string)), {
    FORBID_TAGS: ["style", "iframe", "form", "input", "img"],
    FORBID_ATTR: ["style"],
  });
}

export default function Markdown({ text, className }: { text: string; className?: string }) {
  const html = useMemo(() => renderMarkdown(text), [text]);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => { void hydrateVisuals(root.current); }, [html]);
  return <div ref={root} className={className ? `sk-md ${className}` : "sk-md"} onClick={onCopyClick} dangerouslySetInnerHTML={{ __html: html }} />;
}
