"use strict";
/* The city behind every page: two painted layers (roofs, street), a sky that follows the real sun, and life moving through it.
   Positions are fractions of the painting. To add a city: four paintings, one entry here. */
const CITIES = {
  blr: {
    name: "Bengaluru",
    lat: 12.97,
    lon: 77.59,
    road: ["auto", "auto", "bus", "scooter", "cycle", "car", "scooter", "rider", "hatch"],
    nap: [0.345, 0.832],
    cat: [0.215, 0.385, 0.832],
    tea: [0.335, 0.875],
    roof: [
      [0.27, 0.835],
      [0.62, 0.81],
    ],
    street: [
      [0.6, 0.878],
      [0.145, 0.878],
    ],
    steam: [0.374, 0.678],
    signs: [
      ["#/jobs", "Jobs & books", 0.363, 0.557, 0.112, 0.068],
      ["#/docs", "Resumes stitched", 0.483, 0.56, 0.125, 0.063],
      ["#/approve", "Letters", 0.765, 0.56, 0.107, 0.063],
      ["#/chat", "Cafe", 0.893, 0.53, 0.107, 0.09],
    ],
  },
  mum: {
    name: "Mumbai",
    sea: [0.6, 0.835], // seen where the houses end: from the horizon down to the promenade
    lat: 19.08,
    lon: 72.88,
    road: ["taxi", "taxi", "double", "scooter", "car", "cycle", "taxi", "rider"],
    nap: [0.32, 0.775],
    cat: [0.51, 0.74, 0.845],
    tea: [0.315, 0.875],
    roof: [
      [0.61, 0.85],
      [0.17, 0.77],
    ],
    street: [
      [0.6, 0.88],
      [0.16, 0.88],
    ],
    steam: [0.405, 0.71],
    signs: [
      ["#/chat", "Cafe", 0.256, 0.582, 0.098, 0.05],
      ["#/docs", "Resumes pressed", 0.413, 0.562, 0.094, 0.068],
      ["#/jobs", "Now showing: jobs", 0.524, 0.524, 0.118, 0.092, "#14264d"],
      ["#/approve", "Letters", 0.767, 0.565, 0.1, 0.06],
    ],
  },
  del: {
    name: "Delhi",
    lat: 28.65,
    lon: 77.23,
    road: ["rick", "auto", "bus", "rick", "scooter", "car", "cycle", "rider", "hatch"],
    nap: [0.3, 0.81],
    cat: [0.41, 0.65, 0.838],
    tea: [0.335, 0.88],
    roof: [
      [0.14, 0.845],
      [0.5, 0.845],
    ],
    street: [
      [0.6, 0.885],
      [0.2, 0.885],
    ],
    steam: [0.215, 0.69],
    signs: [
      ["#/chat", "Samosas & gossip", 0.1715, 0.572, 0.1375, 0.077],
      ["#/docs", "Resumes stitched", 0.486, 0.569, 0.129, 0.07],
      ["#/approve", "Things that fly", 0.6235, 0.552, 0.1415, 0.084],
      ["#/jobs", "Jobs", 0.78, 0.568, 0.1, 0.068],
    ],
  },
};
const LIFE = { auto: 0.135, bus: 0.24, scooter: 0.13, cycle: 0.135, car: 0.115, hatch: 0.105, rider: 0.13, taxi: 0.115, double: 0.31, rick: 0.15 }; // heights, as a share of the painting
const WALKERS = {
  sari: 0.122,
  office: 0.126,
  uncle: 0.12,
  girl: 0.1,
  chaiwala: 0.123,
  cow: 0.118,
  dog: 0.06,
  cat: 0.045,
  cart: 0.125,
  office2: 0.126,
  nurse: 0.122,
  builder: 0.126,
  lawyer: 0.122,
  painter: 0.13,
  pigeon: 0.05,
};
// where each page stands: x in the painting, 0 roofs to 1 street
const CAMERA = {
  today: [0.36, 0],
  jobs: [0.14, 0.8],
  people: [0.7, 0.9],
  approve: [0.6, 0.12],
  docs: [0.84, 0.1],
  chat: [0.4, 1],
  setup: [0.5, 0.2],
};
// on a phone the lower half of Today is the street with everyone in it, and the view wanders along it
const ON_PHONE = { ...CAMERA, today: [0.5, 1], setup: [0.5, 1] };
const ROAMING = ["today", "chat"];

const City = (() => {
  let id = CITIES[load("city", "blr")] ? load("city", "blr") : "blr",
    hour = 12,
    mode = load("sky", "clock"),
    W = 0,
    H = 0,
    cam = [0.36, 0],
    raf = 0,
    spin = 0,
    dark = null,
    twilight = false;
  const el = document.createElement("div");
  el.id = "city";
  const near = (x, a, b) => Math.min(1, Math.max(0, (x - a) / (b - a))),
    smooth = (x) => x * x * (3 - 2 * x),
    pick = (a) => a[(Math.random() * a.length) | 0];
  const here = () => CITIES[id],
    small = () => innerWidth <= 720;

  /* ----- sun ----- */
  function sunHour() {
    // local solar time: 12 is when the sun is highest there
    const d = new Date(),
      n = (Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - Date.UTC(d.getFullYear(), 0, 0)) / 864e5,
      b = (2 * Math.PI * (n - 81)) / 364;
    return (
      (d.getUTCHours() + d.getUTCMinutes() / 60 + here().lon / 15 + (9.87 * Math.sin(2 * b) - 7.53 * Math.cos(b) - 1.5 * Math.sin(b)) / 60 + 24) % 24
    );
  }
  function height(h) {
    // degrees above the horizon
    const d = new Date(),
      n = (Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - Date.UTC(d.getFullYear(), 0, 0)) / 864e5,
      r = Math.PI / 180;
    const dec = 23.44 * r * Math.sin((2 * Math.PI * (284 + n)) / 365),
      lat = here().lat * r;
    return Math.asin(Math.sin(lat) * Math.sin(dec) + Math.cos(lat) * Math.cos(dec) * Math.cos(15 * r * (h - 12))) / r;
  }
  const SKY = [
    [-15, "#00133f", "#03245f"],
    [-7, "#1b1a63", "#7a2f7c"],
    [-2.5, "#5b2674", "#d2486c"],
    [1, "#e9606a", "#ff9d4d"],
    [7, "#ffa62b", "#ffc658"],
    [16, "#ffb80f", "#ffc734"],
    [90, "#ffb80f", "#ffc734"],
  ];
  const mix = (a, b, t) =>
    "#" +
    [1, 3, 5]
      .map((i) =>
        Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t)
          .toString(16)
          .padStart(2, "0"),
      )
      .join("");
  function paint() {
    const e = height(hour),
      i = Math.max(
        1,
        SKY.findIndex((k) => e <= k[0]),
      ),
      [a, b] = [SKY[i - 1], SKY[i]],
      t = near(e, a[0], b[0]),
      root = document.documentElement.style;
    root.setProperty("--sky-top", mix(a[1], b[1], t));
    root.setProperty("--sky-low", mix(a[2], b[2], t));
    const night = 1 - smooth(near(e, -9, 4)),
      up = near(hour, 6, 18),
      moon = ((hour - 18 + 24) % 24) / 12;
    el.style.setProperty("--night", night.toFixed(3));
    $(".sun", el).style.transform = `translate(${((8 + 84 * up) * innerWidth) / 100}px, ${(0.66 - 0.54 * Math.sin(Math.PI * up)) * innerHeight}px)`;
    $(".sun", el).style.opacity = e > -8 ? 1 : 0;
    $(".moon", el).style.transform =
      `translate(${((small() ? 91 : 50 + 40 * Math.min(moon, 1)) * innerWidth) / 100}px, ${(small() ? 0.36 : 0.66 - 0.54 * Math.sin(Math.PI * Math.min(moon, 1))) * innerHeight}px)`;
    $(".moon", el).style.opacity = moon < 1 ? near(-e, 2, 9) : 0;
    if (twilight !== (e > -7 && e < 6)) {
      twilight = !twilight;
      document.documentElement.toggleAttribute("data-dusk", twilight);
    }
    if (dark !== e < -1.5) {
      dark = e < -1.5;
      document.documentElement.toggleAttribute("data-dark", dark);
      requestAnimationFrame(
        () => ($('meta[name="theme-color"]').content = getComputedStyle(document.body).getPropertyValue("--sky-top").trim() || "#ffb80f"),
      ); // the phone's own bar
      el.dispatchEvent(new Event("flip"));
    }
  }
  const target = () => (mode === "day" ? 14.2 : mode === "night" ? 21 : sunHour());
  function turn(jump) {
    // the clock runs forward to the new hour: you see the sun set, or rise
    cancelAnimationFrame(spin);
    let left = (target() - hour + 24) % 24,
      last = performance.now();
    if (jump || CALM.matches || left < 0.05 || left > 22) {
      hour = target();
      return paint();
    }
    const step = (t) => {
      const pace = Math.abs(height(hour)) < 12 ? 0.95 : 5,
        d = Math.min(left, (Math.min(t - last, 60) / 1000) * pace);
      last = t;
      left -= d;
      hour = (hour + d) % 24;
      paint();
      if (left > 0.001) spin = requestAnimationFrame(step);
    }; // lingers over dusk and dawn
    spin = requestAnimationFrame(step);
  }

  /* ----- layers ----- */
  function build() {
    const c = here(),
      info = window.CITY[id],
      z = small() ? "-s" : "",
      img = (n) => `/img/city/${id}-${n}`;
    const layer = (
      n,
    ) => `<div class="layer ${n}">${n === "street" && c.sea ? `<i class="sea" style="top:${c.sea[0] * 100}%;height:${(c.sea[1] - c.sea[0]) * 100}%"></i>` : ""}<div class="art" aria-hidden="true"><img src="${img(n)}-day${z}.webp" alt=""><img class="n" src="${img(n)}-night${z}.webp" alt="">
      ${info[n].windows.map(([x, y, w, h], i) => `<i class="win" style="left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%;--t:${17 + ((i * 7.3) % 31)}s;--d:${-((i * 13.7) % 40)}s"></i>`).join("")}
      ${info[n].pieces.map((p, i) => `<span class="piece ${p.how}" style="left:${p.x * 100}%;top:${p.y * 100}%;width:${p.w * 100}%;height:${p.h * 100}%;transform-origin:${p.px * 100}% ${p.py * 100}%;--d:${-((i * 1.37) % 5)}s"><img src="${img(n)}-day-${i}.webp" alt=""><img class="n" src="${img(n)}-night-${i}.webp" alt=""></span>`).join("")}</div>
      ${
        n === "roof"
          ? `<div class="kites" aria-hidden="true">${kite("#a3226d", "#ffc21a", 44, 14, 0)}${kite("#00704a", "#fff3cf", 63, 27, -4)}${kite("#ff6f5c", "#14264d", 94, 22, -7)}</div><i class="cat" aria-hidden="true"></i>`
          : `
      ${c.steam ? `<svg class="steam" aria-hidden="true" viewBox="0 0 20 50" style="left:${c.steam[0] * 100}%;top:${c.steam[1] * 100}%"><path d="M10 50C2 40 18 34 10 24S4 10 12 0"/><path d="M6 50C-1 42 13 34 5 26S1 14 7 6"/></svg>` : ""}
      ${c.signs.map(([to, t, x, y, w, h, ink]) => `<a class="sign" href="${to}" tabindex="-1" aria-hidden="true" style="left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%;font-size:min(calc(var(--H) * .034), calc(var(--W) * ${((w / t.length) * 1.42).toFixed(4)}))${ink ? `;color:${ink}` : ""}"><span>${t}</span></a>`).join("")}<div class="life" aria-hidden="true"></div>`
      }</div>`;
    el.innerHTML = `${stars()}<i class="sun"></i><svg class="moon" viewBox="0 0 100 100"><path d="M62 6a45 45 0 1 0 30 66A38 38 0 0 1 62 6z"/></svg>${cloud(9, 16, 150)}${cloud(48, 8, 210)}<div class="flock"></div>${layer("roof")}${layer("street")}<div class="veil"></div>`;
    size();
    paint();
    fill();
  }
  const stars = () =>
    `<svg class="stars" preserveAspectRatio="xMidYMin slice" viewBox="0 0 1600 600">${Array.from({ length: 90 }, () => `<circle cx="${(Math.random() * 1600) | 0}" cy="${(Math.random() ** 1.5 * 600) | 0}" r="${(0.7 + Math.random() ** 3 * 1.9).toFixed(1)}" ${Math.random() < 0.3 ? `class="tw" style="--d:${(-Math.random() * 6).toFixed(1)}s"` : ""}/>`).join("")}</svg>`;
  const cloud = (x, y, s) =>
    `<svg class="cloud" viewBox="0 0 220 70" aria-hidden="true" style="left:${x}%;top:${y}%;--s:${s}s"><path d="M12 58q-4-20 22-20 4-26 34-22 20-18 42 2 32-6 38 18 34-8 40 14 24-2 22 12z"/></svg>`;
  const kite = (a, b, x, y, d) =>
    `<svg class="kite" viewBox="0 0 60 150" style="left:${x}%;top:${y}%;--d:${d}s"><path d="M30 2 56 34 30 78 4 34z" fill="${a}" stroke="#14264d" stroke-width="2.500"/><path d="M4 34h52M30 2v76" stroke="${b}" stroke-width="2.500"/><path d="M30 78q-14 16 0 30t-3 36" fill="none" stroke="${a}" stroke-width="3"/></svg>`;
  function size() {
    const vw = innerWidth,
      vh = el.clientHeight || innerHeight;
    W = Math.max(vw * 1.16, ((vh * 7) / 3) * (small() ? 0.54 : vh > vw ? 0.72 : 1));
    H = (W * 3) / 7;
    el.style.setProperty("--W", W + "px");
    el.style.setProperty("--H", H + "px");
    el.style.setProperty("--left", (vw - W) / 2 + "px");
    el.style.setProperty("--reach", ((W - vw) / 2) * 0.94 + "px"); // how far the view can wander to either side
    aim();
  }

  /* ----- camera ----- */
  function aim() {
    raf = 0;
    if (!W) return;
    const room = document.documentElement.scrollHeight - innerHeight,
      p = room > 160 ? Math.min(1, scrollY / room) : 0,
      y = cam[1] + (1 - cam[1]) * p,
      free = (W - innerWidth) / 2;
    const x = -Math.min(free, Math.max(-free, (cam[0] - 0.5) * W));
    $(".roof", el).style.transform = `translate3d(${x * 0.86}px, ${(0.075 - y * 0.41) * H}px, 0)`;
    $(".street", el).style.transform = `translate3d(${x}px, ${(1 - y) * 0.68 * H}px, 0)`;
    const seen = y > 0.3;
    if (seen !== el.classList.contains("on-street")) {
      el.classList.toggle("on-street", seen);
      if (seen) fill();
    }
  }
  function go(page, jump) {
    const all = small() ? ON_PHONE : CAMERA,
      to = all[page] || all.today;
    el.classList.toggle("roam", small() && ROAMING.includes(page));
    if (!jump && to !== cam && !CALM.matches) {
      el.classList.add("pan");
      clearTimeout(go.t);
      go.t = setTimeout(() => el.classList.remove("pan"), 1250);
    }
    cam = to;
    $(".veil", el).classList.toggle("work", !["today", "chat"].includes(page));
    aim();
  }

  /* ----- traffic and people ----- */
  const busy = () => {
    const h = hour;
    return (h > 8 && h < 11) || (h > 17 && h < 21) ? 1 : h >= 11 && h <= 17 ? 0.75 : h >= 21 && h < 23.5 ? 0.5 : h > 5 && h <= 8 ? 0.5 : 0.16;
  };
  function pass(kind, h, right, y, speed, at = 0) {
    // one thing crosses the picture
    const life = $(".life", el),
      ratio = kind === "pigeon" ? 1.139 : window.LIFE_RATIO[kind];
    if (!life || !ratio) return;
    const i = document.createElement("i"),
      hh = h * H,
      w = hh * ratio;
    i.className = `mover ${WALKERS[kind] ? "walks" : "rolls"} ${kind}`;
    i.style.cssText = `height:${hh}px;width:${w}px;bottom:${(1 - y) * H}px;z-index:${Math.round(y * 1000)}`;
    i.innerHTML = kind === "pigeon" ? pg("walk") : `<b style="background-image:url(/img/life/${kind}.webp)"></b>${WALKERS[kind] ? "" : "<u></u>"}`;
    if (!right) i.classList.add("back");
    life.append(i);
    const a = i.animate([{ transform: `translateX(${right ? -w - 20 : W + 20}px)` }, { transform: `translateX(${right ? W + 20 : -w - 20}px)` }], {
      duration: ((W + w + 40) / speed) * 1000,
      easing: "linear",
    });
    a.currentTime = at * a.effect.getTiming().duration;
    if (CALM.matches) a.pause();
    a.finished.catch(() => {}).then(() => i.remove());
  }
  // traffic keeps left here: from this side of the road, the far lane runs to the right and the near lane to the left
  const far = (at) => {
      const k = pick(here().road);
      pass(k, LIFE[k] * 0.92, true, 0.935, W / 15, at);
    },
    close = (at) => {
      const k = pick(here().road);
      pass(k, LIFE[k] * 1.06, false, 0.99, W / 12, at);
    };
  const stroll = (at) => {
    const names = Object.keys(WALKERS).filter((k) => k === "pigeon" || window.LIFE_RATIO[k]),
      k = Math.random() < 0.2 ? "pigeon" : pick(names);
    pass(
      k,
      WALKERS[k],
      Math.random() < 0.5,
      0.862 + Math.random() * 0.012,
      W / (k === "dog" ? 34 : k === "cow" ? 95 : k === "pigeon" ? 80 : 55 + Math.random() * 16),
      at,
    );
  };
  function fill() {
    const l = $(".life", el);
    if (!l || l.children.length || !el.classList.contains("on-street")) return;
    const n = busy();
    [0.12, 0.62].forEach((at) => Math.random() < n + 0.3 && far(at + Math.random() * 0.2));
    [0.3, 0.75].forEach((at) => Math.random() < n + 0.2 && close(at + Math.random() * 0.15));
    for (let i = 0; i < 1 + n * 4; i++) stroll(Math.random() * 0.9);
  }
  function traffic() {
    // each lane waits for the last one to clear
    setTimeout(traffic, 700);
    if (document.hidden || CALM.matches || !el.classList.contains("on-street")) return;
    const n = busy(),
      now = performance.now(),
      all = $$(".mover", el).length;
    if (all > (small() ? 12 : 14)) return;
    if (now > (traffic.a || 0)) {
      far();
      traffic.a = now + (3600 / n) * (0.8 + Math.random());
    }
    if (now > (traffic.b || 0)) {
      close();
      traffic.b = now + (4200 / n) * (0.8 + Math.random());
    }
    if (now > (traffic.c || 0)) {
      stroll();
      traffic.c = now + (6000 / n) * (0.7 + Math.random());
    }
  }
  function sky() {
    // a flock goes over by day, a plane by night
    setTimeout(sky, 16000 + Math.random() * 15000);
    if (document.hidden || CALM.matches) return;
    const f = $(".flock", el),
      y = innerHeight * (0.12 + Math.random() * 0.24),
      right = Math.random() < 0.5;
    if (!f) return;
    f.innerHTML = dark
      ? '<i class="plane"></i>'
      : Array.from(
          { length: (5 + Math.random() * 5) | 0 },
          (_, i) =>
            `<svg viewBox="0 0 24 12" style="left:${(i % 2 ? 1 : -1) * Math.ceil(i / 2) * 22 + Math.random() * 8}px;top:${Math.ceil(i / 2) * 11 + Math.random() * 6}px;--d:${-Math.random()}s"><path d="M1 4q6-4 11 4 5-8 11-4"/></svg>`,
        ).join("");
    f.animate(
      [
        { transform: `translate(${right ? -160 : innerWidth + 160}px, ${y + 40}px)` },
        { transform: `translate(${right ? innerWidth + 160 : -160}px, ${y - 60}px)` },
      ],
      { duration: dark ? 30000 : 17000, easing: "linear", fill: "both" },
    );
  }
  function prowl() {
    // the cat takes the parapet, sits, goes home
    setTimeout(prowl, 26000 + Math.random() * 30000);
    const c = $(".cat", el),
      k = here().cat;
    if (!c || document.hidden || CALM.matches || !window.LIFE_RATIO.cat) return;
    const back = Math.random() < 0.5,
      x = (v) => v * W;
    c.className = "cat out" + (back ? " back" : "");
    c.style.top = k[2] * 100 + "%";
    const a = back ? k[1] : k[0],
      b = back ? k[0] : k[1];
    c.animate(
      [
        { transform: `translateX(${x(a)}px)`, opacity: 0 },
        { opacity: 1, offset: 0.05 },
        { opacity: 1, offset: 0.95 },
        { transform: `translateX(${x(b)}px)`, opacity: 0 },
      ],
      { duration: 15000 },
    )
      .finished.catch(() => {})
      .then(() => (c.className = "cat"));
  }

  function crowd() {
    // everybody out on the street at once
    for (let i = 0; i < 6; i++) stroll(0.1 + Math.random() * 0.8);
    far(0.2 + Math.random() * 0.3);
    close(0.3 + Math.random() * 0.4);
  }
  /* the opening scene moves the view itself: to x, y in `ms` */
  function look(x, y, ms) {
    cam = [x, y];
    el.style.setProperty("--pace", `${ms}ms`);
    el.classList.toggle("pan", ms > 0);
    aim();
  }

  function start() {
    if (el.isConnected) return;
    document.body.prepend(el);
    hour = target();
    build();
    new ResizeObserver(() => {
      if (!raf) raf = requestAnimationFrame(aim);
    }).observe($("#main"));
    addEventListener(
      "scroll",
      () => {
        if (!raf) raf = requestAnimationFrame(aim);
      },
      { passive: true },
    );
    let was = small();
    addEventListener("resize", () => {
      if (small() !== was) {
        was = small();
        build();
        el.dispatchEvent(new Event("flip"));
      } else size();
      paint();
    });
    setInterval(() => mode === "clock" && turn(), 60000);
    traffic();
    setTimeout(sky, 5000);
    setTimeout(prowl, 6000);
  }
  return {
    el,
    start,
    go,
    look,
    crowd,
    aim,
    get id() {
      return id;
    },
    get mode() {
      return mode;
    },
    get dark() {
      return dark;
    },
    get name() {
      return here().name;
    },
    get spots() {
      return here();
    },
    get twilight() {
      return twilight;
    },
    sky(m) {
      mode = m;
      save("sky", m);
      turn();
    },
    move(to) {
      id = to;
      save("city", to);
      build();
      el.dispatchEvent(new Event("flip"));
      turn();
    },
  };
})();

/* the nearest painted city to where someone is from */
const TOWNS = {
  agra: [27.18, 78.01],
  ahmedabad: [23.02, 72.57],
  ajmer: [26.45, 74.64],
  allahabad: [25.44, 81.85],
  amritsar: [31.63, 74.87],
  bengaluru: [12.97, 77.59],
  bangalore: [12.97, 77.59],
  bhopal: [23.26, 77.41],
  bhubaneswar: [20.3, 85.82],
  bikaner: [28.02, 73.31],
  chandigarh: [30.73, 76.78],
  chennai: [13.08, 80.27],
  coimbatore: [11.02, 76.96],
  dehradun: [30.32, 78.03],
  delhi: [28.65, 77.23],
  goa: [15.49, 73.83],
  guwahati: [26.14, 91.74],
  gurgaon: [28.46, 77.03],
  gurugram: [28.46, 77.03],
  gwalior: [26.22, 78.18],
  hubli: [15.36, 75.12],
  hyderabad: [17.39, 78.49],
  indore: [22.72, 75.86],
  jaipur: [26.91, 75.79],
  jabalpur: [23.18, 79.99],
  jamshedpur: [22.8, 86.2],
  jodhpur: [26.24, 73.02],
  kanpur: [26.45, 80.33],
  kochi: [9.93, 76.27],
  kolkata: [22.57, 88.36],
  kota: [25.21, 75.86],
  lucknow: [26.85, 80.95],
  ludhiana: [30.9, 75.86],
  madurai: [9.93, 78.12],
  mangalore: [12.91, 74.86],
  meerut: [28.98, 77.71],
  mumbai: [19.08, 72.88],
  mysuru: [12.3, 76.64],
  mysore: [12.3, 76.64],
  nagpur: [21.15, 79.09],
  nashik: [20, 73.79],
  noida: [28.54, 77.39],
  patna: [25.59, 85.14],
  pondicherry: [11.94, 79.81],
  pune: [18.52, 73.86],
  raipur: [21.25, 81.63],
  rajkot: [22.3, 70.8],
  ranchi: [23.34, 85.31],
  shimla: [31.1, 77.17],
  srinagar: [34.08, 74.8],
  surat: [21.17, 72.83],
  thiruvananthapuram: [8.52, 76.94],
  udaipur: [24.59, 73.71],
  vadodara: [22.31, 73.18],
  varanasi: [25.32, 82.97],
  vijayawada: [16.51, 80.65],
  visakhapatnam: [17.69, 83.22],
};
function nearestCity(town) {
  const t = TOWNS[town.trim().toLowerCase()];
  if (!t) return null;
  const far = (c) => Math.hypot(c.lat - t[0], (c.lon - t[1]) * Math.cos((t[0] * Math.PI) / 180)) * 111;
  return Object.entries(CITIES)
    .filter(([k]) => window.CITY[k])
    .map(([k, c]) => ({ id: k, name: c.name, km: Math.round(far(c)) }))
    .sort((a, b) => a.km - b.km)[0];
}
