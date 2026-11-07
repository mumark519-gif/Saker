import { useState } from "react";
import type { WorkJobEvent } from "../lib/api";
import { workActivityLabel } from "../lib/workActivity";

export default function WorkTrail({ events = [], refreshing, onRefresh }: {
  events?: WorkJobEvent[];
  refreshing: boolean;
  onRefresh: () => void;
}) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const visible = events.filter(event => `${workActivityLabel(event.type)} ${event.message}`.toLowerCase().includes(needle));
  return <section className="work-timeline" aria-label="Run Trail">
    <header><strong>Trail</strong><button className="soft-button" disabled={refreshing} onClick={onRefresh}>Refresh Run</button></header>
    <p>Recorded actions and observations. An event alone does not prove successful completion.</p>
    <label>Filter activity <input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search recorded activity" /></label>
    <small>{visible.length} of {events.length} recorded events</small>
    {!events.length ? <p>No activity has been recorded for this Run yet.</p> : !visible.length ? <p>No activity matches this filter.</p> : visible.map(event => <div key={event.id}>
      <span className="task-state" />
      <div>
        <strong>{workActivityLabel(event.type)}</strong>
        {event.created_at && <small><time dateTime={event.created_at}>{event.created_at}</time></small>}
        <p>{event.message}</p>
        <details><summary>Recorded evidence</summary><small>Event {event.id} · {event.type}</small><pre>{JSON.stringify(event.payload ?? {}, null, 2)}</pre></details>
      </div>
    </div>)}
  </section>;
}
