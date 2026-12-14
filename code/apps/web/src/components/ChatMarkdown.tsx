import { useEffect, useRef, useState } from "react";
import { encodeSource, hydrateVisuals } from "../lib/visuals";
import { marked } from "marked";
import DOMPurify from "dompurify";
import markedKatex from "marked-katex-extension";
import { highlightCode } from "../lib/codeHighlight";
import { normalizeTexDelimiters } from "../lib/texDelimiters";

marked.setOptions({ gfm: true, breaks: false });
// Math like Claude: $inline$ and $$display$$, rendered as native MathML. Standard rules, so prices like "$3 to $5" stay text.
marked.use(markedKatex({ throwOnError: false, output: "mathml", nonStandard: false }));
// MathML keeps the TeX source in an <annotation> for screen readers and copying; it must not show as text.
const withoutTexSource = (html: string) => html.replace(/<annotation\b[^>]*>[\s\S]*?<\/annotation>/g, "");
// Tables wrap their text to fit the chat; only a table too wide to fit scrolls sideways, inside its own box.
const withTableWrap = (html: string) => html.replace(/<table>/g, '<div class="sk-table"><table>').replace(/<\/table>/g, "</table></div>");
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") { node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer"); }
});
const html = (text: string) =>
  DOMPurify.sanitize(withTableWrap(withoutTexSource(marked.parse(normalizeTexDelimiters(text), { async: false }) as string)), { FORBID_TAGS: ["style", "iframe", "form", "input", "img"], FORBID_ATTR: ["style"] });

/** Chat answers: full markdown (same renderer as Saker), with code blocks that have a Copy button. Sanitized. */

export default function ChatMarkdown({ text }: { text: string }) {
  const blocks = splitFences(text);
  return (
    <div className="chat-md">
      {blocks.map((b, i) =>
        b.type === "code" && (b.lang === "mermaid" || b.lang === "chart") ? (
          <Visual key={i} kind={b.lang} source={b.content} />
        ) : b.type === "code" ? (
          <CodeBlock key={i} lang={b.lang} code={b.content} />
        ) : (
          <div key={i} className="sk-md" dangerouslySetInnerHTML={{ __html: html(b.content) }} />
        )
      )}
    </div>
  );
}

function splitFences(src: string): { type: "text" | "code"; content: string; lang?: string }[] {
  const out: { type: "text" | "code"; content: string; lang?: string }[] = [];
  const re = /```([\w+-]*)\n?([\s\S]*?)```/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(src))) {
    if (m.index > last) out.push({ type: "text", content: src.slice(last, m.index) });
    out.push({ type: "code", lang: m[1] || undefined, content: m[2].replace(/\n$/, "") });
    last = m.index + m[0].length;
  }
  if (last < src.length) out.push({ type: "text", content: src.slice(last) });
  if (out.length === 0) out.push({ type: "text", content: src });
  return out;
}

function inlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((p, i) =>
    p.startsWith("`") && p.endsWith("`") ? (
      <code key={i} className="chat-md-inline">{p.slice(1, -1)}</code>
    ) : (
      <span key={i}>{p}</span>
    )
  );
}

function CodeBlock({ lang, code }: { lang?: string; code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="sk-code">
      <div className="sk-code-head">
        <span>{lang || "code"}</span>
        <button type="button" onClick={() => void navigator.clipboard.writeText(code).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500); })}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre><code className="hljs" dangerouslySetInnerHTML={{ __html: highlightCode(code, lang) }} /></pre>
    </div>
  );
}

/** A diagram (```mermaid) or chart (```chart JSON), drawn like in Saker; the source shows until it's drawn. */
function Visual({ kind, source }: { kind: "mermaid" | "chart"; source: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { void hydrateVisuals(box.current); }, [source]);
  return (
    <div ref={box}>
      <div className={kind === "mermaid" ? "sk-diagram" : "sk-chart"} {...(kind === "mermaid" ? { "data-mermaid": encodeSource(source) } : { "data-chart": encodeSource(source) })}>
        <pre>{source}</pre>
      </div>
    </div>
  );
}
