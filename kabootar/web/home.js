"use strict";
/* Home: the birds, the headline and the message box in the painted city. The first words turn the same page into the conversation: the
   birds hop up to a small wire, and the box stays where it is. `rest` is Home as it opens, `talk` is a conversation. */
function today() {
  home(HOME, "rest");
  land();
}
function chatPage(id) {
  if (id === "new") return home((Ask.fresh ||= newChat()), "rest");
  home(CHAT_ID.test(id || "") ? id : HOME, "talk");
  if (id === "list") chats(true);
}
function home(chat, state) {
  Talk.at = chat;
  if (!Ask.carry?.keep) Ask.carry = null;
  $("#main").innerHTML = `<div class="home convo ${state}" data-chat="${chat}">
    <section class="hero">${heroHtml(chat)}</section>${state === "talk" ? talkBar(chat) : ""}
    <div class="thread" tabindex="-1"><div class="lines"></div></div>
    ${state === "talk" ? "" : `<div class="wrap down">${downHtml(chat)}</div>`}
    ${underLines(chat)}</div>`;
  $(".home .wires")._html = wireHtml(chat);
  if (state === "talk") opened(chat);
}
/* something changed: everything but the message box is drawn again */
function homeAgain() {
  const root = $(".home"),
    chat = root.dataset.chat,
    top = $(".hero .top", root),
    fresh = heroTop(chat);
  if (!talking() && top._html !== fresh) {
    top.outerHTML = fresh;
    $(".hero .top", root)._html = fresh;
  }
  if (!talking()) {
    $(".down", root).innerHTML = downHtml(chat);
    $(".ideas", root).innerHTML = ideas(chat);
  }
  painted();
}
const heroHtml = (chat) => `${heroTop(chat)}<div class="wires">${wireHtml(chat)}</div>`;
function heroTop(chat) {
  const mine = chat === HOME,
    asleep = mine ? waiting().filter(old).length : 0,
    [title, line, short, buttons] = mine
      ? greeting(forYou())
      : ["What shall we do?", "A clean page. I still remember everything from the others.", "I still remember the others.", ""];
  return `<div class="wrap top"><div><h1>${Ask.carry && !mine ? `Going on from ${esc(cut(Ask.carry.name, 40))}` : title}</h1><p>${SMALL() ? short : line}</p><div class="row">${buttons}${asleep && !SMALL() ? `<a class="btn sky" href="#/approve/all">${asleep} fell asleep</a>` : ""}</div>${needsYou()}${inTheWorks()}</div>${mine && !SMALL() ? emptyWire() : ""}</div>`;
}
/* the ones without a letter sit further back */
const noWords = () => live().filter((x) => !ready(x));
const noLetter = (n) => `${count(n)} ${n === 1 ? "has" : "have"} no letter yet`;
function emptyWire() {
  const back = noWords(),
    birds = back
      .slice(0, 6)
      .map(
        (x, i, all) =>
          `<span class="bird" data-id="${x.id}" style="${place(all.length === 1 ? 50 : 8 + (i * 84) / (all.length - 1))}">${pg(poseOf(x))}</span>`,
      );
  return back.length
    ? `<a class="wire back" href="#/approve/${back[0].id}">${sagLine}${birds.join("")}<span class="tie"><b>${noLetter(back.length)}</b>I never wrote the words</span></a>`
    : "";
}
function wireHtml(chat) {
  const small = SMALL(),
    front = chat === HOME ? forYou().slice(0, small ? 12 : Math.min(6, Math.floor(innerWidth / 200))) : [],
    n = front.length,
    spot = (i) => (small ? ((i + 0.5) * 100) / n : n === 1 ? 50 : 14 + (i * 68) / Math.max(n - 1, 3));
  if (!n) return idleWire();
  return `<div class="swipe"><div class="wire front" style="--w:${n * 128 + 20}px">${sagLine}${front.map((x, i) => onWire(x, spot(i), poseOf(x), tie(x, small))).join("")}</div></div>`;
}
/* a bird that got its yes is gone, a new one has come; nobody else is disturbed */
function paintWire() {
  const wires = $(".home .wires"),
    html = wires && wireHtml($(".home").dataset.chat);
  if (wires && wires._html !== html) wires.innerHTML = wires._html = html;
}
function downHtml(chat) {
  if (chat !== HOME) return "";
  const back = noWords(),
    asleep = waiting().filter(old).length,
    row = (to, bird, title, line) =>
      `<li><a class="also" href="#/approve/${to}">${pg(bird)}<span><b>${title}</b><br><span class="small soft">${line}</span></span></a></li>`,
    also = [
      back.length && row(back[0].id, "look", noLetter(back.length), "I never wrote the words"),
      asleep && row("all", "sleep", `${asleep} fell asleep waiting`, "Wake the ones that matter"),
    ].filter(Boolean);
  return `${SMALL() && also.length ? `<section class="card alsos"><ul class="rows">${also.join("")}</ul></section>` : ""}${restOfToday()}<div class="bye"><p class="card">That's all. I'll be at the tea stall.</p></div>`;
}
const talkBar = (chat) =>
  `<div class="talkbar">${
    CHAT_ID.test(chat)
      ? `<button class="btn" data-talk="menu" data-chat="${chat}" title="Rename, pin or remove this chat"><span class="tname">${esc(
          chatName(
            chat,
            chatList().find((c) => c.id === chat),
          ),
        )}</span>${icon("chev")}</button>`
      : "<span></span>"
  }<button class="btn not-p" data-talk="canvas" title="Open something beside this chat: your browser, an application, a document, the jobs">${icon("side")}Canvas</button></div>`;

/* the first words: the birds hop up, the page becomes the conversation. Nothing waits for it. */
function startTalking(chat) {
  const root = $(".home.rest");
  if (!root) return;
  const birds = $$(".front .bird", root),
    before = birds.map((bird) => $(".pg", bird).getBoundingClientRect());
  scrollTo(0, 0);
  root.classList.replace("rest", "talk");
  $(".down", root)?.remove();
  $(".hero", root).insertAdjacentHTML("afterend", talkBar(chat));
  history.pushState(null, "", `#/chat/${chat}`);
  lastHash = location.hash;
  lastTop = document.body.dataset.page = "chat";
  nav();
  City.go("chat");
  residents();
  opened(chat);
  if (CALM.matches) return;
  birds.forEach((bird, i) => {
    const el = $(".pg", bird),
      now = el.getBoundingClientRect(),
      was = before[i],
      kind = el.dataset.k;
    if (!now.width) return;
    bird.classList.add("landing");
    become(el, "fly");
    el.animate(
      [
        { transform: `translate(${was.left - now.left}px, ${was.top - now.top}px) scale(${was.height / now.height})`, transformOrigin: "0 0" },
        { transform: "none", transformOrigin: "0 0" },
      ],
      { duration: 440, delay: i * 40, easing: "cubic-bezier(0.77, 0, 0.175, 1)", fill: "backwards" },
    )
      .finished.catch(() => {})
      .then(() => {
        become(el, kind);
        bird.classList.remove("landing");
        if (i === birds.length - 1) twang();
      });
  });
}

/* ---------- a few things to start with, from what is there now ---------- */
function ideas(chat) {
  const say = (words, name = words) => `<button class="btn" data-say="${esc(words)}">${esc(name)}</button>`;
  if (chat !== HOME)
    return starters()
      .slice(0, 3)
      .map((words) => say(words))
      .join("");
  const home_ = chatList().find((c) => c.id === HOME),
    app = forYou().find((x) => isApp(x)),
    job = openJobs().find((one) => one.known.length);
  return [
    (Talk.lines[HOME]?.length || home_?.n) &&
      `<a class="btn" href="#/chat/home">${unread(home_) ? '<i class="dot" aria-label="New"></i>' : ""}Our chat</a>`,
    say("Brief me: what happened since we last talked, and what needs me today?", "Brief me"),
    openJobs().length > 2 && say("Which three jobs first, and why?", "Which three jobs first?"),
    app && `<button class="btn" data-do="together" data-id="${app.id}">Apply to ${esc(cut(nameOf(app), 24))} with me</button>`,
    job && `<button class="btn" data-do="referral" data-id="${job.id}">Ask ${esc(firstOf(job.known[0]))} to refer me</button>`,
  ]
    .filter(Boolean)
    .join("");
}
const HOME_DO = { together: (d) => fillForm(itemById(d.id)) };

/* ---------- the box ---------- */
Object.assign(I, {
  at: '<circle cx="12" cy="12" r="3.500"/><path d="M15.500 8.500V13a2.500 2.500 0 0 0 5 0v-1a8.500 8.500 0 1 0-3.500 6.900"/>',
  slash: '<path d="M15 4 9 20"/>',
  halt: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/>',
  chev: '<path d="m8 10 4 4 4-4"/>',
});
const sendButton = `<button class="btn go sends" aria-label="Send">${icon("up")}</button>`,
  stopButton = `<button type="button" class="btn halt" data-talk="stop" aria-label="Stop" title="Stop (Esc)">${icon("halt")}</button>`;
function composer(chat) {
  const tool = (does, sign, words) =>
    `<button type="button" class="clip" data-box="${does}" aria-label="${words}" title="${words}">${icon(sign)}</button>`;
  return `<div class="ideas">${ideas(chat)}</div><form class="composer" data-chat="${chat}"><span class="perch">${pg("chai", "pal")}</span><div class="offers" role="listbox" hidden></div><div class="above"></div>
    <textarea id="t" rows="1" aria-label="Message" placeholder="${SMALL() || Ask.canvas ? "Message Kabootar" : "Ask, or tell me what to do. @ for a job or person, / for actions"}" enterkeyhint="${matchMedia("(pointer: coarse)").matches ? "enter" : "send"}">${esc(Talk.drafts[chat] || "")}</textarea><input type="file" id="tfile" multiple hidden>
    <div class="boxtools"><button type="button" class="clip" data-talk="clip" aria-label="Attach a file" title="Attach a file">${icon("plus")}</button>${tool("at", "at", "Point at a job, a person or a document")}${tool("slash", "slash", "Actions")}
      <span class="end"><button type="button" class="mode" data-box="mode" aria-haspopup="listbox" title="Which model answers, and how long it thinks"><span>${esc(modeWords())}</span>${icon("chev")}</button>${canHear ? `<button type="button" class="clip" data-talk="hear" aria-pressed="false" aria-label="Speak instead of typing" title="Speak instead of typing">${icon("mic")}</button>` : ""}<span class="go-stop">${isWorking(chat) ? stopButton : ""}${sendButton}</span></span></div></form>`;
}
function setBox(text) {
  const box = $("#t");
  box.value = text;
  box.focus();
  box.setSelectionRange(text.length, text.length);
  box.dispatchEvent(new Event("input", { bubbles: true }));
}
/* as high as what is written in it */
function fitBox(box) {
  if (CSS.supports("field-sizing", "content")) return;
  box.style.height = "auto";
  if (box.value) box.style.height = `${box.scrollHeight + 2}px`;
}

/* what @, / and the model button offer. Offer: {list, i, from}; one of the list: {sign, name, why, pick} */
let OFFER = null;
const NAMED = {}; // chat -> Map of what was picked with @: name -> what it is
const namedIn = (chat, text) => [...(NAMED[chat] || [])].filter(([name]) => text.includes(`@${name}`));
function pickNamed(name, ref) {
  const box = $("#t"),
    at = box.selectionStart,
    before = box.value.slice(0, at).replace(/@[^@\n]*$/, "");
  (NAMED[Talk.at] ??= new Map()).set(name, ref);
  const rest = box.value.slice(at);
  setBox(`${before}@${name} ${rest}`);
}
function namesFor(words, found) {
  const hit = (...texts) => texts.join(" ").toLowerCase().includes(words.toLowerCase()),
    people = new Map(
      [
        ...(found?.people || []).map((p) => [p.name, { id: p.id, why: [p.title, p.company].filter(Boolean).join(", ") }]),
        ...everyItem()
          .filter((x) => x.contact && x.who && !x.who.includes("@"))
          .map((x) => [x.who, { id: x.contact, why: orgOf(x) }]),
      ].filter(([name]) => hit(name)),
    ),
    jobs = [...openJobs().filter((job) => hit(job.title, job.company)), ...(found?.jobs || [])].filter(
      (job, i, all) => all.findIndex((other) => other.id === job.id) === i,
    );
  return [
    ...[...people].slice(0, 4).map(([name, { id, why }]) => ({ sign: "people", name, why, ref: `contact ${id}` })),
    ...D.tracked
      .filter((a) => words && hit(a.title, a.company || ""))
      .slice(0, 2)
      .map((a) => ({
        sign: "applied",
        name: `my application to ${a.company || a.title}`,
        why: `${a.title}, ${STAGE[a.stage].toLowerCase()}`,
        ref: `application ${a.id}, job ${a.job}`,
      })),
    ...jobs.slice(0, 5).map((job) => ({ sign: "jobs", name: `${job.title}, ${job.company}`, why: `Fit ${job.fit}`, ref: `job ${job.id}` })),
    ...Object.values(D.docs)
      .filter((doc) => doc.name && !doc.event && hit(doc.name))
      .slice(0, 3)
      .map((doc) => ({ sign: "docs", name: doc.name, why: "Document", ref: `document ${doc.id}` })),
  ].map((one) => ({ ...one, name: one.name.replace(/[@()\n]/g, " ").trim() }));
}
const ACTIONS = [
  ["brief", "Brief me", "What happened, and what needs you", () => say("Brief me: what happened since we last talked, and what needs me today?")],
  [
    "jobs",
    "Which three jobs first?",
    "The best open ones, and who you know there",
    () => say("Which three jobs first, and why? Say who I know there."),
  ],
  ["apply", "Apply to one with me", "I fill in the form while you watch", () => setBox("Apply with me to @")],
  ["prepare", "Prepare an application", "A resume of its own, the answers, a letter", () => setBox("Prepare my application to @")],
  ["refer", "Find somebody to refer me", "People you know first, then new ones", () => setBox("Find somebody who can refer me to @")],
  ["write", "Write to somebody", "You see the words before they go", () => setBox("Write a message to @")],
  ["resume", "Change my resume", "I show each change, you keep or undo it", () => setBox("Change my resume: ")],
  ["add", "Add a job from a link", "I read it and score it", () => go("#/add")],
  ["interview", "Practise an interview", "Questions they ask there, one at a time", () => setBox("Interview me for @")],
  ["browser", "Open my browser", "Watch me, or do it yourself", () => (WIDE() ? openCanvas("#/browser") : go("#/browser"))],
  ["week", "My week in numbers", "What went out, what came back", () => (WIDE() ? openCanvas("#/week") : go("#/week"))],
];
const modeOffers = () => {
  if (!Models.got) return [];
  const { use, now, usd } = Models.got;
  return [
    ...Object.entries(EFFORT).map(([id, [name, why]]) => ({
      sign: id === use.thinking ? "tick" : "",
      name,
      why,
      pick: () => Models.ask({ thinking: id }).catch((error) => toast(error.message)),
    })),
    { sign: "", name: `${modelName(now.chat)}, by ${brand(now.chat.split("/")[0])}`, why: "Pick another model", pick: () => modelSheet("chat") },
    { sign: "", name: `$${usd.toFixed(2)} of $${use.cap_usd} this month`, why: "Limits, and models for other work", pick: () => go("#/me") },
  ];
};
function offer(kind, words = "", found) {
  const el = $(".offers");
  if (!el) return;
  const list =
    kind === "mode"
      ? modeOffers()
      : kind === "/"
        ? ACTIONS.filter(([id, name]) => `${id} ${name}`.toLowerCase().includes(words.toLowerCase())).map(([, name, why, pick]) => ({
            sign: "slash",
            name,
            why,
            pick: () => (setBox(""), pick()),
          }))
        : kind === "@"
          ? namesFor(words, found).map((one) => ({ ...one, pick: () => pickNamed(one.name, one.ref) }))
          : [];
  OFFER = list.length ? { kind, list, i: 0 } : null;
  el.hidden = !list.length;
  el.classList.toggle("right", kind === "mode");
  el.innerHTML = list
    .map(
      (one, i) =>
        `<button type="button" role="option" data-box="pick" data-i="${i}" aria-selected="${!i}">${one.sign ? icon(one.sign) : '<i class="i"></i>'}<span><b>${esc(one.name)}</b><span class="small">${esc(one.why)}</span></span></button>`,
    )
    .join("");
}
/* people and jobs that aren't in the lists on this page are asked for */
let namesLate;
function offerNames(words) {
  offer("@", words);
  clearTimeout(namesLate);
  if (words.length < 3) return;
  namesLate = setTimeout(async () => {
    const found = await api("find", { words }).catch(() => null),
      box = $("#t");
    if (found && box?.value.slice(0, box.selectionStart).endsWith(`@${words}`)) offer("@", words, found);
  }, 220);
}
const BOX_DO = {
  at: () => setBox(`${$("#t").value.replace(/(\S)$/, "$1 ")}@`),
  slash: () => setBox("/"),
  async mode() {
    if (OFFER?.kind === "mode") return offer();
    if (!Models.got) await Models.ask().catch((error) => toast(error.message));
    offer("mode");
  },
  pick(d) {
    const one = OFFER.list[+d.i];
    offer();
    one.pick();
  },
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-box]");
  if (b) return BOX_DO[b.dataset.box](b.dataset);
  if (OFFER && !e.target.closest(".offers")) offer();
});
document.addEventListener("input", (e) => {
  if (e.target.id !== "t") return;
  fitBox(e.target);
  const before = e.target.value.slice(0, e.target.selectionStart),
    named = before.match(/(?:^|\s)@([^@\n]{0,30})$/)?.[1],
    action = before.match(/^\/(\w*)$/)?.[1];
  if (action !== undefined) offer("/", action);
  else if (named !== undefined && !NAMED[Talk.at]?.has(named.trim())) offerNames(named);
  else if (OFFER) offer();
});
document.addEventListener(
  "keydown",
  (e) => {
    if (e.target.id !== "t") return;
    if (e.key === "Escape") {
      if (OFFER) (offer(), e.stopImmediatePropagation());
      else if (isWorking(Talk.at)) (stop(Talk.at), e.stopImmediatePropagation());
      return;
    }
    if (!OFFER || !["ArrowDown", "ArrowUp", "Enter", "Tab"].includes(e.key) || e.isComposing) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (!e.key.startsWith("Arrow")) return BOX_DO.pick({ i: OFFER.i });
    OFFER.i = (OFFER.i + (e.key === "ArrowDown" ? 1 : -1) + OFFER.list.length) % OFFER.list.length;
    $$(".offers button").forEach((b, i) => {
      b.setAttribute("aria-selected", i === OFFER.i);
      if (i === OFFER.i) b.scrollIntoView({ block: "nearest" });
    });
  },
  true,
);
setTimeout(() => KB.me.state === "ready" && Models.ask().catch(() => {}), 2500);
/* on a phone the list below goes under the box: once it does, only the box itself stays, and nothing shows through it */
addEventListener("scroll", () => $(".home.rest")?.classList.toggle("scrolled", scrollY > 60), { passive: true });
