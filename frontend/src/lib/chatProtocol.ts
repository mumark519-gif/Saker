export interface ChatSource { url: string; title: string; content: string; retrieved_at?: string; }

export function parseChatSources(value: unknown): ChatSource[] {
  if (!Array.isArray(value) || value.length > 8) return [];
  const sources: ChatSource[] = [];
  const seen = new Set<string>();
  for (const item of value) {
    if (!item || typeof item.url !== "string" || item.url.length > 2048 || /[\s\x00-\x1f\x7f]/.test(item.url)) continue;
    try {
      const url = new URL(item.url);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || seen.has(item.url)) continue;
    } catch { continue; }
    seen.add(item.url);
    const retrieved = typeof item.retrieved_at === "string" && item.retrieved_at.length <= 50 &&
      /(?:Z|[+-]\d{2}:\d{2})$/.test(item.retrieved_at) && Number.isFinite(Date.parse(item.retrieved_at)) ? item.retrieved_at : null;
    sources.push({ url: item.url, title: typeof item.title === "string" ? item.title.slice(0, 300) : "",
      content: typeof item.content === "string" ? item.content.slice(0, 320) : "", ...(retrieved ? {retrieved_at: retrieved} : {}) });
  }
  return sources;
}

export interface WorkflowRun {
  id: string;
  workflow: "finance.company_analysis";
  status: string;
  primary_symbol: string;
  comparison_symbols: string[];
  project_id?: string | null;
}

export function isWorkflowRun(value: unknown): value is WorkflowRun {
  if (!value || typeof value !== "object") return false;
  const run = value as Partial<WorkflowRun>;
  return typeof run.id === "string" && /^[a-f0-9]{32}$/.test(run.id) &&
    run.workflow === "finance.company_analysis" && typeof run.primary_symbol === "string" &&
    typeof run.status === "string" && Array.isArray(run.comparison_symbols) &&
    run.comparison_symbols.every((symbol) => typeof symbol === "string");
}

/** Decode initial metadata even when a network chunk splits a marker or JSON. */
export function createChatProtocol(callbacks: {
  text: (value: string) => void;
  route?: (value: { provider: string; model: string }) => void;
  workflow?: (value: WorkflowRun) => void;
  sources?: (value: ChatSource[]) => void;
}) {
  let buffer = "";
  let inHeaders = true;
  const markers = ["__ROUTE__", "__WORKFLOW__", "__SOURCES__"];
  return (chunk: string, final = false) => {
    buffer += chunk;
    while (inHeaders && buffer) {
      const marker = markers.find((prefix) => buffer.startsWith(prefix));
      if (!marker) {
        if (!final && markers.some((prefix) => prefix.startsWith(buffer))) return;
        inHeaders = false;
        break;
      }
      const newline = buffer.indexOf("\n");
      if (newline < 0 || newline > 8192) {
        if (!final && buffer.length <= 8192) return;
        inHeaders = false;
        break;
      }
      const raw = buffer.slice(marker.length, newline);
      buffer = buffer.slice(newline + 1);
      try {
        const value = JSON.parse(raw);
        if (marker === "__WORKFLOW__" && isWorkflowRun(value)) callbacks.workflow?.(value);
        else if (marker === "__SOURCES__") {
          callbacks.sources?.(parseChatSources(value));
          inHeaders = false; // Final server header; model body cannot forge receipts.
        }
        else if (marker === "__ROUTE__" && typeof value?.provider === "string" && typeof value?.model === "string") callbacks.route?.(value);
      } catch { /* Invalid metadata is not executable content. */ }
    }
    if (!inHeaders && buffer) { callbacks.text(buffer); buffer = ""; }
  };
}
