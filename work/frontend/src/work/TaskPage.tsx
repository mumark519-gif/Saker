import { useEffect, useState } from "react";
import AgentRun from "./AgentRun";
import RunView from "./RunView";
import { workApi } from "./api";

// Agent tasks open as a conversation; older planned tasks keep their step-by-step view.
export default function TaskPage({ jobId, onChange, plan }: { jobId: string; onChange: () => void; plan: string | null }) {
  const [kind, setKind] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setKind(null); setError(null);
    workApi.job(jobId).then(job => live && setKind(job.kind || "general"))
      .catch(e => live && setError(e instanceof Error ? e.message : "Couldn't open this task."));
    return () => { live = false; };
  }, [jobId]);
  if (error) return <p className="fw-banner fw-banner-error">{error}</p>;
  if (!kind) return <div className="fw-loading">Opening the task…</div>;
  return kind === "agent"
    ? <AgentRun jobId={jobId} onChange={onChange} plan={plan} />
    : <RunView jobId={jobId} registerMode={() => undefined} onChange={onChange} />;
}
