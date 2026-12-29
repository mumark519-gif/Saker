// Tell the person when background work finishes or needs them, if they're looking at another tab.
// Permission is asked the first time they start agent work (a click), never on page load.

const told = new Set<string>();

export function askToNotify(): void {
  try {
    if ("Notification" in window && Notification.permission === "default") void Notification.requestPermission();
  } catch { /* not supported here */ }
}

export function notify(key: string, title: string, body: string): void {
  try {
    if (told.has(key) || !("Notification" in window) || Notification.permission !== "granted" || !document.hidden) return;
    told.add(key);
    const n = new Notification(title, { body, icon: "/brand/saker-v3-icon-192.png", tag: key });
    n.onclick = () => { window.focus(); n.close(); };
  } catch { /* some browsers only allow notifications from a service worker */ }
}
