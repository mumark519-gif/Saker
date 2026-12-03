import { useEffect, useState } from "react";
import { BRAND } from "./brand";
import { parseTime, workApi, type PublicReceipt as Receipt } from "./api";
import { SakerMark } from "./AppSwitch";

// What someone sees when they open a shared receipt. No account needed.
export default function PublicReceipt({ token }: { token: string }) {
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    document.title = `Proof of work · ${BRAND.workName}`;
    workApi.publicReceipt(token).then(setReceipt).catch(() => setMissing(true));
  }, [token]);
  return (
    <div className="fw-public">
      <header className="fw-public-head">
        <a href={BRAND.siteUrl} className="fw-public-brand"><SakerMark size={20} /><span>{BRAND.workName}</span></a>
      </header>
      <main className="fw-public-main">
        {missing && (
          <div className="fw-public-missing">
            <h1>This receipt isn't available</h1>
            <p>The link is wrong, or its owner turned it off. Ask them for a new link.</p>
          </div>
        )}
        {!receipt && !missing && <p className="fw-loading">Checking the receipt…</p>}
        {receipt && (
          <article className="fw-receipt fw-receipt-public" aria-label="Proof of work">
            <header>
              <span className="fw-receipt-seal" aria-hidden>✓</span>
              <div>
                <h1>{receipt.checks_passed ? "Verified proof of work" : "Not verified"}</h1>
                <p>{receipt.verified_at ? `Verified ${parseTime(receipt.verified_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}` : "Verification time not recorded"}</p>
              </div>
            </header>
            <p className="fw-receipt-goal">{receipt.title}</p>
            <ul className="fw-receipt-lines">
              {receipt.steps.map((s, i) => <li key={i}><span>{s.title}</span><span>{s.evidence} evidence</span></li>)}
            </ul>
            <dl className="fw-receipt-total">
              <div><dt>Steps checked</dt><dd>{receipt.steps.length}</dd></div>
              <div><dt>Evidence records</dt><dd>{receipt.evidence_records}</dd></div>
              <div><dt>Deliverables</dt><dd>{receipt.deliverables}</dd></div>
              <div><dt>Result check</dt><dd>{receipt.accepted_by_owner ? "Accepted by the owner"
                : receipt.outcome_review === "passed" ? "Passed independent review"
                : receipt.outcome_review === "gaps" ? "Review found gaps" : "Not reviewed"}</dd></div>
            </dl>
            <p className="fw-receipt-id">Receipt {receipt.receipt_id} · Fingerprint <code title={receipt.digest}>{receipt.digest.slice(0, 16)}</code></p>
            <p className="fw-public-explain">
              {BRAND.ai} checked every step against its evidence before calling this task done. This page shows what was
              checked, not the work itself. Issued by {receipt.issuer}.
            </p>
          </article>
        )}
        <p className="fw-public-cta">Want work you can prove? <a href={BRAND.siteUrl}>Try {BRAND.workName}</a></p>
      </main>
    </div>
  );
}
