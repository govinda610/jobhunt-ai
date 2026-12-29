"use strict";
/* The conversations with the bot. "home" is the one that is always there: where it writes on its own, the same as the Telegram chat when
   that is connected. The others are started here. It is one bot with one memory in all of them. Its answers arrive whole, and it can't
   be stopped: Stop only asks it to stop. */
const HOME = "home";
const Talk = {
  lines: {}, // chat -> its lines, oldest first
  last: 0, // the newest line number heard
  whole: {}, // chats whose older lines were all fetched
  sending: [], // {c, t, files, at, failed}: typed here, not heard back yet
  working: [], // chats where the bot is working now
  doing: "", // its step, in words
  busy: false,
  stuck: null,
  awake: true,
  written: "", // changes when the bot edited a document
  meta: load("chats", {}), // {chat: {t: name, pin, gone: line number when removed}}
  read: load("read", null), // {chat: number of the last line read}
  drafts: {},
  files: {}, // chat -> files attached for the next message
  fresh: new Set(), // keys of lines that arrived while the app was open
  heardOnce: false,
};
const LOOKING = /\n\n\(I'm looking at ([^)]*)\)$/;
const CHAT_ID = /^[a-z0-9]{6,14}$/;
const newChat = () => [...crypto.getRandomValues(new Uint8Array(10))].map((n) => "abcdefghijklmnopqrstuvwxyz0123456789"[n % 36]).join("");

/* What was typed and what isn't sent yet stay on this device: a closed app or a lost line must not cost them their words. */
const mineHere = () => `kb.mine.${KB.me.id}`;
function keepWords() {
  try {
    localStorage.setItem(mineHere(), JSON.stringify({ drafts: Talk.drafts, sending: Talk.sending }));
  } catch {
    /* no room, or a private window */
  }
}
(() => {
  try {
    const kept = JSON.parse(localStorage.getItem(mineHere()) || "{}");
    Talk.drafts = kept.drafts || {};
    Talk.sending = (kept.sending || []).map((sent) => ({
      ...sent,
      failed: sent.gone ? "" : sent.failed || "I didn't get to send it",
      offline: !sent.gone,
    }));
  } catch {
    /* nothing kept */
  }
})();
/* the ones that failed because of the line go by themselves once it is back */
const sendAgain = () => Talk.sending.filter((sent) => sent.failed && sent.offline).forEach(again);

/* ---------- what the server says ---------- */
function heard(news) {
  Object.assign(Talk, {
    busy: !!news.busy,
    stuck: news.stuck || null,
    awake: news.awake !== false,
    working: news.chats || [],
    doing: news.doing || "",
    browser: news.browser || null,
  });
  for (const line of news.said || []) add(line, Talk.heardOnce);
  if (!Talk.read) {
    Talk.read = {}; // the first time: nothing before now counts as new
    for (const chat of chatList()) Talk.read[chat.id] = chat.n;
    save("read", Talk.read);
  }
  Talk.read[HOME] ??= Math.max(Talk.read.telegram || 0, Talk.read.main || 0); // it was two chats once
  Talk.heardOnce = true;
}
function add(line, fresh) {
  const list = (Talk.lines[line.c] ??= []),
    at = list.findIndex((other) => other.key === line.key);
  if (at >= 0) list[at] = line;
  else {
    list.push(line);
    if (list.length > 1 && list.at(-2).n > line.n) list.sort((a, b) => a.n - b.n);
    if (fresh && !line.me) Talk.fresh.add(line.key);
  }
  Talk.last = Math.max(Talk.last, line.n);
  if (line.me) {
    const i = Talk.sending.findIndex((s) => s.c === line.c && s.t === line.t);
    if (i >= 0) {
      Talk.sending.splice(i, 1);
      keepWords();
    }
  }
}
/* the older lines of one chat, 60 at a time */
async function older(chat) {
  if (Talk.whole[chat] || chat === "new") return;
  const before = Talk.lines[chat]?.find((line) => line.n)?.n,
    { said } = await api("history", { chat, ...(before ? { before } : {}) });
  said.forEach((line) => add(line, false));
  if (said.length < 60) Talk.whole[chat] = true;
}

/* ---------- the list of chats ---------- */
function chatList() {
  const all = new Map((D.chats || []).map((chat) => [chat.id, { ...chat }]));
  for (const [id, lines] of Object.entries(Talk.lines)) {
    const end = lines.at(-1),
      was = all.get(id);
    if (end && (!was || was.n < end.n))
      all.set(id, { id, n: end.n, at: end.at, last: end.t, me: end.me, first: was?.first || lines.find((line) => line.me)?.t || "" });
  }
  for (const s of Talk.sending) if (!all.has(s.c)) all.set(s.c, { id: s.c, n: 0, at: s.at, last: s.t, me: true, first: s.t });
  if (!all.has(HOME)) all.set(HOME, { id: HOME, n: 0, at: 0, last: "", me: true, first: "" });
  return [...all.values()].sort((a, b) => (b.id === HOME) - (a.id === HOME) || b.at - a.at);
}
const shown = () => chatList().filter((chat) => !(Talk.meta[chat.id]?.gone >= chat.n));
const cut = (text, n) => (text.length > n ? `${text.slice(0, n - 1).trimEnd()}...` : text);
/* a line as a preview: only its words, without the marks of a link, a list or bold text */
const bare = (text = "") =>
  text
    .replace(LOOKING, "")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^\s*(#{1,6}|[-*>]|\d+\.)\s+/gm, "")
    .replace(/\*\*|__|`/g, "")
    .replace(/\s+/g, " ")
    .trim();
function chatName(id, chat) {
  if (id === HOME) return "Kabootar";
  if (Talk.meta[id]?.t) return Talk.meta[id].t;
  const first = bare(chat?.first || Talk.lines[id]?.find((line) => line.me)?.t || "");
  return first ? cut(first, 120) : "New chat"; // the page shortens it where room ends
}
const unread = (chat) => !chat.me && chat.n > (Talk.read?.[chat.id] ?? 0);
const unreadCount = () => shown().filter(unread).length;
function markRead(chat) {
  const n = (Talk.lines[chat] || []).at(-1)?.n || chatList().find((c) => c.id === chat)?.n || 0;
  if (!Talk.read || document.hidden || !atEnd() || (Talk.read[chat] ?? 0) >= n) return;
  Talk.read[chat] = n;
  save("read", Talk.read);
  return true;
}

/* the end of the conversation is in view: only then is its newest line read */
function atEnd() {
  const thread = $(".convo .thread");
  return !thread || !thread.offsetHeight || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 120;
}

/* ---------- saying something ---------- */
/* what the person is looking at goes along, after the words: "(I'm looking at TITLE; job 12; #/jobs/12)" */
const withLook = (text, look) => (look ? `${text}\n\n(I'm looking at ${look.replace(/[()]/g, "")})` : text);
async function send(chat, text, look = "") {
  text = text.trim();
  const files = Talk.files[chat] || [];
  if (!text && !files.length) return;
  const full = withLook(text || "(a file)", text ? look : ""),
    sent = { id: newChat() + Date.now(), c: chat, t: full, files: files.map(({ name, type, url }) => ({ name, type, url })), at: Date.now() };
  Talk.sending.push(sent);
  Talk.files[chat] = [];
  Talk.drafts[chat] = "";
  Talk.used = { chat, at: Date.now() };
  await deliver(sent);
}
/* one message to the server; its name (id) lets the server drop it when it already came */
async function deliver(sent) {
  Object.assign(sent, { failed: "", offline: false });
  keepWords();
  painted();
  try {
    await api("say", { id: sent.id, text: sent.t, chat: sent.c, files: sent.files });
    sent.gone = true;
    listen();
  } catch (error) {
    Object.assign(sent, { failed: error.message, offline: !!error.offline });
  }
  keepWords();
  painted();
}
const again = deliver;
/* the bot can't be stopped from here: this asks it to, in words */
function stop(chat) {
  send(chat, "Stop, please. Leave what you're doing for me and wait.");
  toast("I asked it to stop. It stops at its next step, and says what it had done.");
}
/* a file for the next message: kept where the bot's own channel keeps them */
async function attach(chat, file) {
  if (file.size > 10e6) return toast(`${file.name} is too big: 10 MB is the most.`);
  const list = (Talk.files[chat] ??= []),
    waiting = { name: file.name, type: file.type, loading: true };
  list.push(waiting);
  paintComposer();
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    Object.assign(waiting, await api("attach", { name: file.name, type: file.type, content: btoa(binary) }), { loading: false });
  } catch (error) {
    list.splice(list.indexOf(waiting), 1);
    toast(error.message);
  }
  paintComposer();
}
/* a name for a chat, once the bot first answered in it */
const naming = new Set();
async function nameChat(chat) {
  const lines = Talk.lines[chat] || [];
  if (!CHAT_ID.test(chat) || Talk.meta[chat]?.t || naming.has(chat) || !lines.some((line) => !line.me) || !lines.some((line) => line.me)) return;
  naming.add(chat);
  try {
    const { title } = await api("title", {
      text: lines
        .slice(0, 4)
        .map((line) => `${line.me ? "Person" : "Assistant"}: ${bare(line.t)}`)
        .join("\n"),
    });
    if (title) {
      (Talk.meta[chat] ??= {}).t = title;
      save("chats", Talk.meta);
      painted();
    }
  } catch {
    naming.delete(chat); // tried again on the next answer
  }
}
function chatMeta(chat, change) {
  Talk.meta[chat] = { ...Talk.meta[chat], ...change };
  save("chats", Talk.meta);
}

/* ---------- the lines, as bubbles ---------- */
/* the bot writes light markdown: bold, lists, links, code; a link into the app is a card under the bubble */
const INSIDE = /(?:^|[\s(>])(#\/(?:approve|docs|jobs|people|company|applied|round|offers|week|browser|chat)(?:\/[\w-]+(?:\.[\w-]+)*)?)/g;
function rich(text) {
  const kept = [], // code and tables, put aside while the rest is read
    aside = (html) => `\u0001${kept.push(html) - 1}\u0001`;
  text = text
    .replace(/```[^\n]*\n?([\s\S]*?)```\n?/g, (_, code) => aside(`<pre>${esc(code.trimEnd())}</pre>`))
    .replace(/(?:^\|.*\|[ \t]*(?:\n|$)){2,}/gm, (rows) => aside(table(rows)));
  return bold(text)
    .replace(/\[([^\]]+)\]\((#\/[\w/.-]+)\)/g, '<a href="$2">$1</a>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>')
    .replace(
      /(^|[\s(])(https?:\/\/[^\s<)]+)/g,
      (all, lead, url) => `${lead}<a href="${url}" target="_blank" rel="noreferrer">${url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 42)}</a>`,
    )
    .replace(/(^|[\s(])(#\/(?:approve|docs|jobs|people|company|applied|round|offers|week|browser|chat)(?:\/[\w.-]+)?)/g, '$1<a href="$2">$2</a>')
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/^#{1,4} (.+)$/gm, "<b>$1</b>")
    .replace(/^[-*] /gm, "• ")
    .replace(/(?:^&gt; ?.*(?:\n|$))+/gm, (lines) => `<blockquote>${lines.replace(/^&gt; ?/gm, "").trimEnd()}</blockquote>`)
    .replace(/\u0001(\d+)\u0001/g, (_, i) => kept[i]);
}
/* a markdown table */
function table(rows) {
  const cells = (row) =>
      row
        .trim()
        .replace(/^\||\|$/g, "")
        .split("|"),
    [head, ...rest] = rows
      .trim()
      .split("\n")
      .filter((row) => !/^[\s|:-]+$/.test(row)),
    line = (row, tag) =>
      `<tr>${cells(row)
        .map((cell) => `<${tag}>${bold(cell.trim())}</${tag}>`)
        .join("")}</tr>`;
  return `<div class="tabled"><table><thead>${line(head, "th")}</thead><tbody>${rest.map((row) => line(row, "td")).join("")}</tbody></table></div>`;
}
function placesIn(text) {
  const found = new Set();
  for (const [, hash] of text.replace(/\]\((#\/[^)]+)\)/g, " $1 ").matchAll(INSIDE)) found.add(hash);
  return [...found];
}
/* [what it is, its name, how it stands] of a place in the app, or null */
function placeOf(hash) {
  const [, top, id] = hash.split("/");
  if (top === "approve" && id) {
    const x = itemById(id);
    return x
      ? [kindName(x), titleOf(x), x.state === "proposed" ? (old(x) ? "Fell asleep" : "Waiting for your yes") : stateOf(x)]
      : ["Request", "Gone, or replaced by a newer one", ""];
  }
  if (top === "docs" && id) return D.docs[id] ? ["Document", D.docs[id].name, "Open it beside the chat"] : null;
  if (top === "jobs" && id) {
    const job = jobById(id);
    return job ? ["Job", `${job.title}, ${job.company}`, `Fit ${job.fit} out of 100`] : null;
  }
  if (["applied", "round"].includes(top) && id) {
    const a = D.tracked.find((x) => String(x.id) === id);
    return a
      ? [top === "round" ? "Interview" : "Application", `${a.title}, ${a.company || "company not known"}`, nextWords(a) || STAGE[a.stage]]
      : null;
  }
  if (top === "company" && id)
    return ["Company", D.jobs.find((job) => String(job.companyId) === id)?.company || COMPANY.get(id)?.name || "What I know about them", ""];
  if (top === "week") return ["Your week", "What went out and what came back", "And what I'd change"];
  if (top === "offers") return ["Offers", "Side by side", "In hand a month, and the days that matter"];
  if (top === "people") return ["People", "Who to write to next", "And who posted an opening"];
  if (top === "browser") return ["Browser", "Your browser", "See it live, click and type in it"];
  return null;
}
const cardsOf = (text) =>
  placesIn(text)
    .map((hash) => [hash, placeOf(hash)])
    .filter(([, place]) => place)
    .map(
      ([hash, [kind, name, how]]) =>
        `<a class="thing" href="${hash}"><span class="small">${esc(kind)}</span><b>${esc(name)}</b>${how ? `<span class="small">${esc(how)}</span>` : ""}</a>`,
    )
    .join("");
/* the files of a line: a picture is shown, sound is played, anything else opens with a tap */
const filesOf = (line) =>
  line.files?.length
    ? `<span class="att">${line.files
        .map(({ name, type = "" }, i) => {
          const url = `/api/chatfile?line=${line.n}&n=${i}`,
            words = `${icon("clip")}${esc(name)}`;
          if (!line.n) return `<span>${words}</span>`; // still on its way
          if (/^image\/(png|jpe?g|webp|gif)$/.test(type))
            return `<button class="pic" data-talk="file" data-url="${url}" data-name="${esc(name)}" data-type="${esc(type)}"><img src="${url}" alt="${esc(name)}" loading="lazy"></button>`;
          if (/^audio\//.test(type)) return `<audio controls preload="none" src="${url}" aria-label="${esc(name)}"></audio>`;
          return `<button data-talk="file" data-url="${url}" data-name="${esc(name)}" data-type="${esc(type)}">${words}</button>`;
        })
        .join("")}</span>`
    : "";
/* a request in the conversation, where it was asked: its exact words, and the yes */
function askCard(x) {
  const open = x.state === "proposed" && !old(x),
    text = isApp(x) ? "" : textOf(x),
    why = isApp(x) ? "" : blocker(x),
    to = `#/approve/${x.id}`,
    lacks = isApp(x) && open ? gaps(x).length : 0,
    form = isApp(x) && x.form.length ? `${plural(x.form.length, "answer")} and the resume${lacks ? `. ${plural(lacks, "answer")} missing` : ""}` : "";
  const buttons = !open
    ? `<a class="btn" href="${to}">${old(x) ? "See it" : "Open"}</a>`
    : ready(x) === 1 && !why
      ? `<button class="btn go" data-do="yeshere" data-id="${x.id}">${x.kind === "other" ? verb(x) : "Send"}</button><button class="btn" data-do="nohere" data-id="${x.id}">Skip</button><a class="btn bare" href="${to}">Change it</a>`
      : `<a class="btn go" href="${to}">${isApp(x) ? "Read it" : "Open it"}</a><button class="btn" data-do="nohere" data-id="${x.id}">Skip</button>`;
  return `<div class="msg bot req" data-key="ask-${x.id}"><div class="words"><span class="small soft">${kindName(x)}${open ? "" : `, ${old(x) && x.state === "proposed" ? "ran out of time" : stateOf(x).toLowerCase()}`}</span><b>${esc(isApp(x) ? titleOf(x) : nameOf(x))}</b>${x.reason ? `<p>${esc(x.reason)}</p>` : ""}${text ? `<blockquote>${esc(text)}</blockquote>` : ""}${form ? `<p class="small soft">${form}</p>` : ""}${open && why ? `<p class="small">${esc(why)}</p>` : ""}<div class="row">${buttons}</div></div></div>`;
}

const timeOf = (line) => `<time class="small">${clock(line.at)}</time>`;
function bubble(line, chat, lastBot) {
  const looking = line.t.match(LOOKING)?.[1].split(";")[0],
    text = line.t.replace(LOOKING, ""),
    key = esc(line.key || "");
  if (line.me) {
    const late = line.failed
      ? `<span class="small fail">Didn't go: ${esc(line.failed)} <button class="link" data-talk="again" data-key="${key}">Try again</button></span>`
      : "";
    return `<div class="msg me ${line.n ? "" : "going"}" data-key="${key}">${text === "(a file)" && line.files?.length ? "" : `<div class="words">${rich(text)}</div>`}${filesOf(line)}${looking ? `<span class="on small">About ${esc(looking)}</span>` : ""}${late}
      <span class="msgacts">${timeOf(line)}<button data-talk="copy" data-key="${key}">Copy</button><button data-talk="edit" data-key="${key}">Edit and send again</button></span></div>`;
  }
  return `<div class="msg bot" data-key="${key}"><div class="words">${linked(rich(text))}</div>${filesOf(line)}${cardsOf(text)}
    <span class="msgacts">${timeOf(line)}<button data-talk="answer" data-key="${key}">Reply</button><button data-talk="copy" data-key="${key}">Copy</button>${lastBot ? `<button data-talk="retry" data-chat="${chat}">Ask again</button>` : ""}</span></div>`;
}
function linesOf(chat) {
  const lines = [...(Talk.lines[chat] || []), ...Talk.sending.filter((s) => s.c === chat).map((s) => ({ ...s, me: true, key: `s${s.at}` }))],
    lastBot = lines.findLast((line) => !line.me);
  if (chat === HOME) {
    const from = Talk.whole[HOME] ? 0 : (lines[0]?.at ?? Date.now()); // a request stands among the lines of its day
    lines.push(...D.items.filter((x) => x.asked >= from && x.state !== "expired").map((x) => ({ at: x.asked, ask: x })));
    lines.sort((a, b) => a.at - b.at);
  }
  let before = "";
  return lines
    .map((line) => {
      const on = new Date(line.at).toDateString() === new Date().toDateString() ? "Today" : day(line.at),
        head = on !== before ? `<p class="dayline small">${on}</p>` : "";
      before = on;
      return head + (line.ask ? askCard(line.ask) : bubble(line, chat, line === lastBot));
    })
    .join("");
}
/* what the bot is doing in this chat right now */
function status(chat) {
  const mine = Talk.sending.some((s) => s.c === chat && !s.failed);
  if (!Talk.awake && (mine || chat === Talk.at)) return `${pg("sleep")}<span>I'm asleep. What you write waits for me.</span>`;
  if (Talk.stuck && (mine || Talk.working.includes(chat))) return `${pg("look")}<span>${esc(cap(Talk.stuck))}</span>`;
  if (Talk.working.includes(chat) && botBrowses())
    return `${pg("look")}<span>${doingThere()}</span><a class="btn" href="#/browser">Watch</a><button class="btn" data-drive="take">Take control</button>`;
  if (Talk.working.includes(chat)) return `${pg("read")}<span>${esc(Talk.doing || "Thinking")}<span class="wait"></span></span>`;
  if (mine)
    return `${pg("letter")}<span>${Talk.sending.some((s) => s.c === chat && !s.failed && !s.gone) ? "Sending" : "Sent. I pick it up in a moment"}<span class="wait"></span></span>`;
  return "";
}
const isWorking = (chat) => Talk.working.includes(chat) || Talk.sending.some((s) => s.c === chat && !s.failed);

/* names of companies, jobs and people become links to where they live in the app */
let LINKS, LINKED;
function relink() {
  const all = [
    ...D.jobs.flatMap((job) => job.known.map((name) => [name, `#/jobs/${job.id}`])),
    ...D.jobs.map((job) => [job.company, `#/jobs/${job.id}`]).reverse(),
    ...D.jobs.filter((job) => D.jobs.every((other) => other === job || other.title !== job.title)).map((job) => [job.title, `#/jobs/${job.id}`]),
    ...waiting()
      .filter((m) => m.who && !m.who.includes("@"))
      .map((m) => [m.who, `#/approve/${m.id}`]),
  ];
  LINKS = new Map(all.filter(([name]) => name?.length > 3).map(([name, to]) => [esc(name), to]));
  const names = [...LINKS.keys()].sort((a, b) => b.length - a.length).map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  LINKED = names.length ? new RegExp(`(?<![\\w>/])(${names.join("|")})(?![\\w<])`, "g") : null;
}
function linked(html) {
  if (!LINKED) return html;
  const used = new Set();
  return html
    .split(/(<a .*?<\/a>)/)
    .map((part) =>
      part.startsWith("<a ")
        ? part
        : part.replace(LINKED, (name) => (used.has(name) ? name : (used.add(name), `<a href="${LINKS.get(name)}">${name}</a>`))),
    )
    .join("");
}

/* ---------- keeping up: quickly while a chat is open, slowly otherwise ---------- */
let listening;
const chatting = () => !!(Talk.at && (Ask.open || location.hash.startsWith("#/chat")));
async function listen() {
  clearTimeout(listening);
  if (!document.hidden && KB.me.state !== "new") {
    try {
      if (KB.old) await arrived(await api("all"));
      const before = JSON.stringify([Talk.last, Talk.working, Talk.doing, Talk.busy, Talk.stuck, Talk.awake, Talk.sending.length]),
        news = await api(`pulse?after=${Talk.last}${chatting() ? "&here=1" : ""}`);
      const first = !Talk.heardOnce;
      heard(news);
      if (first && !typing() && ["", "#/today"].includes(location.hash)) redraw(); // what I last said stands on Today (latest)
      watchSignIn();
      const written = news.written && news.written !== Talk.written;
      Talk.written = news.written || "";
      if ((written || news.stamp !== KB.stamp || news.jobs !== (KB.jobsAt ??= news.jobs)) && !typing() && !deciding()) {
        Object.assign(KB, { stamp: news.stamp, jobsAt: news.jobs });
        await caughtUp();
      }
      if (JSON.stringify([Talk.last, Talk.working, Talk.doing, Talk.busy, Talk.stuck, Talk.awake, Talk.sending.length]) !== before) painted();
    } catch {
      /* offline for a moment: try again later */
    }
  }
  paintLive();
  const leaving = D.items?.some((x) => x.state === "approved" && !x.stuck && Date.now() - x.yesAt < 6e5);
  listening = setTimeout(listen, chatting() || leaving || botBrowses() ? 2500 : 15000);
}
const deciding = () => Object.keys(DECIDING).some((id) => itemById(id)?.state !== "proposed" && Date.now() - itemById(id)?.at < 4000);
/* the box where a message is written doesn't count: what was sent must still come back */
const typing = () =>
  (document.activeElement?.matches("input, textarea, select, [contenteditable=true]") && !document.activeElement.closest(".composer")) ||
  $("#sheet").open ||
  !getSelection().isCollapsed ||
  $("ins");
/* the last known page was shown (boot.js), and here is the newest. What is remembered was read from what was kept: when another
   device changed it since, the app starts again with the new, once nobody is typing. */
async function arrived(all) {
  if (!KB.old) return;
  if (typing()) return setTimeout(() => arrived(all), 1000);
  const same = (key) => JSON.stringify(all.state[key]) === JSON.stringify(KB.was[key]);
  if (all.newer || !Object.keys({ ...all.state, ...KB.was }).every(same)) {
    await Last.at;
    if (!all.newer) sessionStorage.setItem("kb.again", "1");
    return location.reload();
  }
  KB.old = false;
  Reach.reached(true);
  for (const key of [...pending.keys()]) keepNow(key);
  await caughtUp(all);
}
/* something changed on the server: fetch it all, then show what the bot changed on the page that is open */
async function caughtUp(all) {
  const request = location.hash.match(/^#\/approve\/(\d+)$/)?.[1],
    before = request && itemById(request);
  await refresh(all);
  if (location.hash.startsWith("#/chat")) return painted();
  if (onJobs()) return (jobsAgain(), nav(), painted()); // nothing on these two moves under the person's eyes
  if ($(".folk")) return (peopleAgain(), nav(), painted());
  if (before && itemById(request)?.state !== "proposed" && followNewer(before)) return;
  redraw(); // a document the bot changed shows its change as it is drawn (mountDoc)
  painted();
}
function redraw() {
  const y = scrollY;
  draw();
  scrollTo(0, y);
}
document.addEventListener("visibilitychange", () => document.hidden || listen());
