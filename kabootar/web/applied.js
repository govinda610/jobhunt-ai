"use strict";
/* How the applications are going: what needs the person first, then each stage, what is over folded away. A stage is known from
   their mail, a portal, me or the person, and says so; the person corrects it in two taps. */
const STAGE = {
  yes: "Waiting for your yes",
  preparing: "Preparing",
  flying: "On its way",
  applied: "Applied",
  seen: "Seen by them",
  screening: "Screening",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  accepted: "Accepted",
  rejected: "Rejected",
  ghosted: "Gone quiet",
  withdrawn: "Withdrawn",
};
const HAPPENED = {
  preparing: "Not finished yet",
  applied: "Sent",
  seen: "They opened it",
  screening: "They want to talk first",
  assessment: "They sent a test",
  interview: "They invited you to an interview",
  offer: "They made an offer",
  accepted: "You accepted",
  rejected: "They said no",
  ghosted: "They went quiet",
  withdrawn: "You withdrew",
  reply: "They wrote back",
  interview_invite: "They invited you to an interview",
  rejection: "They said no",
};
const ASK_WHEN = { screening: "When is the call?", interview: "When is it?", assessment: "When is it due?", offer: "Until when does it stand?" };
const KNOWN_FROM = { mail: "from their email", portal: "from their site", person: "from you", agent: "from me" };
const OVER = ["accepted", "rejected", "withdrawn", "ghosted"];
const SOON_DAYS = 7;

/* ---------- days and hours. Midnight UTC is a day nobody named an hour for ---------- */
const wholeDay = (at) => at.endsWith("T00:00:00Z");
const asDate = (at) => (wholeDay(at) ? new Date(`${at.slice(0, 10)}T00:00:00`) : new Date(at));
const daysTo = (at) => Math.round((new Date(asDate(at)).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5);
function dayName(at) {
  const n = daysTo(at),
    date = asDate(at);
  const name =
    { "-1": "yesterday", 0: "today", 1: "tomorrow" }[n] || date.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
  return wholeDay(at) ? name : `${name}, ${clock(date)}`;
}
const agoIn = (at) => ago(at).replace(/^(Just|Today)/, (word) => word.toLowerCase()); // in the middle of a sentence
const longAgo = (at) => {
  const date = new Date(at);
  return date.getFullYear() === new Date().getFullYear() || Date.now() - date < 120 * 864e5 ? day(date) : `${day(date)} ${date.getFullYear()}`;
};

/* ---------- which applications there are, and where each stands ---------- */
/* the application's record, joined with the request that waits in Approve for the same job */
function applications() {
  const known = new Set(D.tracked.map((a) => a.job));
  const unrecorded = D.items
    .filter((x) => isApp(x) && x.state !== "rejected" && x.job && !known.has(x.job.id) && known.add(x.job.id))
    .map((x) => ({
      id: null,
      job: x.job.id,
      title: x.job.title,
      company: x.job.company,
      stage: "preparing",
      at: new Date(x.at).toISOString(),
      last: null,
      next: null,
    }));
  return [...D.tracked, ...unrecorded].map(withRequest).filter(Boolean);
}
function withRequest(a) {
  if (a.stage !== "preparing") return a;
  const x = D.apps.get(a.job)?.[0],
    stale = Date.now() - Date.parse(a.at) > 21 * 864e5;
  if (!x) return stale ? { ...a, quiet: "past" } : a;
  if (x.state === "rejected") return null; // they skipped it: Everything I carried has it
  if (x.state === "proposed") return { ...a, stage: "yes", request: x };
  return { ...a, stage: x.state === "done" ? "applied" : "flying", sentAt: new Date(x.at).toISOString(), by: a.by || "agent", request: x };
}
const isOver = (a) => OVER.includes(a.stage) || a.quiet === "past";
/* only the person can take the next step */
const needsThem = (a) =>
  !isOver(a) &&
  (["yes", "offer", "assessment"].includes(a.stage) ||
    a.next?.what === "how_was_it" ||
    (a.next?.what === "interview" && daysTo(a.next.at) <= SOON_DAYS));
/* the sooner its date the higher; a request that fell asleep comes last */
const urgency = (a) => (a.request && old(a.request) ? 9e15 : a.next ? asDate(a.next.at).getTime() : a.stage === "offer" ? 0 : 8e15);
const GROUPS = [
  ["Needs you", needsThem],
  ["Interview", (a) => a.stage === "interview"],
  ["Screening", (a) => a.stage === "screening"],
  ["Seen by them", (a) => a.stage === "seen"],
  ["Applied, no answer yet", (a) => ["applied", "flying"].includes(a.stage)],
  ["I'm preparing these", (a) => a.stage === "preparing"],
];
/* [name, applications] of each group with something in it; an application is in one group only */
function grouped(all) {
  let left = all.filter((a) => !isOver(a));
  const take_ = (fits) => {
    const rows = left.filter(fits);
    left = left.filter((a) => !fits(a));
    return rows;
  };
  const first = ["Needs you", take_(needsThem).sort((a, b) => urgency(a) - urgency(b))],
    quiet = ["Gone quiet?", take_((a) => a.quiet === "quiet")];
  return [first, ...GROUPS.slice(1).map(([name, fits]) => [name, take_(fits)]), quiet].filter(([, rows]) => rows.length);
}

/* ---------- one application in words ---------- */
function nextWords(a) {
  if (a.stage === "yes") return old(a.request) ? "It fell asleep waiting for you" : "Read it and say yes";
  if (a.stage === "flying") return "On its way";
  if (a.stage === "preparing" && a.last?.stage === "preparing" && a.last.from === "mail") return "They want you to finish it";
  const n = a.next;
  if (!n)
    return a.stage === "assessment"
      ? "A test to do"
      : a.stage === "offer"
        ? "An offer to answer"
        : a.quiet === "quiet"
          ? `Silent since ${day(a.at)}`
          : "";
  const when = dayName(n.at),
    late = daysTo(n.at) < 0;
  return {
    interview: `${a.stage === "screening" ? "Call" : "Interview"} ${when}`,
    how_was_it: `Your ${a.stage === "screening" ? "call" : "interview"} was ${when}`,
    assessment: late ? `The test was due ${when}` : `Test due ${when}`,
    offer: late ? `The offer ran out ${when}` : `Answer the offer by ${when}`,
    follow_up: late || daysTo(n.at) === 0 ? "I'm about to follow up" : `I follow up ${when.replace(/, \d+:.*/, "")}`,
  }[n.what];
}
const sentWords = (a) => (a.sentAt ? `Sent ${a.by === "person" ? "by you" : "by me"} ${longAgo(a.sentAt)}` : "Not sent yet");
const happened = (item) =>
  (item.talk ? `Round ${item.talk.round}: ${WENT[item.talk.went].toLowerCase()}` : "") ||
  HAPPENED[item.stage] ||
  HAPPENED[item.kind] ||
  cap(item.kind.replace(/_/g, " "));
const lastWords = (a) =>
  a.last && !["applied", "preparing"].includes(a.last.stage) ? `${happened(a.last)}, ${longAgo(a.last.at)}, ${KNOWN_FROM[a.last.from]}` : "";
/* a stage I read out of a mail or a page is my reading, until the person says otherwise */
const isGuess = (a) => a.undo && ["mail", "portal"].includes(a.last?.from) && Date.now() - Date.parse(a.last.at) < 14 * 864e5;
const wayTo = (a) => (a.stage === "yes" ? `#/approve/${a.request.id}` : a.id ? `#/applied/${a.id}` : `#/approve/${a.request.id}`);
/* the stage, where the words about what comes next don't say it already */
const stageMark = (a, next) =>
  !next || a.quiet || a.next?.what === "follow_up"
    ? `<i class="stage">${a.quiet === "past" && a.stage !== "preparing" ? "No answer" : STAGE[a.stage]}</i>`
    : "";
function appRow(a, showStage) {
  const next = nextWords(a),
    company = a.company || "Company not known yet";
  return `<li class="app"><a class="appline" href="${wayTo(a)}"><span class="box ${colour(company)}" aria-hidden="true">${esc(initials(company))}</span>
      <span class="what"><b>${esc(a.title)}</b><span class="soft">${esc(company)}</span></span>
      <span class="how">${showStage ? stageMark(a, next) : ""}${next ? `<b class="${needsThem(a) ? "due" : ""}">${next}</b>` : ""}</span>
      <span class="small soft when">${[sentWords(a), lastWords(a)].filter(Boolean).join(". ")}</span></a>
    ${rowButtons(a)}</li>`;
}
function rowButtons(a) {
  const buttons = [];
  if (stepButton(a) && needsThem(a)) buttons.push(stepButton(a));
  if (a.quiet === "quiet" && !needsThem(a))
    buttons.push(
      `<button class="btn" data-do="appnudge" data-id="${a.id}">Write to them</button>`,
      `<button class="btn" data-do="appquiet" data-id="${a.id}">Let it go</button>`,
    );
  if (isGuess(a))
    buttons.push(
      `<span class="small soft">My guess from ${a.last.from === "mail" ? "their email" : "their site"}.</span><button class="link small" data-do="appundo" data-event="${a.undo}">That's wrong</button>`,
    );
  return buttons.length ? `<div class="row small-acts">${buttons.join("")}</div>` : "";
}
/* the last 30 days in one honest sentence: only what was sent in them is counted */
function monthWords(all) {
  const sent = all.filter((a) => a.sentAt && Date.now() - Date.parse(a.sentAt) < 30 * 864e5),
    answered = sent.filter((a) => a.answeredAt),
    no = answered.filter((a) => a.stage === "rejected").length,
    talks = sent.filter((a) => a.interviewedAt).length;
  if (!sent.length) return "Nothing went out in the last 30 days.";
  const nos = no ? (no === answered.length ? ` (${no === 1 ? "a no" : "all of them a no"})` : ` (${no} of them a no)`) : "";
  return `In the last 30 days <b>${sent.length}</b> went out. <b>${answered.length}</b> got an answer${nos}, <b>${talks}</b> led to an interview.`;
}

/* ---------- the page ---------- */
const A = { q: "", all: new Set(), past: false };
const MOST_IN_GROUP = 8;
function applied_() {
  const every = applications(),
    words = A.q.toLowerCase().split(/\s+/).filter(Boolean),
    all = every.filter((a) => words.every((w) => `${a.title} ${a.company || ""}`.toLowerCase().includes(w))),
    over = all.filter(isOver).sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
  const group = ([name, rows]) => {
    const few = rows.length > MOST_IN_GROUP + 2 && !A.all.has(name) ? rows.slice(0, MOST_IN_GROUP) : rows;
    return `<section class="stagegroup ${name === "Needs you" ? "first-of-all" : ""}"><h2>${name} <span class="num soft">${rows.length}</span></h2><ul class="rows">${few.map((a) => appRow(a, name === "Needs you" || name === "Gone quiet?")).join("")}</ul>
      ${few.length < rows.length ? `<button class="link" data-do="appall" data-name="${esc(name)}">Show all ${rows.length}</button>` : ""}</section>`;
  };
  const nothing = words.length
    ? "No application by that name."
    : "No applications yet. When you say yes to one, or tell me about one you sent yourself, it shows here with everything that happens to it.";
  $("#main").innerHTML =
    `<div class="wrap track"><section class="card"><div class="between"><h1>Applications</h1><button class="btn" data-do="appadd">I applied elsewhere</button></div>
    ${every.length ? `<p class="month">${monthWords(every)} <a href="#/week">Your week in numbers</a></p>` : ""}
    ${every.length > 12 ? `<input type="search" id="aq" aria-label="Search your applications" placeholder="A company or a job" value="${esc(A.q)}">` : ""}
    ${grouped(all).map(group).join("") || (over.length ? "" : `<p class="empty">${nothing}</p>`)}
    ${over.length ? `<details class="over" ${A.past || words.length ? "open" : ""}><summary><h2>Over <span class="num soft">${over.length}</span></h2><span class="small soft">${overWords(over)}</span></summary><ul class="rows">${over.map((a) => appRow(a, true)).join("")}</ul></details>` : ""}</section></div>`;
  const past = $(".over");
  if (past) past.ontoggle = () => words.length || (A.past = past.open);
}
function overWords(over) {
  const n = (fits) => over.filter(fits).length,
    parts = [
      [n((a) => a.stage === "accepted"), "accepted"],
      [n((a) => a.stage === "rejected"), "said no"],
      [n((a) => a.stage === "withdrawn"), "you withdrew"],
      [n((a) => a.stage === "ghosted" || (a.quiet === "past" && a.stage !== "preparing")), "never answered"],
      [n((a) => a.quiet === "past" && a.stage === "preparing"), "never sent"],
    ];
  return parts
    .filter(([many]) => many)
    .map(([many, what]) => `${many} ${what}`)
    .join(", ");
}

/* ---------- one application ---------- */
const APP_MORE = new Map(); // id -> what the list leaves out
async function application(id) {
  const a = applications().find((x) => String(x.id) === id);
  if (!a)
    return ($("#main").innerHTML =
      `<div class="wrap all"><section class="card"><h1>I don't have that application</h1><div class="row after"><a class="btn go" href="#/applied">All applications</a></div></section></div>`);
  paintApplication(a, APP_MORE.get(id));
  try {
    const more = await api("application", { id: +id });
    APP_MORE.set(id, more);
    if (location.hash === `#/applied/${id}`) paintApplication(a, more);
  } catch (error) {
    const box = $(".track .fetching");
    if (box) box.textContent = `I couldn't fetch the rest: ${error.message}`;
  }
}
function paintApplication(a, more) {
  const next = nextWords(a);
  $("#main").innerHTML =
    `<div class="wrap track one"><section class="card"><a class="btn bare tojobs" href="#/applied">${icon("back")}Applications</a>
    <p class="soft">${a.company ? companyLink(a) : "Company not known yet"}${a.where ? `, ${esc(a.where)}` : ""}</p><h1>${esc(a.title)}</h1>
    <p class="now">${stageMark(a, next)}${next ? `<b class="${needsThem(a) ? "due" : ""}">${next}</b>` : ""}</p>
    ${isGuess(a) ? `<p class="note">My guess from ${a.last.from === "mail" ? `their email${a.last.mail?.subject ? `, "${esc(a.last.mail.subject)}"` : ""}` : "their site"}. <button class="link" data-do="appundo" data-event="${a.undo}">That's wrong, put it back</button></p>` : ""}
    <div class="row">${stepButton(a).replace('"btn"', '"btn go"')}${a.stage === "preparing" ? `<button class="btn go" data-do="appfinish" data-id="${a.id}">Finish it for me</button>` : ""}<button class="btn ${stepButton(a) || a.stage === "preparing" ? "" : "go"}" data-do="appstage" data-id="${a.id}">Change the stage</button><button class="btn" data-do="appnote" data-id="${a.id}">Add a note</button>${isOver(a) ? "" : `<button class="btn" data-do="appnudge" data-id="${a.id}">Write to them</button>`}<a class="btn bare" href="#/jobs/${a.job}">See the job</a></div>
    ${more ? restOfApplication(a, more) : `<p class="fetching soft">Fetching the rest</p>`}</section></div>`;
}
function restOfApplication(a, more) {
  const items = more.requests.map(itemOf),
    form = items.find((x) => isApp(x) && x.state === "done") || items.find(isApp),
    letters = items.filter((x) => !isApp(x)),
    newest = more.history.filter((item) => item.kind !== "app_note").sort((x, y) => y.id - x.id)[0];
  return `<section><h2>What happened</h2><ul class="rows">${more.history.map((item) => eventRow(item, item === newest)).join("")}${more.history.some((item) => item.stage === "applied") || !a.sentAt ? "" : `<li class="it"><div><b>${sentWords(a)}</b></div></li>`}</ul></section>
    <section><h2>What was sent</h2>${sentParts(a, form)}</section>
    ${letters.length ? `<section><h2>Notes and emails about it</h2><ul class="rows">${letters.map((x) => `<li class="it"><div><b><a href="#/approve/${x.id}">${esc(nameOf(x))}</a></b><p class="small soft">${kindName(x)}, ${standsAt(x)}</p></div></li>`).join("")}</ul></section>` : ""}
    <section><h2>People there</h2>${more.people.length ? `<ul class="rows">${more.people.map(personThere).join("")}</ul>` : `<p class="soft">I don't know anyone there yet. <button class="link" data-do="findref" data-id="${a.job}">Find someone</button></p>`}</section>`;
}
const personThere = (p) =>
  `<li class="it"><div><b>${personLink(p.id, p.name)}</b><p class="small soft">${esc(p.title)}</p></div><span class="small soft">${connected(p) ? "You're connected" : p.connected === "pending" ? "Request sent" : "Not connected"}</span></li>`;
/* the thread in Gmail, in the account I read */
const mailLink = (mail) =>
  `https://mail.google.com/mail/?authuser=${encodeURIComponent(KB.state.google?.email || "")}#all/${encodeURIComponent(mail.thread)}`;
function eventRow(item, newest) {
  const isNote = item.kind === "app_note",
    title = isNote ? esc(item.note) : `${esc(happened(item))}${item.when ? `, ${dayName(item.when)}` : ""}`;
  const said = [longAgo(item.at), isNote && item.from === "person" ? "your note" : KNOWN_FROM[item.from]].filter(Boolean).join(", ");
  return `<li class="it"><div><b>${title}</b>${!isNote && item.note ? `<p>${esc(item.note)}</p>` : ""}<p class="small soft">${said}${item.mail ? `. <a href="${esc(mailLink(item.mail))}" target="_blank" rel="noreferrer">Read the email</a>` : ""}</p></div>${isNote ? `<button class="btn bare" data-do="appundo" data-event="${item.id}">Remove</button>` : newest && item.talk && item.can_undo ? `<button class="btn bare" data-do="appundo" data-event="${item.id}">Take it back</button>` : ""}</li>`;
}
function sentParts(a, x) {
  if (!x)
    return `<p class="soft">${a.by === "person" ? "You sent this one yourself, so I don't have the form or the resume you used." : a.sentAt ? "I didn't keep a copy of this one." : "Nothing yet."}</p>`;
  if (x.state !== "done") return `<p><a href="#/approve/${x.id}">${x.state === "proposed" ? "It waits for your yes" : "It's on its way"}</a></p>`;
  return `${sentFiles(x)}<details><summary>${plural(x.form.length, "answer")} on the form</summary><dl class="facts sentform">${x.form.map((f) => `<div><dt>${esc(f.q)}</dt><dd>${esc(f.a)}</dd></div>`).join("")}</dl></details>`;
}

/* ---------- what is coming, on Today ---------- */
function comingUp() {
  const all = applications(),
    soon = all
      .filter((a) => a.stage !== "yes" && needsThem(a) && (!a.next || daysTo(a.next.at) <= SOON_DAYS))
      .sort((a, b) => urgency(a) - urgency(b)),
    open_ = all.filter((a) => !isOver(a) && !["yes", "preparing"].includes(a.stage)).length;
  const row = (a) =>
    `<li class="it"><div><b class="due">${nextWords(a)}</b><br><a href="${wayTo(a)}">${esc(a.title)}${a.company ? `, ${esc(a.company)}` : ""}</a></div>${stepButton(a)}</li>`;
  return `<section class="card coming"><div class="between"><h2>${soon.length ? "Coming up" : "Your applications"}</h2><a href="#/applied">${soon.length ? "All applications" : "See them all"}</a></div>
    ${soon.length ? `<ul class="rows">${soon.slice(0, 5).map(row).join("")}</ul>` : ""}<p class="soft">${open_ ? `${plural(open_, "application")} still open.` : "None is open right now."} <button class="link" data-do="appadd">I applied elsewhere</button></p></section>`;
}

/* ---------- what the person says about one ---------- */
async function changeApp(asked, said) {
  const { applied: rows, ...result } = await api("app", asked);
  setTracked(rows);
  APP_MORE.clear();
  if ($("#sheet").open) close();
  toast(
    said,
    asked.act === "undo" ? null : () => changeApp({ act: "undo", event: result.event }, "Put back as it was.").catch((error) => toast(error.message)),
    "Undo",
    true,
  );
  if (location.hash.startsWith("#/applied/") && !D.tracked.some((a) => `#/applied/${a.id}` === location.hash)) go("#/applied");
  else redraw();
  return result;
}
const localDay = (date = new Date()) => new Date(date - date.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
/* a date alone stays a day; with an hour it is the moment on this clock */
const stampOf = (date, hour) => (hour ? new Date(`${date}T${hour}`).toISOString().replace(/\.\d+Z$/, "Z") : date);
function sheetForm(title, inner, button, submit) {
  sheet(
    `<form class="stack appform" novalidate><h2 id="sheet-title">${title}</h2>${inner}<p class="small warn" id="appsay" role="status"></p><div class="row"><button class="btn go">${button}</button><button type="button" class="btn" data-do="close">Cancel</button></div></form>`,
  );
  const form = $("#sheet form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    try {
      await submit(Object.fromEntries(new FormData(form)));
    } catch (error) {
      if ($("#appsay")) $("#appsay").textContent = error.message;
    }
  };
  return form;
}
const TOLD = ["applied", "seen", "screening", "assessment", "interview", "offer", "accepted", "rejected", "withdrawn", "ghosted"];
function stageSheet(a) {
  const known = a.next && a.next.what !== "follow_up" ? a.next.at : "";
  const form = sheetForm(
    `What happened with ${esc(a.company || a.title)}?`,
    `<div class="picks" role="radiogroup" aria-label="What happened">${TOLD.map((k) => `<label class="pick"><input type="radio" name="stage" value="${k}" ${k === a.stage ? "checked" : ""}>${{ applied: "Sent, no answer yet", interview: "Interview" }[k] || HAPPENED[k]}</label>`).join("")}</div>
    <fieldset id="appwhen" hidden><legend></legend><div class="pair"><input type="date" name="date" aria-label="Day" value="${known && localDay(asDate(known))}"><input type="time" name="hour" aria-label="Time, if you know it" value="${known && !wholeDay(known) ? asDate(known).toTimeString().slice(0, 5) : ""}"></div></fieldset>
    <div><label for="appnoted"><b>Anything to remember?</b> <span class="soft small">Optional</span></label><textarea id="appnoted" name="note" rows="2" maxlength="500"></textarea></div>`,
    "Save",
    async ({ stage, date, hour, note }) => {
      if (!stage) throw new Error("Pick what happened.");
      const words = `${a.company || a.title}: ${STAGE[stage].toLowerCase()}.`;
      await changeApp({ act: "stage", id: a.id, stage, note, when: ASK_WHEN[stage] && date ? stampOf(date, hour) : "" }, words);
    },
  );
  const ask = () => {
    const stage = form.stage.value;
    $("#appwhen").hidden = !ASK_WHEN[stage];
    $("#appwhen legend").textContent = ASK_WHEN[stage] || "";
  };
  form.addEventListener("change", ask);
  ask();
}
function addSheet() {
  const today_ = localDay();
  sheetForm(
    "Where did you apply?",
    `<div><label for="app-url"><b>Link to the job</b></label><input type="url" id="app-url" name="url" placeholder="https://" autocomplete="off"><p class="small soft">The link is enough. I read the rest from it.</p></div>
    <div class="pair"><div><label for="app-co"><b>Company</b></label><input type="text" id="app-co" name="company" autocomplete="off"></div><div><label for="app-role"><b>Role</b></label><input type="text" id="app-role" name="title" autocomplete="off"></div></div>
    <div><label for="app-day"><b>When</b></label><input type="date" id="app-day" name="date" value="${today_}" max="${today_}"></div>`,
    "Add it",
    async ({ url, company, title, date }) => {
      const at = date && date !== today_ ? stampOf(date, "12:00") : "";
      const { created, unnamed, id } = await changeApp({ act: "add", url, company, title, at }, "Added.");
      toast(
        !created
          ? "I had that one already. It's marked as sent."
          : unnamed
            ? "Added. I'm reading the link for the company and the role."
            : `Added. I'll watch your email for ${company}.`,
        null,
        "",
        true,
      );
      go(`#/applied/${id}`);
    },
  );
  $("#app-url").focus();
}
const appById = (d) => applications().find((a) => String(a.id) === d.id);
const APP_DO = {
  appadd: addSheet,
  appstage: (d) => stageSheet(appById(d)),
  appnote(d) {
    sheetForm(
      "Add a note",
      `<textarea name="note" rows="3" maxlength="500" aria-label="Your note" placeholder="Who you spoke to, what they said"></textarea>`,
      "Save",
      ({ note }) => {
        if (!note.trim()) throw new Error("Write something first.");
        return changeApp({ act: "note", id: d.id, note }, "Noted.");
      },
    );
    $("#sheet textarea").focus();
  },
  appundo: (d) => changeApp({ act: "undo", event: +d.event }, "Put back as it was.").catch((error) => toast(error.message)),
  appquiet: (d) =>
    changeApp({ act: "stage", id: d.id, stage: "ghosted" }, `${appById(d).company || "It"} is folded away. If they write, it comes back.`).catch(
      (error) => toast(error.message),
    ),
  appfinish(d) {
    const a = appById(d);
    say(
      `Finish my application ${a.id}, ${a.title} at ${a.company || "that company"}: open the link they gave, fill in everything, and show me the whole form before the last Submit.`,
    );
  },
  appnudge(d) {
    const a = appById(d);
    say(
      `Write a short follow-up about my application ${a.id}, ${a.title} at ${a.company || "that company"}, to the right person there. I'll read it before it goes.`,
    );
  },
  appall: (d) => (A.all.add(d.name), redraw()),
};
document.addEventListener("input", (e) => {
  if (e.target.id !== "aq") return;
  const at = e.target.selectionStart;
  A.q = e.target.value;
  applied_();
  $("#aq")?.focus();
  $("#aq")?.setSelectionRange(at, at);
});
