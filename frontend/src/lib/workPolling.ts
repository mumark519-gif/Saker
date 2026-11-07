export async function loadWorkSnapshot<T>(load: () => Promise<T>, current: () => boolean): Promise<T | undefined> {
  try {
    const value = await load();
    return current() ? value : undefined;
  } catch (cause) {
    if (current()) throw cause;
    return undefined;
  }
}

export function refreshWorkState<T>(load: () => Promise<T>, receive: (value: T) => void, fail: (cause: unknown) => void) {
  let stopped = false;
  void load().then(value => { if (!stopped) receive(value); })
    .catch(cause => { if (!stopped) fail(cause); });
  return () => { stopped = true; };
}

export function startWorkPolling<T>(load: () => Promise<T>, receive: (value: T) => void, fail: (cause: unknown) => void, clock: {
  schedule: (callback: () => void, delay: number) => number;
  cancel: (handle: number) => void;
}, delay = 2000) {
  let stopped = false;
  let timer: number;
  async function poll() {
    try {
      const value = await load();
      if (!stopped) receive(value);
    } catch (cause) { if (!stopped) fail(cause); }
    finally { if (!stopped) timer = clock.schedule(() => void poll(), delay); }
  }
  timer = clock.schedule(() => void poll(), delay);
  return () => { stopped = true; clock.cancel(timer); };
}
