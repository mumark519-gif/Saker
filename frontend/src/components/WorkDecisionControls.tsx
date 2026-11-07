import { useEffect, useState } from "react";
import type { WorkApproval } from "../lib/api";
import { decisionReviewState } from "../lib/workDecision";

export default function WorkDecisionControls({ decision, busy, onApprove, onReject, onRefresh }: {
  decision: WorkApproval; busy: boolean; onApprove: (confirmationScopeHash?: string) => void;
  onReject: () => void; onRefresh: () => void;
}) {
  const [moment, setMoment] = useState(() => Date.now());
  const [confirmationFor, setConfirmationFor] = useState<string | null>(null);
  const [confirmationText, setConfirmationText] = useState("");
  const confirming = confirmationFor === decision.scope_hash;
  useEffect(() => {
    setConfirmationFor(null); setConfirmationText("");
  }, [decision.id, decision.scope_hash]);
  useEffect(() => {
    const timer = window.setInterval(() => setMoment(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const { deadline, valid, pending, expired } = decisionReviewState(decision, moment);
  return <>
    <small>{Number.isFinite(deadline) ? <>Decision expires <time dateTime={decision.expires_at || undefined}>{new Date(deadline).toLocaleString()}</time>.</> : "Decision deadline unavailable."}</small>
    {expired && <small role="status">This Decision is expired or unavailable. Request a fresh review; this does not approve or execute the action.</small>}
    {decision.requires_second_confirmation && <small role="note">Destructive action: the reviewed change may be irreversible. Approval requires a separate confirmation of this exact scope.</small>}
    {decision.requires_second_confirmation && confirming ? <fieldset disabled={busy || !pending || !valid}>
      <legend>Second confirmation</legend>
      <label>Type CONFIRM to authorize the destructive action shown above
        <input value={confirmationText} onChange={event => setConfirmationText(event.target.value)} autoComplete="off" />
      </label>
      <button className="danger-button" disabled={confirmationText !== "CONFIRM"} onClick={() => onApprove(decision.scope_hash)}>Confirm destructive action</button>
      <button className="soft-button" onClick={() => { setConfirmationFor(null); setConfirmationText(""); }}>Back to review</button>
    </fieldset> : <button className="primary-button" disabled={busy || !pending || !valid} onClick={() => {
      if (decision.requires_second_confirmation) { setConfirmationFor(decision.scope_hash); setConfirmationText(""); }
      else onApprove();
    }}>{decision.requires_second_confirmation ? "Review second confirmation" : `Approve level ${decision.risk_level}`}</button>}
    {expired && <button className="soft-button" disabled={busy} onClick={onRefresh}>Request fresh review</button>}
    <button className="danger-button" disabled={busy || !pending} onClick={onReject}>Reject</button>
  </>;
}
