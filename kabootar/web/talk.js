"use strict";
/* The conversation with the bot: the same one as in Telegram. */
const Talk = { said: [], last: 0, unread: 0, busy: false, stuck: null, awake: true, sending: [] };
const READ = "chat-read";
Talk.read = Number(local(READ) || 0);

function heard({ said, busy, stuck, awake }) {
  Object.assign(Talk, { busy, stuck, awake });
  for (const line of said || []) {
    const at = Talk.said.findIndex((other) => other.key === line.key);
    if (at >= 0) Talk.said[at] = line;
    else Talk.said.push(line);
    Talk.last = Math.max(Talk.last, line.n);
    if (line.me) Talk.sending = Talk.sending.filter((text) => text !== line.t);
  }
  if (!Talk.read && Talk.last) markRead(); // the first time: nothing before now counts as new
  Talk.unread = Talk.said.filter((line) => !line.me && line.n > Talk.read).length;
}
function markRead() {
  Talk.read = Talk.last;
  Talk.unread = 0;
  try {
    localStorage.setItem(`kb.${READ}`, JSON.stringify(Talk.read));
  } catch {
    /* private mode */
  }
}

const beside = () => S.about && innerWidth > 1000;
const ABOUT = /\n\n\(I'm looking at ([^)]*)\)$/;
const aboutJob = () => S.about?.job && D.jobs.find((job) => job.id === S.about.job);
const aboutText = () => (aboutJob() ? `${aboutJob().title}, ${aboutJob().company}` : S.about?.doc ? D.docs[S.about.doc]?.name : "");
const STARTERS = {
  job: ["Is this worth my time?", "What would they ask me?", "Who could put in a word?"],
  doc: ["What is the weakest line?", "What would a recruiter skip?"],
  none: ["Which three jobs first?", "What are you doing now?", "What is waiting for me?"],
};

function chat() {
  const job = aboutJob(),
    what = aboutText(),
    lines = [...Talk.said, ...Talk.sending.map((t) => ({ me: true, t, at: Date.now() }))],
    side = !beside() ? "" : `<section class="beside card" aria-label="${esc(what)}">${job ? jobView(job) : `<div id="embed"></div>`}</section>`;
  const starters = STARTERS[job ? "job" : S.about?.doc ? "doc" : "none"].map((t) => `<button class="btn" data-say="${t}">${t}</button>`).join("");
  $("#main").innerHTML =
    `<div class="talk ${beside() ? "with" : ""}">${side}<div class="conv"><div class="says ${lines.length ? "" : "quiet"}"><div class="in">${lines.length ? talked(lines) : `<div class="hello"><h1>${S.about ? "What about it?" : "Ask me anything. I get around."}</h1><div class="asks">${starters}</div></div>`}</div></div>
    <div class="say"><form id="say">${pg(Talk.busy || Talk.sending.length ? "read" : "chai", "mate")}<div class="field">${S.about ? `<p class="about small"><span>About ${esc(what)}</span><button type="button" class="link" data-do="unabout">Close</button></p>` : ""}<textarea id="t" rows="1" aria-label="Message" placeholder="Type a message">${esc(chat.draft || "")}</textarea></div><button class="btn go">Send</button></form>
      <p class="small doing" role="status">${doing()}</p></div></div></div>`;
  if (beside() && S.about.doc) mountDoc(S.about.doc, $("#embed"));
  const says = $(".says");
  says.scrollTop = says.scrollHeight;
  markRead();
}
function doing() {
  if (!Talk.awake) return "I'm asleep. What you write waits for me.";
  if (Talk.stuck) return esc(cap(Talk.stuck));
  return Talk.busy || Talk.sending.length ? "I'm on it. You can close the app, I'll ring." : "";
}
/* one bubble a line, with the day above the first of each day */
function talked(lines) {
  let before = "";
  return lines
    .map((line) => {
      const on = new Date(line.at).toDateString() === new Date().toDateString() ? "Today" : day(line.at),
        head = on !== before ? `<p class="dayline small">${on}</p>` : "",
        about = line.t.match(ABOUT);
      before = on;
      return `${head}<div class="${line.me ? "me" : "bot"}">${line.me ? bold(line.t.replace(ABOUT, "")) : linked(rich(line.t))}${about ? `<span class="small on">About ${esc(about[1])}</span>` : ""}</div>`;
    })
    .join("");
}
/* the bot writes light markdown: bold, lists, links, code */
function rich(text) {
  return bold(text)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>')
    .replace(
      /(^|[\s(])(https?:\/\/[^\s<)]+)/g,
      (all, lead, url) => `${lead}<a href="${url}" target="_blank" rel="noreferrer">${url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 42)}</a>`,
    )
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/^#{1,4} (.+)$/gm, "<b>$1</b>")
    .replace(/^[-*] /gm, "• ");
}

/* names of companies, jobs and people become links to where they live in the app */
let LINKS, LINKED;
function relink() {
  const all = [
    ...D.jobs.flatMap((job) => job.people.map((p) => [p.name, `#/jobs/${job.id}`])),
    ...D.jobs.map((job) => [job.company, `#/jobs/${job.id}`]).reverse(),
    ...D.jobs.map((job) => [job.title, `#/jobs/${job.id}`]),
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

async function say(text) {
  text = text.trim();
  if (!text) return;
  const about = aboutText(),
    full = about ? `${text}\n\n(I'm looking at ${about.replace(/[()]/g, "")}${S.about.job ? `, job ${S.about.job}` : ""})` : text;
  Talk.sending.push(full);
  chat.draft = "";
  if (!location.hash.startsWith("#/chat")) go("#/chat");
  else chat();
  if (!SMALL()) $("#t")?.focus();
  try {
    await api("say", { text: full });
    listen();
  } catch (error) {
    Talk.sending = Talk.sending.filter((other) => other !== full);
    chat.draft = text;
    if (location.hash.startsWith("#/chat")) chat();
    toast(error.message);
  }
}

/* ---------- keeping up: quickly while chatting, slowly otherwise ---------- */
let listening;
async function listen() {
  clearTimeout(listening);
  const here = location.hash.startsWith("#/chat");
  if (!document.hidden && KB.me.state !== "new") {
    try {
      const before = JSON.stringify([Talk.last, Talk.busy, Talk.stuck, Talk.awake, Talk.sending.length]),
        news = await api(`pulse?after=${Talk.last}`);
      heard(news);
      if (
        (news.stamp !== KB.stamp || news.jobs !== (KB.jobs ??= news.jobs)) &&
        !typing() &&
        !Object.keys(DECIDING).some((id) => itemById(id)?.state !== "proposed" && Date.now() - itemById(id)?.at < 4000)
      ) {
        Object.assign(KB, { stamp: news.stamp, jobs: news.jobs });
        await refresh();
        if (!here) redraw();
      }
      if (JSON.stringify([Talk.last, Talk.busy, Talk.stuck, Talk.awake, Talk.sending.length]) !== before) {
        if (here && location.hash.startsWith("#/chat")) {
          chat.draft = $("#t")?.value;
          const focused = document.activeElement?.id === "t";
          chat();
          if (focused) $("#t").focus();
        } else nav();
      }
    } catch {
      /* offline for a moment: try again later */
    }
  }
  listening = setTimeout(listen, here ? 2500 : 15000);
}
const typing = () => document.activeElement?.matches("input, textarea, select, [contenteditable=true]") || $("#sheet").open || $("ins");
function redraw() {
  const y = scrollY;
  draw();
  scrollTo(0, y);
}
document.addEventListener("visibilitychange", () => document.hidden || listen());
