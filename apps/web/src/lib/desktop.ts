/** Thin adapter — no-ops in browser; Tauri injects APIs at runtime in the desktop shell. */

type TauriWindow = Window & {
  __TAURI_INTERNALS__?: unknown;
  __TAURI__?: {
    core?: { invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> };
    dialog?: { open: (opts: Record<string, unknown>) => Promise<string | string[] | null> };
  };
};

export function isDesktop(): boolean {
  return typeof window !== "undefined" && Boolean((window as TauriWindow).__TAURI_INTERNALS__ || (window as TauriWindow).__TAURI__);
}

export async function openLocalWorkspace(): Promise<string | null> {
  if (!isDesktop()) return null;
  const tw = window as TauriWindow;
  const open = tw.__TAURI__?.dialog?.open;
  const invoke = tw.__TAURI__?.core?.invoke;
  if (!open || !invoke) return null;
  const selected = await open({ directory: true, multiple: false });
  if (!selected || Array.isArray(selected)) return null;
  return (await invoke("set_workspace_root", { path: selected })) as string;
}
