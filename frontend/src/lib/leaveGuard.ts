export type CallbackLeaveGuard = (proceed: () => void, cancel?: () => void) => void;

/** Adapt the existing Code dialog to the shared asynchronous location decision. */
export function checkCallbackLeaveGuard(guard: CallbackLeaveGuard): Promise<boolean> {
  return new Promise(resolve => {
    try { guard(() => resolve(true), () => resolve(false)); }
    catch { resolve(false); }
  });
}
