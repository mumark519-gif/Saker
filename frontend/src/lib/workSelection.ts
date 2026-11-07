export function createWorkSelectionGate() {
  let generation = 0;
  return {
    capture() { const own = generation; return () => generation === own; },
    begin() { const own = ++generation; return () => generation === own; },
    invalidate() { generation++; },
  };
}
