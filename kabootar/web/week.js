"use strict";
/* The last seven days, counted from the records (jh/week.py, the applications, the requests), never written by a model. Below five
   of a kind it says "too few to say". */
let WEEK = null;
const TOO_FEW = 5,
  WEEK_MS = 7 * 864e5;
const weekPage = () => fetchedPage("#/week", WEEK, async () => (WEEK = await api("week", {})), paintWeek, "I can't count right now");
const within = (at, from, to = Date.now()) => Date.parse(at) >= from && Date.parse(at) < to;
const LETTERS = ["message", "first_message_known", "referral_ask", "email_send", "negotiate"];
const flown = () => D.items.filter((x) => x.state === "done" && !isApp(x));

/* ---------- what went out ---------- */
function wentOut() {
  const start = Date.now() - WEEK_MS,
    all = applications().filter((a) => a.sentAt),
    apps = all.filter((a) => within(a.sentAt, start)).sort((a, b) => Date.parse(b.sentAt) - Date.parse(a.sentAt)),
    earlier = all.filter((a) => within(a.sentAt, start - WEEK_MS, start)).length,
    letters = flown().filter((x) => LETTERS.includes(x.what) && x.at >= start).length,
    connects = flown().filter((x) => x.what === "connect" && x.at >= start).length;
  const yours = apps.filter((a) => a.by === "person").length,
    who = !apps.length
      ? ""
      : yours
        ? yours === apps.length
          ? "All sent by you. "
          : `${apps.length - yours} by me, ${yours} by you. `
        : "All sent by me. ";
  return `<section><h2>What went out</h2><div class="sums">${sum(apps.length, "application")}${sum(letters, "message")}${sum(connects, "request to connect", "requests to connect")}</div>
    <p class="soft">${who}The week before it was ${plural(earlier, "application")}.</p>
    ${
      apps.length
        ? `<ul class="rows">${apps
            .slice(0, 6)
            .map(
              (a) =>
                `<li class="it"><a href="${wayTo(a)}">${esc(a.title)}${a.company ? `, ${esc(a.company)}` : ""}</a><span class="small soft">${day(a.sentAt)}</span></li>`,
            )
            .join("")}</ul>${apps.length > 6 ? `<p class="small soft">And ${apps.length - 6} more in <a href="#/applied">Applications</a>.</p>` : ""}`
        : ""
    }</section>`;
}
const sum = (n, one, many = `${one}s`) => `<p><b>${n}</b><span>${n === 1 ? one : many}</span></p>`;

/* ---------- what came back ---------- */
function cameBack(w) {
  const rows = [
    ...w.back.map((e) => [
      e.at,
      `<a href="#/applied/${e.app}">${esc(e.company || e.title)}</a>`,
      happened(e) + (e.when ? `, ${{ offer: "answer by ", assessment: "due " }[e.stage] || ""}${dayName(e.when)}` : ""),
    ]),
    ...w.replies.map((r) => [r.at, personLink(r.contact, r.name), "Wrote back to you"]),
  ].sort((a, b) => Date.parse(b[0]) - Date.parse(a[0]));
  return `<section><h2>What came back</h2>${rows.length ? `<ul class="rows">${rows.map(([at, who, what]) => `<li class="it"><div><b>${who}</b><p class="small">${what}</p></div><span class="small soft">${day(at)}</span></li>`).join("")}</ul>` : `<p>Nothing this week.</p>`}</section>`;
}

/* ---------- what is stuck, and since when ---------- */
function stuck() {
  const rows = [],
    waits = live().sort((a, b) => a.asked - b.asked),
    asleep = waiting().length - waits.length,
    all = applications();
  if (waits.length)
    rows.push([
      waits[0].asked,
      `${plural(waits.length, "thing")} ${waits.length === 1 ? "waits" : "wait"} for your yes${asleep ? `, ${asleep} more fell asleep` : ""}`,
      `<a class="btn" href="#/approve/all">Read them</a>`,
    ]);
  for (const a of all.filter((x) => x.next?.what === "how_was_it"))
    rows.push([Date.parse(a.next.at), `You haven't told me how it went at ${esc(a.company || a.title)}`, stepButton(a)]);
  const quiet = all.filter((a) => a.quiet === "quiet").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  for (const a of quiet.slice(0, 5))
    rows.push([
      Date.parse(a.at),
      `<a href="${wayTo(a)}">${esc(a.company || a.title)}</a> went quiet`,
      `<button class="btn" data-do="appnudge" data-id="${a.id}">Write to them</button>`,
    ]);
  return `<section><h2>What is stuck</h2>${rows.length ? `<ul class="rows">${rows.map(([since, what, button]) => `<li class="it"><div><b>${what}</b><p class="small soft">Since ${day(since)}, ${plural(Math.max(1, Math.round((Date.now() - since) / 864e5)), "day")}</p></div>${button}</li>`).join("")}</ul>${quiet.length > 5 ? `<p class="small soft">And ${quiet.length - 5} more went quiet.</p>` : ""}` : `<p>Nothing. Everything moves.</p>`}</section>`;
}

/* ---------- where jobs came from ---------- */
function cameFromWhere(w) {
  const rows = w.sources.slice(0, 8),
    most = Math.max(1, ...rows.map((r) => r.fits)),
    n = (x) => x.toLocaleString("en-IN");
  return `<section><h2>Where jobs came from</h2>${w.found ? `<p>I looked at <b>${n(w.found)}</b> new jobs. <b>${n(w.fits)}</b> fit you well enough to read.</p><ul class="bars">${rows.map((r) => `<li><span>${esc(r.name)}</span><i style="width:${(r.fits * 100) / most}%"></i><span class="small"><b>${n(r.fits)}</b> <span class="soft">of ${n(r.found)}</span></span></li>`).join("")}</ul>` : `<p>I found no new jobs this week.</p>`}</section>`;
}

/* ---------- which kind of approach gets answers: the last 90 days ---------- */
function answersBy(w) {
  const since = Date.now() - 90 * 864e5,
    apps = applications().filter((a) => a.sentAt && Date.parse(a.sentAt) >= since),
    letters = flown().filter((x) => LETTERS.includes(x.what) && x.at >= since),
    wrote = (a) => letters.some((x) => x.job?.id === a.job || x.target === `app:${a.id}`),
    people = letters.filter((x) => x.contact),
    wroteBack = (x) => w.answered_by[x.contact] && Date.parse(w.answered_by[x.contact]) > x.at;
  const kinds = [
    ["Applying, and writing to someone there", apps.filter(wrote), (a) => a.answeredAt],
    ["Applying only, sent by me", apps.filter((a) => !wrote(a) && a.by !== "person"), (a) => a.answeredAt],
    ["Applying only, sent by you", apps.filter((a) => !wrote(a) && a.by === "person"), (a) => a.answeredAt],
    ["Writing to people you know", people.filter((x) => x.known !== null), wroteBack],
    ["Writing to people you don't know", people.filter((x) => x.known === null), wroteBack],
  ].filter(([, list]) => list.length);
  if (!kinds.length) return "";
  return `<section><h2>What gets answers</h2><p class="soft">The last 90 days. A no counts as an answer.</p><ul class="bars kinds">${kinds
    .map(([name, list, answered]) => {
      const yes = list.filter(answered).length,
        few = list.length < TOO_FEW;
      return `<li><span>${name}</span>${few ? "" : `<i style="width:${(yes * 100) / list.length}%"></i>`}<span class="small">${few ? `<span class="soft">${yes} of ${list.length}, too few to say</span>` : `<b>${yes}</b> <span class="soft">of ${list.length} answered</span>`}</span></li>`;
    })
    .join("")}</ul></section>`;
}

/* ---------- my proposals, answered in the chat ---------- */
const proposalSaid = (p) => ["yes", "no"].find((word) => load("asked", {})[`${word}:${p.id}`]);
function proposalRows(w) {
  if (!w.proposals.length) return "";
  return `<section class="proposals"><h2>${w.proposals.length === 1 ? "One thing I'd change" : "Two things I'd change"}</h2><ul class="rows">${w.proposals
    .map((p) => {
      const said = proposalSaid(p);
      return `<li class="it"><div><b>${esc(p.ask)}</b>${p.why ? `<p class="small">${esc(p.why)}</p>` : ""}</div>${said ? `<span class="soft">You said ${said}</span>` : `<div class="row"><button class="btn go" data-do="proposal" data-id="${p.id}" data-word="yes">Yes</button><button class="btn" data-do="proposal" data-id="${p.id}" data-word="no">No</button></div>`}</li>`;
    })
    .join("")}</ul></section>`;
}

function paintWeek(w) {
  $("#main").innerHTML =
    `<div class="wrap track one week"><section class="card">${wayBack("#/applied")}<h1>Your week</h1><p class="soft">${day(w.since)} to ${day(w.until)}. I count these from my records.</p>
    ${proposalRows(w)}<div class="pairs">${wentOut()}${cameBack(w)}${stuck()}${cameFromWhere(w)}</div>${answersBy(w)}</section></div>`;
}
/* on Today, on Sundays */
const weekCard = () =>
  new Date().getDay() === 0
    ? `<section class="card coming"><div class="between"><h2>Your week</h2><a class="btn" href="#/week">Look back at it</a></div><p>What went out, what came back, and what I'd change.</p></section>`
    : "";
const WEEK_DO = {
  proposal(d) {
    const p = WEEK.proposals.find((x) => x.id === d.id);
    save("asked", { ...load("asked", {}), [`${d.word}:${p.id}`]: Date.now() });
    paintWeek(WEEK);
    say(d.word === "yes" ? `Yes, do it: ${p.ask}` : `No, leave it as it is: ${p.ask}`);
  },
};
