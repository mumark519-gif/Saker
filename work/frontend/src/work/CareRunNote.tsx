import { AlertTriangle, Clock } from "lucide-react";
import type { CareRun } from "./api";
import { careRunText } from "./careRun";

/** A short line on a Guardian when its latest look for ideas broke off, with when it runs again. */
export default function CareRunNote({ run }: { run: CareRun | null | undefined }) {
  const text = careRunText(run);
  if (!run || !text) return null;
  const Icon = run.state === "gave_up" ? AlertTriangle : Clock;
  return (
    <p className="sk-care-run-note" data-state={run.state} role="status">
      <Icon size={14} aria-hidden />
      <span>{text} <a href={`#/run/${run.job_id}`}>See what happened</a></span>
    </p>
  );
}
