"use strict";
/* The opening scene: only the city and everyone in it, pigeons leaving the street, the view following them. It plays while the
   day's letters are being fetched, once per visit; a tap skips it. */
const Intro = (() => {
  const SEEN = "kb.opened",
    LONG = 2300;
  let over,
    done = new Promise((resolve) => (over = resolve));

  const small = () => innerWidth <= 720;
  function pigeon(i) {
    // one bird from the pavement up and out of the picture
    const el = document.createElement("div"),
      size = (small() ? 46 : 74) * (0.7 + Math.random() * 0.9),
      from = innerWidth * (0.05 + Math.random() * 0.9),
      ground = innerHeight * (small() ? 0.84 : 0.9),
      right = Math.random() < 0.5 ? 1 : -1,
      to = from + right * innerWidth * (0.25 + Math.random() * 0.5);
    el.className = "flyer";
    el.style.cssText = `width:${size}px;height:${size}px`;
    el.innerHTML = pg("fly");
    $("#air").append(el);
    const at = (x, y, grow, turn) => ({ transform: `translate(${x}px, ${y}px) rotate(${turn * right}deg) scale(${grow * right}, ${grow})` });
    el.animate([at(from, ground, 0.7, -4), { ...at((from + to) / 2, ground * 0.55, 1.05, -14), offset: 0.5 }, at(to, -size * 1.4, 1.35, -8)], {
      duration: 1250 + Math.random() * 700,
      delay: 180 + i * 95,
      easing: "cubic-bezier(.35,.05,.6,.95)",
      fill: "both",
    })
      .finished.catch(() => {})
      .then(() => el.remove());
  }

  function play() {
    City.start();
    const again = sessionStorage.getItem(SEEN);
    try {
      sessionStorage.setItem(SEEN, "1");
    } catch {
      /* private mode */
    }
    if (again || CALM.matches) return over();
    document.body.classList.add("opening");
    const name = document.createElement("p");
    name.id = "opening";
    name.textContent = "Kabootar";
    document.body.append(name);
    City.look(small() ? 0.02 : 0.3, 1, 0);
    City.crowd();
    requestAnimationFrame(() => requestAnimationFrame(() => City.look(small() ? 0.62 : 0.36, small() ? 1 : 0.55, LONG)));
    for (let i = 0; i < (small() ? 11 : 14); i++) pigeon(i);
    setTimeout(over, LONG);
    addEventListener("pointerdown", over, { once: true });
    addEventListener("keydown", over, { once: true });
  }
  /* the page is ready to be shown: the name leaves, the rest comes in */
  function end() {
    if (document.body.classList.contains("opening")) {
      document.body.classList.add("arriving");
      setTimeout(() => document.body.classList.remove("arriving"), 700);
    }
    document.body.classList.remove("opening");
    $("#opening")?.remove();
    City.el.style.removeProperty("--pace");
  }
  return { play, end, done, skip: () => over() };
})();
