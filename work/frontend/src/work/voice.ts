import { useCallback, useEffect, useRef, useState } from "react";

// Voice mode, like Claude's: talk hands-free. Saker listens, sends what you said when you pause,
// reads its answer aloud, then listens again. Uses the browser's own speech recognition and voices,
// so nothing extra is installed and no audio leaves the browser except as the text you said.

type Recognition = {
  continuous: boolean; interimResults: boolean; lang: string;
  onresult: ((ev: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onend: (() => void) | null; onerror: ((ev?: { error?: string }) => void) | null;
  start: () => void; stop: () => void; abort?: () => void;
};
type RecognitionCtor = new () => Recognition;

function ctor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

export const voiceSupported = () => !!ctor() && typeof window !== "undefined" && "speechSynthesis" in window;

export type VoicePhase = "off" | "listening" | "thinking" | "speaking";

const KEY = "saker_voice_mode";
const EVENT = "saker-voice";
let phase: VoicePhase = (() => { try { return sessionStorage.getItem(KEY) === "on" ? "thinking" : "off"; } catch { return "off"; } })();

function set(next: VoicePhase) {
  phase = next;
  try { sessionStorage.setItem(KEY, next === "off" ? "off" : "on"); } catch { /* storage unavailable */ }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: next }));
}

export const voice = {
  get phase() { return phase; },
  start() { set("listening"); },
  stop() { if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel(); set("off"); },
  sent() { if (phase !== "off") set("thinking"); },
  /** Read an answer aloud, then go back to listening. Called when Saker finishes. */
  speak(text: string) {
    if (phase === "off" || !("speechSynthesis" in window)) return;
    const words = spoken(text);
    if (!words) { set("listening"); return; }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(words);
    u.lang = navigator.language || "en-US";
    u.onend = () => { if (phase === "speaking") set("listening"); };
    u.onerror = () => { if (phase === "speaking") set("listening"); };
    set("speaking");
    window.speechSynthesis.speak(u);
  },
  /** Stop talking and listen now (tap while Saker speaks). */
  interrupt() { window.speechSynthesis.cancel(); set("listening"); },
};

export function useVoicePhase(): VoicePhase {
  const [now, setNow] = useState<VoicePhase>(phase);
  useEffect(() => {
    const on = (e: Event) => setNow((e as CustomEvent<VoicePhase>).detail);
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  return now;
}

/** Listens while voice mode is in its listening phase and hands over each finished sentence. */
export function useVoiceListener(onSaid: (text: string) => void) {
  const now = useVoicePhase();
  const handler = useRef(onSaid);
  handler.current = onSaid;
  const [heard, setHeard] = useState("");

  useEffect(() => {
    if (now !== "listening") return;
    const Ctor = ctor();
    if (!Ctor) return;
    const r = new Ctor();
    r.continuous = false;
    r.interimResults = true;
    r.lang = navigator.language || "en-US";
    let finalText = "";
    let alive = true;
    r.onresult = ev => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const piece = ev.results[i][0].transcript;
        if (ev.results[i].isFinal) finalText += piece; else interim += piece;
      }
      setHeard((finalText + interim).trim());
    };
    r.onerror = ev => { if (ev?.error === "not-allowed") { alive = false; voice.stop(); } };
    r.onend = () => {
      setHeard("");
      if (!alive || voice.phase !== "listening") return;
      const said = finalText.trim();
      if (said) { voice.sent(); handler.current(said); }
      else { try { r.start(); } catch { /* already started */ } } // silence: keep listening
    };
    try { r.start(); } catch { /* another recognizer is running */ }
    return () => { alive = false; try { (r.abort ?? r.stop).call(r); } catch { /* stopped */ } };
  }, [now]);

  return { phase: now, heard };
}

/** Speak the answer the way a person would read it: no markdown, code or long link text. */
export function spoken(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " I put the code on screen. ")
    .replace(/!\[[^\]]*\]\([^)]+\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/https?:\/\/\S+/g, " a link ")
    .replace(/^\s*\|.*\|\s*$/gm, " ")
    .replace(/[#*_>`|~]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 4000);
}

/** For components that only need to know whether voice mode is on. */
export function useVoiceOn() {
  const now = useVoicePhase();
  const toggle = useCallback(() => (now === "off" ? voice.start() : voice.stop()), [now]);
  return { on: now !== "off", phase: now, toggle };
}
