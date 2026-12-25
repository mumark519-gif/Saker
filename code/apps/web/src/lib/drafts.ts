// What you've typed but not sent, kept on this device for each conversation (and the new-task box), so a reload,
// a switch to another chat, an app update or a dropped connection never loses it. Private chats keep nothing.
// Pure helpers (tested in tests/drafts.test.mjs) plus useDraft, the hook the message bars use.
import { useCallback, useEffect, useRef, useState } from "react";

const PREFIX = "saker_draft:";
export const DRAFT_MAX_AGE_MS = 14 * 24 * 60 * 60 * 1000; // two weeks, then it's stale
export const DRAFT_MAX_CHARS = 100_000;
export const DRAFT_MAX_KEPT = 40;
const SAVE_DELAY_MS = 400;

type Stored = { text: string; at: number };

/** The draft key for the new-task box, or for a conversation. */
export const draftKey = (jobId?: string | null) => (jobId ? `run:${jobId}` : "home");

function storage(): Storage | null {
  try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; }
}

function read(store: Storage, key: string): Stored | null {
  try {
    const raw = store.getItem(PREFIX + key);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<Stored>;
    return typeof value.text === "string" && typeof value.at === "number" ? { text: value.text, at: value.at } : null;
  } catch { return null; }
}

/** The kept draft for this key, or "" (nothing kept, too old, or storage unavailable). */
export function loadDraft(key: string, now = Date.now()): string {
  const store = storage();
  if (!store) return "";
  const kept = read(store, key);
  if (!kept) return "";
  if (now - kept.at > DRAFT_MAX_AGE_MS) { clearDraft(key); return ""; }
  return kept.text;
}

/** Keep this text for the key; blank text forgets it. Old and extra drafts are tidied away. */
export function saveDraft(key: string, text: string, now = Date.now()): void {
  const store = storage();
  if (!store) return;
  if (!text.trim()) { clearDraft(key); return; }
  try {
    store.setItem(PREFIX + key, JSON.stringify({ text: text.slice(0, DRAFT_MAX_CHARS), at: now } satisfies Stored));
  } catch { /* storage full or blocked: the text is still in the box */ }
  prune(store, now);
}

export function clearDraft(key: string): void {
  try { storage()?.removeItem(PREFIX + key); } catch { /* storage unavailable */ }
}

/** Forget drafts older than two weeks, and keep only the newest DRAFT_MAX_KEPT. */
export function prune(store: Storage, now = Date.now()): void {
  const kept: { key: string; at: number }[] = [];
  for (let i = 0; i < store.length; i += 1) {
    const full = store.key(i);
    if (!full?.startsWith(PREFIX)) continue;
    const key = full.slice(PREFIX.length);
    const value = read(store, key);
    kept.push({ key, at: value?.at ?? 0 });
  }
  kept.sort((a, b) => b.at - a.at);
  kept.forEach((item, index) => {
    if (index >= DRAFT_MAX_KEPT || now - item.at > DRAFT_MAX_AGE_MS) {
      try { store.removeItem(PREFIX + item.key); } catch { /* ignore */ }
    }
  });
}

/**
 * A message box's text that survives reloads. `key` names the box (draftKey()); its draft is restored when the key
 * changes and saved shortly after typing stops (at once when the page is hidden or the box goes away).
 * `keep` false keeps nothing on this device and forgets what was kept (private chats).
 * Sending clears the box, which forgets the draft; put the text back if the send fails and it's kept again.
 */
export function useDraft(key: string, keep = true, initial?: string): [string, (next: string) => void] {
  const [text, setText] = useState(() => initial || (keep ? loadDraft(key) : ""));
  const latest = useRef(text);
  const pending = useRef<{ key: string; text: string } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const shown = useRef(key);

  const flush = useCallback(() => {
    if (timer.current) { clearTimeout(timer.current); timer.current = null; }
    const next = pending.current;
    pending.current = null;
    if (next) saveDraft(next.key, next.text);
  }, []);

  // Another conversation: keep the one we were in, then show this one's draft.
  useEffect(() => {
    if (shown.current === key) return;
    flush();
    shown.current = key;
    const restored = keep ? loadDraft(key) : "";
    latest.current = restored;
    setText(restored);
  }, [key, keep, flush]);

  // Private: nothing kept. Back to normal: keep what's in the box now.
  useEffect(() => {
    if (!keep) {
      if (timer.current) { clearTimeout(timer.current); timer.current = null; }
      pending.current = null;
      clearDraft(key);
    } else if (latest.current.trim()) {
      saveDraft(key, latest.current);
    }
  }, [keep, key]);

  useEffect(() => {
    const hide = () => flush();
    window.addEventListener("pagehide", hide);
    document.addEventListener("visibilitychange", hide);
    return () => { window.removeEventListener("pagehide", hide); document.removeEventListener("visibilitychange", hide); flush(); };
  }, [flush]);

  const update = useCallback((next: string) => {
    latest.current = next;
    setText(next);
    if (!keep) return;
    pending.current = { key, text: next };
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(flush, SAVE_DELAY_MS);
  }, [key, keep, flush]);

  return [text, update];
}
