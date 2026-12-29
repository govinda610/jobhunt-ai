"use strict";
/* The app's own files, answered from this device (boot.js keeps them there, each version under its own address), and
   notifications. The push itself is empty; the text is fetched from the server, so it passes through nobody else's. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
  const { request } = event,
    url = new URL(request.url),
    page = request.mode === "navigate" && url.pathname === "/" && !url.search;
  if (request.method === "POST" && url.pathname === "/share") return event.respondWith(shared(request));
  if (request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  if (!page && !/\.(js|css|woff2|webp|png|jpg|svg)$/.test(url.pathname)) return;
  event.respondWith(caches.match(page ? "/" : request.url, { cacheName: "kb-files", ignoreVary: true }).then((kept) => kept || fetch(request)));
});
/* another app shared words, a link or files: kept on this device, and the app takes them from there (addShared) */
async function shared(request) {
  try {
    const form = await request.formData(),
      store = await caches.open("kb-shared"),
      files = form.getAll("files").filter((file) => file.size);
    for (const key of await store.keys()) await store.delete(key);
    await Promise.all(
      files.map((file, i) =>
        store.put(`/shared/${i}`, new Response(file, { headers: { "Content-Type": file.type, "X-Name": encodeURIComponent(file.name) } })),
      ),
    );
    await store.put(
      "/shared/words",
      new Response(
        ["title", "text", "url"]
          .map((name) => form.get(name))
          .filter(Boolean)
          .join("\n"),
      ),
    );
  } catch {
    /* the app says that nothing came */
  }
  return Response.redirect("/#/shared", 303);
}
const digest = async (text) =>
  [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))].map((n) => n.toString(16).padStart(2, "0")).join("");
const show = (notice, csrf) =>
  self.registration.showNotification(notice.title, {
    body: notice.body,
    icon: "/img/icon-192.png",
    badge: "/img/badge-96.png",
    tag: notice.tag,
    renotify: true,
    data: { page: notice.page, event: notice.event, title: notice.title, csrf },
    actions: notice.act
      ? [
          { action: "yes", title: notice.act },
          { action: "no", title: "Skip" },
        ]
      : [],
  });
self.addEventListener("push", (event) => {
  const ring = async () => {
    try {
      const mine = await self.registration.pushManager.getSubscription(),
        answer = await fetch(`/api/notice?to=${mine ? await digest(mine.endpoint) : ""}`, { signal: AbortSignal.timeout(6000) }); // an iPhone takes the permission back from an app that shows nothing
      if (answer.ok) {
        const { notices, waiting, csrf } = await answer.json();
        await (waiting ? self.navigator.setAppBadge?.(waiting) : self.navigator.clearAppBadge?.());
        for (const notice of notices) await show(notice, csrf);
        if (notices.length) return;
        if ((await self.registration.getNotifications()).length) return; // another push already brought it
      }
    } catch {
      /* offline, or signed out: the plain words will do */
    }
    await show({ title: "Kabootar", body: "I have something for you.", page: "#/today", tag: "plain" });
  };
  event.waitUntil(ring());
});
/* a yes or a no given on the notification itself, where all of its words were shown */
async function answered({ event, title, csrf }, action) {
  const post = (path, body) =>
      fetch(`/api/${path}`, { method: "POST", headers: { "Content-Type": "application/json", "X-Kabootar": csrf }, body: JSON.stringify(body) }),
    say = (words, more = {}) =>
      self.registration.showNotification(words, {
        icon: "/img/icon-192.png",
        badge: "/img/badge-96.png",
        tag: `ask-${event}`,
        silent: true,
        ...more,
      });
  const data = { page: `#/approve/${event}`, event, title, csrf };
  try {
    const answer = await (action === "back" ? post("undecide", { id: event }) : post("decide", { id: event, yes: action === "yes" }));
    if (!answer.ok) return say(title, { body: `That didn't work: ${(await answer.json()).error} Tap to open it.`, data });
    if (action === "back") return say(title, { body: "I called it back. Nothing went out.", data });
    if (action === "no") return say(title, { body: "Skipped.", data });
    return say(title, { body: "On its way in half a minute.", data, actions: [{ action: "back", title: "Call it back" }] });
  } catch {
    return say(title, { body: "I couldn't reach home, so nothing was sent. Tap to open it.", data });
  }
}
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  if (event.action) return event.waitUntil(answered(data, event.action));
  const open = async () => {
    const where = data.page || "#/today",
      [page] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (!page) return self.clients.openWindow(`/${where}`);
    page.postMessage({ go: where });
    await page.focus();
  };
  event.waitUntil(open());
});
/* the browser made a new address for this device: the app tells the server */
self.addEventListener("pushsubscriptionchange", (event) => {
  const renew = async () => {
    const { csrf } = await (await fetch("/api/notice?to=")).json(),
      was = event.oldSubscription?.endpoint,
      now = event.newSubscription || (await self.registration.pushManager.subscribe(event.oldSubscription?.options || { userVisibleOnly: true }));
    await fetch("/api/push", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Kabootar": csrf },
      body: JSON.stringify({ endpoint: now.endpoint, was }),
    });
  };
  event.waitUntil(renew().catch(() => {}));
});
