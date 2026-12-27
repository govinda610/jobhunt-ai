"use strict";
/* The person's own browser on the server, live: a picture of its tab, and their clicks and typing sent to it. The bot may fill
   in a form there; the last Submit is always the person's: their yes (Approve and apply), or their own click.
   One row on top, the picture takes the rest. On a laptop you click in the picture and type, as in any browser; on a phone a
   box under the picture brings up the keyboard. */
const Browse = { url: "" };
const bareUrl = (url) => url.replace(/^https:\/\//, ""); // the row is short
function browserPane(form, ask) {
  Site.big = SMALL() ? 1 : 0; // on a phone the page is shown large, and scrolls
  const key = (k, name) => `<button type="button" class="btn" data-key="${k}">${name}</button>`;
  return `<div class="browser"><div class="bbar"><button class="btn bare" data-site="back" aria-label="Back" title="Back">${icon("back")}</button>
      <form id="goto"><input type="text" id="where" inputmode="url" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="Type a web address" aria-label="Web address" value="${esc(bareUrl(Browse.url))}"></form>
      <span id="btabs"></span>${form ? `<button class="btn" data-do="openform" data-url="${esc(form)}" ${form === Browse.url ? "hidden" : ""}>Open the form</button>` : ""}${form && ask ? `<button class="btn go" data-say="${esc(ask)}">Fill it in for me</button>` : ""}
      <button class="btn bare" data-site="big">${BIGGER[Site.big]}</button></div>
    <p class="small warn" id="otherpage" role="status" hidden>This page isn't the form of this application.</p>
    <div class="screen ${Site.big ? "big" : ""}" style="--zoom: ${ZOOM[Site.big]}" tabindex="0" role="application" aria-label="Your browser. Click in the picture, then type."><p class="empty">Looking at your browser</p></div>
    <form id="typing" class="only-touch"><input type="text" id="keys" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="Tap a box, type here" aria-label="Text to type"><button class="btn">Type</button>${key("Tab", "Next")}${key("Enter", "Enter")}${key("Backspace", "Delete")}<button type="button" class="btn" data-site="scroll">Down</button></form>
    <p class="small" id="driver">${driver()}</p><p class="small warn" id="sitesay" role="status"></p></div>`;
}
/* who is moving the mouse: the bot while it says it is using the browser, else the person */
function driver() {
  return Talk.working.length && /browser/i.test(Talk.doing)
    ? `<i class="dot"></i><b>Kabootar is driving.</b> Watch, or click in the picture to take over.`
    : `<b>You're driving.</b> Click in the picture and type. The last Submit is yours.`;
}
function browserPage() {
  Object.assign(Site, { info: null, name: "" });
  $("#main").innerHTML = `<div class="wrap browse"><section class="card live"><h1 class="sr">Your browser</h1>${browserPane()}</section></div>`;
  watchSite();
}
/* each new picture: who drives, the tabs, the address */
function paintBrowser(shot) {
  if (!$("#driver")) return;
  Browse.url = shot.url || Browse.url;
  $("#driver").innerHTML = driver();
  const tabs = shot.tabs || [],
    html =
      tabs.length > 1
        ? `<select id="btab" aria-label="Tab">${tabs.map((tab) => `<option value="${esc(tab.id)}" ${tab.id === shot.tab ? "selected" : ""}>${esc(cut(tab.title || "Tab", 40))}</option>`).join("")}</select>`
        : "";
  if ($("#btabs")._html !== html && document.activeElement?.id !== "btab") $("#btabs").innerHTML = $("#btabs")._html = html;
  const form = $(".bbar [data-do=openform]");
  if (form) {
    const there = (shot.url || "").startsWith(form.dataset.url);
    form.hidden = there; // it is open already
    $("#otherpage").hidden = there || /^about:/.test(shot.url || "about:");
  }
  if (document.activeElement !== $("#where")) $("#where").value = bareUrl(shot.url || "");
}
function openAddress(text) {
  const url = text.trim();
  if (!url) return;
  siteAct({ act: "open", url: /^https?:\/\//.test(url) ? url : `https://${url}` });
}

/* ---------- typing and scrolling straight into the picture ---------- */
/* letters go a few at a time, in order; a key like Enter waits for the letters before it */
let going = Promise.resolve();
const inOrder = (act) => (going = going.then(act, act));
function sendTyped() {
  clearTimeout(sendTyped.soon);
  const text = Site.text;
  Site.text = "";
  if (text) inOrder(() => siteAct({ act: "text", text }));
}
const KEYS_SENT = ["Enter", "Tab", "Backspace", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Delete", "Home", "End"];
document.addEventListener("keydown", (e) => {
  if (!e.target.classList?.contains("screen") || !$("#driver") || e.metaKey || e.ctrlKey) return;
  if (e.key === "Tab" && e.shiftKey) return; // the way out for somebody who uses only keys
  if (e.key.length === 1) {
    Site.text += e.key;
    clearTimeout(sendTyped.soon);
    sendTyped.soon = setTimeout(sendTyped, 220);
  } else if (KEYS_SENT.includes(e.key)) {
    sendTyped();
    inOrder(() => siteAct({ act: "key", key: e.key }));
  } else return;
  e.preventDefault();
  e.stopImmediatePropagation();
});
document.addEventListener("paste", (e) => {
  if (!e.target.classList?.contains("screen")) return;
  e.preventDefault();
  Site.text += e.clipboardData.getData("text/plain");
  sendTyped();
});
document.addEventListener(
  "wheel",
  (e) => {
    const picture = e.target.closest?.(".browser .screen img");
    if (!picture || !Site.info || Site.big) return;
    e.preventDefault();
    const box = picture.getBoundingClientRect(),
      x = ((e.clientX - box.left) / box.width) * Site.info.width,
      y = ((e.clientY - box.top) / box.height) * Site.info.height;
    Site.wheel += e.deltaY;
    clearTimeout(sendTyped.wheel);
    sendTyped.wheel = setTimeout(() => {
      const dy = Math.round(Site.wheel);
      Site.wheel = 0;
      if (dy) siteAct({ act: "scroll", x, y, dy });
    }, 120);
  },
  { passive: false },
);
