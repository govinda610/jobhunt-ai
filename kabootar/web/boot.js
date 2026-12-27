"use strict";
/* Fetch everything the app shows, then load the app. Nothing personal is in the files themselves. */
const FILES = ["base", "art", "data", "city", "birds", "docs", "pages", "talk", "me", "setup", "events"];

(async () => {
  try {
    const answer = await fetch("/api/all", { headers: { Accept: "application/json" } });
    if (answer.status === 401) return location.replace("/in");
    window.KB = await answer.json();
    if (!answer.ok) throw new Error(window.KB.error);
  } catch (error) {
    const main = document.querySelector("#main");
    main.innerHTML = `<div class="card waking"><p></p><button class="btn go">Try again</button></div>`;
    main.querySelector("p").textContent =
      error.message === "Failed to fetch" || error instanceof TypeError ? "I can't reach home. Are you online?" : error.message;
    main.querySelector("button").onclick = () => location.reload();
    return;
  }
  for (const name of FILES) {
    const script = document.createElement("script");
    script.src = `/${name}.js`;
    script.async = false; // in this order
    document.body.append(script);
  }
})();
