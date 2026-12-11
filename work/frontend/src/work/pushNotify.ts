// Push notifications on this phone or computer: Saker reaches you even when the app is closed.
import { workRequest } from "../lib/api";

export type PushState = "unsupported" | "off" | "on" | "blocked" | "not-set-up";

function supported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

function keyBytes(base64: string): Uint8Array {
  const padded = (base64 + "=".repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function deviceName(): string {
  const ua = navigator.userAgent;
  const os = /Android/i.test(ua) ? "Android" : /iPhone|iPad/i.test(ua) ? "iPhone" : /Windows/i.test(ua) ? "Windows" : /Mac/i.test(ua) ? "Mac" : "Linux";
  return `${os} · ${/Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : "Browser"}`;
}

async function serverKey(): Promise<string | null> {
  const r = await (await workRequest("/notifications/push")).json() as { public_key: string | null };
  return r.public_key;
}

export async function pushState(): Promise<PushState> {
  if (!supported()) return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  if (!(await serverKey())) return "not-set-up";
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = await reg?.pushManager.getSubscription();
  return sub && Notification.permission === "granted" ? "on" : "off";
}

export async function turnOnPush(): Promise<PushState> {
  if (!supported()) return "unsupported";
  const key = await serverKey();
  if (!key) return "not-set-up";
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "blocked" : "off";
  const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  await navigator.serviceWorker.ready;
  const sub = (await reg.pushManager.getSubscription())
    ?? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) as BufferSource });
  const body = { ...sub.toJSON(), device: deviceName() };
  await workRequest("/notifications/push", { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
  return "on";
}

export async function turnOffPush(): Promise<PushState> {
  if (!supported()) return "unsupported";
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = await reg?.pushManager.getSubscription();
  if (sub) {
    await workRequest("/notifications/push/remove", { method: "POST", body: JSON.stringify({ endpoint: sub.endpoint }), headers: { "Content-Type": "application/json" } }).catch(() => undefined);
    await sub.unsubscribe();
  }
  return "off";
}

export async function testPush(): Promise<void> {
  await workRequest("/notifications/push/test", { method: "POST" });
}
