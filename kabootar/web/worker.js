"use strict";
/* Notifications. The push itself is empty; the text is fetched from the server, so it passes through nobody else's.
   Nothing is kept offline: what you decide on must be the current version. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("push", (event) => {
  const show = async () => {
    let notice = { title: "Kabootar", body: "Something is waiting for you." };
    try {
      const answer = await fetch("/api/notice");
      if (answer.ok) notice = await answer.json();
    } catch {
      /* offline: the plain words will do */
    }
    await self.registration.showNotification(notice.title, { body: notice.body, icon: "/img/icon-192.png", badge: "/img/badge-96.png", tag: "kabootar", renotify: true });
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
