"use strict";
/* The person's own browser on the server, live: a picture of its tab, and their clicks and typing sent to it. The bot may fill
   in a form there; the last Submit is always the person's: their yes (Approve and apply), or their own click.
   One row on top, the picture takes the rest. On a laptop you click in the picture and type, as in any browser; on a phone a
   box under the picture brings up the keyboard. */
const Browse = { url: "", bot: "", follow: true, mine: false, went: "", offered: false, opened: new Set(), thanked: new Set(), filling: "" }; // bot: the tab it works in; mine: the person took over; filling: the application I was asked to fill in
const LOOKS_SENT =
  /thank[- _]?you|application[- _](?:received|submitted|sent|complete)|successfully[- _](?:applied|submitted)|\/(?:confirmation|success|submitted)\b/i;
const bareUrl = (url) => url.replace(/^https:\/\//, ""); // the row is short
function browserPane(form) {
  Site.big = SMALL() ? 1 : 0; // on a phone the page is shown large, and scrolls
  const key = (k, name) => `<button type="button" class="btn" data-key="${k}">${name}</button>`;
  return `<div class="browser"><div class="bbar"><button class="btn bare" data-site="back" aria-label="Back" title="Back">${icon("back")}</button>
      <form id="goto"><input type="text" id="where" inputmode="url" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="Type a web address" aria-label="Web address" value="${esc(bareUrl(Browse.url))}"></form>
      <span id="btabs"></span>${form ? `<button class="btn" data-do="openform" data-url="${esc(form)}" ${form === Browse.url ? "hidden" : ""}>Open the form</button>` : ""}${form ? `<button class="btn go" data-do="fill">Fill it in for me</button>` : ""}
      <button class="btn bare" data-site="big">${BIGGER[Site.big]}</button></div>
    <p class="small warn" id="otherpage" role="status" hidden>This page isn't the form of this application.</p>
    <div class="screen ${Site.big ? "big" : ""}" style="--zoom: ${ZOOM[Site.big]}" tabindex="0" role="application" aria-label="Your browser. Click in the picture, then type."><p class="empty">Looking at your browser</p></div>
    <form id="typing" class="only-touch"><input type="text" id="keys" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="Tap a box, type here" aria-label="Text to type"><button class="btn">Type</button>${key("Tab", "Next")}${key("Enter", "Enter")}${key("Backspace", "Delete")}<button type="button" class="btn" data-site="scrollup">Up</button><button type="button" class="btn" data-site="scroll">Down</button></form>
    <p class="small" id="driver">${driver()}</p><p class="small warn" id="sitesay" role="status"></p></div>`;
}
/* who is moving the mouse: the bot while it says it is using the browser, else the person */
const botBrowses = () => !!Talk.working.length && (!!Browse.bot || /browser/i.test(Talk.doing));
function driver() {
  if (Browse.mine) return `<b>You have control.</b> I wait until you give it back. <button class="btn" data-drive="back">Give it back</button>`;
  if (!botBrowses()) return `<b>You're driving.</b> Click in the picture and type. The last Submit is yours.`;
  const away = Browse.bot && Browse.bot !== Site.info?.tab ? ` <button class="btn" data-drive="there">Show me where</button>` : "";
  return `<i class="dot"></i><b>Kabootar has control.</b> ${esc(Talk.doing || "Working in this browser")} <button class="btn" data-drive="take">Take over</button>${away}`;
}
/* the bot has no brake: taking over asks it, in the chat it is working in, to stop at its next step */
const DRIVE = {
  take() {
    Browse.mine = true;
    send(
      Talk.working[0] || Talk.at,
      "I'm taking over the browser. Stop at your next step and leave the page as it is. I'll tell you when it's yours again.",
    );
  },
  back() {
    Object.assign(Browse, { mine: false, follow: true, went: "" });
    send(Talk.used?.chat || Talk.at, "The browser is yours again. Look at the page as it is now, then go on.");
  },
  there: () => Object.assign(Browse, { follow: true, went: "" }),
};
document.addEventListener("click", (e) => {
  const button = e.target.closest("[data-drive]");
  if (!button) return;
  DRIVE[button.dataset.drive]();
  $("#driver").innerHTML = driver();
});
/* the picture goes to the tab the bot works in, until the person picks another tab themselves */
function followBot() {
  if (!Browse.bot || !Browse.follow || Browse.mine || Browse.bot === Site.info.tab || Browse.went === Browse.bot) return;
  Browse.went = Browse.bot;
  siteAct({ act: "tab", id: Browse.bot });
}
/* the bot started to use the browser in the chat on screen: it opens beside the chat, once each time it works */
function offerBrowser() {
  const using = Talk.working.includes(Talk.at) && /browser/i.test(Talk.doing);
  if (!Talk.working.includes(Talk.at)) Browse.offered = false;
  if (!using || Browse.offered || !WIDE() || !chatting() || Talk.drafts[Talk.at]) return;
  Browse.offered = true;
  if (onChatPage()) openCanvas("#/browser");
  else if (inCanvas() && !Ask.tabs.includes("#/browser")) {
    Ask.tabs.push("#/browser");
    paintCanvas();
  }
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
  Browse.bot = shot.bot || "";
  followBot();
  const words = driver();
  if ($("#driver")._html !== words) $("#driver").innerHTML = $("#driver")._html = words;
  const tabs = shot.tabs || [],
    html =
      tabs.length > 1
        ? `<select id="btab" aria-label="Tab">${tabs.map((tab) => `<option value="${esc(tab.id)}" ${tab.id === shot.tab ? "selected" : ""}>${esc(cut(tab.title || "Tab", 40))}</option>`).join("")}</select>`
        : "";
  if ($("#btabs")._html !== html && document.activeElement?.id !== "btab") $("#btabs").innerHTML = $("#btabs")._html = html;
  const app = location.hash.startsWith("#/approve/") && itemById(location.hash.split("/")[2]);
  if (app && isApp(app) && app.state === "proposed" && !Browse.thanked.has(app.id) && LOOKS_SENT.test(`${shot.title} ${shot.url}`)) {
    Browse.thanked.add(app.id);
    toast("That page says it was received. Did you send it?", () => byHand(app.id), "Yes, I sent it", true, 60000);
  }
  const form = $(".bbar [data-do=openform]");
  if (form) {
    const there = (shot.url || "").startsWith(form.dataset.url);
    form.hidden = there; // it is open already
    if (!there && !botBrowses() && !Browse.opened.has(form.dataset.url)) {
      Browse.opened.add(form.dataset.url); // once: after that the person may go where they like
      siteAct({ act: "open", url: form.dataset.url });
    }
    $("#otherpage").hidden = there || /^about:/.test(shot.url || "about:");
  }
  if (document.activeElement !== $("#where")) $("#where").value = bareUrl(shot.url || "");
}
function openAddress(text) {
  const url = text.trim();
  if (!url) return;
  Browse.follow = false;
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
