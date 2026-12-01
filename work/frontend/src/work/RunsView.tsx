import { useEffect, useMemo, useState } from "react";
import { tone, workApi, type Job } from "./api";
import { JobList } from "./Home";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "needs", label: "Needs you" },
  { id: "live", label: "In progress" },
  { id: "proven", label: "Proven" },
  { id: "stopped", label: "Stopped" },
] as const;

export default function RunsView() {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("all");
  const [query, setQuery] = useState("");

  useEffect(() => {
    let live = true;
    const load = () => workApi.jobs().then(j => live && setJobs(j))
      .catch(e => live && setError(e instanceof Error ? e.message : "Could not load runs."));
    void load();
    const timer = window.setInterval(load, 8000);
    return () => { live = false; window.clearInterval(timer); };
  }, []);

  const shown = useMemo(() => (jobs ?? []).filter(job => {
    const t = tone(job.status);
    const matches = filter === "all" || t === filter || (filter === "live" && t === "idle");
    return matches && (job.title || job.goal).toLowerCase().includes(query.trim().toLowerCase());
  }), [jobs, filter, query]);

  return (
    <div className="fw-page">
      <header className="fw-page-head">
        <h1>Runs</h1>
        <input className="fw-search" type="search" placeholder="Search runs" value={query}
               onChange={e => setQuery(e.target.value)} aria-label="Search runs" />
      </header>
      <div className="fw-tabs" role="tablist" aria-label="Filter runs">
        {FILTERS.map(f => (
          <button key={f.id} role="tab" aria-selected={filter === f.id} onClick={() => setFilter(f.id)}>{f.label}</button>
        ))}
      </div>
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {jobs === null ? <p className="fw-empty">Loading runs…</p>
        : shown.length === 0 ? <p className="fw-empty">No runs match. <a href="#/">Start a task</a>.</p>
        : <div className="fw-panel fw-panel-flush"><JobList jobs={shown} /></div>}
    </div>
  );
}
