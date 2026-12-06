import { Github, Laptop, Loader2, ShieldCheck } from "lucide-react";
import type { Project } from "../lib/api";

export type Pending =
  | { kind: "clone"; repo: string; text: string }
  | { kind: "trust"; project: Project; text: string };

/** Before Saker starts in a new folder or repo: say exactly where, and let the person continue or cancel. */
export default function TrustCard({ pending, busy, onContinue, onCancel }: {
  pending: Pending; busy?: boolean; onContinue: () => void; onCancel: () => void;
}) {
  const clone = pending.kind === "clone";
  const p = pending.kind === "trust" ? pending.project : null;
  const where = clone ? pending.repo : p?.local_path || p?.github_repo || p?.name || "";
  return (
    <div className="sk-trust" role="dialog" aria-label={clone ? "Clone this repository?" : "Trust this folder?"}>
      <div className="sk-trust-icon">{clone || p?.github_repo ? <Github size={18} /> : p?.local_path ? <Laptop size={18} /> : <ShieldCheck size={18} />}</div>
      <div className="sk-trust-body">
        <strong>{clone ? `Clone ${pending.repo} and work on it?` : `Work in ${p?.name}?`}</strong>
        <code>{where}</code>
        <p>
          {clone
            ? "Saker will copy this repository, make the changes on a new branch, run the tests, and open a pull request for you to review."
            : p?.local_path
              ? "Saker will read and edit files in this folder on your computer and run commands there. Only continue if you trust the code in it."
              : "Saker will read and edit files in this repository and run its commands in a sandbox. Changes go on a new branch."}
        </p>
        <div className="sk-trust-actions">
          <button type="button" className="sk-btn sk-btn-primary" disabled={busy} onClick={onContinue} autoFocus>
            {busy ? <><Loader2 size={15} className="sk-spin" /> {clone ? "Cloning…" : "Starting…"}</> : clone ? "Clone and continue" : "Trust and continue"}
          </button>
          <button type="button" className="sk-btn" disabled={busy} onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </div>
  );
}
