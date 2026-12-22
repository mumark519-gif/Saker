// What only Saker for desktop can do: start tools installed on this computer, and notice files changing on disk.
type Listen = (event: string, handler: (ev: { payload: any }) => void) => Promise<() => void>;
type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function tauri(): { invoke: Invoke; listen?: Listen } | null {
  const t = (window as unknown as { __TAURI__?: { core?: { invoke: Invoke }; event?: { listen: Listen } } }).__TAURI__;
  return t?.core?.invoke ? { invoke: t.core.invoke, listen: t.event?.listen } : null;
}

export type Channel = {
  send: (message: object) => void;
  close: () => void;
  onMessage: (message: any) => void;
  /** `error` is what the tool printed before it stopped. */
  onClose: (error: string) => void;
};

type Ended = { id: string; code: number | null; error: string };
const channels = new Map<string, Channel>();
const early = new Map<string, any[]>();
const ended = new Map<string, Ended>();
let listening: Promise<unknown> | null = null;

function listenOnce(listen: Listen) {
  listening ||= Promise.all([
    listen("tool://message", (ev) => {
      const c = channels.get(ev.payload.id);
      // A fast tool can answer before its id has come back: keep that until it has.
      if (c) c.onMessage(ev.payload.message); else early.set(ev.payload.id, [...(early.get(ev.payload.id) || []), ev.payload.message]);
    }),
    listen("tool://exit", (ev) => {
      const c = channels.get(ev.payload.id);
      channels.delete(ev.payload.id);
      if (c) c.onClose(ev.payload.error || ""); else ended.set(ev.payload.id, ev.payload);
    }),
  ]);
  return listening;
}

/** False in a browser, and in versions of the app before 1.4. */
let supported: Promise<boolean> | null = null;
export function hasNativeTools(): Promise<boolean> {
  const t = tauri();
  if (!t?.listen) return Promise.resolve(false);
  // Left over from before a reload: stop them, and learn whether this app has the command at all.
  supported ||= t.invoke("tool_stop_all").then(() => true, () => false);
  return supported;
}

export async function findTools(root: string, programs: string[]): Promise<string[]> {
  if (!(await hasNativeTools())) return [];
  return (await tauri()!.invoke("tool_find", { root, programs })) as string[];
}

export async function startTool(root: string, program: string, args: string[]): Promise<Channel> {
  const t = tauri();
  if (!t?.listen || !(await hasNativeTools())) throw new Error("This needs the latest Saker for desktop.");
  await listenOnce(t.listen);
  const id = String(await t.invoke("tool_start", { root, program, args }));
  const channel: Channel = {
    send: (message) => { void t.invoke("tool_send", { id, message }).catch(() => undefined); },
    close: () => { channels.delete(id); void t.invoke("tool_stop", { id }).catch(() => undefined); },
    onMessage: () => undefined,
    onClose: () => undefined,
  };
  channels.set(id, channel);
  // Hand over what came early once the caller has set its handlers.
  window.setTimeout(() => {
    for (const m of early.get(id) || []) channel.onMessage(m);
    early.delete(id);
    const e = ended.get(id);
    if (e) { ended.delete(id); channels.delete(id); channel.onClose(e.error); }
  }, 0);
  return channel;
}

export type DiskChange = { root: string; tree: boolean; files: string[] };

/** Tells when files in the folder change outside the editor. Returns how to stop. */
export async function watchFolder(root: string, onChange: (c: DiskChange) => void): Promise<() => void> {
  const t = tauri();
  if (!t?.listen || !(await hasNativeTools())) return () => undefined;
  const off = await t.listen("fs://changed", (ev) => { if (ev.payload.root === root) onChange(ev.payload as DiskChange); });
  await t.invoke("watch_folder", { path: root }).catch(() => undefined);
  return () => { off(); void t.invoke("unwatch_folder", { path: root }).catch(() => undefined); };
}
