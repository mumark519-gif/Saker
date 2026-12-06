import { useEffect, useState } from "react";
import { Check, Copy, RotateCcw, ThumbsDown, ThumbsUp, Volume2, VolumeX } from "lucide-react";

// The row under a finished answer. Same look as Saker's.
export default function AnswerActions({ text, storageKey, onRetry }: { text: string; storageKey: string; onRetry?: () => void }) {
  const [copied, setCopied] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [rating, setRating] = useState<"up" | "down" | null>(() => {
    try { return (localStorage.getItem(`saker_rating:${storageKey}`) as "up" | "down" | null) || null; } catch { return null; }
  });
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
  useEffect(() => () => { if (canSpeak && speaking) window.speechSynthesis.cancel(); }, [canSpeak, speaking]);

  function rate(next: "up" | "down") {
    const value = rating === next ? null : next;
    setRating(value);
    try { if (value) localStorage.setItem(`saker_rating:${storageKey}`, value); else localStorage.removeItem(`saker_rating:${storageKey}`); }
    catch { /* storage unavailable */ }
  }
  function speak() {
    if (!canSpeak) return;
    if (speaking) { window.speechSynthesis.cancel(); setSpeaking(false); return; }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text.replace(/```[\s\S]*?```/g, " (code) ").replace(/[#*_>`|]/g, " ").replace(/\s+/g, " "));
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(u);
    setSpeaking(true);
  }
  async function copy() {
    try { await navigator.clipboard.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 1600); } catch { /* blocked */ }
  }

  return (
    <div className="sk-actions" role="toolbar" aria-label="Answer actions">
      <button type="button" className="sk-action" onClick={() => void copy()} aria-label={copied ? "Copied" : "Copy"} title={copied ? "Copied" : "Copy"}>
        {copied ? <Check size={15} /> : <Copy size={15} />}
      </button>
      {canSpeak && (
        <button type="button" className="sk-action" onClick={speak} aria-pressed={speaking} data-on={speaking || undefined}
                aria-label={speaking ? "Stop reading" : "Read aloud"} title={speaking ? "Stop reading" : "Read aloud"}>
          {speaking ? <VolumeX size={15} /> : <Volume2 size={15} />}
        </button>
      )}
      <button type="button" className="sk-action" onClick={() => rate("up")} aria-pressed={rating === "up"} data-on={rating === "up" || undefined} aria-label="Good answer" title="Good answer">
        <ThumbsUp size={15} />
      </button>
      <button type="button" className="sk-action" onClick={() => rate("down")} aria-pressed={rating === "down"} data-on={rating === "down" || undefined} aria-label="Not helpful" title="Not helpful">
        <ThumbsDown size={15} />
      </button>
      {onRetry && (
        <button type="button" className="sk-action" onClick={onRetry} aria-label="Try again" title="Try again"><RotateCcw size={15} /></button>
      )}
    </div>
  );
}
