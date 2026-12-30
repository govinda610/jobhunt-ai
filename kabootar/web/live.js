"use strict";
/* What the bot does and writes, while it does it (kabootar/live.py). The line is open only while a conversation is on screen.
   Where the server has no such line, the slower questions of listen() still say that it works and on what. */
const Live = {
  line: null,
  now: null, // {chats, since, steps, texts}: the piece of work that is going on
  cut: null, // {chat, text, did}: what stood there when they pressed Stop
  did: new Map(), // key of a message of the bot -> {steps, secs} that came before it
};
function followLive() {
  const want = KB.me.state === "ready" && !KB.old && !document.hidden && chatting();
  if (want && !Live.line) {
    Live.line = new EventSource("/api/live");
    Live.line.onmessage = (e) => liveHeard(JSON.parse(e.data));
    Live.line.onerror = () => Live.line?.readyState === EventSource.CLOSED && (Live.line = null); // opened again by the next listen()
  } else if (!want && Live.line) {
    Live.line.close();
    Object.assign(Live, { line: null, now: null });
  }
}
function liveHeard(said) {
  const x = Live.now;
  if (said.at === "news") return void listen();
  if (said.at === "idle") return void (x && liveOver());
  if (said.at === "begin")
    Object.assign(Live, { now: { chats: said.chats, since: said.since, from: said.since, steps: [], texts: new Map() }, cut: null });
  else if (!x) return;
  else if (said.at === "think") x.thinking = true;
  else if (said.at === "step") {
    x.thinking = false;
    const last = x.steps.at(-1);
    if (last?.t === said.step.t) ((last.n += 1), (last.d = said.step.d || last.d));
    else x.steps.push({ ...said.step, n: 1 });
  } else if (said.at === "text") {
    x.thinking = false;
    const had = x.texts.get(said.n)?.text || "";
    x.texts.set(said.n, { ...said, text: had.slice(0, said.from) + said.text });
  } else if (said.at === "end") return void (said.stopped ? liveStopped() : liveOver());
  landLive();
  paintSoon();
}
/* the last words are in the log now: they are read from there, and the live ones go */
async function liveOver() {
  const over = Live.now;
  await listen();
  landLive();
  if (Live.now === over) Live.now = null;
  painted();
}
function liveStopped() {
  const x = Live.now,
    chat = x?.chats[0] || Talk.at;
  if (x)
    Live.cut = { chat, text: [...x.texts.values()].map((said) => said.text).join("\n\n"), did: { steps: x.steps, secs: secsOf(x) }, at: Date.now() };
  Live.now = null;
  Talk.working = [];
  listen();
  painted();
}
const secsOf = (x) => Math.max(1, Math.round((Date.now() - x.from) / 1000));
const sameWords = (a, b) => a.replace(/\s+/g, " ").trim().slice(0, 240) === b.replace(/\s+/g, " ").trim().slice(0, 240);
/* a message that was seen while it was written has arrived in the log: what was done for it is kept with it */
function landLive() {
  const x = Live.now;
  if (!x) return;
  for (const [n, said] of x.texts) {
    if (!said.whole) continue;
    const line = (Talk.lines[said.to] || []).findLast((other) => !other.me && other.at > x.since - 60000 && sameWords(other.t, said.text));
    if (!line) continue;
    x.texts.delete(n);
    if (x.steps.length && !Live.did.has(line.key)) Live.did.set(line.key, { steps: x.steps, secs: secsOf(x) });
    Object.assign(x, { steps: [], from: Date.now() });
  }
}
/* the live work belongs to the chats it began for; words written without being asked, to where they go */
const liveTexts = (chat) =>
  [...(Live.now?.texts.values() || [])].filter((said) => (said.whole ? said.to === chat : Live.now.chats.length === 1 && Live.now.chats[0] === chat));
const liveIn = (chat) => !!Live.now && (Live.now.chats.includes(chat) || liveTexts(chat).length > 0);
const isWorking = (chat) => liveIn(chat) || Talk.working.includes(chat);

/* ---------- on screen ---------- */
const stepsHtml = (steps, now) =>
  steps
    .map((step, i) => {
      const doing = now && i === steps.length - 1;
      return `<li class="${doing ? "now" : ""}">${icon(doing ? "wait" : "tick")}<span>${esc(step.t)}${step.n > 1 ? `, ${step.n} times` : ""}${step.d ? ` <span class="at">${esc(cut(step.d, 60))}</span>` : ""}${doing ? '<span class="wait"></span>' : ""}</span></li>`;
    })
    .join("");
/* folded once the answer is there */
const didHtml = (did) =>
  did?.steps.length
    ? `<details class="did"><summary>${plural(
        did.steps.reduce((sum, step) => sum + step.n, 0),
        "step",
      )} in ${did.secs < 90 ? plural(did.secs, "second") : plural(Math.round(did.secs / 60), "minute")}${icon("chev")}</summary><ul>${stepsHtml(did.steps)}</ul></details>`
    : "";
/* words that are still being written: a link or bold text that isn't finished doesn't show its marks */
function tidyEnd(text) {
  text = text.replace(/\[([^\]\n]*)\]\([^)\n]*$/, "$1").replace(/!?\[([^\]\n]*)$/, "$1");
  if ((text.match(/```/g) || []).length % 2) return `${text}\n\`\`\``;
  if ((text.match(/\*\*/g) || []).length % 2) text = text.endsWith("**") ? text.slice(0, -2) : `${text}**`;
  return text;
}
function liveHtml(chat) {
  const x = Live.now,
    texts = liveTexts(chat).filter((said) => said.text.trim()),
    writing = texts.some((said) => !said.whole),
    steps = x.thinking && !writing ? [...x.steps, { t: "Thinking", n: 1 }] : x.steps;
  const top = steps.length
    ? `<ul class="did">${stepsHtml(steps, !writing)}</ul>`
    : texts.length
      ? ""
      : `<ul class="did">${stepsHtml([{ t: "Thinking", n: 1 }], true)}</ul>`;
  return `<div class="words">${top}${texts.map((said) => `<div class="reply">${rich(said.whole ? said.text : tidyEnd(said.text))}</div>`).join("")}</div>`;
}
const cutHtml = ({ text, did }) =>
  `<div class="words">${didHtml(did)}${text.trim() ? `<div class="reply">${rich(tidyEnd(text))}</div>` : ""}<p class="small stopped">You stopped me here. <button class="link" data-talk="retry">Start again</button></p></div>`;
/* at most once a frame, however fast the words come */
function paintSoon() {
  if (paintSoon.asked) return;
  paintSoon.asked = true;
  requestAnimationFrame(() => {
    paintSoon.asked = false;
    paintReply();
  });
}
/* the last bubble of the conversation on screen */
function paintReply() {
  const convo = $(".convo"),
    lines = $(".lines", convo || undefined);
  if (!convo || !lines) return;
  const chat = convo.dataset.chat,
    stopped = Live.cut?.chat === chat && !Live.now ? Live.cut : null,
    html = liveIn(chat) ? liveHtml(chat) : stopped ? cutHtml(stopped) : "";
  let el = $(".msg.live", lines);
  const say = status(chat),
    line = $(".status", convo);
  if (line._html !== say) line.innerHTML = line._html = say;
  if (!html) return (mateDoes("chai"), el?.remove());
  const end = atEnd();
  if (!el) {
    el = Object.assign(document.createElement("div"), { className: "msg bot live" });
    lines.insertBefore(el, $(".msg.run", lines));
    lines.classList.remove("fresh");
  }
  const last = $(".msg.run", lines); // the form that is open stays below
  if (el.nextElementSibling !== last) lines.insertBefore(el, last);
  if (el._html !== html) el.innerHTML = el._html = html;
  if (end) toBottom(true);
  mateDoes(Live.now ? (liveTexts(chat).length ? "pencil" : "read") : "chai");
}
/* the bird on the box: he reads while I look things up, writes while I write, and has his tea in between */
const mateDoes = (kind) => $$(".pal").forEach((el) => el.classList.contains("out") || become(el, kind));
document.addEventListener("visibilitychange", followLive);
