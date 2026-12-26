import { CircleAlert, CircleCheck, Loader2, RotateCcw, Wand2 } from "lucide-react";
import type { CareIdea, FollowUp } from "./api";
import { workApi } from "./api";

type Act = (key: string, work: () => Promise<unknown>) => void | Promise<void>;

/** One line under an approved idea: was it done the way the person approved it? With `act`, a difference or a stop
 *  comes with one-tap next steps: make it match, keep it as it is, or try again. Nothing while its task still runs. */
export function CareDoneLine({ idea, act, busy }: { idea: CareIdea; act?: Act; busy?: string | null }) {
  const done = idea.result?.done;
  if (!done || idea.status === "undone" || idea.status === "rolled_back") return null;
  const key = (kind: FollowUp) => `follow-${kind}-${idea.id}`;
  const follow = (kind: FollowUp, label: string, Icon: typeof Wand2, quiet = false) => act && (
    <button type="button" className={`fw-btn fw-btn-small${quiet ? " fw-btn-quiet" : ""}`} disabled={busy != null}
            aria-label={`${label}: ${idea.title}`}
            onClick={() => void act(key(kind), async () => {
              const r = await workApi.followUpIdea(idea.id, kind);
              if (kind !== "keep" && r.job_id) location.hash = `#/run/${r.job_id}`;
            })}>
      {busy === key(kind) ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Icon size={14} aria-hidden />}{label}
    </button>
  );
  if (done.state === "matches") {
    return <span className="sk-idea-result sk-idea-done" data-better><CircleCheck size={13} aria-hidden />Done just as you approved it</span>;
  }
  if (done.state === "working") {
    return (
      <span className="sk-idea-result sk-idea-done" role="status">
        <Loader2 size={13} className="sk-spin" aria-hidden />
        <span>{done.kind === "match" ? "Making it match what you approved" : "Trying again"}…{idea.job_id && <> <a href={`#/run/${idea.job_id}`}>See the task</a></>}</span>
      </span>
    );
  }
  if (done.state === "differs") {
    return (
      <span className="sk-idea-followup">
        <span className="sk-idea-result sk-idea-done" data-differs={done.kept ? undefined : ""}>
          <CircleAlert size={13} aria-hidden />
          <span>{done.kept ? "Done with a difference you kept" : "Done with a difference"}: {done.differs || "open the task to see what changed and why."}</span>
        </span>
        {!done.kept && act && (
          <span className="sk-idea-actions">
            {follow("match", "Make it match", Wand2)}
            {follow("keep", "Keep it as it is", CircleCheck, true)}
          </span>
        )}
      </span>
    );
  }
  if (done.state === "failed") {
    return (
      <span className="sk-idea-followup">
        <span className="sk-idea-result sk-idea-done" data-worse>
          <CircleAlert size={13} aria-hidden />
          <span>{done.stopped ? "You stopped it before it was done." : "Saker stopped before it was done."}
            {!act && idea.job_id && <> <a href={`#/run/${idea.job_id}`}>Open the task and reply to try again</a></>}</span>
        </span>
        {act && <span className="sk-idea-actions">{follow("retry", "Try again", RotateCcw)}</span>}
      </span>
    );
  }
  return <span className="sk-idea-result sk-idea-done"><CircleCheck size={13} aria-hidden />Done</span>;
}
