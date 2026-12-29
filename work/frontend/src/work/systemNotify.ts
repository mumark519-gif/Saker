// Show Saker's notices as system notifications while the person is in another tab.
// Permission is asked when they start a task (a click), never on page load.

export function askToNotify(): void {
  try {
    if ("Notification" in window && Notification.permission === "default") void Notification.requestPermission();
  } catch { /* not supported here */ }
}

export function showSystemNotice(id: string, title: string, body: string, href?: string): void {
  try {
    if (!("Notification" in window) || Notification.permission !== "granted" || !document.hidden) return;
    const n = new Notification(title, { body, icon: "/brand/saker-v3-icon-192.png", tag: id });
    n.onclick = () => { window.focus(); if (href) window.location.hash = href; n.close(); };
  } catch { /* some browsers only allow notifications from a service worker */ }
}
