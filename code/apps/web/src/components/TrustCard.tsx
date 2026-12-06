import { useEffect } from "react";
import { createPortal } from "react-dom";
import { FilePen, FolderOpen, GitBranch, GitPullRequest, Github, Laptop, Loader2, Lock, SquareTerminal } from "lucide-react";
import type { Project } from "../lib/api";

export type Pending =
  | { kind: "clone"; repo: string; text: string }
  | { kind: "trust"; project: Project; text: string };

/**
 * Before Saker works anywhere new, it says exactly where and what it will be able to do,
 * and waits. Enter continues, Escape cancels.
 */
export default function TrustCard({ pending, busy, onContinue, onCancel }: {
  pending: Pending; busy?: boolean; onContinue: () => void; onCancel: () => void;
}) {
  const clone = pending.kind === "clone";
  const p = pending.kind === "trust" ? pending.project : null;
  const local = Boolean(p?.local_path);
  const where = clone ? pending.repo : p?.local_path || p?.github_repo || p?.name || "";

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
      if (e.key === "Enter" && !busy && !(e.target instanceof HTMLTextAreaElement)) { e.preventDefault(); onContinue(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [busy, onCancel, onContinue]);

  const title = clone ? "Clone this repository?" : local ? "Trust this folder?" : "Trust this repository?";
  const abilities = clone || !local
    ? [
        ...(clone ? [{ icon: Lock, text: "Copy it to your private cloud computer" }] : []),
        { icon: FilePen, text: "Read and edit its files" },
        { icon: SquareTerminal, text: "Run its commands and tests in a sandbox" },
        { icon: GitPullRequest, text: "Open a pull request for you to review" },
      ]
    : [
        { icon: FilePen, text: "Read and edit files in this folder" },
        { icon: SquareTerminal, text: "Run commands here, like your tests" },
        { icon: GitBranch, text: "Use git on this computer to push a branch" },
      ];

  return createPortal(
    <div className="sk-trust-backdrop" onMouseDown={() => !busy && onCancel()}>
      <div className="sk-trust" role="alertdialog" aria-modal="true" aria-labelledby="sk-trust-title" aria-describedby="sk-trust-desc"
           onMouseDown={(e) => e.stopPropagation()}>
        <div className="sk-trust-icon" aria-hidden>{clone || p?.github_repo ? <Github size={22} /> : <FolderOpen size={22} />}</div>
        <h2 id="sk-trust-title">{title}</h2>
        <p id="sk-trust-desc" className="sk-trust-sub">Saker is about to work in</p>
        <div className="sk-trust-path" title={where}>
          {clone || p?.github_repo ? <Github size={14} /> : local ? <Laptop size={14} /> : <FolderOpen size={14} />}
          <code>{where}</code>
        </div>
        <div className="sk-trust-can">
          <span>Saker will be able to</span>
          <ul>{abilities.map(({ icon: Icon, text }) => <li key={text}><Icon size={15} />{text}</li>)}</ul>
        </div>
        <p className="sk-trust-note">
          {local ? "Only trust folders whose code you'd run yourself. Saker remembers your answer for this folder."
            : "Nothing is pushed to your main branch. Saker remembers your answer for this repository."}
        </p>
        <div className="sk-trust-actions">
          <button type="button" className="sk-btn" disabled={busy} onClick={onCancel}>Cancel<kbd>Esc</kbd></button>
          <button type="button" className="sk-btn sk-btn-primary" disabled={busy} onClick={onContinue} autoFocus>
            {busy ? <><Loader2 size={15} className="sk-spin" />{clone ? "Cloning…" : "Starting…"}</>
              : <>{clone ? "Clone and continue" : local ? "Trust folder" : "Trust repository"}<kbd>↵</kbd></>}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
