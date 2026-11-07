import { useEffect, useRef, useState } from "react";
import type { ProductSurface } from "../app/App";
import ProductSwitcher from "./ProductSwitcher";
import {
  ApiError, briefNewsStory,
  createNewsAlert, deleteNewsAlert, getNewsCluster, getNewsSources, investigateNewsStory, listNewsAlertEvents,
  listNewsAlerts, listNewsStories, listProjects, setNewsAlertEnabled,
  saveNewsStory, unsaveNewsStory,
  type NewsAlert, type NewsAlertEvent, type NewsCluster, type NewsSource, type NewsStory, type NewsStoryBrief, type Project,
} from "../lib/api";

const categories = ["all", "top", "business", "markets", "technology", "science", "world"] as const;
type Category = typeof categories[number];

function detail(error: unknown): string {
  if (error instanceof ApiError && error.status >= 500) return "Falcon News is temporarily unavailable. Your search is preserved; try again shortly.";
  return error instanceof Error ? error.message : "Falcon News could not load this request.";
}

export default function NewsView({ onMenuClick, onNavigate, onFinanceCompany, onAskStory }: {
  onMenuClick: () => void;
  onNavigate: (surface: ProductSurface) => void;
  onFinanceCompany: (symbol: string) => void;
  onAskStory: (id: string) => void;
}) {
  const [category, setCategory] = useState<Category>("all");
  const [query, setQuery] = useState("");
  const [savedOnly, setSavedOnly] = useState(false);
  const [alertsView, setAlertsView] = useState(false);
  const [alertKeyword, setAlertKeyword] = useState("");
  const [alertCategory, setAlertCategory] = useState("");
  const [alerts, setAlerts] = useState<NewsAlert[]>([]);
  const [alertEvents, setAlertEvents] = useState<NewsAlertEvent[]>([]);
  const [cluster, setCluster] = useState<NewsCluster | null>(null);
  const [briefs, setBriefs] = useState<Record<string, NewsStoryBrief>>({});
  const [alertsLoading, setAlertsLoading] = useState(false);
  const [stories, setStories] = useState<NewsStory[]>([]);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const feedGeneration = useRef(0);
  const [sources, setSources] = useState<NewsSource[]>([]);
  const [configured, setConfigured] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    let live = true;
    void Promise.all([getNewsSources(), listProjects()]).then(([status, hubs]) => {
      if (!live) return;
      setConfigured(status.configured);
      setSources(status.sources);
      setProjects(hubs);
      setProjectId(current => current || hubs[0]?.id || "");
    }).catch(cause => { if (live) setError(detail(cause)); });
    return () => { live = false; };
  }, [retryKey]);

  useEffect(() => {
    let live = true;
    feedGeneration.current += 1;
    setNextOffset(null);
    setLoadingMore(false);
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError(null);
      void listNewsStories({ category: savedOnly || category === "all" ? undefined : category, query: query.trim(), savedOnly })
        .then(page => { if (live) { setStories(page.stories); setNextOffset(page.next_offset); } })
        .catch(cause => { if (live) setError(detail(cause)); })
        .finally(() => { if (live) setLoading(false); });
    }, 220);
    return () => { live = false; window.clearTimeout(timer); };
  }, [category, query, savedOnly, retryKey]);

  const loadMore = async () => {
    if (nextOffset === null || loadingMore) return;
    const generation = feedGeneration.current;
    setLoadingMore(true);
    setError(null);
    try {
      const page = await listNewsStories({ category: savedOnly || category === "all" ? undefined : category,
        query: query.trim(), savedOnly, offset: nextOffset });
      if (generation !== feedGeneration.current) return;
      setStories(rows => [...rows, ...page.stories.filter(story => !rows.some(row => row.id === story.id))]);
      setNextOffset(page.next_offset);
    } catch (cause) { if (generation === feedGeneration.current) setError(detail(cause)); }
    finally { if (generation === feedGeneration.current) setLoadingMore(false); }
  };

  useEffect(() => {
    if (!alertsView) return;
    let live = true;
    setAlertsLoading(true);
    void Promise.all([listNewsAlerts(), listNewsAlertEvents()])
      .then(([rules, events]) => { if (live) { setAlerts(rules); setAlertEvents(events); } })
      .catch(cause => { if (live) setError(detail(cause)); })
      .finally(() => { if (live) setAlertsLoading(false); });
    return () => { live = false; };
  }, [alertsView]);

  const addAlert = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!alertKeyword.trim()) return;
    setBusyId("new-alert");
    setError(null);
    try {
      const created = await createNewsAlert(alertKeyword.trim(), alertCategory || null);
      setAlerts(rows => [created, ...rows]);
      setAlertKeyword("");
    } catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const toggleAlert = async (alert: NewsAlert) => {
    setBusyId(alert.id);
    setError(null);
    try {
      const changed = await setNewsAlertEnabled(alert.id, !alert.enabled);
      setAlerts(rows => rows.map(row => row.id === changed.id ? changed : row));
    } catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const removeAlert = async (alert: NewsAlert) => {
    setBusyId(alert.id);
    setError(null);
    try {
      await deleteNewsAlert(alert.id);
      setAlerts(rows => rows.filter(row => row.id !== alert.id));
      setAlertEvents(rows => rows.filter(row => row.alert_id !== alert.id));
    } catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const toggleSave = async (story: NewsStory) => {
    setBusyId(story.id);
    setError(null);
    try {
      if (story.saved) await unsaveNewsStory(story.id);
      else await saveNewsStory(story.id);
      setStories(rows => savedOnly && story.saved
        ? rows.filter(row => row.id !== story.id)
        : rows.map(row => row.id === story.id ? { ...row, saved: !story.saved } : row));
    } catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const investigate = async (story: NewsStory) => {
    if (!projectId) { setError("Choose or create a Hub before starting a Work investigation."); return; }
    setBusyId(story.id);
    setError(null);
    try {
      const run = await investigateNewsStory(story.id, projectId);
      setNotice(`Investigation queued as Work Run ${run.id.slice(0, 8)}. Open Work to run and inspect it.`);
    } catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const compareSources = async (story: NewsStory) => {
    if (cluster?.anchor_id === story.id) { setCluster(null); return; }
    setBusyId(story.id);
    setError(null);
    try { setCluster(await getNewsCluster(story.id)); }
    catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const summarizeExcerpt = async (story: NewsStory) => {
    if (briefs[story.id]) { setBriefs(current => { const next = { ...current }; delete next[story.id]; return next; }); return; }
    setBusyId(story.id);
    setError(null);
    try { const brief = await briefNewsStory(story.id); setBriefs(current => ({ ...current, [story.id]: brief })); }
    catch (cause) { setError(detail(cause)); }
    finally { setBusyId(null); }
  };

  const sourceHealth = sources.length
    ? `${sources.filter(source => source.last_success_at && !source.last_error_type).length}/${sources.length} sources refreshed`
    : "No licensed feeds configured";

  return <div className="news-view news-product" aria-label="Falcon News product">
    <header className="news-header news-product-topbar">
      <ProductSwitcher currentSurface="news" onNavigate={onNavigate} variant="topbar" />
      <div><small>FALCON NEWS</small><h1>Markets. Policy. Technology. Sourced.</h1>
        <p>Publisher headlines with timestamps, source links, AI excerpt briefs, and Work handoff — no fabricated live wire.</p></div>
      <span className="news-source-health" title="Feed health is based on the last scheduler refresh">{sourceHealth}</span>
    </header>
    <div className="news-toolbar">
      <nav aria-label="News categories">
        {categories.map(item => <button key={item} className={!alertsView && !savedOnly && category === item ? "active" : ""}
          onClick={() => { setAlertsView(false); setSavedOnly(false); setCategory(item); }}>{item === "all" ? "Latest" : item[0].toUpperCase() + item.slice(1)}</button>)}
        <button className={!alertsView && savedOnly ? "active" : ""} onClick={() => { setAlertsView(false); setSavedOnly(true); }}>Saved</button>
        <button className={alertsView ? "active" : ""} onClick={() => setAlertsView(true)}>Alerts</button>
      </nav>
      {!alertsView && <input aria-label="Search stories" placeholder="Search sourced stories" value={query}
        onChange={event => setQuery(event.target.value)} />
      }
    </div>
      {error && <div className="news-feedback error" role="alert"><span>{error}</span><button type="button" onClick={() => { setError(null); setRetryKey(value => value + 1); }}>Retry</button></div>}
    {notice && <div className="news-feedback" role="status">{notice} <button onClick={() => onNavigate("work")}>Open Work →</button></div>}
    {!configured && <div className="news-empty"><h2>News feeds are not connected</h2>
      <p>An operator must configure licensed RSS or Atom feeds before Falcon can show current stories. Falcon will not fabricate live headlines.</p></div>}
    {alertsView && <section className="news-alerts">
      <h2>Story alerts</h2><p>Get an in-app event when a newly ingested, recent sourced story matches a keyword. Alerts do not send email or push notifications.</p>
      <form onSubmit={event => void addAlert(event)} className="news-alert-form">
        <input aria-label="Alert keyword" placeholder="Company, ticker, or topic" maxLength={120} value={alertKeyword} onChange={event => setAlertKeyword(event.target.value)} />
        <select aria-label="Alert category" value={alertCategory} onChange={event => setAlertCategory(event.target.value)}>
          <option value="">All categories</option>{categories.filter(item => item !== "all").map(item => <option key={item} value={item}>{item[0].toUpperCase() + item.slice(1)}</option>)}
        </select>
        <button disabled={busyId === "new-alert" || alertKeyword.trim().length < 2}>Create alert</button>
      </form>
      {alertsLoading ? <p role="status">Loading alerts…</p> : <>
        {!alerts.length && <p>No alerts yet. Create one to follow a topic.</p>}
        {alerts.map(alert => <div className="news-alert-row" key={alert.id}>
          <div><strong>{alert.keyword}</strong><small>{alert.category || "All categories"} · {alert.enabled ? "On" : "Paused"}{alert.last_triggered_at ? ` · Last match ${new Date(alert.last_triggered_at).toLocaleString()}` : ""}</small></div>
          <button disabled={busyId === alert.id} onClick={() => void toggleAlert(alert)}>{alert.enabled ? "Pause" : "Resume"}</button>
          <button disabled={busyId === alert.id} onClick={() => void removeAlert(alert)}>Delete</button>
        </div>)}
        <h3>Recent matches</h3>
        {!alertEvents.length && <p>No matches yet. Only newly ingested stories can trigger alerts.</p>}
        {alertEvents.map(item => <article className="news-alert-event" key={item.id}>
          <small>Matched “{item.keyword}” · {new Date(item.created_at).toLocaleString()} · {item.story.source}</small>
          <a href={item.story.url} target="_blank" rel="noopener noreferrer">{item.story.title} ↗</a>
        </article>)}
      </>}
    </section>}
    {!alertsView && <div className="news-workspace">
    <div className="news-feed-column">
    {!alertsView && configured && !loading && !stories.length && <div className="news-empty"><h2>No stories found</h2>
      <p>Try another category or search. Check source health if fresh stories have not arrived.</p></div>}
    {!alertsView && loading && <div className="news-empty" role="status">Loading sourced stories…</div>}
    {!alertsView && !loading && stories.length > 0 && <div className="news-list">
      {stories.map(story => <article className="news-card" key={story.id}>
        <div className="news-meta"><span>{story.source}</span><span>{story.category}</span>
          <span>{story.published_at ? new Date(story.published_at).toLocaleString() : "Publication time unavailable"}</span>
          {story.stale && <span className="news-stale">Old or undated</span>}</div>
        <h2><a href={story.url} target="_blank" rel="noopener noreferrer">{story.title}</a></h2>
        {story.summary && <p>{story.summary}</p>}
        {story.linked_companies.length > 0 && <div className="news-company-mentions" aria-label="Possible company mentions">
          {story.linked_companies.map(company => <button key={company.symbol} type="button"
            title={`Publisher text mentions ${company.name}; identity checked by ${company.identity_provider}. This does not establish cause or impact.`}
            onClick={() => onFinanceCompany(company.symbol)}>Finance: {company.symbol} →</button>)}
        </div>}
        <div className="news-actions">
          <a href={story.url} target="_blank" rel="noopener noreferrer">Read original ↗</a>
          <button disabled={busyId === story.id} onClick={() => void toggleSave(story)}>{story.saved ? "Remove saved" : "Save"}</button>
          <button disabled={busyId === story.id} onClick={() => void compareSources(story)}>{cluster?.anchor_id === story.id ? "Hide sources" : "Compare sources"}</button>
          <button disabled={busyId === story.id || !story.summary} onClick={() => void summarizeExcerpt(story)}>{briefs[story.id] ? "Hide AI brief" : busyId === story.id ? "Preparing brief…" : "AI excerpt brief"}</button>
          <button disabled={busyId === story.id || !projectId} onClick={() => void investigate(story)}>Investigate in Work</button>
          <button onClick={() => onAskStory(story.id)}>Discuss in Chat</button>
        </div>
        {briefs[story.id] && <section className="news-ai-brief" aria-label="AI excerpt brief">
          <strong>AI excerpt brief</strong><p>{briefs[story.id].brief}</p>
          <small>{briefs[story.id].limitation}</small>
          <a href={briefs[story.id].citation.url} target="_blank" rel="noopener noreferrer">Source: {briefs[story.id].citation.publisher} ↗</a>
          <button onClick={() => onNavigate("artifacts")}>Saved to Artifacts →</button>
        </section>}
        {cluster?.anchor_id === story.id && <section className="news-cluster" aria-label="Related source timeline">
          <h3>Related source timeline</h3><p>{cluster.note}</p>
          <p>{cluster.sources.length} named source{cluster.sources.length === 1 ? "" : "s"} · {cluster.stories.length} linked article{cluster.stories.length === 1 ? "" : "s"} · {cluster.timeline.length} observed version{cluster.timeline.length === 1 ? "" : "s"}</p>
          <ol>{cluster.timeline.map((item, index) => <li key={`${item.story_id}-${item.observed_at}-${index}`}>
            <time>Observed {new Date(item.observed_at).toLocaleString()}</time>
            <span>{item.source}</span>
            <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title} ↗</a>
            {item.published_at && <small>Published {new Date(item.published_at).toLocaleString()}</small>}
            {item.summary && <p>{item.summary}</p>}
          </li>)}</ol>
        </section>}
      </article>)}
      {nextOffset !== null && <button className="news-load-more" type="button" disabled={loadingMore}
        onClick={() => void loadMore()}>{loadingMore ? "Loading more stories…" : "Load more stories"}</button>}
    </div>}
    </div>
    <aside className="news-handoff"><label htmlFor="news-hub">Investigation desk</label>
      <p>Send a story into Work with source attribution preserved.</p>
      <select id="news-hub" value={projectId} onChange={event => setProjectId(event.target.value)}>
        {!projects.length && <option value="">No Hubs yet</option>}
        {projects.map(project => <option value={project.id} key={project.id}>{project.name}</option>)}
      </select>
      {!projects.length && <button onClick={() => onNavigate("projects")}>Create a Hub →</button>}
      <p>{sourceHealth}</p>
    </aside>
    </div>}
  </div>;
}
