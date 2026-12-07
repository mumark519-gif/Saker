import { useSyncExternalStore } from "react";

/** What Saker did on its computer in this chat, for the side panel: commands it ran, pages it looked at, files it changed. */
export type ComputerItem =
  | { id: string; kind: "command"; command: string; output: string; ok: boolean | null; running?: boolean }
  | { id: string; kind: "shot"; url: string; viewport: string; src: string }
  | { id: string; kind: "change"; path: string; diff: string };

export type ComputerTab = "browser" | "terminal" | "changes";

let items: ComputerItem[] = [];
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function pushComputer(item: ComputerItem) {
  const at = items.findIndex((x) => x.id === item.id);
  if (at >= 0) {
    const next = [...items];
    next[at] = item;
    items = next;
  } else {
    items = [...items, item];
  }
  emit();
}

export function resetComputer() {
  if (!items.length) return;
  items = [];
  emit();
}

export function useComputer(): ComputerItem[] {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => items,
    () => items,
  );
}

/** Open the side panel at a tab (and an item in it). */
export function openComputer(tab: ComputerTab, id?: string) {
  window.dispatchEvent(new CustomEvent("saker:computer-open", { detail: { tab, id } }));
}
