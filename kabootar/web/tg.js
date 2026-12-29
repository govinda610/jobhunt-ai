"use strict";
/* Opened from Telegram. From a button, Telegram signs who opened it, and the server lets them in. From a link in a message, or a window
   Telegram kept for hours, there is no fresh word from it: then the app opens as it is on this device, or asks them to sign in first. */
(async () => {
  const data = new URLSearchParams(location.hash.slice(1)).get("tgWebAppData"),
    page = location.pathname.replace(/^\/tg\//, "");
  try {
    if (data) await fetch("/api/telegram/app", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data }) });
    location.replace(`/#/${page}`);
  } catch {
    const say = document.querySelector("#say");
    say.innerHTML = 'I can\'t reach home. Are you online? <button class="btn go">Try again</button>';
    say.querySelector("button").onclick = () => location.reload();
  }
})();
