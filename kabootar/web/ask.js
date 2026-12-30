"use strict";
/* A conversation beside something else: the canvas (the conversation at the left, and at the right whatever is being worked on, in
   tabs), and the panel that opens at the right of every other page with Ask (cmd/ctrl+J). On a phone the panel is a sheet, and there
   is no canvas: things open as pages. The conversation as a page of its own is Home (home.js). */
const Ask = {
  open: sessionStorage.getItem("kb.ask") === "1",
  canvas: sessionStorage.getItem("kb.canvas") === "1",
  full: false,
  tabs: JSON.parse(sessionStorage.getItem("kb.tabs") || "[]"),
  shut: [],
  q: "",
  found: [],
  unlook: "",
  carry: null,
  fresh: "",
};
const WIDE = () => innerWidth >= 1180;
const onChatPage = () => /^(#\/(today|chat)\b.*)?$/.test(location.hash); // Home, at rest or talking
const talking = () => !!$(".home.talk");

/* ---------- the canvas ---------- */
const inCanvas = () => Ask.canvas && Ask.open && WIDE() && !onChatPage() && KB.me.state === "ready";
function setCanvas(on) {
  Ask.open = on;
  Ask.canvas = on;
  Ask.min = Ask.full = false;
  sessionStorage.setItem("kb.ask", on ? "1" : "0");
  sessionStorage.setItem("kb.canvas", on ? "1" : "0");
}
function openCanvas(hash) {
  if (WIDE()) setCanvas(true);
  go(hash || Ask.tabs.at(-1) || "#/canvas");
}
const closeCanvas = () => (setCanvas(false), go(`#/chat/${!Talk.at || Talk.at === Ask.fresh ? "new" : Talk.at}`));
/* one tab for each application, message and document; the lists and the browser have one each, wherever they stand */
const tabKey = (hash) => (/^#\/(approve|docs)\/./.test(hash) ? hash : hash.split("/")[1]);
function tabName(hash) {
  const [, top, id] = hash.split("/");
  if (top === "approve" && itemById(id)) return `${isApp(itemById(id)) ? "Apply: " : ""}${nameOf(itemById(id))}`;
  if (top === "docs" && D.docs[id]) return D.docs[id].name;
  if (top === "company") return COMPANY.get(id)?.name || "Company";
  return (
    {
      browser: "Browser",
      add: "Add a job",
      jobs: "Jobs",
      people: "People",
      approve: "Approve",
      docs: "Documents",
      sent: "Sent",
      me: "Settings",
      today: "Today",
    }[top] || "Page"
  );
}
function paintCanvas() {
  const bar = $("#cbar"),
    on = inCanvas(),
    here = location.hash;
  document.body.classList.toggle("canvas", on);
  document.body.classList.toggle("full", on && Ask.full);
  bar.hidden = !on;
  if (!on) return;
  if (!here.startsWith("#/canvas")) {
    const at = Ask.tabs.findIndex((tab) => tabKey(tab) === tabKey(here));
    if (at >= 0) Ask.tabs[at] = here;
    else Ask.tabs = [...Ask.tabs, here].slice(-7);
    sessionStorage.setItem("kb.tabs", JSON.stringify(Ask.tabs));
  }
  const tabHtml = (tab) => {
    const now = tabKey(tab) === tabKey(here),
      name = esc(tabName(tab)),
      top = tab.split("/")[1],
      mark = tab === "#/browser" && botBrowses() ? '<i class="dot" aria-label="Kabootar is using it"></i>' : icon(I[top] ? top : "docs");
    return `<span class="ctab ${now ? "on" : ""}" draggable="true" data-tab="${esc(tabKey(tab))}"><a href="${esc(tab)}" draggable="false" ${now ? 'aria-current="page"' : ""} title="${name}">${mark}${esc(cut(tabName(tab), 28))}</a><button data-talk="shut" data-tab="${esc(tabKey(tab))}" aria-label="Close ${name}">${icon("x")}</button></span>`;
  };
  const button = (does, sign, words) => `<button class="cbtn" data-talk="${does}" aria-label="${words}" title="${words}">${icon(sign)}</button>`;
  const html = `${Ask.full ? button("whole", "side", "Show the chat (Ctrl or Cmd + \\)") : ""}<div class="ctabs">${Ask.tabs.map(tabHtml).join("")}</div>
    <a class="cbtn" href="#/canvas" ${here.startsWith("#/canvas") ? 'aria-current="page"' : ""} aria-label="Open something here" title="Open something here">${icon("plus")}</a>
    <span class="end">${Ask.full ? "" : button("whole", "full", "Hide the chat (Ctrl or Cmd + \\)")}${button("uncanvas", "x", "Close the canvas")}</span>`;
  if (bar._html === html) return;
  bar.innerHTML = bar._html = html;
  $(".ctab.on", bar)?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
/* an empty canvas: what can be opened on it */
function canvasPage() {
  const tile = (title, more, rows, empty) =>
      `<section class="tile"><header><h3>${title}</h3>${more}</header>${rows.length ? `<ul>${rows.join("")}</ul>` : `<p class="soft">${empty}</p>`}</section>`,
    line = (to, name, words, end = "") => `<li><a href="${to}"><b>${esc(name)}</b><span class="small soft">${esc(words)}</span></a>${end}</li>`,
    all = (to, words) => `<a class="small" href="${to}">${words}</a>`,
    docs = Object.values(D.docs),
    linkedHere = [...new Set((Talk.lines[Talk.at] || []).toReversed().flatMap((said) => (said.me ? [] : placesIn(said.t))))].filter(
      (hash) => !hash.startsWith("#/chat") && placeOf(hash),
    ),
    places = (list) => list.slice(0, 5).map((hash) => line(hash, placeOf(hash)[1], [placeOf(hash)[0], placeOf(hash)[2]].filter(Boolean).join(", "))),
    shut = Ask.shut.filter(placeOf);
  $("#main").innerHTML =
    `<div class="wrap canvas-home"><section class="card"><h1>What shall we work on?</h1><p class="soft">It opens here, beside our chat. I see what you see, and you can change anything yourself.</p><div class="tiles-4">${linkedHere.length ? tile("From this chat", "", places(linkedHere), "") : ""}${shut.length ? tile("Closed lately", "", places(shut), "") : ""}${tile(
      "Open",
      "",
      [
        line("#/browser", "Your browser", "Watch me fill in a form, or do it yourself"),
        line("#/people", "People", "Who to write to next, and who posted an opening"),
        line("#/sent", "Everything I carried", "What went out, and what came back"),
        line("#/me", "What I go by", "Your preferences and connections"),
      ],
      "",
    )}${tile(
      "Waiting for your yes",
      all("#/approve", "All"),
      forYou()
        .slice(0, 5)
        .map((x) => line(`#/approve/${x.id}`, nameOf(x), kindName(x))),
      "Nothing is waiting.",
    )}${tile(
      "Best jobs",
      all("#/jobs", "All"),
      openJobs()
        .slice(0, 5)
        .map((job) => line(`#/jobs/${job.id}`, job.title, job.company, `<span class="f" aria-label="Fit ${job.fit}">${job.fit}</span>`)),
      "No open jobs yet.",
    )}${tile(
      "Your documents",
      all("#/docs", "All"),
      docs.slice(0, 5).map((doc) => line(`#/docs/${doc.id}`, doc.name, doc.about || "Edit it here")),
      "No documents yet.",
    )}</div></section></div>`;
}

/* ---------- what the person is looking at, which goes with what they write ---------- */
function lookAt() {
  const [, top = "today", id] = location.hash.split("/");
  if (["today", "chat"].includes(top)) return Ask.carry;
  if (top === "jobs" && id) {
    const job = jobById(id);
    if (job) return { name: `${job.title}, ${job.company}`, ref: `job ${job.id}`, hash: `#/jobs/${job.id}` };
  }
  if (top === "approve" && id && id !== "all") {
    const x = itemById(id);
    if (x) return lookAtRequest(x);
  }
  if (top === "people" && id) {
    const p = PERSON.get(id);
    if (p) return { name: p.name, ref: `contact ${p.id}`, hash: `#/people/${p.id}` };
  }
  if (top === "applied" && id) {
    const a = applications().find((x) => String(x.id) === id);
    if (a)
      return {
        name: `Application to ${a.title}${a.company ? `, ${a.company}` : ""}`,
        ref: `application ${a.id}, job ${a.job}`,
        hash: `#/applied/${a.id}`,
      };
  }
  if (top === "round" && D.tracked.some((a) => String(a.id) === id)) {
    const a = D.tracked.find((x) => String(x.id) === id);
    return { name: `Interview, ${a.company || a.title}`, ref: `the interview of application ${a.id}`, hash: `#/round/${a.id}` };
  }
  if (top === "company" && id) {
    const c = COMPANY.get(id);
    if (c) return { name: c.name, ref: `company ${c.id}`, hash: `#/company/${c.id}` };
  }
  if (top === "docs") {
    const doc = D.docs[id] || D.resume;
    if (doc) return { name: doc.name, ref: `document ${doc.id}`, hash: `#/docs/${doc.id}` };
  }
  const page = {
    jobs: "the jobs",
    applied: "my applications",
    offers: "my offers side by side",
    week: "my week in numbers",
    people: "the people I could write to",
    approve: "what waits for my yes",
    sent: "everything you carried",
    me: "my settings",
    browser: "my browser",
  }[top];
  return page ? { name: page, ref: "", hash: location.hash || "#/today" } : null;
}
const lookAtRequest = (x) => ({
  name: isApp(x) ? `Application to ${titleOf(x)}` : `${kindName(x)} to ${nameOf(x)}`,
  ref: isOwn(x) ? "a request I started, not sent to you yet" : `request ${x.id}${x.resume ? `, its resume is ${x.resume}` : ""}`,
  hash: `#/approve/${x.id}`,
  unsaved: unsavedOf(x),
});
/* wording or answers on screen that the bot hasn't got yet */
function unsavedOf(x) {
  if (isApp(x))
    return x.form
      .filter((field) => S.form[`${x.id}:${field.id}`] !== undefined && S.form[`${x.id}:${field.id}`] !== String(field.a ?? ""))
      .map((field) => `${field.q}: ${S.form[`${x.id}:${field.id}`]}`)
      .join(" | ");
  const text = textOf(x),
    subject = subjectOf(x);
  return [text !== (x.text || "") && `the wording "${text}"`, subject !== (x.subject || "") && `the subject "${subject}"`].filter(Boolean).join(", ");
}
const looking = () => {
  const look = lookAt();
  return look && look.hash !== Ask.unlook ? look : null;
};
const lookWords = (look) =>
  look ? [look.name, look.ref, look.hash, look.unsaved && `on my screen, not saved yet: ${cut(look.unsaved, 6000)}`].filter(Boolean).join("; ") : "";

/* a few things worth asking, about what is on screen */
function starters() {
  const [, top, id] = location.hash.split("/"),
    job = top === "jobs" && id && jobById(id),
    x = top === "approve" && id && itemById(id);
  if (Ask.carry) return ["Where were we?", "What's still open from that chat?"];
  if (job) {
    const friend = job.known[0];
    return [
      friend ? `Write to ${firstOf(friend)} for a referral first, then prepare the application` : "Find someone there who could refer me",
      "Is this worth my time?",
      "What would they ask me?",
    ];
  }
  if (x && isApp(x)) return ["Fill in what you can of what's missing", "Open the form in my browser and fill it in. Don't submit."];
  if (x) return ["Make it warmer and shorter", "Is this the right person to ask?"];
  if (top === "docs") return ["What is the weakest line?", "What would a recruiter skip?"];
  if (top === "jobs") return ["Which three jobs first?", "What did you find today?"];
  if (top === "people") return ["Who should I write to first, and why?", "Draft notes for the best three"];
  return ["What are you doing now?", "Which three jobs first?"];
}

/* ---------- one conversation: the lines, what the bot is doing, the box ---------- */
/* an empty one: a few things worth asking */
const hello = () =>
  `<div class="brief">${Ask.carry ? `<h2>Going on from ${esc(Ask.carry.name)}</h2><p>I remember it: it's the same me.</p>` : "<h2>What shall we do?</h2>"}<div class="asks">${starters()
    .slice(0, 3)
    .map((text, i) => `<button class="btn ${i ? "" : "go"}" data-say="${esc(text)}">${esc(text)}</button>`)
    .join("")}</div></div>`;
function lookChip(chat) {
  const look = looking();
  return look
    ? `<span class="chip look" title="${esc(lookWords(look))}">Looking at ${esc(cut(look.name, 46))}<button type="button" data-talk="unlook" aria-label="Don't send what I'm looking at">&times;</button></span>`
    : "";
}
function filesRow(chat) {
  return (Talk.files[chat] || [])
    .map(
      (file, i) =>
        `<span class="chip file">${icon("clip")}${esc(cut(file.name, 30))}${file.loading ? " ..." : `<button type="button" data-talk="unfile" data-n="${i}" aria-label="Remove ${esc(file.name)}">&times;</button>`}</span>`,
    )
    .join("");
}
const convoHtml = (chat) =>
  `<div class="convo" data-chat="${chat}"><div class="thread" tabindex="-1"><div class="lines"></div></div>${underLines(chat)}</div>`;
/* what stands under the lines, wherever the conversation is */
const underLines = (chat) =>
  `<button class="newest" data-talk="newest" hidden aria-label="Go to the newest message">${icon("down")}<span class="num"></span></button><p class="status small" role="status">${status(chat)}</p><div class="boxdock">${composer(chat)}</div>`;

/* ---------- the list of chats ---------- */
const isToday = (at) => new Date(at).toDateString() === new Date().toDateString();
function chatRow(chat) {
  const name = chatName(chat.id, chat),
    late = unread(chat);
  return `<li><a class="crow" href="#/chat/${chat.id}" data-talk="pick" data-chat="${chat.id}" ${chat.id === Talk.at ? 'aria-current="true"' : ""}>
    <b>${late ? '<i class="dot" aria-label="New"></i>' : ""}${esc(name)}</b>
    <span class="small soft">${esc(cut(bare(chat.last), 90))}</span><span class="small soft when">${chat.at ? ago(chat.at) : ""}</span></a>
    ${chat.id === HOME ? "" : `<button class="more" data-talk="menu" data-chat="${chat.id}" aria-label="More for ${esc(name)}">${icon("more")}</button>`}</li>`;
}
function listBody() {
  const words = Ask.q.toLowerCase().split(/\s+/).filter(Boolean),
    hit = (chat) => words.every((w) => `${chatName(chat.id, chat)} ${chat.last} ${chat.first}`.toLowerCase().includes(w)),
    all = shown().filter(hit),
    first = (chat) => chat.id === HOME || Talk.meta[chat.id]?.pin,
    rest = all.filter((chat) => !first(chat)),
    part = (title, list) => (list.length ? `<h2 class="small">${title}</h2><ul class="rows">${list.map(chatRow).join("")}</ul>` : "");
  const found =
    words.length && Ask.found.length
      ? `<h2 class="small">In the messages</h2><ul class="rows">${Ask.found.map((line) => `<li><a class="crow" href="#/chat/${line.c}" data-said="${line.n}" data-talk="pick" data-chat="${line.c}"><b>${esc(chatName(line.c))}</b><span class="small soft">${esc(cut(bare(line.t), 110))}</span><span class="small soft when">${ago(line.at)}</span></a></li>`).join("")}</ul>`
      : "";
  return `${part("Pinned", all.filter(first))}${part(
    "Today",
    rest.filter((chat) => isToday(chat.at)),
  )}${part(
    "Earlier",
    rest.filter((chat) => !isToday(chat.at)),
  )}${found}
    ${all.length || found ? "" : `<p class="empty">No chat has those words.</p>`}`;
}
/* a drawer that is there when asked for */
function chats(on = !$("#chats")) {
  $("#chats")?.remove();
  if (on) {
    const el = Object.assign(document.createElement("aside"), { id: "chats" });
    el.setAttribute("aria-label", "All chats");
    el.innerHTML = `<header><b>All chats</b><button class="btn go" data-talk="new">${icon("plus")}New chat</button><button class="clip" data-talk="list" aria-label="Close">${icon("x")}</button></header>
      <input type="search" id="cq" placeholder="Search chats and messages" aria-label="Search chats and messages" value="${esc(Ask.q)}"><div class="lbody">${listBody()}</div>`;
    document.body.append(el);
    if (SMALL()) layer("chats");
    else $("#cq").focus();
  } else if (history.state?.layer === "chats") history.back();
  $(".allchats")?.setAttribute("aria-expanded", on);
}

/* a conversation came on screen: its older lines if missing, the last line in view, read */
async function opened(chat) {
  sessionStorage.setItem("kb.at", chat);
  const thread = $(".convo .thread");
  if (thread) ((thread._end = true), stays.observe(thread));
  if (Ask.look) return showLine(chat);
  painted();
  toBottom(true);
  markRead(chat);
  if (!Talk.lines[chat]?.length || Talk.lines[chat].length < 20) {
    await older(chat).catch(() => {});
    painted();
    toBottom(true);
  }
}
/* a line that was searched for: fetched with what is around it, brought into view and marked */
async function showLine(chat) {
  const n = Ask.look;
  Ask.look = 0;
  for (let i = 0; i < 12 && !Talk.whole[chat] && !(Talk.lines[chat]?.[0]?.n <= n); i++) await older(chat).catch(() => (Talk.whole[chat] = true));
  painted();
  const key = Talk.lines[chat]?.findLast((line) => line.n <= n)?.key,
    el = key && $(`.msg[data-key="${CSS.escape(key)}"]`);
  if (!el) return toBottom(true);
  const thread = $(".convo .thread");
  thread._end = false;
  thread.scrollTop +=
    el.getBoundingClientRect().top - thread.getBoundingClientRect().top - (thread.clientHeight - Math.min(el.offsetHeight, thread.clientHeight)) / 2;
  el.classList.add("found");
}
function toBottom(always) {
  const thread = $(".convo .thread");
  if (!thread) return;
  if (always || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120) thread.scrollTop = thread.scrollHeight;
}

/* ---------- the panel ---------- */
function recentChat() {
  return Talk.used && Date.now() - Talk.used.at < 8 * 3600e3 ? Talk.used.chat : HOME;
}
function openAsk(chat, focus = !matchMedia("(pointer: coarse)").matches) {
  if (onChatPage()) return $("#t")?.focus();
  if (!Ask.open) setCanvas(false); // Ask on a page: the page stays where it is, the chat comes at its right
  Ask.open = true;
  Ask.min = false;
  if (SMALL()) {
    Ask.hash = location.hash;
    layer("ask");
  }
  sessionStorage.setItem("kb.ask", "1");
  Talk.at = chat || Talk.at || recentChat();
  paintPanel(true);
  if (focus) $("#panel #t")?.focus();
  listen();
}
function closeAsk() {
  if (inCanvas()) return closeCanvas();
  if (history.state?.layer === "ask") history.back();
  Ask.open = false;
  sessionStorage.setItem("kb.ask", "0");
  paintPanel();
  $(".ask-open")?.focus();
}
function paintPanel(again) {
  const panel = $("#panel"),
    show = Ask.open && !onChatPage() && KB.me.state === "ready";
  document.body.classList.toggle("asking", show);
  paintCanvas();
  $("#grip").hidden = !show || !WIDE() || (inCanvas() && Ask.full);
  document.body.classList.toggle("ask-min", show && !!Ask.min && !WIDE());
  panel.hidden = !show;
  $$(".ask-open").forEach((b) => b.setAttribute("aria-expanded", show));
  if (!show) return void (panel.innerHTML = "");
  const chat = (Talk.at ||= shown().find((c) => c.id === sessionStorage.getItem("kb.at"))?.id || recentChat()), // after a reload: where they were
    name = chatName(
      chat,
      chatList().find((c) => c.id === chat),
    ),
    late = shown().filter((c) => c.id !== chat && unread(c)).length;
  const head = `<header class="phead"><button class="ptitle" data-talk="${Ask.min && !WIDE() ? "grow" : "list"}" title="All chats">${icon("side")}<b>${esc(name)}</b>${late ? `<span class="count num" aria-label="${late} with news">${late}</span>` : ""}</button>
    <button data-talk="new" aria-label="New chat" title="New chat">${icon("plus")}</button>${inCanvas() ? "" : `<a href="#/chat/${chat === Ask.fresh ? "new" : chat}" aria-label="Open as a full page" title="Full page">${icon("full")}</a><button data-talk="close" aria-label="Close the chat" title="Close (Esc)">${icon("x")}</button>`}</header>`;
  if (again || !$(".phead", panel) || !$(`.convo[data-chat="${chat}"]`, panel)) {
    panel.innerHTML = head + convoHtml(chat);
    opened(chat);
  } else {
    if ($(".phead", panel)._html !== head) (($(".phead", panel).outerHTML = head), ($(".phead", panel)._html = head));
    paintConvo(panel);
  }
  fitPanel();
}
/* Send doesn't take the cursor out of the box, or the keyboard would close after every message */
document.addEventListener("pointerdown", (e) => e.target.closest(".composer .go") && document.activeElement?.id === "t" && e.preventDefault());
/* a phone's keyboard covers the bottom of the screen without making it smaller: the sheet sits above it */
function fitPanel() {
  const view = window.visualViewport,
    panel = $("#panel");
  if (!view || !panel) return;
  document.body.style.setProperty("--kb", `${Math.max(0, innerHeight - view.height - view.offsetTop)}px`);
  document.body.style.setProperty("--vh", `${view.height}px`);
  if (onChatPage() && document.body.classList.contains("typing") && scrollY) scrollTo(0, 0); // Safari pushes the whole page up instead
}
visualViewport?.addEventListener("resize", fitPanel);
visualViewport?.addEventListener("scroll", fitPanel);

/* ---------- drawing what changed, without touching what is being typed ---------- */
function paintConvo(root) {
  const convo = $(".convo", root);
  if (!convo) return;
  const chat = convo.dataset.chat,
    lines = $(".lines", convo),
    end = atEnd(),
    pieces = linesOf(chat);
  if (!pieces.length && !liveIn(chat)) pieces.push({ key: "hello", html: hello() });
  if (!Talk.whole[chat] && (Talk.lines[chat] || []).length >= 20)
    pieces.unshift({ key: "older", html: `<button class="link earlier" data-talk="older">Earlier messages</button>` });
  landLive();
  pieces.push(...runPiece(chat));
  patchLines(lines, pieces);
  paintReply();
  const buttons = `${isWorking(chat) ? stopButton : ""}${sendButton}`,
    box = $(".go-stop", convo);
  if (box._html !== buttons) box.innerHTML = box._html = buttons;
  paintComposer();
  if (end) toBottom(true);
  paintNewest(convo);
}
/* only the pieces that changed are drawn anew, and never the one that is being typed in */
function patchLines(lines, pieces) {
  const have = new Map([...lines.children].filter((el) => el._key).map((el) => [el._key, el])),
    want = new Set(pieces.map((piece) => piece.key));
  for (const [key, el] of have) if (!want.has(key)) el.remove();
  let after = null;
  for (const { key, html } of pieces) {
    let el = have.get(key);
    if (!el || (el._html !== html && !el.contains(document.activeElement?.closest("input, textarea, select")))) {
      const made = Object.assign(document.createElement("template"), { innerHTML: html }).content.firstElementChild;
      Object.assign(made, { _key: key, _html: html });
      for (const open of el ? $$("details[open]", el) : []) $(`details.${open.classList[0]}`, made)?.setAttribute("open", "");
      el?.replaceWith(made);
      el = made;
    }
    const next = after ? after.nextSibling : lines.firstChild;
    if (el !== next) lines.insertBefore(el, next);
    after = el;
  }
}
/* reading further up: a way down, with how many came meanwhile */
function paintNewest(convo = $(".convo")) {
  const button = $(".newest", convo);
  if (!button) return;
  const chat = convo.dataset.chat,
    n = (Talk.lines[chat] || []).filter((line) => !line.me && line.n > (Talk.read?.[chat] ?? 0)).length;
  button.hidden = atEnd();
  $(".num", button).textContent = n || "";
}
document.addEventListener(
  "scroll",
  (e) => {
    if (!e.target.classList?.contains("thread")) return;
    paintNewest();
    if (atEnd() && markRead(Talk.at)) painted();
  },
  { capture: true, passive: true },
);
/* the keyboard, a picture that loaded, a turned phone: whoever was at the end stays there */
const stays = new ResizeObserver(([{ target }]) => target._end && (target.scrollTop = target.scrollHeight));
document.addEventListener("scroll", (e) => e.target.classList?.contains("thread") && (e.target._end = atEnd()), { capture: true, passive: true });
function paintComposer() {
  const form = $(".composer");
  if (form) $(".above", form).innerHTML = lookChip(form.dataset.chat) + filesRow(form.dataset.chat);
}
function painted() {
  if (KB.me.state !== "ready") return;
  const badge = $('#nav a[href="#/today"] .count'),
    n = unreadCount();
  if (!!badge !== !!n || (badge && badge.textContent !== String(n))) nav();
  const list = $("#chats .lbody"),
    html = list && listBody();
  if (list && list._html !== html) list.innerHTML = list._html = html;
  if ($(".home")) {
    paintWire();
    if (talking()) paintConvo($("#main"));
  } else if (Ask.open) paintPanel();
  if (chatting() && markRead(Talk.at)) return painted(); // the dots and counts of what is on screen go at once
  paintFilling();
  for (const chat of Object.keys(Talk.lines)) nameChat(chat);
  offerBrowser();
  openBeside();
}
/* on a laptop, the one application or document the bot just linked in this chat opens beside it; a message is answered in the chat */
function openBeside() {
  const lines = Talk.lines[Talk.at] || [],
    line = lines.findLast((l) => Talk.fresh.has(l.key));
  for (const l of lines) Talk.fresh.delete(l.key);
  const big = (h) => h === "#/browser" || h.startsWith("#/docs/") || (h.startsWith("#/approve/") && isApp(itemById(h.split("/")[2]) || {})),
    [hash, another] = line ? placesIn(line.t).filter((h) => big(h) && placeOf(h)) : [];
  if (!hash || another || !WIDE() || !chatting() || typing() || location.hash === hash) return;
  if (hash === "#/browser" && $("#driver")) return; // it is on screen already, beside the application
  if (onChatPage() || Ask.canvas) openCanvas(hash);
  else go(hash);
}

/* ---------- what a tap does ---------- */
const lineByKey = (chat, key) => (Talk.lines[chat] || []).find((line) => line.key === key) || Talk.sending.find((s) => `s${s.at}` === key);
const chatOf = (el) => el.closest("[data-chat]")?.dataset.chat || Talk.at;
/* the drawer goes, and the step it had in a phone's history stays unused */
const shutChats = () => {
  if (history.state?.layer === "chats") history.replaceState(null, "", location.hash);
  if ($("#chats")) chats(false);
};
function useChat(chat) {
  Talk.at = chat;
  if (onChatPage() || !Ask.open) go(`#/chat/${chat === Ask.fresh ? "new" : chat}`);
  else paintPanel(true);
}
const TALK = {
  list: () => chats(),
  pick: (d) => (shutChats(), useChat(d.chat)),
  new: () => (shutChats(), (Ask.carry = null), (Ask.fresh = newChat()), useChat(Ask.fresh), $("#t")?.focus()),
  close: closeAsk,
  canvas: () => openCanvas(),
  uncanvas: closeCanvas,
  whole: () => ((Ask.full = !Ask.full), paintPanel()),
  shut(d) {
    const here = d.tab === tabKey(location.hash);
    Ask.shut = [...new Set([...Ask.tabs.filter((tab) => tabKey(tab) === d.tab), ...Ask.shut])].slice(0, 5);
    Ask.tabs = Ask.tabs.filter((tab) => tabKey(tab) !== d.tab);
    sessionStorage.setItem("kb.tabs", JSON.stringify(Ask.tabs));
    if (here) go(Ask.tabs.at(-1) || "#/canvas");
    else paintCanvas();
  },
  grow: () => ((Ask.min = false), paintPanel(), $("#panel #t")?.focus()),
  unlook: () => ((Ask.unlook = lookAt()?.hash || ""), paintComposer()),
  unfile: (d, b) => (Talk.files[chatOf(b)].splice(+d.n, 1), paintComposer()),
  newest: () => toBottom(true),
  answer(d, b) {
    const chat = chatOf(b),
      box = $("#t"),
      words = cut(bare(lineByKey(chat, d.key).t), 160);
    box.value = Talk.drafts[chat] = `> ${words}\n\n${box.value.replace(/^> .*\n\n/, "")}`;
    keepWords();
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  },
  clip: () => $("#tfile").click(),
  stop: (d, b) => stop(chatOf(b)),
  older: async (d, b) => {
    const thread = b.closest(".thread"),
      from = thread.scrollHeight - thread.scrollTop;
    await older(chatOf(b));
    painted();
    thread.scrollTop = thread.scrollHeight - from;
  },
  copy: (d, b) =>
    navigator.clipboard.writeText(lineByKey(chatOf(b), d.key).t.replace(LOOKING, "")).then(
      () => toast("Copied."),
      () => toast("This browser didn't let me copy."),
    ),
  edit(d, b) {
    const chat = chatOf(b);
    Talk.drafts[chat] = lineByKey(chat, d.key).t.replace(LOOKING, "");
    const box = $("#t");
    box.value = Talk.drafts[chat];
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  },
  again: (d, b) => again(lineByKey(chatOf(b), d.key)),
  retry(d, b) {
    const chat = chatOf(b),
      mine = (Talk.lines[chat] || []).findLast((line) => line.me);
    if (mine) send(chat, `Try that again, please: ${mine.t.replace(LOOKING, "")}`, mine.t.match(LOOKING)?.[1] || "");
  },
  /* a file of the conversation. An iPhone's app has no way back from a page with a file, so there it goes to the share sheet */
  async file(d) {
    if (!(isApple() && navigator.standalone)) return void window.open(d.url, "_blank", "noopener");
    try {
      const file = new File([await (await fetch(d.url)).blob()], d.name, { type: d.type });
      await navigator.share({ files: [file] });
    } catch (error) {
      if (error.name !== "AbortError") toast("I couldn't open it here. It's in Telegram and on the laptop too.");
    }
  },
  hear(d, b) {
    if (Ask.hearing) return Ask.hearing.stop();
    const box = $("#t"),
      had = box.value ? `${box.value.trimEnd()} ` : "",
      ear = new Hears();
    Object.assign(ear, { lang: "en-IN", continuous: true, interimResults: true });
    ear.onresult = (e) => {
      box.value = had + [...e.results].map((result) => result[0].transcript.trim()).join(" ");
      box.dispatchEvent(new Event("input", { bubbles: true }));
    };
    ear.onerror = (e) => !["aborted", "no-speech"].includes(e.error) && toast("I couldn't hear you. Is the microphone allowed for this page?");
    ear.onend = () => ((Ask.hearing = null), b.setAttribute("aria-pressed", "false"));
    Ask.hearing = ear;
    ear.start();
    b.setAttribute("aria-pressed", "true");
  },
  menu(d) {
    const chat = d.chat,
      meta = Talk.meta[chat] || {},
      name = chatName(
        chat,
        chatList().find((c) => c.id === chat),
      );
    sheet(`<div class="stack"><h2 id="sheet-title">${esc(name)}</h2><div class="row">${CHAT_ID.test(chat) ? `<button class="btn" data-talk="rename" data-chat="${chat}">Rename</button>` : ""}
      <button class="btn" data-talk="pin" data-chat="${chat}">${meta.pin ? "Unpin" : "Pin to the top"}</button>${CHAT_ID.test(chat) ? `<button class="btn" data-talk="remove" data-chat="${chat}">Remove</button>` : ""}</div>
      ${CHAT_ID.test(chat) ? `<p class="small soft">Removing takes it out of the app. What I learned in it stays in my memory: I'm the same bird in every chat.</p>` : ""}<div class="row"><button class="btn bare" data-do="close">Close</button></div></div>`);
  },
  rename: (d) =>
    askName("Name this chat", chatName(d.chat), async (name) => (chatMeta(d.chat, { t: name.slice(0, 60) || undefined }), painted(), route())),
  pin: (d) => (chatMeta(d.chat, { pin: !Talk.meta[d.chat]?.pin }), close(), painted()),
  remove(d) {
    const chat = d.chat,
      n = chatList().find((c) => c.id === chat)?.n || 0;
    chatMeta(chat, { gone: n });
    close();
    toast(
      "Removed from the app. My memory keeps what I learned there.",
      () => (chatMeta(chat, { gone: undefined }), painted(), route()),
      "Undo",
      true,
    );
    if (Talk.at === chat) Talk.at = shown()[0]?.id || (Ask.fresh = newChat());
    if (onChatPage()) go("#/today");
    else painted();
  },
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-talk]");
  if (b?.dataset.said) Ask.look = +b.dataset.said;
  if (b && TALK[b.dataset.talk]) {
    e.preventDefault();
    return TALK[b.dataset.talk](b.dataset, b);
  }
  const link = e.target.closest("a[href^='#/']");
  if (link?.dataset.said) {
    Ask.look = +link.dataset.said;
    if (link.getAttribute("href") === location.hash) showLine(Talk.at);
  }
  if (link && link.closest(".home.talk") && WIDE() && !link.getAttribute("href").startsWith("#/chat")) setCanvas(true); // opens beside the chat
  if ($("#chats") && !e.target.closest("#chats, #sheet, #toast")) chats(false);
  if (link && link.closest("#nav") && inCanvas()) {
    setCanvas(false); // the bar at the top leaves the canvas
    if (link.getAttribute("href") === location.hash) route();
  }
  if (link && link.closest("#panel") && !WIDE() && !link.getAttribute("href").startsWith("#/chat")) {
    Ask.min = true; // a drawer or a sheet would cover it: it folds down to its bar
    paintPanel();
  }
});
document.addEventListener("submit", (e) => {
  if (!e.target.classList.contains("composer")) return;
  e.preventDefault();
  submitChat();
});
function submitChat() {
  const form = $(".composer"),
    chat = form.dataset.chat,
    box = $("#t", form);
  if (!box.value.trim() && !(Talk.files[chat] || []).some((file) => !file.loading)) return;
  if ((Talk.files[chat] || []).some((file) => file.loading)) return toast("A file is still on its way. Send in a moment.");
  Ask.hearing?.stop();
  const text = box.value;
  box.value = "";
  fitBox(box);
  sayIn(chat, text);
}
/* their words go to a conversation, with what they are looking at and whom they named (@) */
function sayIn(chat, text, about = looking()) {
  const named = namedIn(chat, text),
    look = [lookWords(about) || named.map(([name]) => name).join(" and "), ...named.map(([name, ref]) => `${name} is ${ref}`)]
      .filter(Boolean)
      .join("; ");
  startTalking(chat);
  if (chat === Ask.fresh) Ask.fresh = "";
  if (Ask.carry?.keep) Ask.carry = { ...Ask.carry, keep: false };
  send(chat, text, look);
  Ask.unlook = "";
  toBottom(true);
}
document.addEventListener("input", (e) => {
  if (e.target.id === "t" && e.target.closest(".composer")) {
    Talk.drafts[e.target.closest(".composer").dataset.chat] = e.target.value;
    clearTimeout(keepWords.soon);
    keepWords.soon = setTimeout(keepWords, 300);
  }
  if (e.target.id === "cq") {
    Ask.q = e.target.value;
    $("#chats .lbody").innerHTML = listBody();
    clearTimeout(Ask.searching);
    Ask.searching = setTimeout(async () => {
      Ask.found = Ask.q.trim().length > 2 ? (await api("found", { words: Ask.q }).catch(() => ({ said: [] }))).said.slice(0, 12) : [];
      if ($("#chats")) $("#chats .lbody").innerHTML = listBody();
    }, 350);
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "tfile") [...e.target.files].forEach((file) => attach(chatOf(e.target), file));
});
document.addEventListener("paste", (e) => {
  const files = [...(e.clipboardData?.files || [])];
  if (!files.length || !$(".composer") || (e.target.id !== "t" && !onChatPage())) return;
  e.preventDefault();
  files.forEach((file) => attach($(".composer").dataset.chat, file));
});
document.addEventListener("dragover", (e) => e.target.closest?.(".convo") && e.preventDefault());
document.addEventListener("drop", (e) => {
  const convo = e.target.closest?.(".convo");
  if (!convo || !e.dataTransfer.files.length) return;
  e.preventDefault();
  [...e.dataTransfer.files].forEach((file) => attach(convo.dataset.chat, file));
});
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j" && KB.me.state === "ready") {
    e.preventDefault();
    return Ask.open && !onChatPage() ? closeAsk() : openAsk();
  }
  if (e.key === "Escape" && $("#chats") && !$("#sheet").open) return chats(false);
  const wide = (e.metaKey || e.ctrlKey) && WIDE() && KB.me.state === "ready";
  if (wide && e.key === "\\" && inCanvas()) {
    e.preventDefault();
    return TALK.whole();
  }
  if (wide && e.key.toLowerCase() === "b" && !e.shiftKey && !e.target.isContentEditable) {
    e.preventDefault();
    return chats();
  }
  if (e.key === "Escape" && Ask.open && !$("#sheet").open && e.target.closest?.("#panel")) return closeAsk();
  if (e.target.id === "t" && e.key === "Enter" && !e.shiftKey && !e.isComposing && !matchMedia("(pointer: coarse)").matches) {
    e.preventDefault();
    submitChat();
  }
});
addEventListener("resize", () => Ask.open && fitPanel());

/* words from a button ("Brief me", a starter, "Do both") go to the chat on screen, or to the panel */
function say(text, about) {
  if (!$(".composer")) openAsk(undefined, false);
  Ask.min = false;
  paintPanel();
  sayIn($(".composer").dataset.chat, text, about); // what stands half written in the box stays there
}
/* on a phone the chat would cover the form they asked to watch: it is told, and they stay where they are */
function fillForm(app) {
  const words = `Fill in the form of ${app.job?.company || nameOf(app)} in my browser while I watch, with the answers as they stand now. Don't submit.`,
    chat = $(".composer")?.dataset.chat || Talk.at || recentChat();
  Object.assign(Browse, { filling: app.id, chat, began: Date.now(), changed: null });
  if (!SMALL() || onChatPage()) return say(words, lookAtRequest(app));
  if (chat === Ask.fresh) Ask.fresh = "";
  send(chat, words, lookWords(lookAtRequest(app)));
}
const filling = (app) => Browse.filling === app.id && (Talk.working.includes(Browse.chat) || Date.now() - Browse.began < 8000);
/* the line beside the yes says that I'm at it, and stops saying it when I'm done */
function paintFilling() {
  const app = Browse.filling && itemById(Browse.filling),
    line = $("#gap");
  if (!app || !line || location.hash !== `#/approve/${app.id}`) return;
  const html = gapWords(app) + oddOf(app);
  if (line._html !== html) line.innerHTML = line._html = html;
  if (!filling(app)) Browse.filling = "";
}
/* a page was drawn: the panel follows, with what is on screen now */
function askFollows() {
  if (!onChatPage()) Ask.carry = null;
  if (Ask.unlook && Ask.unlook !== lookAt()?.hash) Ask.unlook = "";
  paintPanel();
}

/* ---------- the edge between the chat and what is beside it: drag it, or use the arrow keys; a double click puts it back ---------- */
const grip = $("#grip");
function chatWidth(px) {
  if (px) px = Math.round(Math.max(340, Math.min(px, innerWidth - 760)));
  document.body.style.setProperty("--chatw", px ? `${px}px` : "");
  if (!px) document.body.style.removeProperty("--chatw");
  return px;
}
chatWidth(load("chatw", 0));
grip.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  grip.setPointerCapture(e.pointerId);
  const start = e.clientX,
    width = $("#panel").offsetWidth,
    way = inCanvas() ? 1 : -1; // the chat is at the left of the canvas, at the right of a page
  let now = 0;
  document.body.classList.add("gripped");
  grip.onpointermove = (move) => (now = chatWidth(width + way * (move.clientX - start)));
  grip.onlostpointercapture = () => {
    grip.onpointermove = null;
    document.body.classList.remove("gripped");
    if (now) save("chatw", now);
  };
});
grip.addEventListener("dblclick", () => save("chatw", chatWidth(0)));
grip.addEventListener("keydown", (e) => {
  const step = { ArrowLeft: -24, ArrowRight: 24 }[e.key];
  if (step) save("chatw", chatWidth($("#panel").offsetWidth + step * (inCanvas() ? 1 : -1)));
});
addEventListener("resize", () => chatWidth(load("chatw", 0)));

/* tabs of the canvas are put in order by dragging them */
let dragged = "";
document.addEventListener("dragstart", (e) => (dragged = e.target.closest?.(".ctab")?.dataset.tab || ""));
document.addEventListener("dragover", (e) => {
  const over = dragged && e.target.closest?.(".ctab");
  if (!over) return;
  e.preventDefault();
  if (over.dataset.tab === dragged) return;
  const at = (key) => $$(".ctab").findIndex((tab) => tab.dataset.tab === key),
    before = at(dragged) > at(over.dataset.tab);
  over[before ? "before" : "after"]($(`.ctab[data-tab="${CSS.escape(dragged)}"]`)); // moved where it stands: drawn anew, the drag would end
});
document.addEventListener("dragend", () => {
  if (!dragged) return;
  dragged = "";
  const order = $$(".ctab").map((tab) => tab.dataset.tab);
  Ask.tabs.sort((a, b) => order.indexOf(tabKey(a)) - order.indexOf(tabKey(b)));
  sessionStorage.setItem("kb.tabs", JSON.stringify(Ask.tabs));
  paintCanvas();
});
