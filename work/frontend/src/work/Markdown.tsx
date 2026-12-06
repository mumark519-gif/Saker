import { useMemo } from "react";
import { marked } from "marked";
import DOMPurify from "dompurify";

marked.setOptions({ gfm: true, breaks: false });

const escapeHtml = (t: string) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
// Code blocks get a header with the language and a Copy button (same design as Saker Code).
marked.use({
  renderer: {
    code({ text, lang }: { text: string; lang?: string }) {
      const language = (lang || "").split(/\s/)[0];
      return `<div class="sk-code"><div class="sk-code-head"><span>${escapeHtml(language || "code")}</span>`
        + `<button type="button" data-copy-code>Copy</button></div><pre><code>${escapeHtml(text)}</code></pre></div>`;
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
  return DOMPurify.sanitize(marked.parse(text, { async: false }) as string, {
    FORBID_TAGS: ["style", "iframe", "form", "input", "img"],
    FORBID_ATTR: ["style"],
  });
}

export default function Markdown({ text, className }: { text: string; className?: string }) {
  const html = useMemo(() => renderMarkdown(text), [text]);
  return <div className={className ? `sk-md ${className}` : "sk-md"} onClick={onCopyClick} dangerouslySetInnerHTML={{ __html: html }} />;
}
