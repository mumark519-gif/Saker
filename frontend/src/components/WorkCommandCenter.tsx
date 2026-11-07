import type { WorkJob, WorkMission } from "../lib/api";
import WorkOverview from "./WorkOverview";

export default function WorkCommandCenter({ loading, available, busy, onOpenRun, onNavigate }: {
  jobs: WorkJob[]; missions: WorkMission[]; loading: boolean; available: boolean; busy: boolean;
  onOpenRun: (id: string) => void;
  onNavigate: (surface: "missions" | "runs" | "artifacts" | "live-view" | "decisions" | "proof" | "routines" | "connectors") => void;
}) {
  if (loading) return <section aria-label="Work activity" aria-busy="true"><p role="status">Loading persisted Work activity…</p></section>;
  if (!available) return <section aria-label="Work activity"><p role="status">Work activity is unavailable. Retry loading before relying on a snapshot.</p></section>;
  return <section className="work-missions" aria-label="Command Center activity">
    <WorkOverview busy={busy} onOpenRun={onOpenRun} onNavigate={onNavigate}/>
    <div className="work-mission-actions">
      <button className="soft-button" onClick={() => onNavigate("live-view")}>Open Live View</button>
    </div>
  </section>;
}
