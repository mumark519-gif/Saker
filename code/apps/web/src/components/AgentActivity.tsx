import { FileCode2, Terminal, Wrench, CheckCircle2, AlertCircle, Loader2, Shield, BadgeCheck } from "lucide-react";
import { BRAND } from "../brand";

export type ActivityEvent = {
  id?: string;
  kind: string;
  payload: Record<string, unknown>;
  created_at?: string;
};

type Props = {
  events: ActivityEvent[];
  compact?: boolean;
};

function label(kind: string, payload: Record<string, unknown>) {
  if (kind === "tool_call") return `Tool · ${String(payload.name || "")}`;
  if (kind === "tool_result") {
    const ok = payload.result && typeof payload.result === "object" && (payload.result as { ok?: boolean }).ok;
    const reason = payload.result && typeof payload.result === "object" ? (payload.result as { reason?: string }).reason : undefined;
    return `Result · ${String(payload.name || "")}${ok === false ? ` · ${reason || "failed"}` : ok ? " · ok" : ""}`;
  }
  if (kind === "file_change") return `File · ${String(payload.path || "")}`;
  if (kind === "awaiting_approval") return `Approval · ${String(payload.command || "").slice(0, 80)}`;
  if (kind === "status") return `Status · ${String(payload.status || "")}`;
  if (kind === "plan") return "Plan ready";
  if (kind === "completed") {
    if (!BRAND.codeProofs) return "Completed · review the diff";
    if (payload.proven === true) return "Completed and proven";
    return payload.proof ? "Completed, not proven" : "Completed";
  }
  if (kind === "verifying") return "Running the final check";
  if (kind === "proof") {
    const status = String(payload.status || "");
    if (status === "passed") return "Proof · passed";
    if (status === "failed") return `Proof · ${String(payload.reason || "check failed").slice(0, 120)}`;
    if (status === "untested") return "Proof · tests pass, but nothing tests the new code";
    if (status === "unavailable") return "Proof · could not run the check";
    return "Proof · nothing to verify";
  }
  if (kind === "failed") return `Failed · ${String(payload.error || "").slice(0, 100)}`;
  if (kind === "model_request") return "Thinking…";
  if (kind === "model_response") return "Model reply";
  if (kind === "todos") {
    const todos = Array.isArray(payload.todos) ? payload.todos : [];
    const done = todos.filter((t) => (t as { status?: string }).status === "completed").length;
    return `Todos · ${done}/${todos.length}`;
  }
  return kind;
}

function Icon({ kind }: { kind: string }) {
  if (kind === "file_change") return <FileCode2 size={14} />;
  if (kind === "awaiting_approval") return <Shield size={14} />;
  if (kind.includes("terminal") || (kind === "tool_call" )) return <Wrench size={14} />;
  if (kind === "completed") return <CheckCircle2 size={14} />;
  if (kind === "proof" || kind === "verifying") return <BadgeCheck size={14} />;
  if (kind === "failed") return <AlertCircle size={14} />;
  if (kind === "model_request") return <Loader2 size={14} className="spin" />;
  if (kind === "tool_result") return <Terminal size={14} />;
  return <Wrench size={14} />;
}

export default function AgentActivity({ events, compact }: Props) {
  const visible = events.filter((e) =>
    ["tool_call", "tool_result", "file_change", "awaiting_approval", "status", "plan", "completed", "failed", "model_request", "todos", ...(BRAND.codeProofs ? ["verifying", "proof"] : [])].includes(e.kind)
  ).slice(-(compact ? 12 : 40));

  if (visible.length === 0) return null;

  return (
    <div className={`k-activity ${compact ? "compact" : ""}`}>
      <div className="k-activity-head">Activity</div>
      <ul className="k-activity-list">
        {visible.map((ev, i) => (
          <li key={ev.id || `${ev.kind}-${i}-${ev.created_at || ""}`} className={`k-activity-item kind-${ev.kind}`}>
            <span className="k-activity-icon"><Icon kind={ev.kind} /></span>
            <div className="k-activity-body">
              <strong>{label(ev.kind, ev.payload)}</strong>
              {ev.kind === "file_change" && typeof ev.payload.diff === "string" && (
                <pre className="k-activity-diff">{(ev.payload.diff as string).slice(0, 500)}</pre>
              )}
              {ev.kind === "tool_result" && typeof (ev.payload.result as { stdout?: string } | undefined)?.stdout === "string" && (
                <pre className="k-activity-term">{((ev.payload.result as { stdout: string }).stdout).slice(0, 400)}</pre>
              )}
              {ev.kind === "proof" && <ProofNote payload={ev.payload} />}
              {ev.kind === "todos" && Array.isArray(ev.payload.todos) && (
                <ul className="k-activity-todos">
                  {(ev.payload.todos as { content?: string; status?: string }[]).slice(0, 8).map((t, idx) => (
                    <li key={idx} data-status={t.status || "pending"}>
                      {t.status === "completed" ? "✓" : t.status === "in_progress" ? "…" : "○"} {t.content}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ProofNote({ payload }: { payload: Record<string, unknown> }) {
  const status = String(payload.status || "skipped");
  const command = typeof payload.command === "string" ? payload.command : null;
  return (
    <div className="k-proof" data-status={status}>
      {command ? <code>{command}</code> : null}
      {typeof payload.exit_code === "number" ? <span> · exit {payload.exit_code}</span> : null}
      {status === "passed" ? (
        <p>Independent final run passed and source files were unchanged during the check.</p>
      ) : (
        <p>{String(payload.reason || "No verification was needed.")}</p>
      )}
    </div>
  );
}
