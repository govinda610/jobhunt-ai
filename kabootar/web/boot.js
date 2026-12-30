"use strict";
/* The city first, then everything the app shows, then the app. Nothing personal is in the files themselves. What the server said
   last is kept on this device until the person signs out: on a slow line it is shown at once, and the new takes its place. */
window.KB = { state: {} };
const CITY_FILES = ["base", "art", "city", "birds", "intro"],
  APP_FILES = ["data", "docs", "pages", "jobs", "add", "people", "person", "applied", "company", "interview", "offers", "week", "changes", "live", "models", "talk", "cards", "ask", "home", "browse", "run", "paper", "me", "setup", "street", "events"],
  BUILD = document.documentElement.dataset.build, // which version of the files this page is made of
  WAIT = 900; // ms for the server to answer before the last known page is shown

/* inside Telegram: use the whole window, and let a finger that scrolls not push the window away */
for (const [event, what] of [
  ["web_app_ready", {}],
  ["web_app_expand", {}],
  ["web_app_setup_swipe_behavior", { allow_vertical_swipe: false }],
])
  window.TelegramWebviewProxy?.postEvent(event, JSON.stringify(what));

function load_(names) {
  const last = names.map((name) => {
    const script = document.createElement("script");
    script.src = `/${name}.js?v=${BUILD}`;
    script.async = false; // in this order
    document.body.append(script);
    return new Promise((loaded, failed) => Object.assign(script, { onload: loaded, onerror: () => failed(new TypeError()) }));
  });
  return Promise.all(last);
}
/* asked for before the painted city is, or on a slow line they wait behind all its pictures */
function preload(names) {
  for (const name of names)
    document.head.append(Object.assign(document.createElement("link"), { rel: "preload", as: "script", href: `/${name}.js?v=${BUILD}` }));
}
async function fetchAll() {
  const answer = await fetch("/api/all", { headers: { Accept: "application/json" }, priority: "high" });
  if (answer.status === 401) return (await Last.forget(), location.replace(`/in${location.hash}`), new Promise(() => {}));
  const all = await answer.json();
  if (!answer.ok) throw new Error(all.error);
  Last.keep(all);
  if (all.build !== BUILD && sessionStorage.getItem("kb.build") !== all.build && (await Last.newFiles(all.build))) all.newer = true;
  return all;
}

/* what is kept on this device */
const Last = {
  open: (name) => (window.caches ? caches.open(name) : Promise.reject(new Error("nothing is kept here"))),
  put: (key, value) =>
    Last.open("kb-last")
      .then((store) => store.put(key, new Response(JSON.stringify(value), { headers: { "X-At": String(Date.now()) } })))
      .catch(() => {}),
  keep(all) {
    if (all.me.state === "ready") Last.at = Promise.all([Last.put("/last/all", all), Last.put("/last/state", all.state)]);
  },
  async known() {
    try {
      const store = await Last.open("kb-last"),
        [all, state] = await Promise.all([store.match("/last/all"), store.match("/last/state")]);
      return all && { ...(await all.json()), ...(state ? { state: await state.json() } : {}), at: +all.headers.get("X-At") };
    } catch {
      return null;
    }
  },
  forget: () => (window.caches ? caches.delete("kb-last") : Promise.resolve()).catch(() => {}),
  /* a newer app is there: its page is kept, and the next load is that one */
  async newFiles(build) {
    try {
      sessionStorage.setItem("kb.build", build);
      await (await Last.open("kb-files")).put("/", await fetch("/?fresh"));
      return true;
    } catch {
      return false;
    }
  },
  /* the app's own files, for the next start and for when there is no line; the ones of older versions go */
  async files() {
    if (!("serviceWorker" in navigator)) return;
    try {
      const store = await Last.open("kb-files"),
        have = new Set((await store.keys()).map((request) => request.url)),
        own = performance
          .getEntriesByType("resource")
          .map((entry) => entry.name)
          .filter((url) => url.startsWith(location.origin) && /\.(js|css|woff2|webp|png|jpg|svg)(\?v=|$)/.test(url) && !url.includes("/api/"));
      for (const url of have) if (url.includes("?v=") && !url.endsWith(`?v=${BUILD}`)) await store.delete(url);
      if (!have.has(`${location.origin}/`)) await store.put("/", await fetch("/?fresh"));
      for (const url of new Set(own)) if (!have.has(url)) await store.add(url).catch(() => {});
      await navigator.serviceWorker.register("/worker.js");
    } catch {
      /* no room, or a private window: it works without */
    }
  },
};

(async () => {
  const say = (html) => (document.querySelector("#main").innerHTML = html);
  try {
    const again = sessionStorage.getItem("kb.again"), // what was kept a moment ago is the newest there is
      last = Last.known();
    sessionStorage.removeItem("kb.again");
    const all = again ? last.then((known) => known || fetchAll()) : fetchAll();
    all.catch(() => {}); // looked at below
    preload([...CITY_FILES, ...APP_FILES]);
    await load_(CITY_FILES);
    Intro.play();
    const slow = setTimeout(() => say('<p class="waking card">Waking the pigeons</p>'), 1800),
      first = await Promise.race([all.catch(() => null), new Promise((done) => setTimeout(done, WAIT))]),
      known = first ? null : await last;
    if (first?.newer) return location.reload();
    window.KB = known ? { ...known, old: true, was: structuredClone(known.state) } : await all;
    clearTimeout(slow);
    if (known) Intro.skip();
    else if (KB.newer) return location.reload();
    await Intro.done;
    Reach.at = KB.at || Date.now();
    await load_(APP_FILES);
    Reach.paint();
    Intro.end();
    if (known) all.then(arrived, () => listen());
    setTimeout(Last.files, 3000);
  } catch (error) {
    document.body.classList.remove("opening");
    document.querySelector("#opening")?.remove();
    say(`<div class="card waking"><p></p><button class="btn go">Try again</button></div>`);
    document.querySelector("#main p").textContent = error instanceof TypeError ? "I can't reach home. Are you online?" : error.message;
    document.querySelector("#main button").onclick = () => location.reload();
  }
})();
