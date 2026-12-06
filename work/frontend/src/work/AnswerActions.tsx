import { useEffect, useState } from "react";
import { Check, Copy, Link2, RotateCcw, ThumbsDown, ThumbsUp, Volume2, VolumeX } from "lucide-react";

// The row under a finished answer: copy, read aloud, rate, and (for the latest answer) retry and share.
export default function AnswerActions({ text, rating, onRate, onRetry, onShare, busy }: {
  text: string;
  rating?: "up" | "down";
  onRate: (rating: "up" | "down" | null) => void;
  onRetry?: () => void;
  onShare?: () => Promise<string | null>;
  busy?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [shared, setShared] = useState(false);
  const [speaking, setSpeaking] = useState(false);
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
      <Action label="Not helpful" pressed={rating === "down"} onClick={() => onRate(rating === "down" ? null : "down")}><ThumbsDown size={15} /></Action>
      {onRetry && <Action label="Try again" disabled={busy} onClick={onRetry}><RotateCcw size={15} /></Action>}
      {onShare && <Action label={shared ? "Link copied" : "Share"} disabled={busy} onClick={() => void share()}>
        {shared ? <Check size={15} /> : <Link2 size={15} />}</Action>}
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
