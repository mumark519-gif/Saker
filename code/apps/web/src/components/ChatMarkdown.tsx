import { marked } from "marked";
import DOMPurify from "dompurify";

marked.setOptions({ gfm: true, breaks: false });
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") { node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer"); }
});
const html = (text: string) =>
  DOMPurify.sanitize(marked.parse(text, { async: false }) as string, { FORBID_TAGS: ["style", "iframe", "form", "input", "img"], FORBID_ATTR: ["style"] });

/** Chat answers: full markdown (same renderer as Saker), with code blocks that have a Copy button. Sanitized. */

export default function ChatMarkdown({ text }: { text: string }) {
  const blocks = splitFences(text);
  return (
    <div className="chat-md">
      {blocks.map((b, i) =>
        b.type === "code" ? (
          <pre key={i} className="chat-md-code">
            <div className="chat-md-code-head">
              <span>{b.lang || "code"}</span>
              <button
                type="button"
                onClick={() => void navigator.clipboard.writeText(b.content)}
              >
                Copy
              </button>
            </div>
            <code>{b.content}</code>
          </pre>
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
