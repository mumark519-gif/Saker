/** Saker Code IDE is the desktop product surface. Web is Agents Window. */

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
  const w = window as Window & { __TAURI_INTERNALS__?: unknown; __TAURI__?: unknown; __SAKER_DESKTOP__?: unknown };
  if (w.__SAKER_DESKTOP__ || w.__TAURI_INTERNALS__ || w.__TAURI__) return true;
  if (import.meta.env.VITE_SAKER_SURFACE === "desktop") return true;
  return /Tauri/i.test(navigator.userAgent || "");
}

export async function desktopSetWorkspaceRoot(path: string): Promise<string> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Saker Code Desktop");
  return String(await invoke("set_workspace_root", { path }));
}

export async function desktopListWorkspace(): Promise<{ path: string; entry_type: string }[]> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Saker Code Desktop");
  return (await invoke("list_workspace")) as { path: string; entry_type: string }[];
}

export async function desktopReadFile(path: string): Promise<string> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Saker Code Desktop");
  return String(await invoke("read_workspace_file", { path }));
}

export async function desktopWriteFile(path: string, content: string): Promise<void> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Not running in Saker Code Desktop");
  await invoke("write_workspace_file", { path, content });
}

/** The system's folder picker. Null when the person cancels. */
export async function pickFolder(title = "Open folder"): Promise<string | null> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Opening a folder needs Saker for desktop.");
  const picked = await invoke("plugin:dialog|open", { options: { directory: true, multiple: false, title } });
  return typeof picked === "string" && picked ? picked : null;
}

export type LinkedFolder = { path: string; project_id: string | null; name: string; online: boolean };

/**
 * Link a folder on this computer to Saker, so the editor, chat and agents work on its files.
 * The app keeps the link open (and reconnects it after a restart). Returns the folder's project.
 */
export async function linkFolder(path: string, pairCode: () => Promise<string>): Promise<LinkedFolder> {
  const invoke = tauriInvoke();
  if (!invoke) throw new Error("Opening a folder needs Saker for desktop.");
  const server = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin;
  try {
    // Linked before: reconnects without a new code.
    return (await invoke("connect_folder", { server, path, code: null })) as LinkedFolder;
  } catch (e) {
    if (!/link code/i.test(String(e))) throw new Error(String(e));
  }
  return (await invoke("connect_folder", { server, path, code: await pairCode() })) as LinkedFolder;
}

export async function linkedFolders(): Promise<LinkedFolder[]> {
  const invoke = tauriInvoke();
  if (!invoke) return [];
  try { return (await invoke("connected_folders")) as LinkedFolder[]; } catch { return []; }
}

export type UpdateStatus = { current: string; latest: string | null; available: boolean; ready?: boolean; progress?: number | null; store: boolean };

/** Called whenever the app's update state changes (downloading, ready to relaunch). */
export function onDesktopUpdate(fn: (s: UpdateStatus) => void): () => void {
  const w = window as unknown as { __TAURI__?: { event?: { listen: (e: string, h: (ev: { payload: UpdateStatus }) => void) => Promise<() => void> } } };
  const listen = w.__TAURI__?.event?.listen;
  if (!listen) return () => undefined;
  let off: (() => void) | null = null;
  let gone = false;
  void listen("saker://update", (ev) => fn(ev.payload)).then((u) => { if (gone) u(); else off = u; }).catch(() => undefined);
  return () => { gone = true; off?.(); };
}

/** Whether a newer Saker for desktop is out (null outside the app, or on versions without the check). */
export async function desktopUpdate(): Promise<UpdateStatus | null> {
  const invoke = tauriInvoke();
  if (!invoke) return null;
  try { return (await invoke("update_status")) as UpdateStatus; } catch { return null; }
}

export async function openDesktopUpdate(): Promise<void> {
  const invoke = tauriInvoke();
  if (invoke) await invoke("open_update").catch(() => undefined);
}

/** True when this app can open folders itself (1.3 and later). */
export function canLinkFolders(): boolean {
  return !!tauriInvoke();
}
