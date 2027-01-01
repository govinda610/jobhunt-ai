"use strict";
/* The person's own browser on the server, live: a picture of its tab, and their clicks and typing sent to it. The bot may fill
   in a form there; the last Submit is always the person's: their yes (Approve and apply), or their own click.
   One row on top, the picture takes the rest. On a laptop you click in the picture and type, as in any browser; on a phone a
   box under the picture brings up the keyboard. */
const Browse = {
  url: "",
  bot: "",
  follow: true,
  mine: false,
  went: "",
  offered: false,
  opened: new Set(),
  thanked: new Set(),
  filling: "",
  attached: {}, // application -> the version of its resume that is on the page
  ran: new Set(),
  typed: {},
  chat: "",
  changed: null,
}; // bot: the tab it works in; mine: the person took over; filling: the application I was asked to fill in
const LOOKS_SENT =
  /thank[- _]?you|application[- _](?:received|submitted|sent|complete)|successfully[- _](?:applied|submitted)|\/(?:confirmation|success|submitted)\b/i;
const bareUrl = (url) => url.replace(/^https?:\/\//, ""); // the row is short
function browserPane(form) {
  Object.assign(Site, { big: SMALL() ? 1 : 0, centred: false }); // on a phone the page is shown large, and scrolls
  const key = (k, name) => `<button type="button" class="btn" data-key="${k}">${name}</button>`;
  return `<div class="browser"><div class="bbar"><button class="btn bare" data-site="back" aria-label="Back" title="Back">${icon("back")}</button>
      <form id="goto"><input type="text" id="where" inputmode="url" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="Type a web address" aria-label="Web address" value="${esc(bareUrl(Browse.url))}"></form>
      <span id="btabs"></span>${form ? `<button class="btn" data-do="openform" data-url="${esc(form)}" ${form === Browse.url ? "hidden" : ""}>Open the form</button>` : ""}${form ? `<button class="btn go" data-do="fill">Fill it in for me</button>` : ""}
      <button class="btn bare" data-site="big">${BIGGER[Site.big]}</button></div>
    <div id="driver">${driver()}</div>
    <p class="small warn" id="otherpage" role="status" hidden>This page isn't the form of this application.</p>
    <div class="screen ${Site.big ? "big" : ""}" style="--zoom: ${ZOOM[Site.big]}" tabindex="0" role="application" aria-label="Your browser. Click in the picture, then type."><p class="empty">Looking at your browser</p></div>
    <form id="typing" class="only-touch"><input type="text" id="keys" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="Tap a box, type here" aria-label="Text to type"><button class="btn">Type</button>${key("Tab", "Next")}${key("Enter", "Enter")}${key("Backspace", "Delete")}<button type="button" class="btn" data-site="scrollup">Up</button><button type="button" class="btn" data-site="scroll">Down</button></form>
    <p class="small warn" id="sitesay" role="status"></p></div>`;
}
/* who is moving the mouse: the bot while it says it is using the browser, else the person */
const STILL_AT_IT = 45; // seconds since its last step that still count as working in the browser
const botBrowses = () => !!Talk.browser?.bot && !Talk.browser.held && Talk.browser.ago < STILL_AT_IT;
const whereBot = () => {
  try {
    return new URL(Talk.browser.url).hostname.replace(/^www\./, "");
  } catch {
    return "a page";
  }
};
const doingThere = () => esc(Talk.browser?.doing || `Working on ${whereBot()}`);
/* a step nobody here can read was held at the door (kabootar/door.py): they say whether it may leave */
function doorCard() {
  const held = Talk.door?.[0];
  if (!held) return "";
  const rows = [["On", held.site], ["I did", held.did], ["It goes to", held.where], ...held.carries].filter(([, value]) => value);
  return `<div class="held" role="alertdialog" aria-label="May this leave your browser?"><b>May I send this to ${esc(held.site)}?</b>
    <p>I can't tell what this step does, so I held it back. Nothing has left.</p>
    <details><summary>What it carries</summary><dl>${rows.map(([name, value]) => `<dt>${esc(name)}</dt><dd>${esc(value)}</dd>`).join("")}</dl></details>
    <div class="row"><button class="btn go" data-drive="letout" data-id="${held.id}">Let it through</button><button class="btn" data-drive="keepin" data-id="${held.id}">No</button>${held.always ? `<button class="btn bare" data-drive="letalways" data-id="${held.id}">It's harmless, always let it</button>` : ""}</div></div>`;
}
const answerDoor = async (id, allow, always) => {
  await api("door", { id: +id, allow, always });
  Talk.door = Talk.door.filter((one) => one.id !== +id);
  (paintDriver(), paintLive());
  toast(allow ? "I'll do that step again." : "Held back.");
};
function driver() {
  return doorCard() || whoDrives();
}
function whoDrives() {
  const strip = runStrip();
  if (strip) return strip;
  if (Talk.browser?.held)
    return `<b>You have control.</b> I can't touch the browser until you hand it back. <button class="btn go" data-drive="back">Hand it back</button>`;
  if (!botBrowses()) return `<b>You're driving.</b> Click in the picture and type. The last Submit is yours.`;
  const away = Browse.bot && Browse.bot !== (Watch.page || Site.info)?.tab ? ` <button class="btn" data-drive="there">Show me where</button>` : "";
  return `<i class="dot"></i><b>${doingThere()}.</b> <button class="btn" data-drive="take">Take control</button>${away}`;
}
function paintDriver() {
  const el = $("#driver"),
    words = el && driver();
  if (el && el._html !== words) el.innerHTML = el._html = words;
}
/* the brake is in the browser itself: from that moment every step of the bot is refused, whatever it had in mind */
async function holdBrowser(on) {
  const busy = atWork(),
    { changed } = await api("site", { act: "hold", on });
  Talk.browser = { ...Talk.browser, held: on };
  if (Watch.page) Watch.page = { ...Watch.page, held: on };
  Object.assign(
    Browse,
    on ? { mine: true, stopped: busy || Browse.stopped, changed: null } : { mine: false, follow: true, went: "", changed: changed || [] },
  );
  paintRun();
  paintLive();
  paintDriver();
}
const DRIVE = {
  letout: ({ id }) => answerDoor(id, true),
  letalways: ({ id }) => answerDoor(id, true, true),
  keepin: ({ id }) => answerDoor(id, false),
  async take() {
    await holdBrowser(true);
    if (!location.hash.startsWith("#/browser") && !$(".screen")) go("#/browser");
    toast("Stopped. The browser is yours.");
  },
  async back() {
    const { stopped } = Browse,
      app = openForm()?.app;
    await holdBrowser(false);
    if (app) Browse.changed.forEach(({ q, v }) => v && keepAnswer(app, q, v));
    const mine = Browse.changed.length
      ? ` I changed ${Browse.changed.map(({ q, v }) => `${q}: ${v ? cut(v, 200) : "(empty)"}`).join("; ")}. Keep that.`
      : "";
    if (stopped) tellBot(`The browser is yours again.${mine} Look at the page as it is now, then go on. Don't submit.`);
    Browse.stopped = false;
  },
  there: () => (Object.assign(Browse, { follow: true, went: "" }), siteAct({ act: "tab", id: Browse.bot })),
};
document.addEventListener("click", (e) => {
  const button = e.target.closest("[data-drive]");
  if (!button) return;
  button.disabled = true;
  Promise.resolve(DRIVE[button.dataset.drive](button.dataset))
    .catch((error) => toast(error.message))
    .finally(() => (button.disabled = false));
});
/* a hand on the page is enough: from that moment it is theirs */
async function handOn() {
  if (!atWork() || Talk.browser?.held) return;
  await holdBrowser(true);
  toast("You touched the page, so I let go.");
}
/* on every page but the browser's own: what I'm doing in their browser, to watch or to stop */
function paintLive() {
  let bar = $("#live");
  if (!bar) document.body.append((bar = Object.assign(document.createElement("div"), { id: "live", role: "status" })));
  const held = Talk.browser?.held,
    asks = !$(".screen") && doorCard(),
    on = !!asks || ((held || botBrowses()) && !$(".screen") && !$(".msg.run")),
    form = on && !held && openForm(),
    words = !on
      ? ""
      : asks ||
        (["asks", "ready", "next"].includes(form?.state)
          ? `<span>${esc(cut(form.app.job?.company || nameOf(form.app), 24))}: ${form.state === "asks" ? `needs ${plural(form.lacks.length, "answer")}` : form.state === "ready" ? "filled in" : "one page is done"}</span><a class="btn go" href="#/chat/${Browse.chat || HOME}">${form.state === "asks" ? "Answer" : "Look"}</a>`
          : held
            ? '<span>You have the browser</span><a class="btn" href="#/browser">Open it</a><button class="btn go" data-drive="back">Hand it back</button>'
            : `<i class="dot"></i><span>${SMALL() && !Talk.browser.doing ? esc(whereBot()) : doingThere()}</span><a class="btn" href="#/browser">Watch</a><button class="btn" data-drive="take">Stop</button>`);
  if (bar._html !== words) bar.innerHTML = bar._html = words;
  document.body.classList.toggle("live", on);
  document.body.style.setProperty("--bar", on ? `${parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--bar")) + 58}px` : "");
}
addEventListener("hashchange", () => setTimeout(paintLive, 50));
/* the picture goes to the tab the bot works in, until the person picks another tab themselves */
function followBot() {
  if (!Browse.bot || !Browse.follow || Talk.browser?.held || Browse.bot === Site.info.tab || Browse.went === Browse.bot) return;
  Browse.went = Browse.bot;
  siteAct({ act: "tab", id: Browse.bot });
}
/* the bot started to use the browser in the chat on screen: it opens beside the chat, once each time it works */
function offerBrowser() {
  const using = Talk.working.includes(Talk.at) && botBrowses();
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
  if (Talk.browser && "held" in shot) Talk.browser.held = shot.held;
  if (Watch.none) followBot();
  paintDriver();
  const tabs = shot.tabs || [],
    html =
      tabs.length > 1
        ? `<select id="btab" aria-label="Tab">${tabs.map((tab) => `<option value="${esc(tab.id)}" ${tab.id === shot.tab ? "selected" : ""}>${esc(cut(tab.title || "Tab", 40))}</option>`).join("")}</select>`
        : "";
  if ($("#btabs")._html !== html && document.activeElement?.id !== "btab") $("#btabs").innerHTML = $("#btabs")._html = html;
  const app = location.hash.startsWith("#/approve/") && itemById(location.hash.split("/")[2]);
  if (Watch.none && app && isApp(app) && app.state === "proposed" && !Browse.thanked.has(app.id) && LOOKS_SENT.test(`${shot.title} ${shot.url}`)) {
    Browse.thanked.add(app.id);
    toast("That page says it was received. Did you send it?", () => byHand(app.id), "Yes, I sent it", true, 60000);
  }
  const form = $(".bbar [data-do=openform]");
  if (form) {
    const there = samePosting(shot.url, form.dataset.url) || (app && openForm()?.app === app);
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
  inOrder(handOn);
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
    const picture = e.target.closest?.(".browser .pic");
    if (!picture || !Watch.size || Site.big) return;
    e.preventDefault();
    const box = picture.getBoundingClientRect(),
      x = ((e.clientX - box.left) / box.width) * Watch.size.width,
      y = ((e.clientY - box.top) / box.height) * Watch.size.height;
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
