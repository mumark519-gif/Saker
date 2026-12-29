// Saker's service worker: push notifications, files shared to Saker from other apps (Android share sheet), and a
// friendly page when the phone is offline. It never caches the app itself, so updates always arrive.
const OFFLINE = "saker-offline-v2";
const SHARED = "saker-shared";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(OFFLINE).then((c) => c.addAll(["/offline.html", "/brand/saker-v3-icon-192.png"])).catch(() => undefined));
  self.skipWaiting();
});
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // Share → Saker with photos or files: keep them for the message box, then open a new task.
  if (request.method === "POST" && url.pathname === "/share-target") {
    event.respondWith((async () => {
      const form = await request.formData();
      const cache = await caches.open(SHARED);
      for (const key of await cache.keys()) await cache.delete(key);
      const files = form.getAll("files").filter((f) => f && typeof f === "object" && f.size > 0).slice(0, 10);
      await Promise.all(files.map((file, i) => cache.put(`/__shared/${i}`, new Response(file, {
        headers: { "Content-Type": file.type || "application/octet-stream", "X-Name": encodeURIComponent(file.name || `shared-${i + 1}`) },
      }))));
      const text = [form.get("title"), form.get("text"), form.get("url")].map((v) => String(v || "").trim()).filter(Boolean)
        .filter((v, i, all) => all.indexOf(v) === i).join("\n").slice(0, 4000);
      const query = new URLSearchParams();
      if (text) query.set("q", text);
      if (files.length) query.set("attach", "shared");
      return Response.redirect(`/?app=android#/?${query.toString()}`, 303);
    })());
    return;
  }
  // Offline: show Saker's offline page instead of the browser's.
  // Only when the phone says it's offline, so normal page loads never pass through here.
  if (request.mode === "navigate" && request.method === "GET" && self.navigator && self.navigator.onLine === false) {
    event.respondWith(fetch(request).catch(async () => (await caches.match("/offline.html")) || Response.error()));
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { body: event.data ? event.data.text() : "" }; }
  const title = data.title || "Saker";
  event.waitUntil(self.registration.showNotification(title, {
    body: data.body || "",
    icon: "/brand/saker-v3-icon-192.png",
    badge: "/brand/saker-v3-favicon-96.png",
    tag: data.tag || undefined,
    data: { url: data.url || "/" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const client of open) {
      if (new URL(client.url).origin === self.location.origin && "focus" in client) {
        await client.focus();
        if ("navigate" in client) await client.navigate(url);
        return;
      }
    }
    await self.clients.openWindow(url);
  })());
});
