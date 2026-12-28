"use strict";
/* The city first, then everything the app shows, then the app. Nothing personal is in the files themselves. */
window.KB = { state: {} };
const CITY_FILES = ["base", "art", "city", "birds", "intro"],
  APP_FILES = ["data", "docs", "pages", "jobs", "people", "person", "applied", "company", "interview", "offers", "week", "changes", "talk", "ask", "browse", "me", "setup", "events"];

function load_(names) {
  const last = names.map((name) => {
    const script = document.createElement("script");
    script.src = `/${name}.js`;
    script.async = false; // in this order
    document.body.append(script);
    return new Promise((loaded, failed) => Object.assign(script, { onload: loaded, onerror: () => failed(new TypeError()) }));
  });
  return Promise.all(last);
}
async function everything() {
  const answer = await fetch("/api/all", { headers: { Accept: "application/json" } });
  if (answer.status === 401) return (location.replace("/in"), new Promise(() => {}));
  const all = await answer.json();
  if (!answer.ok) throw new Error(all.error);
  return all;
}

(async () => {
  try {
    const all = everything();
    all.catch(() => {}); // looked at below
    await load_(CITY_FILES);
    Intro.play();
    const slow = setTimeout(() => (document.querySelector("#main").innerHTML = '<p class="waking card">Waking the pigeons</p>'), 5000);
    window.KB = await all;
    clearTimeout(slow);
    await Intro.done;
    await load_(APP_FILES);
    Intro.end();
  } catch (error) {
    document.body.classList.remove("opening");
    document.querySelector("#opening")?.remove();
    const main = document.querySelector("#main");
    main.innerHTML = `<div class="card waking"><p></p><button class="btn go">Try again</button></div>`;
    main.querySelector("p").textContent = error instanceof TypeError ? "I can't reach home. Are you online?" : error.message;
    main.querySelector("button").onclick = () => location.reload();
  }
})();
