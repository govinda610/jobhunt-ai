"use strict";
/* The person's own browser on the server, live: a picture of its tab, and their clicks and typing sent to it. The bot may fill
   in a form there; the last Submit is always the person's: their yes (Approve and apply), or their own click. */
const Browse = { url: "" };
function browserPane(form, ask) {
  Site.big ||= SMALL(); // on a phone the page is shown large, and scrolls
  return `<div class="browser"><div class="bbar"><p class="driver small" id="driver">${driver()}</p><div class="chips" id="btabs"></div></div>
    <form id="goto" class="row tight"><input type="text" id="where" inputmode="url" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="A web address to open" aria-label="Web address" value="${esc(Browse.url)}"><button class="btn">Open</button></form>
    ${form ? `<div class="row"><button class="btn" data-do="openform" data-url="${esc(form)}">Open the form</button>${ask ? `<button class="btn" data-say="${esc(ask)}">Ask me to fill it in</button>` : ""}</div>` : ""}
    <form id="typing" class="row tight"><input type="text" id="keys" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="Tap a box in the picture, then type here" aria-label="Text to type"><button class="btn">Type</button></form>
    <div class="row small keys"><button class="btn" data-key="Tab">Next box</button><button class="btn" data-key="Enter">Enter</button><button class="btn" data-key="Backspace">Delete</button><button class="btn" data-site="scroll">Scroll</button><button class="btn" data-site="back">Back</button><button class="btn" data-site="big" aria-pressed="${Site.big}">Bigger</button></div>
    <p class="small soft" id="sitesay" role="status">Filling in is fine. The last Submit is yours: your yes, or your own click.</p>
    <div class="screen ${Site.big ? "big" : ""}"><p class="empty">Looking at your browser</p></div></div>`;
}
/* who is moving the mouse: the bot while it says it is using the browser, else the person */
function driver() {
  return Talk.working.length && /browser/i.test(Talk.doing)
    ? `<b>Kabootar is driving.</b> Watch, or click in the picture to take over.`
    : `<b>You're driving.</b> Kabootar isn't using it right now.`;
}
function browserPage() {
  Object.assign(Site, { info: null, big: SMALL(), name: "" });
  $("#main").innerHTML = `<div class="wrap browse"><section class="card"><h1>Your browser</h1>${browserPane()}</section></div>`;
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
        ? tabs
            .map(
              (tab) =>
                `<button class="chip" data-btab="${esc(tab.id)}" aria-pressed="${tab.id === shot.tab}">${esc(cut(tab.title || "Tab", 30))}</button>`,
            )
            .join("")
        : "";
  if ($("#btabs")._html !== html) $("#btabs").innerHTML = $("#btabs")._html = html;
  if (document.activeElement !== $("#where")) $("#where").value = shot.url || "";
}
function openAddress(text) {
  const url = text.trim();
  if (!url) return;
  siteAct({ act: "open", url: /^https?:\/\//.test(url) ? url : `https://${url}` });
}
