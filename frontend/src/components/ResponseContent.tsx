import { Children, isValidElement, memo, useEffect, useId, useRef, useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";

function plainText(children: ReactNode): string {
  return Children.toArray(children).map(child => {
    if (typeof child === "string" || typeof child === "number") return String(child);
    return isValidElement<{ children?: ReactNode }>(child) ? plainText(child.props.children) : "";
  }).join("");
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const text = plainText(children);
  const lineCount = text.replace(/\n$/, "").split("\n").length;
  const [status, setStatus] = useState<"idle" | "copying" | "copied" | "error">("idle");
  const pending = useRef(false);
  const latestText = useRef(text);
  const mounted = useRef(true);
  latestText.current = text;
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => { if (!pending.current) setStatus("idle"); }, [text]);
  async function copy() {
    if (pending.current) return;
    pending.current = true;
    setStatus("copying");
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(text);
      if (mounted.current) setStatus(latestText.current === text ? "copied" : "idle");
    } catch { if (mounted.current) setStatus(latestText.current === text ? "error" : "idle"); }
    finally { pending.current = false; }
  }
  return <div className="response-code">
    <div className="response-code-toolbar"><span>Code</span><button type="button" disabled={status === "copying"} onClick={() => void copy()}>{status === "copied" ? "Copied" : status === "copying" ? "Copying…" : "Copy code"}</button></div>
    {lineCount > 40 ? <details className="response-code-details" open>
      <summary>Code listing · {lineCount} lines</summary>
      <pre>{children}</pre>
    </details> : <pre>{children}</pre>}
    <span className="response-copy-status" role="status">{status === "error" ? "Could not copy. Select the code and copy it manually." : status === "copied" ? "Code copied to clipboard." : ""}</span>
  </div>;
}

function responseRows(section: ReactNode): string[][] {
  if (!isValidElement<{ children?: ReactNode }>(section)) return [];
  return Children.toArray(section.props.children).flatMap(row => {
    if (!isValidElement<{ children?: ReactNode }>(row)) return [];
    return [Children.toArray(row.props.children).flatMap(cell =>
      isValidElement<{ children?: ReactNode }>(cell) ? [plainText(cell.props.children).trim()] : [])];
  });
}

function ResponseTable({ children }: { children?: ReactNode }) {
  const sections = Children.toArray(children);
  const headers = responseRows(sections.find(section => isValidElement(section) && section.type === "thead"))[0] || [];
  const rows = responseRows(sections.find(section => isValidElement(section) && section.type === "tbody"));
  const samples = rows.map(row => {
    const match = row[1]?.match(/^([+-]?(?:\d+(?:\.\d+)?|\.\d+))(%?)$/);
    return row.length === 2 && row[0] && match && Number.isFinite(Number(match[1]))
      ? { label: row[0], raw: row[1], value: Number(match[1]), unit: match[2] } : null;
  });
  const eligible = headers.length === 2 && rows.length >= 3 && rows.length <= 30 && samples.every(sample => sample !== null && sample.unit === samples[0]?.unit);
  const data = eligible ? samples.filter(sample => sample !== null) : [];
  const magnitude = Math.max(1, ...data.map(sample => Math.abs(sample.value)));
  return <>
    <div className="response-table" role="region" aria-label="Response table" tabIndex={0}><table>{children}</table></div>
    {eligible && <details className="response-chart-preview">
      <summary>Chart preview · {headers[1]}</summary>
      <figure aria-label={`${headers[1]} by ${headers[0]}`}>
        <figcaption>{headers[1]} by {headers[0]} — values from the table, not independently verified.</figcaption>
        <ul>{data.map((sample, index) => {
          const width = Math.abs(sample.value) / magnitude * 50;
          return <li key={index}><span>{sample.label}</span>
            <span className="response-chart-track" aria-hidden="true"><i style={{ left: `${sample.value < 0 ? 50 - width : 50}%`, width: `${width}%` }} /></span>
            <strong>{sample.raw}</strong></li>;
        })}</ul>
      </figure>
    </details>}
  </>;
}

function ResponseContent({ text, onFinanceRun }: { text: string; onFinanceRun?: (id: string) => void }) {
  const responseId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const citationPrefix = `response-${responseId}-`;
  const footnoteLabelId = `${citationPrefix}footnote-label`;
  return <div className="response-content prose-block"><Markdown skipHtml
    remarkRehypeOptions={{ clobberPrefix: citationPrefix }}
    remarkPlugins={[remarkGfm, remarkMath]}
    rehypePlugins={[[rehypeKatex, { trust: false, strict: "ignore", maxExpand: 1000 }], [rehypeHighlight, { detect: false, ignoreMissing: true }]]}
    urlTransform={value => {
      if (value.startsWith("#")) return value;
      if (/^\/\?finance_run=[a-f0-9]{32}$/.test(value)) return value;
      try { const url = new URL(value, typeof window === "undefined" ? "http://localhost" : window.location.origin);
        return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
      } catch { return ""; }
    }}
    components={{
      h1: ({ children }) => <h2>{children}</h2>,
      h2: ({ children, id, className }) => <h3 id={id === "footnote-label" ? footnoteLabelId : id} className={className}>{children}</h3>,
      h3: ({ children }) => <h4>{children}</h4>,
      h4: ({ children }) => <h5>{children}</h5>,
      h5: ({ children }) => <h6>{children}</h6>,
      pre: CodeBlock,
      table: ResponseTable,
      th: ({ children, style }) => <th scope="col" style={style}>{children}</th>,
      a: ({ href, children, node: _node, ...linkProps }) => {
        const finance = href?.match(/^\/\?finance_run=([a-f0-9]{32})$/);
        if (finance && onFinanceRun) return <button className="soft-button" type="button" onClick={() => onFinanceRun(finance[1])}>{children}</button>;
        if (href?.startsWith("#")) return <a {...linkProps} aria-describedby={linkProps["aria-describedby"] === "footnote-label" ? footnoteLabelId : linkProps["aria-describedby"]} href={href}>{children}</a>;
        return href ? <a {...linkProps} href={href} target="_blank" rel="noopener noreferrer">{children}</a> : <span>{children}</span>;
      },
      img: ({ src, alt }) => src ? <a href={src} target="_blank" rel="noopener noreferrer">{alt || "Open image"}</a> : <span>{alt || "Image unavailable"}</span>,
    }}>{typeof text === "string" ? text : ""}</Markdown></div>;
}

// A streamed answer should not reparse unchanged historical Markdown.
export default memo(ResponseContent);
