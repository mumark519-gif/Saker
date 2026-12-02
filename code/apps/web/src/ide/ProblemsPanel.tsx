import { CircleCheck, CircleX, Info, TriangleAlert } from "lucide-react";
import { FileIcon } from "./FileTreeView";

export type IdeProblem = {
  path: string;
  line: number;
  column?: number;
  severity: "error" | "warning" | "info" | "hint" | string;
  message: string;
  source?: string;
};

type Props = {
  projectId: string;
  activePath: string | null;
  problems: IdeProblem[];
  onProblems: (p: IdeProblem[]) => void;
  /** When true, the language server is owned by IdeWorkspace; this panel only renders. */
  managedExternally?: boolean;
  onOpen?: (path: string, line: number) => void;
};

const ICON = { error: CircleX, warning: TriangleAlert } as Record<string, typeof Info>;

export default function ProblemsPanel({ problems, onOpen }: Props) {
  const real = problems.filter((p) => p.path && p.message && !(p.severity === "info" && /^no (problems|diagnostics)/i.test(p.message)));
  if (real.length === 0) {
    return <p className="kide-panel-empty"><CircleCheck size={14} />No problems in open files.</p>;
  }
  const byFile = new Map<string, IdeProblem[]>();
  for (const p of real) byFile.set(p.path, [...(byFile.get(p.path) || []), p]);
  return (
    <div className="kprob">
      {[...byFile.entries()].map(([path, list]) => (
        <div key={path}>
          <div className="kprob-file"><FileIcon name={path.split("/").pop() || path} /><span>{path.split("/").pop()}</span><em>{path}</em><span className="ksc-count">{list.length}</span></div>
          {list.map((p, i) => {
            const Icon = ICON[p.severity] || Info;
            return (
              <button key={`${p.line}-${i}`} type="button" className={`kprob-row kprob-${p.severity}`} onClick={() => onOpen?.(p.path, p.line)}>
                <Icon size={13} />
                <span className="kprob-msg">{p.message}</span>
                {p.source && <span className="kprob-src">{p.source}</span>}
                <span className="kprob-pos">Ln {p.line}{p.column ? `, Col ${p.column}` : ""}</span>
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}
