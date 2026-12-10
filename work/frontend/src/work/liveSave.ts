import { useCallback, useEffect, useRef, useState } from "react";
import { workApi, type EditableArtifact } from "./api";

export type SaveState = "saved" | "saving" | "unsaved" | "conflict" | "error";

/** Edits save on their own a moment after you stop, like Claude's Sheets and Docs. Each save is a new version. */
export function useLiveSave<T>(item: EditableArtifact, parse: (text: string) => T, onSaved?: (next: EditableArtifact) => void) {
  const [doc, setDoc] = useState<T>(() => parse(item.content));
  const [state, setState] = useState<SaveState>("saved");
  const version = useRef(item.current_version);
  const pending = useRef<T | null>(null);
  const timer = useRef<number | null>(null);
  const saving = useRef(false);
  const latest = useRef(item);
  latest.current = item;

  const flush = useCallback(async () => {
    if (saving.current || pending.current === null) return;
    const next = pending.current;
    pending.current = null;
    saving.current = true;
    setState("saving");
    try {
      const saved = await workApi.saveArtifact(latest.current.id, {
        title: latest.current.title, content: JSON.stringify(next), expected_version: version.current, project_id: latest.current.project_id,
      });
      version.current = saved.current_version;
      onSaved?.(saved);
      setState(pending.current === null ? "saved" : "unsaved");
    } catch (e) {
      const message = e instanceof Error ? e.message : "";
      setState(/changed since|409/i.test(message) ? "conflict" : "error");
      if (!/changed since|409/i.test(message)) pending.current = pending.current ?? next; // try again on the next edit
    } finally {
      saving.current = false;
      if (pending.current !== null) timer.current = window.setTimeout(() => void flush(), 400);
    }
  }, [onSaved]);

  const change = useCallback((update: T | ((d: T) => T)) => {
    setDoc(prev => {
      const next = typeof update === "function" ? (update as (d: T) => T)(prev) : update;
      pending.current = next;
      return next;
    });
    setState("unsaved");
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush(), 800);
  }, [flush]);

  // Save on the way out (closing the viewer, leaving the page).
  useEffect(() => {
    const out = () => { if (pending.current !== null) void flush(); };
    window.addEventListener("beforeunload", out);
    return () => { window.removeEventListener("beforeunload", out); if (timer.current) window.clearTimeout(timer.current); out(); };
  }, [flush]);

  const reload = useCallback(async () => {
    const fresh = await workApi.editableArtifact(latest.current.id);
    version.current = fresh.current_version;
    pending.current = null;
    setDoc(parse(fresh.content));
    onSaved?.(fresh);
    setState("saved");
  }, [parse, onSaved]);

  return { doc, change, state, reload };
}

export function saveLabel(state: SaveState): string {
  return { saved: "Saved", saving: "Saving…", unsaved: "Editing…", conflict: "Changed somewhere else", error: "Couldn't save. Will retry" }[state];
}
