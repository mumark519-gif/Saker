import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { KeyRound, Search, Sparkles } from "lucide-react";
import BrandIcon from "../../components/BrandIcon";
import { api } from "../../lib/api";
import { Empty, Group, Page, PageHeader, Row, Segmented, Tag } from "../../components/ui/Page";

type Model = {
  id: string;
  name: string;
  provider: string;
  configured: boolean;
  roles: string[];
  popular?: boolean;
  tier?: string;
};

const PROVIDERS: Record<string, string> = { anthropic: "Anthropic", openai: "OpenAI", google: "Google", xai: "xAI" };
const providerName = (p: string) => PROVIDERS[p] ?? p.charAt(0).toUpperCase() + p.slice(1);
const ROLE: Record<string, string> = { agent: "agents", reasoning: "reasoning", coding: "coding", chat: "chat", fast: "quick tasks" };

function bestFor(roles: string[]) {
  const words = roles.map((r) => ROLE[r] ?? r);
  if (!words.length) return "";
  if (words.length === 1) return `Good for ${words[0]}`;
  return `Good for ${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

export default function AppModels() {
  const [models, setModels] = useState<Model[] | null>(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [provider, setProvider] = useState("all");

  useEffect(() => {
    void api.models()
      .then((r) => setModels(r.models as Model[]))
      .catch((e) => { setModels([]); setError(e instanceof Error ? e.message : "Couldn't load models."); });
  }, []);

  const list = models || [];
  const providers = useMemo(() => [...new Set(list.map((m) => m.provider))], [list]);
  const filtered = list.filter((m) => {
    if (provider !== "all" && m.provider !== provider) return false;
    const s = q.trim().toLowerCase();
    return !s || m.name.toLowerCase().includes(s) || providerName(m.provider).toLowerCase().includes(s);
  });
  const ready = filtered.filter((m) => m.configured);
  const needsKey = filtered.filter((m) => !m.configured);

  const row = (m: Model) => (
    <Row key={m.id}
      icon={<BrandIcon brand={m.provider === "google" ? "gemini" : m.provider} size={18} title={providerName(m.provider)} />}
      title={<span>{m.name}</span>}
      meta={[providerName(m.provider), bestFor(m.roles || [])].filter(Boolean).join(" · ")}>
      {m.configured ? <Tag tone="ok">Ready</Tag> : <Link className="set-btn" to="/app/settings/models"><KeyRound size={13} />Add key</Link>}
    </Row>
  );

  return (
    <Page>
      <PageHeader
        title="Models"
        description="Every model Saker can use, from Anthropic, OpenAI, Google and xAI. Pick one in the message bar, or let Saker choose."
        actions={<Link className="set-btn" to="/app/settings/models"><KeyRound size={14} />Your API keys</Link>}
      />
      <div className="pg-toolbar">
        <Segmented label="Provider" value={provider} onChange={setProvider}
          options={[{ id: "all", label: "All", count: list.length }, ...providers.map((p) => ({ id: p, label: providerName(p), count: list.filter((m) => m.provider === p).length }))]} />
        <label className="pg-search"><Search size={14} aria-hidden /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search models" aria-label="Search models" /></label>
      </div>
      {error && <div className="pg-alert is-error" role="alert">{error}</div>}

      {models === null ? (
        <div className="pg-rows"><div className="pg-empty"><p>Loading models…</p></div></div>
      ) : filtered.length === 0 ? (
        <div className="pg-rows"><Empty title="No models match" body="Try another name or provider." /></div>
      ) : (
        <>
          {provider === "all" && !q.trim() && (
            <Group title="Default">
              <Row icon={<Sparkles size={17} className="sk-auto-icon" />} title={<span>Auto</span>}
                   meta="Saker picks the best model that's set up for each task">
                <Tag tone="ok">Default</Tag>
              </Row>
            </Group>
          )}
          {ready.length > 0 && <Group title="Ready to use">{ready.map(row)}</Group>}
          {needsKey.length > 0 && (
            <Group title="Needs an API key" note="Add your own key for a provider to use its models. Requests with your key don't use Saker credits.">
              {needsKey.map(row)}
            </Group>
          )}
        </>
      )}
    </Page>
  );
}
