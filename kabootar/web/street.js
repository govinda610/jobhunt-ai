"use strict";
/* Small scenes on the street: one at a time, now and then, each made of painted people that already move the cheap way (the browser
   moves them, no script runs while they walk). None plays in a hidden tab, for people who asked for less movement, or when they want the street quiet (Me). */
const Street = (() => {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  let busy = false,
    H = 0,
    left = 0;
  const box = () => $("#city .street .life");
  /* px: where its middle stands, measured from the left of the window; y: 0 roofs to 1 road, as in the painting */
  function put(kind, h, px, y, back) {
    const el = document.createElement("i"),
      hh = h * H,
      w = hh * LIFE_RATIO[kind];
    el.className = `mover ${LIFE[kind] ? "rolls" : "walks"} ${kind} actor ${back ? "back" : ""}`;
    el.style.cssText = `height:${hh}px;width:${w}px;left:${px - left - w / 2}px;bottom:${(1 - y) * H}px;z-index:${Math.round(y * 1000) + 1}`;
    el.innerHTML = `<b style="background-image:url(/img/life/${kind}.webp)"></b><u></u>`;
    el.w = w;
    box().append(el);
    return el;
  }
  const turnInto = (el, kind) => {
    const w = el.offsetHeight * LIFE_RATIO[kind];
    el.style.left = `${parseFloat(el.style.left) + (el.w - w) / 2}px`;
    el.style.width = `${(el.w = w)}px`;
    el.firstChild.style.backgroundImage = `url(/img/life/${kind}.webp)`;
  };
  const stand = (el, on = true) => el.classList.toggle("still", on);
  const move = (el, from, to, speed, easing = "linear") =>
    el.animate([{ transform: `translateX(${from}px)` }, { transform: `translateX(${to}px)` }], {
      duration: (Math.abs(to - from) / speed) * 1000,
      easing,
      fill: "both",
    });
  function drops(px, y, n, reach, up) {
    for (let i = 0; i < n; i++) {
      const el = document.createElement("i"),
        far = (Math.random() * 2 - 1.25) * reach,
        high = up * (0.35 + Math.random() * 0.75),
        size = 4 + Math.random() * 9;
      el.className = "spatter";
      el.style.cssText = `left:${px - left}px;bottom:${(1 - y) * H}px;width:${size}px;height:${size * 1.3}px`;
      box().append(el);
      const ms = 460 + Math.random() * 380;
      el.animate([{ translate: "0 0" }, { translate: `${far}px 0` }], { duration: ms, easing: "linear", fill: "both" });
      el.animate(
        [
          { transform: "none", easing: "cubic-bezier(0,.6,.4,1)" },
          { transform: `translateY(${-high}px)`, offset: 0.45, easing: "cubic-bezier(.6,0,1,.4)" },
          { transform: "translateY(6px)" },
        ],
        { duration: ms, fill: "both" },
      ).finished.then(
        () => el.remove(),
        () => {},
      );
    }
  }
  const puddle = (px, y, w) => {
    const el = document.createElement("i");
    el.className = "puddle";
    el.style.cssText = `left:${px - left - w / 2}px;bottom:${(1 - y) * H - w * 0.07}px;width:${w}px;height:${w * 0.15}px`;
    box().append(el);
    el.animate([{ opacity: 0 }, { opacity: 1 }], 400);
    return el;
  };
  const SCENES = {
    /* a car takes the puddle at speed; so do the man at the kerb and our own bird with his tea */
    async splash(at) {
      const tea = $("#city .street .regular.tea"),
        r = tea?.getBoundingClientRect(),
        own = r && r.left + r.width / 2 > H * 0.125 + 30 && r.right < innerWidth && tea, // on a phone the street drifts, and he may be out of view
        px = own ? r.left + r.width / 2 : at + H * 0.2,
        pool = puddle(px - H * 0.02, 0.93, H * 0.2),
        man = put("office", 0.126, px - H * 0.125, 0.893);
      await move(man, -px - 40, 0, Math.max(H * 0.11, px / 2.6)).finished;
      stand(man);
      await wait(700);
      const car = put("car", LIFE.car * 1.05, 0, 0.95),
        go = move(car, -car.w * 1.5, innerWidth + car.w * 2, H * 0.95),
        meets = ((px + car.w * 1.35) / (innerWidth + car.w * 3.5)) * go.effect.getTiming().duration;
      go.finished.then(
        () => car.remove(),
        () => {},
      );
      while (go.currentTime < meets) await new Promise(requestAnimationFrame);
      drops(px - H * 0.02, 0.925, SMALL() ? 34 : 54, H * 0.17, H * 0.21);
      pool.animate([{ transform: "none" }, { transform: "scale(.7, .5)", offset: 0.3 }, { transform: "none" }], 900);
      await wait(230);
      turnInto(man, "soaked");
      const wet = own && put("wetchai", own.offsetHeight / H, px, City.spots.street[1][1] + 0.002);
      if (wet) (stand(wet), (own.style.visibility = "hidden"));
      for (const el of [man, wet].filter(Boolean))
        el.animate(
          [
            { transform: "none" },
            { transform: "translateX(-5px) rotate(-3deg)" },
            { transform: "translateX(3px) rotate(2deg)" },
            { transform: "none" },
          ],
          300,
        );
      for (let i = 0; i < 5; i++) (await wait(560), drops(wet && i % 2 ? px : px - H * 0.125, i % 2 ? 0.862 : 0.872, 3, 14, 4));
      if (wet) {
        const shake = wet.firstChild.animate(
          [0, -8, 8, -8, 8, -5, 5, 0].map((d) => ({ transform: `rotate(${d}deg)` })),
          640,
        ); // shakes itself dry
        drops(px, 0.8, 22, H * 0.12, H * 0.07);
        await shake.finished;
        own.style.visibility = "";
        wet.remove();
      }
      stand(man, false);
      man.classList.add("back");
      await move(man, 0, -px - 60, H * 0.09).finished;
      await wait(1500);
      await pool.animate([{ opacity: 1 }, { opacity: 0 }], 500).finished;
    },
    /* somebody trusts somebody with their car */
    async keys(at) {
      const wide = LIFE.hatch * 1.04 * LIFE_RATIO.parked * H,
        park = Math.max(at * 0.6, wide / 2 + 10),
        here = park + wide / 2 + H * 0.045,
        there = here + H * 0.125,
        car = put("parked", LIFE.hatch * 1.04, park, 0.915),
        owner = put("keys", 0.126, here, 0.9),
        boy = put("valet", 0.122, there, 0.9, true);
      stand(owner);
      const comes = move(boy, innerWidth - there + 60, 0, Math.max(H * 0.2, (innerWidth - there) / 5));
      await move(car, -park - wide, 0, H * 0.4, "cubic-bezier(.2,.6,.3,1)").finished;
      stand(car);
      await comes.finished;
      stand(boy);
      await wait(400);
      turnInto(owner, "waves");
      const key = document.createElement("i");
      key.className = "keyring";
      key.style.cssText = `left:${here + H * 0.035 - left}px;bottom:${0.185 * H}px`;
      box().append(key);
      await key.animate(
        [
          { transform: "none" },
          { transform: `translate(${H * 0.03}px, ${-H * 0.055}px) rotate(200deg)`, offset: 0.5 },
          { transform: `translate(${H * 0.055}px, 0) rotate(380deg)` },
        ],
        { duration: 640, easing: "ease-in-out" },
      ).finished;
      key.remove();
      boy.animate([{ translate: "0 0" }, { translate: "0 -9px" }, { translate: "0 0" }], 260);
      await wait(700);
      stand(boy, false);
      boy.style.zIndex = 890;
      await move(boy, 0, park - there, H * 0.2).finished;
      await boy.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, fill: "both" }).finished;
      await wait(400);
      stand(car, false);
      await move(car, 0, innerWidth - park + wide, H * 0.7, "cubic-bezier(.6,0,.8,.7)").finished;
      stand(owner, false);
      await move(owner, 0, innerWidth - here + 100, H * 0.14).finished; // goes after it, a little worried
    },
    /* late again, toast in his mouth, and a dog that likes toast */
    async late() {
      const man = put("late", 0.125, 0, 0.892),
        dog = put("dog", 0.062, 0, 0.897),
        run = (el, gap) => move(el, -el.w - gap, innerWidth + el.w * 2 + 200 - gap, H * 0.42).finished;
      await Promise.all([run(man, 40), run(dog, 40 + H * 0.14)]);
      man.remove();
      dog.remove();
    },
  };
  async function play(name) {
    if (busy || CALM.matches || KB.state.still || !$("#city").classList.contains("on-street")) return;
    busy = true;
    const street = $("#city .street");
    H = street.offsetHeight;
    left = street.getBoundingClientRect().left;
    try {
      await SCENES[name](SMALL() ? innerWidth * 0.32 : Math.max(120, (innerWidth - 780) * 0.2));
    } finally {
      $$(".actor, .puddle, .spatter, .keyring").forEach((el) => el.remove());
      $$(".regular").forEach((el) => (el.style.visibility = ""));
      busy = false;
    }
  }
  const order = ["splash", "late", "keys"];
  let i = 0;
  (function next(first) {
    setTimeout(() => (document.hidden || play(order[i++ % order.length]), next()), first ? 9000 : 32000 + Math.random() * 20000);
  })(true);
  return { play };
})();
