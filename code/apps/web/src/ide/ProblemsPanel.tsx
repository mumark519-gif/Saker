import { CircleCheck, CircleX, Info, Sparkles, TriangleAlert } from "lucide-react";
import { FileIcon } from "./FileTreeView";

export type IdeProblem = {
  path: string;
  line: number;
  column?: number;
  severity: "error" | "warning" | "info" | "hint" | string;
  message: string;
  source?: string;
};

const ICON = { error: CircleX, warning: TriangleAlert } as Record<string, typeof Info>;

export default function ProblemsPanel({ problems, onOpen, onFix }: { problems: IdeProblem[]; onOpen: (path: string, line: number, column?: number) => void; /** Hand these to the agent. */ onFix: (list: IdeProblem[]) => void }) {
  if (problems.length === 0) return <p className="kide-panel-empty"><CircleCheck size={14} />No problems found in the files you've opened.</p>;
  const byFile = new Map<string, IdeProblem[]>();
  for (const p of problems) byFile.set(p.path, [...(byFile.get(p.path) || []), p]);
  return (
    <div className="kprob">
      {[...byFile.entries()].map(([path, list]) => (
        <div key={path}>
          <div className="kprob-file"><FileIcon name={path.split("/").pop() || path} /><span>{path.split("/").pop()}</span><em>{path}</em><span className="ksc-count">{list.length}</span>
            <button type="button" className="ksc-link" onClick={() => onFix(list)}><Sparkles size={12} />Fix with AI</button></div>
          {list.slice(0, 200).map((p, i) => {
            const Icon = ICON[p.severity] || Info;
            return (
              <button key={`${p.line}-${i}`} type="button" className={`kprob-row kprob-${p.severity}`} onClick={() => onOpen(p.path, p.line, p.column)}>
                <Icon size={13} /><span className="kprob-msg">{p.message}</span>{p.source && <span className="kprob-src">{p.source}</span>}
                <span className="kprob-pos">Ln {p.line}{p.column ? `, Col ${p.column}` : ""}</span>
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}
