export function createArtifactActionGate(onBusy: (busy: boolean) => void, onError: (message: string | null) => void) {
  let active = false;
  return async (action: () => Promise<unknown>): Promise<boolean> => {
    if (active) return false;
    active = true;
    onBusy(true);
    onError(null);
    try {
      await action();
      return true;
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : "The Deliverable action failed. Please retry.");
      return false;
    } finally {
      active = false;
      onBusy(false);
    }
  };
}
