"use strict";
/* The app's own files, answered from this device (boot.js keeps them there, each version under its own address), and
   notifications. The push itself is empty; the text is fetched from the server, so it passes through nobody else's. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
  const { request } = event,
    url = new URL(request.url),
    page = request.mode === "navigate" && url.pathname === "/" && !url.search;
  if (request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  if (!page && !/\.(js|css|woff2|webp|png|jpg|svg)$/.test(url.pathname)) return;
  event.respondWith(caches.match(page ? "/" : request.url, { cacheName: "kb-files", ignoreVary: true }).then((kept) => kept || fetch(request)));
});
self.addEventListener("push", (event) => {
  const show = async () => {
    let notice = { title: "Kabootar", body: "Something is waiting for you." };
    try {
      const answer = await fetch("/api/notice");
      if (answer.ok) notice = await answer.json();
    } catch {
      /* offline: the plain words will do */
    }
    await self.registration.showNotification(notice.title, {
      body: notice.body,
      icon: "/img/icon-192.png",
      badge: "/img/badge-96.png",
      tag: "kabootar",
      renotify: true,
    });
  };
  event.waitUntil(show());
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const open = async () => {
    const [page] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (!page) return self.clients.openWindow("/#/approve/all");
    await page.focus();
  };
  event.waitUntil(open());
});
