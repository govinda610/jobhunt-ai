"use strict";
/* Small helpers every other file uses: finding elements, talking to the server, remembering things. */
const $ = (selector, el = document) => el.querySelector(selector);
const $$ = (selector, el = document) => [...el.querySelectorAll(selector)];
const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const cap = (word) => (word ? word[0].toUpperCase() + word.slice(1) : "");
const day = (when) => new Date(when).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const clock = (when) => new Date(when).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
const CALM = matchMedia("(prefers-reduced-motion: reduce)");
const SMALL = () => innerWidth <= 720;

/* ---------- the line: whether the server can be reached, and from when what is shown is ---------- */
const Reach = {
  off: false,
  at: 0,
  reached(current) {
    if (current) Reach.at = Date.now();
    const back = Reach.off;
    Reach.off = false;
    Reach.paint();
    if (!back) return;
    for (const key of [...pending.keys()]) keepNow(key);
    if (typeof Talk === "object") sendAgain();
  },
  lost() {
    Reach.off = true;
    Reach.paint();
  },
  paint() {
    const strip = $("#strip");
    if (!strip) return; // at the door
    const from =
      Reach.at && `This is from ${new Date(Reach.at).toDateString() === new Date().toDateString() ? "" : `${day(Reach.at)}, `}${clock(Reach.at)}.`;
    const shown = !!((Reach.off || KB.old) && from);
    if (shown === strip.hidden) {
      const root = document.documentElement;
      root.style.removeProperty("--bar");
      if (shown) root.style.setProperty("--bar", `${parseFloat(getComputedStyle(root).getPropertyValue("--bar")) + 26}px`);
      root.classList.toggle("stale", shown);
      strip.hidden = !shown;
    }
    const words = Reach.off ? `${navigator.onLine ? "I can't reach home." : "Offline."} ${from}` : `${from} Getting the latest`;
    if (strip.textContent !== words) strip.textContent = words;
  },
};
addEventListener("offline", () => KB.me && Reach.lost());
addEventListener("online", () => KB.me && typeof listen === "function" && listen());
/* what didn't happen because of the line, by what was asked */
const UNDONE = {
  decide: "your answer didn't reach me. Nothing was sent. Press it again when you're back",
  undecide: "I couldn't call it back. Try again at once when you're back",
  say: "that message didn't reach me",
  "doc/save": "this change isn't saved yet",
  "doc/show": "I can't fetch that document now",
  settings: "this change isn't saved yet",
  add: "I can't read that page now",
  upload: "the file didn't go",
  attach: "the file didn't go",
  prepare: "I haven't started on it",
  filter: "I could only look through the jobs that are here",
  ...Object.fromEntries(["all", "more", "rest", "network", "history", "found", "status"].map((path) => [path, "I can't fetch that now"])),
};
const noLine = (path) =>
  Object.assign(
    new Error(
      `${navigator.onLine ? "I can't reach home" : "You're offline"}, so ${UNDONE[path.split("?")[0]] || "that didn't happen. Try again when you're back"}.`,
    ),
    { offline: true },
  );

/* ---------- the server ---------- */
const QUICK = /^(say|state|pulse|decide|undecide|settings|policy|push)\b/; // a line that hangs for 20 seconds is no line
async function api(path, body) {
  const options =
    body === undefined
      ? {}
      : { method: "POST", headers: { "Content-Type": "application/json", "X-Kabootar": KB.me?.csrf || "" }, body: JSON.stringify(body) };
  const never = !navigator.onLine; // it can't even have left
  let answer;
  try {
    answer = await fetch(`/api/${path}`, QUICK.test(path) && AbortSignal.timeout ? { ...options, signal: AbortSignal.timeout(20000) } : options);
  } catch {
    if (KB.me) Reach.lost();
    throw path === "decide" && !never
      ? Object.assign(new Error("The line dropped, so I can't tell yet if your answer reached me. Look here again in a moment."), { offline: true })
      : noLine(path);
  }
  if (KB.me) Reach.reached(path === "all" || path.startsWith("pulse"));
  if (answer.status === 401 && KB.me) return (location.replace(`/in${location.hash}`), new Promise(() => {}));
  const result = await answer.json().catch(() => ({ error: "Something broke on my side." }));
  if (!answer.ok) throw Object.assign(new Error(result.error), { status: answer.status });
  return result;
}

/* ---------- what is remembered between devices (wording being edited, saved places), a moment after it changed ---------- */
const pending = new Map();
const load = (key, otherwise) => KB.state?.[key] ?? local(key) ?? otherwise;
function local(key) {
  try {
    return JSON.parse(localStorage.getItem(`kb.${key}`));
  } catch {
    return null;
  }
}
function save(key, value) {
  if (["city", "sky"].includes(key)) {
    try {
      localStorage.setItem(`kb.${key}`, JSON.stringify(value)); // the sign-in page wants these before it knows who you are
    } catch {
      /* private mode: keep going */
    }
  }
  if (!KB.me) return;
  KB.state[key] = value;
  clearTimeout(pending.get(key));
  pending.set(
    key,
    setTimeout(() => keepNow(key), 700),
  );
}
function keepNow(key) {
  clearTimeout(pending.get(key));
  if (!pending.has(key) || KB.old) return; // on the last known page it waits until the new one is here (arrived)
  pending.delete(key);
  Last.put("/last/state", KB.state);
  api("state", { key, value: KB.state[key] }).catch((error) =>
    error.offline ? pending.has(key) || pending.set(key, 0) : toast(`I couldn't save that: ${error.message}`),
  ); // without a line it is saved later, when there is one (Reach.reached)
}
addEventListener("pagehide", () => {
  for (const key of pending.keys()) {
    const body = JSON.stringify({ key, value: KB.state[key] });
    fetch("/api/state", {
      method: "POST",
      keepalive: body.length < 60000,
      headers: { "Content-Type": "application/json", "X-Kabootar": KB.me.csrf },
      body,
    });
  }
});

/* ---------- icons (one stroke) ---------- */
const I = {
  today: '<path d="m3 11.500 9-7.500 9 7.500"/><path d="M6 9.500V20h12V9.500"/><path d="M10 20v-5.500h4V20"/>',
  jobs: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18"/>',
  approve: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  docs: '<path d="M6 3h8l5 5v13H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>',
  people:
    '<circle cx="9" cy="8" r="3.5"/><path d="M2.500 20c.7-4 3-6 6.500-6s5.800 2 6.500 6M15.500 4.800a3.500 3.500 0 0 1 0 6.400M17.500 14.400c2.200.8 3.500 2.600 4 5.600"/>',
  applied: '<path d="M21 4 3 11l7 3 3 7z"/><path d="m10 14 5-5"/>',
  look: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/>',
  back: '<path d="m14 6-6 6 6 6"/>',
  me: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 4-7 8-7s7 2 8 7"/>',
  undo: '<path d="M8 5 4 9l4 4"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  search: '<circle cx="11" cy="11" r="6"/><path d="m16 16 5 5"/>',
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${I[n]}</svg>`;

Object.assign(I, {
  place: '<path d="M12 21s7-6.3 7-11.5A7 7 0 0 0 5 9.500C5 14.700 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.500"/>',
  night: '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.500 10.500z"/>',
  day: '<circle cx="12" cy="12" r="4.500"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500 19 19M5 19l1.500-1.500M17.500 6.500 19 5"/>',
  tick: '<path d="m5 13 4 4L19 7"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  down: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.500 11a6.500 6.500 0 0 0 13 0M12 17.500V21"/>',
  clip: '<path d="m20 11-8.500 8.500a5 5 0 0 1-7-7L13 4a3.300 3.300 0 0 1 4.700 4.700l-8.500 8.500a1.700 1.700 0 0 1-2.400-2.400L14 7.500"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  browser: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
  side: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M9 5v14"/>',
  full: '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
  keep: '<path d="M6 4h12v17l-6-4.500L6 21z"/>',
  wait: '<circle cx="12" cy="12" r="8" stroke-dasharray="3 4"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
});
