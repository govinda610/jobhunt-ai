"use strict";
/* Pigeons. Each kind has one sheet of frames (12 a second, 10 across). A bird is never still: it goes from one act to the
   next with a breath in between. [first frame, last frame, 1 = play it back again to the start]. */
const ACTS = {
  look: { blink: [2, 12], glance: [14, 23, 1], groom: [14, 95], stretch: [69, 95] },
  letter: { blink: [14, 23], waggle: [24, 62], turn: [63, 95], all: [2, 95] },
  post: { salute: [1, 22], march: [22, 54], cap: [54, 84], drill: [1, 54] },
  hop: { bounce: [2, 28], flap: [24, 40], tail: [36, 50], tap: [58, 95], all: [2, 60] },
  dance: { all: [0, 95] },
  seed: { all: [0, 95] },
  tie: { all: [0, 95] },
  radio: { all: [0, 95] },
  bath: { all: [0, 95] },
  read: { read: [0, 26], page: [24, 54], stare: [66, 95] },
  chai: { blow: [0, 26], sip: [24, 50], look: [51, 72], again: [72, 95] },
  pencil: { think: [0, 20], write: [16, 60] },
  sleep: { breathe: [0, 30], peek: [30, 72] },
  walk: { walk: [0, 35] },
  fly: { fly: [0, 35] },
};
const BUSY = new Set(["walk", "fly", "sleep"]); // these loop without a pause
/* who is on the wire: birds with a letter, and birds without one. Each bird keeps its own character. */
const CAST = { ready: ["letter", "post", "hop"], empty: ["radio", "seed", "dance", "tie", "look"] },
  ROLE_OF = new Map(),
  NEXT = { ready: 0, empty: 0 };
const has = (k) => window.SHEETS_READY.has(k);
function roleOf(id, group) {
  const key = group + id,
    cast = CAST[group].filter(has);
  if (!ROLE_OF.has(key)) ROLE_OF.set(key, cast[NEXT[group]++ % cast.length]);
  return ROLE_OF.get(key);
}

const pg = (kind, cls = "", alt = "") => `<i class="pg ${cls}" data-k="${kind}" ${alt ? `role="img" aria-label="${alt}"` : ""}></i>`;
const mood = new WeakMap(),
  anyOf = (a) => a[(Math.random() * a.length) | 0];
function become(el, kind) {
  if (el && el.dataset.k !== kind) {
    el.dataset.k = kind;
    mood.delete(el);
    show(el, 0);
  }
}
function act(el, name) {
  const acts = ACTS[el.dataset.k],
    a = acts[name] || acts[anyOf(Object.keys(acts))];
  mood.set(el, { a, i: a[0], dir: 1 });
}
function show(el, f) {
  const n = SHEETS[el.dataset.k];
  f = Math.min(f, n.n - 1);
  el.style.backgroundPosition = `${((f % 10) / 9) * 100}% ${(((f / 10) | 0) / (n.rows - 1)) * 100}%`;
}
const inView = (el) => {
  const r = el.getBoundingClientRect();
  return r.bottom > -40 && r.top < innerHeight + 40 && r.right > -40 && r.left < innerWidth + 40;
};
let beat = 0;
setInterval(() => {
  if (document.hidden || CALM.matches) return;
  beat++;
  $$(".pg").forEach((el) => {
    if (beat % 12 === 0 || el._seen === undefined) el._seen = inView(el);
    if (!el._seen) return;
    let m = mood.get(el);
    const k = el.dataset.k;
    if (!m) {
      mood.set(el, (m = { rest: BUSY.has(k) ? 0 : (Math.random() * 12) | 0 }));
      show(el, 0);
    }
    if (m.a) {
      show(el, m.i);
      m.i += m.dir;
      if (m.i > m.a[1]) {
        if (m.a[2]) ((m.dir = -1), (m.i = m.a[1] - 1));
        else done();
      } else if (m.i < m.a[0]) done();
      return;
    }
    if (m.rest-- > 0) return;
    act(el, k === "sleep" ? (Math.random() < 0.84 ? "breathe" : "peek") : anyOf(Object.keys(ACTS[k])));
    function done() {
      mood.set(el, { rest: BUSY.has(k) ? 0 : (2 + Math.random() * 9) | 0 });
      if (!BUSY.has(k)) show(el, 0);
    }
  });
}, 84);

/* ----- the wire ----- */
const sagLine = '<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M0 0Q50 200 100 0"/></svg>';
const place = (x) => `--x:${x.toFixed(2)};--y:${(((4 * x) / 100) * (1 - x / 100)).toFixed(3)}`; // where the wire hangs at x percent
const poseOf = (x) => (old(x) ? "sleep" : roleOf(x.id, ready(x) ? "ready" : "empty"));
let landed = false;
function twang() {
  $$(".wire svg path").forEach((p) => p.animate([{ transform: "translateY(4px)" }, { transform: "translateY(-2px)" }, { transform: "none" }], 380));
}
function land() {
  // the birds arrive once per visit, all within a second; they can be clicked from the start
  if (landed || CALM.matches) return;
  landed = true;
  $$(".hero .front .bird").forEach((b, i) => {
    const el = $(".pg", b),
      kind = el.dataset.k;
    become(el, "fly");
    b.classList.add("landing");
    el.animate(
      [
        { transform: `translate(${-Math.min(b.offsetLeft + 200, 520)}px, -170px) rotate(-6deg)` },
        { transform: "translate(-22px, -34px) rotate(6deg)", offset: 0.78, easing: "ease-out" },
        { transform: "none" },
      ],
      { duration: 560 + i * 40, delay: i * 70, easing: "cubic-bezier(.3,.5,.3,1)", fill: "backwards" },
    )
      .finished.catch(() => {})
      .then(() => {
        become(el, kind);
        b.classList.remove("landing");
        twang();
      });
  });
}
function takeOff(from, back) {
  // yes sends the bird up and away; undo brings it home. The page never waits for it.
  if (!from || CALM.matches) return;
  const r = from.getBoundingClientRect(),
    w = Math.max(r.width, 100) * 1.1,
    el = document.createElement("div");
  el.className = "flyer";
  el.innerHTML = pg("fly");
  el.style.cssText = `width:${w}px;height:${w}px`;
  $("#air").append(el);
  const x = r.left,
    y = r.top - 10,
    X = innerWidth * 0.16,
    face = back ? 1 : -1,
    at = (a, b, s, d) => ({ transform: `translate(${a}px, ${b}px) rotate(${d}deg) scale(${s * face}, ${s})` });
  const path = [at(x, y, 1, 0), at(x - (x - X) * 0.42, y - innerHeight * 0.34, 1.5, 9), at(X, -260, 1.1, 16)];
  [0, 0.5, 1].forEach((o, i) => (path[i].offset = o));
  el.animate(path, {
    duration: back ? 420 : 720,
    easing: back ? "ease-in" : "cubic-bezier(.35,.1,.6,.9)",
    direction: back ? "reverse" : "normal",
    fill: "both",
  })
    .finished.catch(() => {})
    .then(() => {
      el.remove();
      if (back) twang();
    });
}

/* ----- small things birds do on the wire, each about a second and a half; the bird stays clickable where it sits ----- */
const free = (b) => b.isConnected && !b.matches(".out, .landing");
const run = (b, el, frames, ms, after) => {
  b.classList.add("out");
  el.animate(frames, { duration: ms, easing: "ease-in-out" })
    .finished.catch(() => {})
    .then(() => {
      b.classList.remove("out");
      after?.();
    });
};
const DEEDS = {
  lap(b, el, k) {
    // round the block and back
    const s = Math.random() < 0.5 ? 1 : -1,
      R = Math.min(170, innerWidth * 0.22),
      at = (x, y, d, f, o) => ({ transform: `translate(${x}px, ${y}px) rotate(${d}deg) scaleX(${f})`, offset: o });
    become(el, "fly");
    run(
      b,
      el,
      [
        at(0, 0, 0, s, 0),
        at(s * R, -84, -5 * s, s, 0.44),
        at(s * R, -84, 0, -s, 0.4401),
        at(-s * 8, -20, 4 * s, -s, 0.93),
        at(0, 0, 0, -s, 0.99),
        at(0, 0, 0, 1, 0.9901),
        at(0, 0, 0, 1, 1),
      ],
      1500,
      () => {
        become(el, k);
        twang();
      },
    );
  },
  jump(b, el) {
    run(
      b,
      el,
      [
        { transform: "none" },
        { transform: "scale(1.05, .93)", offset: 0.18 },
        { transform: "translateY(-20px) scale(.97, 1.04)", offset: 0.45 },
        { transform: "scale(1.04, .95)", offset: 0.8 },
        { transform: "none" },
      ],
      520,
      twang,
    );
  },
  strut(b, el, k) {
    // a few steps along the wire
    const px = b.closest(".back") ? 14 : 24,
      at = (x, f, o) => ({ transform: `translateX(${x}px) scaleX(${f})`, offset: o });
    if (CAST.ready.includes(k)) return DEEDS.jump(b, el);
    become(el, "walk");
    run(b, el, [at(0, 1, 0), at(px, 1, 0.48), at(px, -1, 0.4801), at(0, -1, 0.98), at(0, 1, 0.9801), at(0, 1, 1)], 2200, () => become(el, k));
  },
  turn(b, el) {
    run(
      b,
      el,
      [{ transform: "scaleX(1)" }, { transform: "scaleX(-1)", offset: 0.08 }, { transform: "scaleX(-1)", offset: 0.92 }, { transform: "scaleX(1)" }],
      2600,
    );
  }, // has a word with its neighbour
  change(b, el, k) {
    // turns its back and comes round with something else
    const group = CAST.ready.includes(k) ? "ready" : "empty",
      other = anyOf(CAST[group].filter((x) => x !== k && has(x))),
      id = b.dataset.id;
    if (!other) return;
    setTimeout(() => {
      become(el, other);
      if (id) ROLE_OF.set(group + id, other);
    }, 170);
    run(b, el, [{ transform: "scaleX(1)" }, { transform: "scaleX(.04) translateY(-6px)", offset: 0.5 }, { transform: "scaleX(1)" }], 340);
  },
};
setInterval(() => {
  if (document.hidden || CALM.matches || $("#sheet").open) return;
  const b = anyOf($$(".hero .bird, .queue .bird").filter((x) => free(x) && inView(x) && !x.matches(".asleep, :hover, :focus-visible"))),
    el = b && $(".pg", b);
  if (!b) return;
  const deeds = b.closest(".queue") ? ["jump", "turn", "change", "strut"] : ["lap", "jump", "strut", "turn", "change"];
  DEEDS[anyOf(deeds)](b, el, el.dataset.k);
}, 1500);
document.addEventListener("pointerover", (e) => {
  const b = e.target.closest?.(".bird, .regular"),
    el = b && $(".pg", b);
  if (el && !b.contains(e.relatedTarget) && free(b))
    act(el, { letter: "waggle", post: "salute", hop: "flap", look: "glance", chai: "sip", sleep: "peek" }[el.dataset.k]);
});
document.addEventListener("pointerdown", (e) => {
  const b = e.target.closest?.(".regular"),
    el = b && $(".pg", b);
  if (el && free(b) && !CALM.matches) DEEDS.lap(b, el, el.dataset.k);
}); // shoo
function carry(b) {
  const i = $(".pg", b);
  if (i) {
    $$(".pg").forEach((x) => (x.style.viewTransitionName = ""));
    i.style.viewTransitionName = "bird";
  }
}

/* ----- the one that keeps you company in chat ----- */
setInterval(() => {
  const m = $(".mate");
  if (
    !m ||
    document.hidden ||
    CALM.matches ||
    m.dataset.k !== "chai" ||
    m.classList.contains("out") ||
    (document.activeElement?.id === "t" && $("#t").value)
  )
    return;
  if (Math.random() < 0.45) return;
  m.classList.add("out");
  become(m, "walk");
  const far = m.parentElement.clientWidth - m.clientWidth - 40,
    ms = far * 9;
  m.animate(
    [
      { transform: "translateX(0)" },
      { transform: `translateX(${far}px)`, offset: 0.49 },
      { transform: `translateX(${far}px) scaleX(-1)`, offset: 0.4901 },
      { transform: "translateX(0) scaleX(-1)", offset: 0.995 },
      { transform: "none", offset: 0.9951 },
      { transform: "none" },
    ],
    ms * 2,
  )
    .finished.catch(() => {})
    .then(() => {
      if (m.dataset.k === "walk") become(m, "chai");
      m.classList.remove("out");
    });
}, 9000);
