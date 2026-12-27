"use strict";
/* Where the chats are seen: the Chat page (a list and one conversation), and the panel that opens on every other page with Ask
   (cmd/ctrl+J), beside what the person is looking at. On a laptop the page makes room for it; on a phone it is a sheet. */
const Ask = { open: sessionStorage.getItem("kb.ask") === "1", list: false, q: "", found: [], unlook: "", carry: null, fresh: "" };
const WIDE = () => innerWidth >= 1180;
const onChatPage = () => location.hash.startsWith("#/chat");

/* ---------- what the person is looking at, which goes with what they write ---------- */
function lookAt() {
  const [, top = "today", id] = location.hash.split("/");
  if (top === "chat") return Ask.carry;
  if (top === "jobs" && id) {
    const job = jobById(id);
    if (job) return { name: `${job.title}, ${job.company}`, ref: `job ${job.id}`, hash: `#/jobs/${job.id}` };
  }
  if (top === "approve" && id && id !== "all") {
    const x = itemById(id);
    if (x)
      return {
        name: isApp(x) ? `Application to ${titleOf(x)}` : `${kindName(x)} to ${nameOf(x)}`,
        ref: isOwn(x) ? "a request I started, not sent to you yet" : `request ${x.id}`,
        hash: `#/approve/${x.id}`,
        unsaved: unsavedOf(x),
      };
  }
  if (top === "docs") {
    const doc = D.docs[id] || D.resume;
    if (doc) return { name: doc.name, ref: `document ${doc.id}`, hash: `#/docs/${doc.id}` };
  }
  const page = {
    today: "Today",
    jobs: "the jobs",
    people: "the people I could write to",
    approve: "what waits for my yes",
    sent: "everything you carried",
    me: "my settings",
    browser: "my browser",
  }[top];
  return page ? { name: page, ref: "", hash: location.hash || "#/today" } : null;
}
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
/* a new chat starts with what is already known, made at once: four tiles, and each line in them can be acted on */
function briefing() {
  const hour = new Date().getHours(),
    part = hour < 5 || hour >= 17 ? "evening" : hour < 12 ? "morning" : "afternoon",
    name = esc(firstOf(KB.me.name || "")),
    tile = (title, more, rows, empty) =>
      `<section class="tile"><header><h3>${title}</h3>${more}</header>${rows.length ? `<ul>${rows.join("")}</ul>` : `<p class="soft">${empty}</p>`}</section>`,
    all = (to, words) => `<a class="small" href="${to}">${words}</a>`;
  const yes = live().filter(ready),
    found = openJobs().filter((job) => !S.seen[job.id]),
    write = toWrite().filter((w) => !askedOf(w.contact)),
    going = D.items.filter((x) => x.state === "approved"),
    empty = live().filter((x) => !ready(x));
  const moving = [
    ...preparing().map((job) => `<li><a href="#/jobs/${job.id}"><b>${esc(job.company)}</b><span class="small soft">Preparing the application</span></a></li>`),
    ...going.map((x) => `<li><a href="#/approve/${x.id}"><b>${esc(nameOf(x))}</b><span class="small soft">${kindName(x)}, ${stateOf(x).toLowerCase()}</span></a></li>`),
    ...empty.map((x) => `<li><a href="#/approve/${x.id}"><b>${esc(nameOf(x))}</b><span class="small soft">${kindName(x)}, no words yet</span></a></li>`),
  ];
  const lead = [
    yes.length && `${count(yes.length)} ${yes.length === 1 ? "waits" : "wait"} for your yes`,
    found.length && `${found.length} good ${found.length === 1 ? "job" : "jobs"} you haven't opened`,
  ].filter(Boolean);
  return `<div class="brief"><h2>Good ${part}, ${name}.</h2><p>${lead.length ? `${lead.join(", and ")}.` : "Nothing needs you right now. I'm out looking."}</p>
    <div class="tiles-4">${tile(
      "Waiting for your yes",
      yes.length > 3 ? all("#/approve/all", `All ${yes.length}`) : "",
      yes.slice(0, 3).map((x) => `<li><a href="#/approve/${x.id}"><b>${esc(nameOf(x))}</b><span class="small soft">${isApp(x) && gaps(x).length ? `Needs ${plural(gaps(x).length, "answer")}` : kindName(x)}</span></a></li>`),
      "Nothing is waiting.",
    )}${tile(
      "Best new jobs",
      found.length > 3 ? all("#/jobs", `All ${found.length}`) : "",
      found
        .slice(0, 3)
        .map((job) => `<li><a href="#/jobs/${job.id}"><b>${esc(job.title)}</b><span class="small soft">${esc(job.company)}${job.known.length ? `, ${esc(firstOf(job.known[0]))} is there` : ""}</span></a><span class="f" aria-label="Fit ${job.fit}">${job.fit}</span></li>`),
      "You've opened every good one. More come every few hours.",
    )}${tile(
      "Write to next",
      write.length > 3 ? all("#/people", "Everyone") : "",
      write
        .slice(0, 3)
        .map((w) => `<li><a href="#/people"><b>${esc(w.name)}</b><span class="small soft">${esc(w.kind === "referral_ask" ? `${w.job_company} is hiring` : w.company || w.title || "")}</span></a><button class="btn" data-do="write" data-n="${Net.data.write_to.indexOf(w)}">${w.connected === "yes" ? "Write" : "Connect"}</button></li>`),
      Net.data || Net.failed ? "Nobody to write to right now." : "Going through everyone you know",
    )}${tile("On the move", moving.length > 3 ? all("#/sent", "Everything") : "", moving.slice(0, 3), "Nothing is on its way.")}</div></div>`;
}

/* ---------- one conversation: the lines, what the bot is doing, the box ---------- */
function hello(chat) {
  if (chat === TG) return `<p class="quiet small">Nothing from Telegram yet.</p>`;
  if (chat === MAIN) return `<p class="quiet small">This is where I write when I have news.</p>`;
  if (!Net.data && !Net.failed) network().then(painted); // who to write to takes a second
  const asks = [...(Ask.carry ? [] : ["Brief me: what happened since we last talked, and what needs me today?"]), ...starters()]
    .slice(0, 3)
    .map((text, i) => `<button class="btn ${i ? "" : "go"}" data-say="${esc(text)}">${i || Ask.carry ? esc(text) : "Brief me"}</button>`)
    .join("");
  return `${Ask.carry ? `<div class="brief"><h2>Going on from ${esc(Ask.carry.name)}</h2><p>I remember it: it's the same me.</p></div>` : briefing()}<div class="asks">${asks}</div>`;
}
function threadHtml(chat) {
  const lines = linesOf(chat);
  return `${!Talk.whole[chat] && (Talk.lines[chat] || []).length >= 20 ? `<button class="link earlier" data-talk="older">Earlier messages</button>` : ""}${lines || hello(chat)}`;
}
function lookChip(chat) {
  const look = chat === TG ? null : looking();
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
function composer(chat) {
  const tg = chat === TG;
  return `<form class="composer" data-chat="${chat}"><div class="above">${lookChip(chat)}${filesRow(chat)}</div>
    <div class="row-box">${tg ? "" : `<button type="button" class="clip" data-talk="clip" aria-label="Attach a file" title="Attach a file">${icon("clip")}</button><input type="file" id="tfile" multiple hidden>`}
      <textarea id="t" rows="1" aria-label="Message" placeholder="${tg ? "Write in your Telegram chat" : "Ask me anything"}" enterkeyhint="send">${esc(Talk.drafts[chat] || "")}</textarea>
      <span class="go-stop">${stopButton(chat)}<button class="btn go" aria-label="Send">Send</button></span></div>
    ${tg ? `<p class="small soft hint">It shows in Telegram as "You, in the app".</p>` : ""}</form>`;
}
const stopButton = (chat) => (Talk.working.includes(chat) ? `<button type="button" class="btn" data-talk="stop">Stop</button>` : "");
function convoHtml(chat, where) {
  const tg = chat === TG,
    name = chatName(
      chat,
      chatList().find((c) => c.id === chat),
    );
  const head =
    where === "page"
      ? `<header class="chead"><a class="btn bare only-p" href="#/chat">${icon("back")}Chats</a><h1>${esc(name)}</h1>
        ${tg ? `<button class="btn" data-talk="goon">Go on in a new chat</button>` : ""}<a class="btn bare" href="#/browser" title="See your browser beside the chat">Browser</a>${CHAT_ID.test(chat) || tg || chat === MAIN ? `<button class="btn bare" data-talk="menu" data-chat="${chat}" aria-label="More for this chat">${icon("more")}</button>` : ""}</header>`
      : "";
  return `<div class="convo" data-chat="${chat}">${head}<div class="thread" tabindex="-1"><div class="lines ${linesOf(chat) ? "" : "fresh"}">${threadHtml(chat)}</div></div>
    <p class="status small" role="status">${status(chat)}</p>${composer(chat)}</div>`;
}

/* ---------- the list of chats ---------- */
const isToday = (at) => new Date(at).toDateString() === new Date().toDateString();
function chatRow(chat, inPanel) {
  const name = chatName(chat.id, chat),
    late = unread(chat);
  return `<li><a class="crow" href="#/chat/${chat.id}" ${inPanel ? `data-talk="pick" data-chat="${chat.id}"` : ""} ${chat.id === Talk.at ? 'aria-current="true"' : ""}>
    <b>${late ? '<i class="dot" aria-label="New"></i>' : ""}${esc(name)}</b>
    <span class="small soft">${esc(cut(bare(chat.last), 90))}</span><span class="small soft when">${ago(chat.at)}</span></a>
    ${inPanel ? "" : `<button class="more" data-talk="menu" data-chat="${chat.id}" aria-label="More for ${esc(name)}">${icon("more")}</button>`}</li>`;
}
const listHtml = (inPanel) =>
  `<header class="lhead">${inPanel ? "" : `<div class="between"><h1>Chats</h1><a class="btn go" href="#/chat/new">New chat</a></div>`}
    <input type="search" id="cq" placeholder="Search chats and messages" aria-label="Search chats and messages" value="${esc(Ask.q)}"></header><div class="lbody">${listBody(inPanel)}</div>`;
function listBody(inPanel) {
  const words = Ask.q.toLowerCase().split(/\s+/).filter(Boolean),
    hit = (chat) => words.every((w) => `${chatName(chat.id, chat)} ${chat.last} ${chat.first}`.toLowerCase().includes(w)),
    all = shown().filter(hit),
    pinned = all.filter((chat) => Talk.meta[chat.id]?.pin),
    rest = all.filter((chat) => !Talk.meta[chat.id]?.pin);
  const part = (title, list) =>
    list.length ? `<h2 class="small">${title}</h2><ul class="rows">${list.map((chat) => chatRow(chat, inPanel)).join("")}</ul>` : "";
  const found =
    words.length && Ask.found.length
      ? `<h2 class="small">In the messages</h2><ul class="rows">${Ask.found.map((line) => `<li><a class="crow" href="#/chat/${line.c}" ${inPanel ? `data-talk="pick" data-chat="${line.c}"` : ""}><b>${esc(chatName(line.c))}</b><span class="small soft">${esc(cut(bare(line.t), 110))}</span><span class="small soft when">${ago(line.at)}</span></a></li>`).join("")}</ul>`
      : "";
  return `${part("Pinned", pinned)}${part(
    "Today",
    rest.filter((chat) => isToday(chat.at)),
  )}${part(
    "Earlier",
    rest.filter((chat) => !isToday(chat.at)),
  )}${found}
    ${all.length || found ? "" : `<p class="empty">${words.length ? "No chat has those words." : "No chats yet. Start one."}</p>`}`;
}

/* ---------- the Chat page: the list beside one conversation; on a phone one or the other ---------- */
function chatPage(id) {
  if (id === "new") Talk.at = Ask.fresh ||= newChat();
  else if (id) Talk.at = id;
  else if (!SMALL()) Talk.at = Talk.at && Talk.at !== Ask.fresh ? Talk.at : shown()[0]?.id || (Ask.fresh ||= newChat());
  if (id !== "new" && !Ask.carry?.keep) Ask.carry = null;
  const one = !!id || !SMALL();
  $("#main").innerHTML = `<div class="wrap chats ${id ? "has-one" : ""}"><section class="clist card" aria-label="Chats">${listHtml(false)}</section>
    ${one ? `<section class="cmain card" aria-label="Conversation">${convoHtml(Talk.at, "page")}</section>` : ""}</div>`;
  if (one) opened(Talk.at);
}
/* a conversation came on screen: its older lines if missing, the last line in view, read */
async function opened(chat) {
  toBottom(true);
  markRead(chat);
  if (!Talk.lines[chat]?.length || Talk.lines[chat].length < 20) {
    await older(chat).catch(() => {});
    painted();
    toBottom(true);
  }
}
function toBottom(always) {
  const thread = $(".convo .thread");
  if (!thread) return;
  if ($(".fresh", thread)) thread.scrollTop = 0; // a new chat is read from its top
  else if (always || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120) thread.scrollTop = thread.scrollHeight;
}

/* ---------- the panel ---------- */
function recentChat() {
  if (Talk.used && Date.now() - Talk.used.at < 8 * 3600e3) return Talk.used.chat;
  return shown().find((chat) => CHAT_ID.test(chat.id) && chat.id !== TG && Date.now() - chat.at < 8 * 3600e3)?.id;
}
function openAsk(chat, focus = !matchMedia("(pointer: coarse)").matches) {
  if (onChatPage()) return $("#t")?.focus();
  Ask.open = true;
  Ask.list = false;
  Ask.min = false;
  sessionStorage.setItem("kb.ask", "1");
  Talk.at = chat || (Talk.at && Talk.at !== MAIN ? Talk.at : recentChat()) || (Ask.fresh ||= newChat());
  paintPanel(true);
  if (focus) $("#panel #t")?.focus();
  listen();
}
function closeAsk() {
  Ask.open = false;
  sessionStorage.setItem("kb.ask", "0");
  paintPanel();
  $(".ask-open")?.focus();
}
function paintPanel(again) {
  const panel = $("#panel"),
    show = Ask.open && !onChatPage() && KB.me.state === "ready";
  document.body.classList.toggle("asking", show);
  document.body.classList.toggle("ask-min", show && !!Ask.min && !WIDE());
  panel.hidden = !show;
  $$(".ask-open").forEach((b) => b.setAttribute("aria-expanded", show));
  if (!show) return void (panel.innerHTML = "");
  const chat = Talk.at,
    name = chatName(
      chat,
      chatList().find((c) => c.id === chat),
    ),
    late = shown().filter((c) => c.id !== chat && unread(c)).length;
  const head = `<header class="phead"><button class="ptitle" data-talk="${Ask.min && !WIDE() ? "grow" : "list"}" aria-expanded="${Ask.list}">${icon("chat")}<b>${esc(Ask.list ? "All chats" : name)}</b>${late && !Ask.list ? `<span class="count num" aria-label="${late} with news">${late}</span>` : ""}</button>
    <button data-talk="new" aria-label="New chat" title="New chat">${icon("plus")}</button><a href="#/chat/${chat === Ask.fresh ? "new" : chat}" aria-label="Open as a full page" title="Full page">${icon("full")}</a><button data-talk="close" aria-label="Close the chat" title="Close (Esc)">${icon("x")}</button></header>`;
  if (again || !$(".phead", panel) || Ask.list || !$(`.convo[data-chat="${chat}"]`, panel)) {
    panel.innerHTML = head + (Ask.list ? `<div class="plist">${listHtml(true)}</div>` : convoHtml(chat, "panel"));
    if (!Ask.list) opened(chat);
  } else {
    $(".phead", panel).outerHTML = head;
    paintConvo(panel);
  }
  fitPanel();
}
/* a phone's keyboard covers the bottom of the screen without making it smaller: the sheet sits above it */
function fitPanel() {
  const view = window.visualViewport,
    panel = $("#panel");
  if (!view || !panel) return;
  panel.style.setProperty("--kb", `${Math.max(0, innerHeight - view.height - view.offsetTop)}px`);
  panel.style.setProperty("--vh", `${view.height}px`);
}
visualViewport?.addEventListener("resize", fitPanel);
visualViewport?.addEventListener("scroll", fitPanel);

/* ---------- drawing what changed, without touching what is being typed ---------- */
function paintConvo(root) {
  const convo = $(".convo", root);
  if (!convo) return;
  const chat = convo.dataset.chat,
    thread = $(".thread", convo),
    end = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120,
    html = threadHtml(chat);
  const lines = $(".lines", convo);
  if (lines._html !== html) lines.innerHTML = lines._html = html;
  lines.classList.toggle("fresh", !linesOf(chat));
  $(".status", convo).innerHTML = status(chat);
  $(".go-stop", convo).innerHTML = `${stopButton(chat)}<button class="btn go" aria-label="Send">Send</button>`;
  paintComposer();
  const name = $(".chead h1", convo);
  if (name)
    name.firstChild.textContent = chatName(
      chat,
      chatList().find((c) => c.id === chat),
    );
  if (end && linesOf(chat)) thread.scrollTop = thread.scrollHeight;
}
function paintComposer() {
  const form = $(".composer");
  if (form) $(".above", form).innerHTML = lookChip(form.dataset.chat) + filesRow(form.dataset.chat);
}
function painted() {
  if (KB.me.state !== "ready") return;
  const badge = $('#nav a[href="#/chat"] .count'),
    n = unreadCount();
  if (!!badge !== !!n || (badge && badge.textContent !== String(n))) nav();
  if (onChatPage() && $(".chats")) {
    const list = $(".clist .lbody"),
      html = listBody(false);
    if (list && list._html !== html) list.innerHTML = list._html = html;
    paintConvo($(".cmain"));
  } else if (Ask.open && !Ask.list) paintPanel();
  if (chatting() && markRead(Talk.at)) return painted(); // the dots and counts of what is on screen go at once
  for (const chat of Object.keys(Talk.lines)) nameChat(chat);
  openBeside();
}
/* on a laptop, a request or document the bot just linked in this chat opens beside it */
function openBeside() {
  const lines = Talk.lines[Talk.at] || [],
    line = lines.findLast((l) => Talk.fresh.has(l.key));
  for (const l of lines) Talk.fresh.delete(l.key);
  const hash = line && placesIn(line.t).find((h) => placeOf(h) && !h.startsWith("#/chat"));
  if (!hash || !WIDE() || !chatting() || typing() || location.hash === hash) return;
  if (hash === "#/browser" && $("#driver")) return; // it is on screen already, beside the application
  if (onChatPage()) Ask.open = true;
  go(hash);
}

/* ---------- what a tap does ---------- */
const lineByKey = (chat, key) => (Talk.lines[chat] || []).find((line) => line.key === key) || Talk.sending.find((s) => `s${s.at}` === key);
const chatOf = (el) => el.closest("[data-chat]")?.dataset.chat || Talk.at;
function useChat(chat) {
  Talk.at = chat;
  if (onChatPage()) go(`#/chat/${chat === Ask.fresh ? "new" : chat}`);
  else paintPanel(true);
}
const TALK = {
  list: () => ((Ask.list = !Ask.list), paintPanel(true), Ask.list && $("#cq")?.focus()),
  pick: (d) => ((Ask.list = false), useChat(d.chat)),
  new: () => ((Ask.list = false), (Ask.carry = null), (Ask.fresh = newChat()), useChat(Ask.fresh)),
  close: closeAsk,
  grow: () => ((Ask.min = false), paintPanel(), $("#panel #t")?.focus()),
  unlook: () => ((Ask.unlook = lookAt()?.hash || ""), paintComposer()),
  unfile: (d, b) => (Talk.files[chatOf(b)].splice(+d.n, 1), paintComposer()),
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
  goon: () => ((Ask.carry = { name: "our Telegram chat", ref: "", hash: "#/chat/telegram", keep: true }), (Ask.fresh = newChat()), go("#/chat/new")),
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
    if (onChatPage()) go("#/chat");
    else painted();
  },
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-talk]");
  if (b && TALK[b.dataset.talk]) {
    e.preventDefault();
    return TALK[b.dataset.talk](b.dataset, b);
  }
  const link = e.target.closest("a[href^='#/']");
  if (link && onChatPage() && link.closest(".convo") && WIDE() && !link.getAttribute("href").startsWith("#/chat")) Ask.open = true; // opens beside the chat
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
    text = $("#t", form).value;
  if (!text.trim() && !(Talk.files[chat] || []).some((file) => !file.loading)) return;
  if ((Talk.files[chat] || []).some((file) => file.loading)) return toast("A file is still on its way. Send in a moment.");
  const look = chat === TG ? "" : lookWords(looking());
  if (onChatPage() && location.hash === "#/chat/new") {
    history.replaceState(null, "", `#/chat/${chat}`);
    Ask.fresh = "";
  } else if (chat === Ask.fresh) Ask.fresh = "";
  if (Ask.carry?.keep) Ask.carry = { ...Ask.carry, keep: false };
  send(chat, text, look);
  $("#t", form).value = "";
  Ask.unlook = "";
  toBottom(true);
}
document.addEventListener("input", (e) => {
  if (e.target.id === "t" && e.target.closest(".composer")) Talk.drafts[e.target.closest(".composer").dataset.chat] = e.target.value;
  if (e.target.id === "cq") {
    Ask.q = e.target.value;
    $(".lbody", e.target.closest(".clist, .plist")).innerHTML = listBody(!!e.target.closest("#panel"));
    clearTimeout(Ask.searching);
    Ask.searching = setTimeout(async () => {
      Ask.found = Ask.q.trim().length > 2 ? (await api("found", { words: Ask.q }).catch(() => ({ said: [] }))).said.slice(0, 12) : [];
      const list = $(".lbody", $("#cq")?.closest(".clist, .plist"));
      if (list) list.innerHTML = listBody(!!list.closest("#panel"));
    }, 350);
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "tfile") [...e.target.files].forEach((file) => attach(chatOf(e.target), file));
});
document.addEventListener("paste", (e) => {
  const files = [...(e.clipboardData?.files || [])];
  if (e.target.id !== "t" || !files.length) return;
  e.preventDefault();
  files.forEach((file) => attach(chatOf(e.target), file));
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
  if (e.key === "Escape" && Ask.open && !$("#sheet").open && e.target.closest?.("#panel")) return closeAsk();
  if (e.target.id === "t" && e.key === "Enter" && !e.shiftKey && !e.isComposing && !matchMedia("(pointer: coarse)").matches) {
    e.preventDefault();
    submitChat();
  }
});
addEventListener("resize", () => Ask.open && fitPanel());

/* words from a button ("Brief me", a starter, "Do both") go to the chat on screen, or to the panel */
function say(text) {
  if (!$(".composer")) openAsk(undefined, false);
  Ask.min = false;
  paintPanel();
  $("#t").value = text;
  submitChat();
}
/* a page was drawn: the panel follows, with what is on screen now */
function askFollows() {
  if (!onChatPage()) Ask.carry = null;
  if (Ask.unlook && Ask.unlook !== lookAt()?.hash) Ask.unlook = "";
  paintPanel();
}
