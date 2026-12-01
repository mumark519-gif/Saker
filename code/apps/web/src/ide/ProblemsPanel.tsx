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
  /** When true, LSP is owned by IdeWorkspace (lspBridge); this panel only renders. */
  managedExternally?: boolean;
};

export default function ProblemsPanel({ problems, managedExternally }: Props) {
  return (
    <div className="kide-problems">
      {!managedExternally && (
        <div className="muted" style={{ marginBottom: 6 }}>
          Open a file to start LSP diagnostics (completion / hover / definition via language server).
        </div>
      )}
      <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {problems.map((p, i) => (
          <li
            key={`${p.path}:${p.line}:${i}`}
            style={{ padding: "2px 0", fontFamily: "ui-monospace, monospace", fontSize: 12 }}
          >
            <span
              style={{
                color: p.severity === "error" ? "#f87171" : p.severity === "warning" ? "#fbbf24" : "#a3a3a3",
              }}
            >
              [{p.severity}]
            </span>{" "}
            {p.path}:{p.line}
            {p.column ? `:${p.column}` : ""} — {p.message}
          </li>
        ))}
      </ul>
    </div>
  );
}
