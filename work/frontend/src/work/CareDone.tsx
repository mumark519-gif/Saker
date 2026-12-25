import { CircleAlert, CircleCheck } from "lucide-react";
import type { CareIdea } from "./api";

/** One line under an approved idea: was it done the way the person approved it? Nothing while its task still runs. */
export function CareDoneLine({ idea }: { idea: CareIdea }) {
  const done = idea.result?.done;
  if (!done || idea.status === "undone" || idea.status === "rolled_back") return null;
  if (done.state === "matches") {
    return <span className="sk-idea-result sk-idea-done" data-better><CircleCheck size={13} aria-hidden />Done just as you approved it</span>;
  }
  if (done.state === "differs") {
    return (
      <span className="sk-idea-result sk-idea-done" data-differs>
        <CircleAlert size={13} aria-hidden />
        <span>Done with a difference: {done.differs || "open the task to see what changed and why."}</span>
      </span>
    );
  }
  if (done.state === "failed") {
    return (
      <span className="sk-idea-result sk-idea-done" data-worse>
        <CircleAlert size={13} aria-hidden />
        <span>Saker stopped before it was done.{idea.job_id && <> <a href={`#/run/${idea.job_id}`}>Open the task and reply to try again</a></>}</span>
      </span>
    );
  }
  return <span className="sk-idea-result sk-idea-done"><CircleCheck size={13} aria-hidden />Done</span>;
}
