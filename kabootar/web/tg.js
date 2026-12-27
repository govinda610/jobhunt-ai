"use strict";
/* Opened from a button in Telegram. Telegram signs who opened it; the server checks that and lets them in. */
(async () => {
  const data = new URLSearchParams(location.hash.slice(1)).get("tgWebAppData"),
    page = location.pathname.replace(/^\/tg\//, "");
  try {
    const answer = await fetch("/api/telegram/app", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data }) }),
      result = await answer.json();
    if (!answer.ok) throw new Error(result.error);
    location.replace(`/#/${page}`);
  } catch (error) {
    document.querySelector("#say").textContent = error.message;
  }
})();
