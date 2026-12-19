import { useEffect, useState } from "react";
import type { FeedbackReason } from "./api";
import { Check, Copy, Link2, RotateCcw, ThumbsDown, ThumbsUp, Volume2, VolumeX, X } from "lucide-react";

// The row under a finished answer: copy, read aloud, rate, and (for the latest answer) retry and share.
export default function AnswerActions({ text, rating, onRate, onRetry, onShare, busy }: {
  text: string;
  rating?: "up" | "down";
  onRate: (rating: "up" | "down" | null, details?: { reason: FeedbackReason; comment?: string }) => Promise<boolean> | void;
  onRetry?: () => void;
  onShare?: () => Promise<string | null>;
  busy?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [shared, setShared] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [asking, setAsking] = useState(false);
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

  useEffect(() => () => { if (canSpeak && speaking) window.speechSynthesis.cancel(); }, [canSpeak, speaking]);

  function speak() {
    if (!canSpeak) return;
    if (speaking) { window.speechSynthesis.cancel(); setSpeaking(false); return; }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(plain(text));
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance);
    setSpeaking(true);
  }

  async function copy() {
    try { await navigator.clipboard.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 1600); }
    catch { /* clipboard blocked */ }
  }

  async function share() {
    if (!onShare) return;
    const url = await onShare();
    if (!url) return;
    try {
      if (navigator.share && /Android|iPhone|iPad/.test(navigator.userAgent)) await navigator.share({ url });
      else await navigator.clipboard.writeText(url);
      setShared(true); window.setTimeout(() => setShared(false), 2200);
    } catch { /* share sheet dismissed */ }
  }

  return (
    <div className="sk-actions" role="toolbar" aria-label="Answer actions">
      <Action label={copied ? "Copied" : "Copy"} onClick={() => void copy()}>{copied ? <Check size={15} /> : <Copy size={15} />}</Action>
      {canSpeak && <Action label={speaking ? "Stop reading" : "Read aloud"} pressed={speaking} onClick={speak}>
        {speaking ? <VolumeX size={15} /> : <Volume2 size={15} />}</Action>}
      <Action label="Good answer" pressed={rating === "up"} onClick={() => onRate(rating === "up" ? null : "up")}><ThumbsUp size={15} /></Action>
      <Action label="Not helpful or report" pressed={rating === "down"}
              onClick={() => { if (rating === "down") { setAsking(false); void onRate(null); } else { setAsking(true); void onRate("down"); } }}>
        <ThumbsDown size={15} /></Action>
      {onRetry && <Action label="Try again" disabled={busy} onClick={onRetry}><RotateCcw size={15} /></Action>}
      {onShare && <Action label={shared ? "Link copied" : "Share"} disabled={busy} onClick={() => void share()}>
        {shared ? <Check size={15} /> : <Link2 size={15} />}</Action>}
      {asking && <FeedbackForm onClose={() => setAsking(false)} onSend={details => onRate("down", details)} />}
    </div>
  );
}

const REASONS: { id: FeedbackReason; label: string }[] = [
  { id: "harmful", label: "Harmful or offensive" },
  { id: "untrue", label: "Not true" },
  { id: "instructions", label: "Didn't do what I asked" },
  { id: "other", label: "Something else" },
];

// Asked after a thumbs down, like Claude: what went wrong, and an optional note. "Harmful or offensive" is a report.
function FeedbackForm({ onSend, onClose }: {
  onSend: (details: { reason: FeedbackReason; comment?: string }) => Promise<boolean> | void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState<FeedbackReason | null>(null);
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "failed">("idle");

  async function send() {
    if (!reason) return;
    setState("sending");
    const ok = await onSend({ reason, comment: comment.trim() || undefined });
    setState(ok === false ? "failed" : "sent");
    if (ok !== false) window.setTimeout(onClose, 1600);
  }

  if (state === "sent") return <div className="sk-feedback" role="status"><Check size={15} /> Thanks. Your feedback was sent.</div>;
  return (
    <div className="sk-feedback" role="group" aria-label="What went wrong?">
      <div className="sk-feedback-head">
        <span>What went wrong?</span>
        <button type="button" className="sk-feedback-close" onClick={onClose} aria-label="Close"><X size={15} /></button>
      </div>
      <div className="sk-feedback-reasons">
        {REASONS.map(r => (
          <button key={r.id} type="button" className="sk-feedback-chip" aria-pressed={reason === r.id} data-on={reason === r.id || undefined}
                  onClick={() => setReason(r.id)}>{r.label}</button>
        ))}
      </div>
      <textarea className="sk-feedback-note" rows={2} maxLength={2000} value={comment} onChange={e => setComment(e.target.value)}
                placeholder="Tell us more (optional)" aria-label="Tell us more" />
      <div className="sk-feedback-foot">
        {state === "failed" && <span className="sk-feedback-error">Couldn't send. Try again.</span>}
        <button type="button" className="sk-feedback-send" disabled={!reason || state === "sending"} onClick={() => void send()}>
          {state === "sending" ? "Sending…" : "Send"}</button>
      </div>
    </div>
  );
}

function Action({ label, onClick, pressed, disabled, children }: {
  label: string; onClick: () => void; pressed?: boolean; disabled?: boolean; children: React.ReactNode;
}) {
  return (
    <button type="button" className="sk-action" onClick={onClick} disabled={disabled} aria-label={label} title={label}
            aria-pressed={pressed ?? undefined} data-on={pressed || undefined}>
      {children}
    </button>
  );
}

// Markdown read aloud sounds better without the symbols.
function plain(text: string) {
  return text
    .replace(/```[\s\S]*?```/g, " (code) ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[#*_>`|]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}
