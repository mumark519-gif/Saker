/** Register only while a draft differs from its persisted version. */
export function protectDraftUnload(target: Pick<Window, "addEventListener" | "removeEventListener">): () => void {
  const warn = (event: BeforeUnloadEvent) => {
    event.preventDefault();
    // Required by browsers that still use the legacy beforeunload contract.
    event.returnValue = "";
  };
  target.addEventListener("beforeunload", warn);
  return () => target.removeEventListener("beforeunload", warn);
}
