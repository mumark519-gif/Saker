/** Falcon Build IDE is the desktop product surface. Web is Agents Window. */

type TauriInvoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function tauriInvoke(): TauriInvoke | null {
  if (typeof window === "undefined") return null;
  const w = window as Window & {
    __TAURI_INTERNALS__?: { invoke?: TauriInvoke };
    __TAURI__?: { core?: { invoke?: TauriInvoke } };
  };
  return w.__TAURI__?.core?.invoke || w.__TAURI_INTERNALS__?.invoke || null;
}

export function isDesktopShell(): boolean {
  if (typeof window === "undefined") return false;
  const w = window as Window & { __TAURI_INTERNALS__?: unknown; __TAURI__?: unknown };
  if (w.__TAURI_INTERNALS__ || w.__TAURI__) return true;
  if (import.meta.env.VITE_KERNEL_SURFACE === "desktop") return true;
  return /Tauri/i.test(navigator.userAgent || "");
}

export async function desktopSetWorkspaceRoot(path: string): Promise<string> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Falcon Build Desktop");
  return String(await invoke("set_workspace_root", { path }));
}

export async function desktopListWorkspace(): Promise<{ path: string; entry_type: string }[]> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Falcon Build Desktop");
  return (await invoke("list_workspace")) as { path: string; entry_type: string }[];
}

export async function desktopReadFile(path: string): Promise<string> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Falcon Build Desktop");
  return String(await invoke("read_workspace_file", { path }));
}

export async function desktopWriteFile(path: string, content: string): Promise<void> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Falcon Build Desktop");
  await invoke("write_workspace_file", { path, content });
}
