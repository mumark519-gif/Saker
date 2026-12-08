// Diagrams and charts in Saker's answers, like Claude's inline visuals.
// ```mermaid blocks become diagrams (mermaid loads only when an answer has one);
// ```chart blocks hold a small JSON spec and become bar, line or pie charts drawn here, in Saker's colours.
import DOMPurify from "dompurify";

export type ChartSpec = {
  type?: "bar" | "line" | "pie";
  title?: string;
  labels: string[];
  series: { name?: string; values: number[] }[];
  unit?: string;
};

const PALETTE = ["#20b486", "#5b8def", "#e0a234", "#d4566b", "#8e6bd8", "#3fb6c6"];
const esc = (t: string) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const fmt = (n: number) => Math.abs(n) >= 1e6 ? `${+(n / 1e6).toFixed(1)}M` : Math.abs(n) >= 1e4 ? `${+(n / 1e3).toFixed(1)}k` : `${+n.toFixed(2)}`;

export function parseChart(source: string): ChartSpec | null {
  try {
    const spec = JSON.parse(source) as ChartSpec;
    if (!Array.isArray(spec.labels) || !Array.isArray(spec.series) || !spec.series.length) return null;
    spec.series = spec.series.slice(0, 6).map(s => ({ name: String(s.name ?? ""), values: (s.values || []).map(Number).slice(0, 60) }));
    spec.labels = spec.labels.slice(0, 60).map(String);
    return spec;
  } catch { return null; }
}

/** A chart as SVG (no library): readable on a phone, with a legend and values. */
export function chartSvg(spec: ChartSpec): string {
  const W = 640, H = 340, pad = { l: 48, r: 16, t: spec.title ? 36 : 16, b: 56 };
  const title = spec.title ? `<text x="${W / 2}" y="22" text-anchor="middle" class="ch-title">${esc(spec.title)}</text>` : "";
  const legend = spec.series.length > 1 || spec.type === "pie"
    ? (spec.type === "pie" ? spec.labels : spec.series.map(s => s.name || "")).map((name, i) =>
        `<g transform="translate(${pad.l + i * 120},${H - 14})"><rect width="10" height="10" rx="2" fill="${PALETTE[i % PALETTE.length]}"/><text x="14" y="9" class="ch-legend">${esc(String(name).slice(0, 16))}</text></g>`).join("")
    : "";
  if (spec.type === "pie") {
    const values = spec.series[0].values.map(v => Math.max(0, v));
    const total = values.reduce((a, b) => a + b, 0) || 1;
    let angle = -Math.PI / 2;
    const cx = W / 2, cy = (H - 30) / 2 + 10, r = Math.min(W, H - 60) / 2 - 20;
    const slices = values.map((v, i) => {
      const a = (v / total) * Math.PI * 2;
      const x1 = cx + r * Math.cos(angle), y1 = cy + r * Math.sin(angle);
      angle += a;
      const x2 = cx + r * Math.cos(angle), y2 = cy + r * Math.sin(angle);
      const mid = angle - a / 2;
      const label = a > 0.25 ? `<text x="${cx + r * 0.62 * Math.cos(mid)}" y="${cy + r * 0.62 * Math.sin(mid)}" text-anchor="middle" class="ch-pie">${Math.round((v / total) * 100)}%</text>` : "";
      return `<path d="M${cx},${cy} L${x1},${y1} A${r},${r} 0 ${a > Math.PI ? 1 : 0} 1 ${x2},${y2} Z" fill="${PALETTE[i % PALETTE.length]}"/>${label}`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(spec.title || "Chart")}">${title}${slices}${legend}</svg>`;
  }
  const all = spec.series.flatMap(s => s.values);
  const max = Math.max(0, ...all), min = Math.min(0, ...all);
  const span = max - min || 1;
  const iw = W - pad.l - pad.r, ih = H - pad.t - pad.b;
  const y = (v: number) => pad.t + ih - ((v - min) / span) * ih;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => min + f * span);
  const grid = ticks.map(v => `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" class="ch-grid"/><text x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end" class="ch-axis">${fmt(v)}</text>`).join("");
  const n = spec.labels.length || 1;
  const step = iw / n;
  const every = Math.ceil(n / 10);
  const xlabels = spec.labels.map((l, i) => i % every ? "" :
    `<text x="${pad.l + step * i + step / 2}" y="${H - pad.b + 16}" text-anchor="middle" class="ch-axis">${esc(l.slice(0, 12))}</text>`).join("");
  let marks = "";
  if (spec.type === "line") {
    marks = spec.series.map((s, si) => {
      const pts = s.values.map((v, i) => `${pad.l + step * i + step / 2},${y(v)}`).join(" ");
      return `<polyline points="${pts}" fill="none" stroke="${PALETTE[si % PALETTE.length]}" stroke-width="2.5" stroke-linejoin="round"/>`
        + s.values.map((v, i) => `<circle cx="${pad.l + step * i + step / 2}" cy="${y(v)}" r="3" fill="${PALETTE[si % PALETTE.length]}"><title>${esc(spec.labels[i] || "")}: ${fmt(v)}</title></circle>`).join("");
    }).join("");
  } else {
    const groups = spec.series.length;
    const bw = Math.max(3, (step * 0.72) / groups);
    marks = spec.series.map((s, si) => s.values.map((v, i) => {
      const x = pad.l + step * i + (step - bw * groups) / 2 + bw * si;
      const top = Math.min(y(v), y(0)), h = Math.abs(y(v) - y(0));
      return `<rect x="${x}" y="${top}" width="${bw - 1}" height="${Math.max(h, 1)}" rx="2" fill="${PALETTE[si % PALETTE.length]}"><title>${esc(spec.labels[i] || "")}: ${fmt(v)}${spec.unit ? ` ${esc(spec.unit)}` : ""}</title></rect>`;
    }).join("")).join("");
  }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(spec.title || "Chart")}">${title}${grid}${marks}${xlabels}${legend}</svg>`;
}

/** Visual sources travel base64-encoded in data attributes: the sanitizer drops attribute values with "-->". */
export function encodeSource(text: string): string {
  return btoa(unescape(encodeURIComponent(text)));
}
function decodeSource(value: string | undefined): string {
  if (!value) return "";
  try { return decodeURIComponent(escape(atob(value))); } catch { return ""; }
}

let mermaidReady: Promise<typeof import("mermaid").default> | null = null;
let count = 0;

/** Draw every diagram and chart inside an answer that hasn't been drawn yet. */
export async function hydrateVisuals(root: HTMLElement | null) {
  if (!root) return;
  for (const el of Array.from(root.querySelectorAll<HTMLElement>(".sk-chart:not([data-done])"))) {
    el.dataset.done = "1";
    const spec = parseChart(decodeSource(el.dataset.chart));
    if (spec) el.innerHTML = DOMPurify.sanitize(chartSvg(spec), { USE_PROFILES: { svg: true } });
  }
  const diagrams = Array.from(root.querySelectorAll<HTMLElement>(".sk-diagram:not([data-done])"));
  if (!diagrams.length) return;
  mermaidReady ??= import("mermaid").then(m => {
    const dark = document.documentElement.dataset.theme === "dark" || document.documentElement.classList.contains("dark");
    m.default.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "neutral", fontFamily: "inherit" });
    return m.default;
  });
  const mermaid = await mermaidReady;
  for (const el of diagrams) {
    el.dataset.done = "1";
    const source = decodeSource(el.dataset.mermaid);
    const id = `sk-mermaid-${++count}`;
    try {
      // Check first: a failed render would otherwise leave mermaid's error picture on the page.
      if (!source || !(await mermaid.parse(source, { suppressErrors: true }))) throw new Error("not a diagram");
      const { svg } = await mermaid.render(id, source);
      el.innerHTML = DOMPurify.sanitize(svg, { USE_PROFILES: { svg: true, svgFilters: true }, ADD_TAGS: ["foreignObject"] });
      el.classList.add("is-drawn");
    } catch {
      el.classList.add("is-failed");  // keep the source visible if it can't be drawn
    } finally {
      document.getElementById(`d${id}`)?.remove();  // mermaid's scratch element
    }
  }
}
