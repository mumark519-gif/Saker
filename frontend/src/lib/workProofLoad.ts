export function loadSelectedProof<T>(load: () => Promise<T>, onProof: (proof: T) => void, onError: (cause: unknown) => void) {
  let current = true;
  void Promise.resolve().then(load).then(proof => {
    if (current) onProof(proof);
  }).catch(cause => {
    if (current) onError(cause);
  });
  return () => { current = false; };
}
