type LocationSnapshot = { url: string; index: number | null };
type Adapter = {
  read: () => LocationSnapshot;
  restore: (previous: LocationSnapshot, target: LocationSnapshot) => void;
  accept: (target: LocationSnapshot) => void;
  check: () => Promise<boolean>;
  onError?: () => void;
};

/** Keep the rendered editor mounted until a location transition is approved. */
export function createLocationDecision(adapter: Adapter, initial: LocationSnapshot) {
  let accepted = initial;
  let revision = 0;
  let pending = false;
  let disposed = false;
  return {
    remember(snapshot: LocationSnapshot) { if (disposed) return; accepted = snapshot; revision++; pending = false; },
    async changed() {
      if (disposed) return;
      const target = adapter.read();
      if (target.url === accepted.url) return;
      const previous = accepted;
      // Returning to the accepted history entry does not remount the editor.
      try { adapter.restore(previous, target); }
      catch { adapter.onError?.(); return; }
      if (pending) return;
      pending = true;
      const current = ++revision;
      try {
        if (await adapter.check() && current === revision) {
          adapter.accept(target);
          accepted = target;
        }
      } catch { if (current === revision) adapter.onError?.();
      } finally { if (current === revision) pending = false; }
    },
    dispose() { disposed = true; revision++; pending = false; },
  };
}
