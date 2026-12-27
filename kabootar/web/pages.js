"use strict";
/* The pages where you read and decide: Today, Jobs, Approve, Everything I carried. */

/* ---------- state: what is on screen, and what was typed but not decided yet ---------- */
const S = {
  text: load("text", {}), // wording being edited, by request
  form: load("form", {}), // answers being edited, "request:question"
  subject: load("subject", {}),
  was: load("was", {}), // earlier wordings
  asks: load("asks", []), // started here, from a job, and not sent yet
  seen: load("seen", {}),
  preparing: load("preparing", {}), // jobs the bot was asked to prepare, and when
  tab: load("tab", "form"),
  fit: "all",
  view: "checked", // jobs: checked, or found and still being checked
  filter: { source: "", place: "", remote: false, company: "", posted: 0 },
  sort: "fit",
  more: 40, // how many jobs of the list are drawn
  draftNow: "", // a request started from a job: its words are written at once
  kind: "all",
  q: "",
  sent: "",
  show: "page",
};
const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
const count = (n) => WORDS[n] || String(n);
const OTHER = {
  profile_edit: "Profile change",
  profile_refresh: "Profile refresh",
  public_post: "Post",
  proposal: "Proposal",
  paid_action: "Payment",
  negotiate: "Negotiation",
  offer_decision: "Answer to an offer",
};
const KINDS = { connection: "Connection request", message: "Message", email: "Email", application: "Job application", other: "Something to do" };
const SHORT = { connection: "Connect", message: "Message", email: "Email", other: "To do" };
const CONNECT_LIMIT = 300;

const kindName = (x) => (x.kind === "other" && OTHER[x.what]) || KINDS[x.kind];
const isApp = (x) => x.kind === "application";
const everyItem = () => [...S.asks, ...D.items];
const itemById = (id) => everyItem().find((x) => x.id === String(id));
const textOf = (m) => S.text[m.id] ?? m.text ?? "";
const subjectOf = (m) => S.subject[m.id] ?? m.subject ?? "";
const STANDING = [
  [/notice/i, "notice"],
  [/expect\w*.*(pay|salary|ctc|compensation)|(pay|salary|ctc|compensation).*expect/i, "expected_pay"],
  [/(current|present|last).*(pay|salary|ctc|compensation)/i, "current_pay"],
  [/(authori[sz]ed|allowed|eligible|right) to work|work (permit|authori[sz]ation)/i, "authorised"],
  [/sponsor/i, "sponsorship"],
  [/relocat/i, "relocation"],
];
/* what they told us once, for a question the bot left empty; a drop-down takes it only when it is one of its choices */
function standing(field) {
  const known = D.settings.questions?.[field.q] ?? D.settings[STANDING.find(([ask]) => ask.test(field.q))?.[1]] ?? "";
  return field.options?.length && !field.options.includes(known) ? "" : known;
}
const answer = (app, field) => S.form[`${app.id}:${field.id}`] ?? (field.a || standing(field));
const gaps = (app) => app.form.filter((field) => !field.optional && !String(answer(app, field)).trim());
const old = (x) => x.expires && Date.parse(x.expires) < Date.now();
const waiting = () => everyItem().filter((x) => x.state === "proposed");
/* 2: a filled form, 1: words to read, 0: nothing to say yes to yet */
const ready = (x) => (isApp(x) ? (x.form.length ? 2 : 0) : x.kind === "other" || textOf(x).trim() ? 1 : 0);
const live = () =>
  waiting()
    .filter((x) => !old(x))
    .sort((a, b) => ready(b) - ready(a) || b.asked - a.asked);
const decidedOf = (yes) => D.items.filter((x) => (yes ? ["approved", "done"] : ["rejected"]).includes(x.state)).sort((a, b) => b.at - a.at);
const sentFor = (job) => D.items.find((x) => isApp(x) && x.job?.id === job.id && ["approved", "done"].includes(x.state));
const applied = (job) => (job.stage && job.stage !== "preparing") || sentFor(job);
const waitingFor = (job) => waiting().find((x) => isApp(x) && x.job?.id === job.id && !old(x));
const connected = (person) => person.connected === "yes";
const friends = (job) => job.people.filter(connected);
const canCallBack = (x) => x.state === "approved" && !x.started && x.hold > Date.now();

function keepText(id, text) {
  if (!text?.trim()) return;
  (S.was[id] ??= []).push(text);
  S.was[id] = S.was[id].slice(-10);
  save("was", S.was);
}

/* an address like hr@ or careers@ is a company's mailbox, not a person */
const SHARED = /^(careers?|jobs?|hr|hiring|recruit\w*|talent\w*|info|contact|join\w*|hello|india)$/i;
function nameOf(x) {
  if (isApp(x)) return x.job?.company || x.about.replace(/^Apply( to)?:? /i, "").slice(0, 40) || "A job";
  const who = x.who || x.about.slice(0, 40) || kindName(x);
  if (!who.includes("@")) return who;
  const [box, host] = who.replace(/^email:/, "").split("@"),
    words = box.split(/[._]/).filter(Boolean);
  if (words.length > 1 && !words.some((word) => SHARED.test(word))) return words.map((word) => cap(word.toLowerCase())).join(" ");
  return x.job?.company || cap(host.split(".")[0]);
}
const titleOf = (x) => (isApp(x) ? [x.job?.title, x.job?.company].filter(Boolean).join(", ") || x.about : nameOf(x));
const orgOf = (x) => (x.person?.company && !/^(unknown|unspecified)/i.test(x.person.company) ? x.person.company.replace(/ \(.*/, "") : "");

/* ---------- the bar ---------- */
const NAV = [
  ["today", "Today"],
  ["jobs", "Jobs"],
  ["approve", "Approve"],
  ["docs", "Documents"],
  ["chat", "Chat"],
];
const UNDER = { sent: "today", me: "", site: "" };
function nav() {
  const page = location.hash.split("/")[1] || "today",
    on = UNDER[page] ?? page,
    n = live().length,
    news = unreadCount();
  const badge = (k) =>
    k === "approve" && n
      ? `<span class="count num" aria-label="${n} waiting">${n}</span>`
      : k === "chat" && news
        ? `<span class="count num" aria-label="${news} with news">${news}</span>`
        : "";
  $("#nav").innerHTML = `<div class="wrap"><a class="brand" href="#/today">Kabootar</a>
    <div class="tabs row">${NAV.map(([k, t]) => `<a class="to" href="#/${k}" ${on === k ? 'aria-current="page"' : ""}>${icon(k)}<span>${t}</span>${badge(k)}</a>`).join("")}</div>
    <div class="end"><button class="ask-open" data-do="ask" aria-expanded="${document.body.classList.contains("asking")}" aria-keyshortcuts="Control+J Meta+J" title="Ask me about what you see (Ctrl or Cmd + J)">${icon("chat")}<span>Ask</span></button><button data-do="find" aria-label="Search">${icon("search")}</button>
      <button data-do="places" aria-label="City: ${City.name}">${icon("place")}<span class="where">${City.name}</span></button>
      <button data-do="night" aria-label="${City.dark ? "Make it day" : "Make it night"}">${icon(City.dark ? "day" : "night")}</button>
      <a class="to" href="#/me" aria-label="You: settings and connections" ${page === "me" ? 'aria-current="page"' : ""}>${icon("me")}</a></div></div>`;
}

/* ---------- pieces ---------- */
const COLOURS = new Map();
function colour(company) {
  if (!COLOURS.has(company)) COLOURS.set(company, COLOURS.size % 6);
  return `c${COLOURS.get(company)}`;
}
function initials(company) {
  const words = company
    .replace(/[^\p{L}\p{N} ]/gu, "")
    .split(" ")
    .filter(Boolean);
  return words.length > 1 ? (words[0][0] + words[1][0]).toUpperCase() : (words[0] || "?").slice(0, 2);
}
const fitLine = (job) =>
  `<div class="fitline" role="img" aria-label="Fit ${job.fit} out of 100">${job.parts.map((p) => `<span class="${p.got / p.of < 0.5 ? "low" : ""}" style="--of:${p.of};--got:${p.got / p.of}" title="${esc(p.name)}: ${p.got} of ${p.of}"><i></i></span>`).join("")}</div>`;
const SITE_NAMES = { ambitionbox: "AmbitionBox", glassdoor: "Glassdoor", indeed: "Indeed", comparably: "Comparably" };
const flat = (text) =>
  text
    .toLowerCase()
    .replace(/bangalore/g, "bengaluru")
    .replace(/gurgaon/g, "gurugram");
const AT_HOME = /remote|work from home|anywhere/i;
function elsewhere(job) {
  const places = D.settings.places || [];
  return places.length && !AT_HOME.test(job.where) && !places.some((place) => flat(job.where).includes(flat(place)));
}
const tooSenior = (job) => job.asksN && job.asksN >= 8 && job.asksN > (D.settings.max_years < 60 ? D.settings.max_years : 7);
/* what to know before opening a job, on one line under its name */
function tags(job, mark) {
  const all = [
    mark,
    tooSenior(job) && `<span class="warn small">Asks for ${esc(job.asks)}</span>`,
    elsewhere(job) && `<span class="soft small">Not one of your places</span>`,
  ];
  return all.some(Boolean) ? `<span class="tags">${all.filter(Boolean).join("")}</span>` : "";
}
function jobRow(job, on) {
  const mark = applied(job)
    ? `<span class="good small">Applied</span>`
    : job.no
      ? `<span class="soft small">Turned down</span>`
      : waitingFor(job)
        ? `<span class="good small">Ready for your yes</span>`
        : unchecked(job)
          ? `<span class="soft small">Found ${since(Date.parse(job.foundAt))}${job.sources?.length ? ` on ${esc(job.sources[0])}` : ""}${job.also?.length ? `, also ${plural(job.also.length, "more place")}` : ""}</span>`
          : S.seen[job.id]
            ? ""
            : `<span class="new small">New</span>`;
  return `<li><a class="job" href="#/jobs/${job.id}" ${on === true ? 'aria-current="true"' : ""}><span class="box ${colour(job.company)}" aria-hidden="true">${esc(initials(job.company))}</span>
    <span><b class="t">${esc(job.title)}</b><span class="soft">${esc(job.company)}, ${esc(job.where)}</span>${tags(job, mark)}</span>
    <span class="f" aria-label="Fit ${job.fit}">${job.fit}</span></a></li>`;
}
const tie = (x, brief) =>
  `<span class="tie"><b>${esc(nameOf(x))}</b>${isApp(x) ? (gaps(x).length ? (brief ? `${gaps(x).length} missing` : `Needs ${plural(gaps(x).length, "answer")}`) : "Application") : esc(orgOf(x) || (brief ? SHORT[x.kind] : kindName(x)))}</span>`;
const onWire = (x, at, kind, label, cls = "") =>
  `<a class="bird ${cls}" data-id="${x.id}" href="#/approve/${x.id}" style="${place(at)}">${pg(kind)}${label}</a>`;
function ago(t) {
  const minutes = Math.round((Date.now() - t) / 60000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${plural(minutes, "minute")} ago`;
  return new Date(t).toDateString() === new Date().toDateString() ? `Today, ${clock(t)}` : day(t);
}

/* ---------- today ---------- */
const isPreparing = (job) =>
  S.preparing[job.id] > Date.now() - 864e5 && !D.items.some((x) => isApp(x) && x.job?.id === job.id && x.asked > S.preparing[job.id] - 60000);
const preparing = () => D.jobs.filter(isPreparing);
const openJobs = () => D.jobs.filter((job) => job.ready && !job.no && !applied(job) && !waitingFor(job) && !isPreparing(job));
/* what the person asked for and does not see in Approve yet */
const inTheWorks = () =>
  preparing()
    .map(
      (job) =>
        `<p class="works"><b>I'm preparing your application to <a href="#/jobs/${job.id}">${esc(job.company)}</a></b><br><span class="small">Asked ${ago(S.preparing[job.id]).toLowerCase()}. It comes to Approve for you to read. Nothing has been sent.</span></p>`,
    )
    .join("");
function today() {
  const front = live().filter(ready),
    back = live().filter((x) => !ready(x)),
    asleep = waiting().filter(old).length;
  (SMALL() ? todayOnPhone : todayWide)(front, back, asleep, `${count(back.length)} ${back.length === 1 ? "has" : "have"} no letter yet`);
  land();
}
const restOfToday = () => `${bestJob()}<div class="two">${otherJobs()}${delivered()}</div>`;
const goodbye = `<div class="bye"><p class="card">That's all. I'll be at the tea stall.</p></div>`;

function todayWide(front, back, asleep, noLetter) {
  const [title, line, , buttons] = greeting(front),
    rows = [];
  for (let i = 0; i < Math.min(front.length, 12); i += 6) rows.push(front.slice(i, i + 6));
  const spots = (n) => (n === 1 ? [50] : Array.from({ length: n }, (_, i) => 14 + (i * 68) / Math.max(n - 1, 3)));
  const wires = rows.map(
    (row) => `<div class="wire front">${sagLine}${row.map((x, i) => onWire(x, spots(row.length)[i], poseOf(x), tie(x))).join("")}</div>`,
  );
  const empty = back
    .slice(0, 12)
    .map(
      (x, i, a) =>
        `<span class="bird" data-id="${x.id}" style="${place(a.length === 1 ? 50 : 8 + (i * 84) / (a.length - 1))}">${pg(poseOf(x))}</span>`,
    );
  $("#main").innerHTML =
    `<section class="hero"><div class="wrap top"><div><h1>${title}</h1><p>${line}</p><div class="row">${buttons}</div>${needsYou()}${inTheWorks()}</div>
      ${back.length ? `<a class="wire back" href="#/approve/${back[0].id}">${sagLine}${empty.join("")}<span class="tie"><b>${noLetter}</b>I never wrote the words</span></a>` : ""}</div>
    <div class="lines">${wires.join("") || idleWire()}</div></section>
  <div class="wrap down">${restOfToday()}</div>${goodbye}`;
}

/* On a phone the words and the birds take the upper half, and the lower half is the street: nothing covers it. What else waits
   comes right below. */
function todayOnPhone(front, back, asleep, noLetter) {
  const [title, , short, buttons] = greeting(front),
    n = front.length,
    wire = `<div class="swipe"><div class="wire front" style="--w:${n * 128 + 20}px">${sagLine}${front.map((x, i) => onWire(x, ((i + 0.5) * 100) / n, poseOf(x), tie(x, true))).join("")}</div></div>`;
  const also = [
    back.length &&
      `<li><a class="also" href="#/approve/${back[0].id}">${pg("look")}<span><b>${noLetter}</b><br><span class="small soft">I never wrote the words</span></span></a></li>`,
    asleep &&
      `<li><a class="also" href="#/approve/all">${pg("sleep")}<span><b>${asleep} fell asleep waiting</b><br><span class="small soft">Wake the ones that matter</span></span></a></li>`,
  ].filter(Boolean);
  const more = needsYou() + inTheWorks();
  $("#main").innerHTML =
    `<section class="hero"><div class="wrap top"><h1>${title}</h1><p>${short}</p><div class="row">${buttons}</div></div>${n ? wire : idleWire()}</section>
  <div class="wrap down">${also.length || more ? `<section class="card alsos">${more}${also.length ? `<ul class="rows">${also.join("")}</ul>` : ""}</section>` : ""}${restOfToday()}</div>${goodbye}`;
}
/* [title, a line under it, the same in fewer words for a phone, buttons] */
function greeting(front) {
  const found = openJobs().filter((job) => !S.seen[job.id]).length,
    link = (to, text, main) => `<a class="btn ${main ? "go" : "sky"}" href="#/${to}">${text}</a>`,
    talk = link("chat", "Talk to me");
  if (front.length)
    return [
      `${count(front.length)} ${front.length === 1 ? "bird is" : "birds are"} ready to fly`,
      "Each one holds something I wrote for you. Read it, fix it, then let it go.",
      "Read it, fix it, then let it go.",
      link(`approve/${front[0].id}`, "Read the first one", true) +
        link("approve/all", '<span>See <span class="not-p">everything waiting</span><span class="just-p">all</span></span>'),
    ];
  if (found)
    return [
      `I found ${found === 1 ? "a job" : `${count(found).toLowerCase()} jobs`} for you`,
      "I read every word of the posting and checked it's still open. Tell me which ones to prepare.",
      "All checked and still open.",
      link("jobs", `Look at ${found === 1 ? "it" : "them"}`, true) + talk,
    ];
  if (D.items.length)
    return [
      "Nothing is waiting for you",
      "Nothing needs your yes. I'm out looking for more.",
      "I'm out looking for more.",
      link("jobs", "Look at the jobs", true) + talk,
    ];
  return [
    "I'm out looking for you",
    "When I find something worth your time, I bring it here and ring. You can close the app; I don't sleep much.",
    "I ring when I find something. You can close the app.",
    link("docs", "See your resume", true) + talk,
  ];
}
/* nobody is waiting: the birds on the wire are only passing the time */
const idleWire = () =>
  `<div class="wire front idle" aria-hidden="true">${sagLine}${(SMALL()
    ? [
        ["seed", 30],
        ["radio", 72],
      ]
    : [
        ["radio", 24],
        ["seed", 46],
        ["dance", 70],
      ]
  )
    .map(([kind, x]) => `<span class="bird" style="${place(x)}">${pg(kind)}</span>`)
    .join("")}</div>`;
const napping = (n, cls = "") =>
  `<a class="doze ${cls}" href="#/approve/all">${pg("sleep")}<span class="tie"><b>${n} fell asleep waiting</b>Wake the ones that matter</span></a>`;
/* something I can't do without the person */
function needsYou() {
  const broken = KB.status && KB.status.google === false && KB.ways.google;
  return broken ? `<p class="hush"><a href="#/me/google">I can't read your Gmail. Sign in to Google again</a></p>` : "";
}
function bestJob() {
  const pool = openJobs(),
    best = pool.find((job) => !tooSenior(job)) || pool[0];
  if (!best)
    return `<section class="card find"><figure>${pg("read", "keen", "The pigeon in reading glasses, going through the job listings")}</figure><div><h2>Nothing worth your time yet</h2><p>I read whole postings, check they're still open and look up what employees say. Jobs show up here once they pass.</p><div class="row"><a class="btn" href="#/me">Change what I look for</a></div></div></section>`;
  const known = friends(best)
    .slice(0, 2)
    .map((p) => esc(p.name))
    .join(" and ");
  return `<section class="card find"><figure>${pg("read", "keen", "The pigeon in reading glasses, going through the job listings")}</figure><div><p class="soft">${pool.length > 1 ? `${pool.length} jobs passed my checks. Start with this one.` : "One job passed my checks."}</p>
      <h2>${esc(best.title)}</h2><p>${esc(best.company)}, ${esc(best.where)}${best.rating ? `. Employees rate it ${best.rating}` : ""}</p>${fitLine(best)}
      <p><b>${best.fit} out of 100.</b> ${known ? `You already know ${known} there.` : "You don't know anyone there yet."}</p>
      <div class="row"><a class="btn go" href="#/jobs/${best.id}">Look closer</a></div></div></section>`;
}
function otherJobs() {
  const rest = openJobs().slice(1, 6);
  return rest.length
    ? `<section class="card"><div class="between"><h2>Also worth a look</h2><a href="#/jobs">All ${openJobs().length} jobs</a></div><ul class="rows">${rest.map(jobRow).join("")}</ul></section>`
    : "";
}
function delivered() {
  const flown = decidedOf(true).slice(0, 4);
  if (!flown.length && !D.applied.length) return "";
  return `<section class="card sent"><div class="between"><h2>Delivered</h2><a href="#/sent">Everything I carried</a></div><ul class="rows">
    ${flown.map((x) => `<li><a href="#/approve/${x.id}">${esc(isApp(x) ? `Application to ${titleOf(x)}` : `${kindName(x)} to ${nameOf(x)}`)}</a><br><span class="small soft">${x.state === "done" ? ago(x.at) : "On its way"}</span></li>`).join("")}
    ${D.applied.length ? `<li><a href="#/sent"><b>${plural(D.applied.length, "application")}</b></a> out in the world</li>` : ""}</ul></section>`;
}
/* the ones that ran out of time sleep on a parapet; others live on the roofs and the pavement, on every page */
function residents() {
  const asleep = waiting().filter(old).length,
    spots = City.spots,
    nap = $("#nap"),
    page = location.hash.split("/")[1] || "today",
    put = ([x, y], kind, cls = "") => `<span class="regular ${cls}" style="left:${x * 100}%;top:${y * 100}%">${pg(kind)}</span>`;
  if (nap) {
    nap.style.cssText = `left:${spots.nap[0] * 100}%;top:${spots.nap[1] * 100}%`;
    nap.innerHTML = asleep && page === "today" && !SMALL() ? napping(asleep) : "";
  }
  $$("#city .regular").forEach((bird) => bird.remove());
  $(".roof").insertAdjacentHTML(
    "beforeend",
    City.dark
      ? put(spots.roof[0], "sleep", "up") + put(spots.roof[1], "radio", "up")
      : put(spots.roof[0], "bath", "up") + put(spots.roof[1], "dance", "up"),
  );
  $(".street").insertAdjacentHTML(
    "beforeend",
    (page === "chat" ? "" : put(spots.tea, "chai")) + put(spots.street[0], "radio") + put(spots.street[1], City.dark ? "sleep" : "seed"),
  );
}

/* ---------- everything carried so far ---------- */
function sent() {
  const words = S.sent.toLowerCase().split(/\s+/).filter(Boolean),
    hit = (...texts) => words.every((w) => texts.join(" ").toLowerCase().includes(w));
  const found = (list) => list.filter((x) => hit(titleOf(x), textOf(x), x.about));
  const yes = found(decidedOf(true)),
    no = found(decidedOf(false)),
    jobsNo = D.jobs.filter((job) => job.no && hit(job.title, job.company)),
    apps = D.applied.filter((a) => hit(a.title, a.company || ""));
  const row = (x) =>
    `<li class="it"><div><b><a href="#/approve/${x.id}">${esc(titleOf(x))}</a></b><p class="soft">${kindName(x)}, ${stateOf(x).toLowerCase()} ${ago(x.at).toLowerCase()}</p>${!isApp(x) && x.text ? `<details><summary>What it said</summary><p>${esc(x.text)}</p></details>` : ""}</div>${canCallBack(x) || x.state === "rejected" ? `<button class="btn" data-do="back" data-id="${x.id}">${x.state === "rejected" ? "Put it back" : "Call it back"}</button>` : ""}</li>`;
  const part = (title, rows) => (rows.length ? `<h2>${title}</h2><ul class="rows">${rows.join("")}</ul>` : "");
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>Everything I carried</h1><input type="search" id="sq" aria-label="Search what was sent" placeholder="A person, company or job" value="${esc(S.sent)}">
    ${part("You said yes", yes.map(row))}${part("You skipped", no.map(row))}
    ${part(
      "Jobs you turned down",
      jobsNo.map(
        (job) =>
          `<li class="it"><div><b><a href="#/jobs/${job.id}">${esc(job.title)}, ${esc(job.company)}</a></b></div><button class="btn" data-do="unno" data-id="${job.id}">Put it back</button></li>`,
      ),
    )}
    ${part(
      plural(apps.length, "application"),
      apps.map(
        (a) =>
          `<li class="it"><div><b>${esc(a.title)}</b><p class="soft">${esc(a.company || "")}${a.stage === "applied" ? "" : `, ${esc(a.stage.replace(/_/g, " "))}`}</p></div><span class="small soft">${day(a.at)}</span></li>`,
      ),
    )}
    ${yes.length + no.length + jobsNo.length + apps.length ? "" : `<p class="empty">${words.length ? "I never carried anything by that name." : "Nothing yet. What you say yes to will be listed here, word for word."}</p>`}</section></div>`;
}
const stateOf = (x) => ({ done: "Sent", approved: canCallBack(x) ? "Leaving" : "On its way", rejected: "You skipped it" })[x.state];

/* ---------- jobs ---------- */
const FITS = [
  ["all", "All"],
  ["good", "Rated 4+"],
  ["people", "Know someone"],
  ["kept", "Saved"],
];
/* a job found on a board and not checked yet (open? who is there? does it fit?) */
const unchecked = (job) => job.ready === false && !!job.foundAt && !job.no && !job.saved && !applied(job);
const newest = (job) => Date.parse(job.foundAt || job.seenAt || job.checked || 0) || 0;
const townOf = (job) => cap(flat(job.where.split(/[,(]/)[0].trim()));
const remoteOk = (job) => AT_HOME.test(job.where) || job.remote === true;
function postedDays(job) {
  if (job.postedAt) return (Date.now() - Date.parse(job.postedAt)) / 864e5;
  const why = job.parts.find((p) => p.name === "recency")?.why || "";
  if (/posted today/.test(why)) return 0;
  const n = why.match(/posted (\d+) (day|week|month)/);
  return n ? +n[1] * { day: 1, week: 7, month: 30 }[n[2]] : null;
}
const POSTED = [
  [0, "Any time"],
  [1, "Today"],
  [3, "3 days"],
  [7, "A week"],
  [30, "A month"],
];
function jobPool() {
  if (S.fit === "no") return D.jobs.filter((job) => job.no);
  if (S.view === "found") return D.jobs.filter(unchecked);
  return D.jobs.filter((job) => !job.no && !unchecked(job) && (job.ready || job.saved || applied(job)));
}
function jobList() {
  const words = S.q.toLowerCase().split(/\s+/).filter(Boolean),
    f = S.filter,
    said = (job) => [job.title, job.company, job.where, job.text].join(" ").toLowerCase();
  const passes = {
    all: () => true,
    good: (job) => (job.rating || 0) >= 4,
    people: (job) => friends(job).length,
    kept: (job) => job.saved,
    no: () => true,
  }[S.fit];
  const list = jobPool().filter(
    (job) =>
      passes(job) &&
      words.every((w) => said(job).includes(w)) &&
      (!f.source || (job.sources || []).includes(f.source)) &&
      (!f.place || townOf(job) === f.place) &&
      (!f.remote || remoteOk(job)) &&
      (!f.company || job.company === f.company) &&
      (!f.posted || (postedDays(job) ?? 99) <= f.posted),
  );
  return S.sort === "new" ? list.sort((a, b) => newest(b) - newest(a)) : list;
}
const filtersOn = () => Object.values(S.filter).filter(Boolean).length;
const checkedJobs = () => D.jobs.filter((job) => !job.no && !unchecked(job) && (job.ready || job.saved || applied(job)));
/* how many jobs there are, before anything else: the ones that passed every check, and everything found and still being checked */
function tally(found) {
  const c = D.coverage,
    seen = c?.week?.found?.week,
    fixing = c?.repairs?.length,
    tile = (k, num, words) => `<button role="tab" data-view="${k}" aria-selected="${S.view === k}"><b>${num}</b><span>${words}</span></button>`;
  return `<div class="tally" role="tablist" aria-label="Which jobs">${tile("checked", checkedJobs().length, "passed my checks")}${tile("found", found >= 500 ? "500+" : found, "found, still checking")}</div>
    ${c ? `<p class="small sweep">${seen ? `${seen.toLocaleString("en-IN")} postings seen this week. ` : ""}${fixing ? `<span class="warn">Repairing ${fixing === 1 ? "one place" : `${fixing} places`}.</span> ` : ""}<button class="link" data-do="coverage">Where I look</button></p>` : ""}`;
}
const since = (t) => {
  const hours = (Date.now() - t) / 36e5;
  return hours < 1 ? "just now" : hours < 24 ? `${Math.round(hours)} h ago` : `${plural(Math.round(hours / 24), "day")} ago`;
};
/* the list carries the start of a posting; the rest is fetched when the job is opened, and kept */
const POSTINGS = {};
const postingOf = (job) => POSTINGS[job.id] ?? job.text;
async function wholePosting(job) {
  if (!job?.cut || POSTINGS[job.id] !== undefined) return;
  try {
    const { text } = await api("posting", { id: job.id });
    POSTINGS[job.id] = job.text = text;
    job.cut = false;
    const box = $(`.detail .posting[data-id="${job.id}"]`);
    if (box) box.textContent = text;
    $("#more-posting")?.remove();
  } catch {
    $("#more-posting") && ($("#more-posting").textContent = "I couldn't fetch the rest just now. Open it on the site.");
  }
}
function jobs(id) {
  const found = D.jobs.filter(unchecked).length;
  if (!found) S.view = "checked";
  else if (!checkedJobs().length) S.view = "found";
  const pool = jobPool(),
    list = jobList(),
    job = D.jobs.find((x) => String(x.id) === id) || (SMALL() ? null : list[0]);
  if (id && !job) id = undefined; // it closed, or was never here: show the list
  if (id && unchecked(job) && S.view !== "found") return ((S.view = "found"), jobs(id)); // the list it belongs to
  if (job && !S.seen[job.id]) {
    S.seen[job.id] = 1;
    save("seen", S.seen);
  }
  const chips = [...FITS, ...(D.jobs.some((x) => x.no) ? [["no", "Turned down"]] : [])],
    words = S.q.trim();
  const empty = !pool.length
    ? S.fit === "no"
      ? "You haven't turned any down."
      : S.view === "found"
        ? "Nothing waits to be checked."
        : "No jobs have passed my checks yet. I look every few hours, so come back later today."
    : words || filtersOn()
      ? "Nothing matches that. Try fewer words or filters."
      : {
          kept: "Nothing saved yet. Save a job and it waits here.",
          people: "You don't know anyone at these companies yet.",
          good: "None of these is rated 4 or higher.",
        }[S.fit] || "Nothing here.";
  const rows = list
      .slice(0, S.more)
      .map((x) => jobRow(x, x === job))
      .join(""),
    more = moreRow(list);
  $("#main").innerHTML =
    `<div class="wrap split ${id ? "has-one" : ""}"><section class="side card" aria-label="Jobs"><header><div class="row tight"><input type="search" id="q" placeholder="Search jobs" aria-label="Search jobs by title, company or posting" value="${esc(S.q)}">
      <select id="sort" aria-label="Order"><option value="fit" ${S.sort === "fit" ? "selected" : ""}>Best fit</option><option value="new" ${S.sort === "new" ? "selected" : ""}>Newest</option></select></div>${tally(found)}
    <div class="fitrow"><div class="chips one-line">${chips.map(([k, t]) => `<button class="chip" data-fit="${k}" aria-pressed="${S.fit === k}">${t}</button>`).join("")}</div><button class="chip" data-do="filters" aria-pressed="${!!filtersOn()}">Filters${filtersOn() ? ` ${filtersOn()}` : ""}</button></div></header>
    <ul>${rows || `<li class="empty">${empty}</li>`}${more}</ul></section>
    <section class="detail card" aria-label="Job">${job ? jobView(job) : ""}</section></div>`;
  watchMore();
  wholePosting(job);
}
/* long lists are drawn 40 at a time: the next ones when the end comes into view */
const moreRow = (list) =>
  list.length > S.more
    ? `<li class="more-jobs"><button class="link" data-do="morejobs">Show ${Math.min(40, list.length - S.more)} more of ${list.length}</button></li>`
    : "";
function watchMore() {
  const last = $(".more-jobs");
  if (last && "IntersectionObserver" in window)
    new IntersectionObserver((seen, watch) => seen[0].isIntersecting && (watch.disconnect(), moreJobs())).observe(last);
}
function moreJobs() {
  const list = jobList(),
    from = S.more,
    on = location.hash.split("/")[2];
  S.more += 40;
  $(".more-jobs")?.remove();
  $(".side ul").insertAdjacentHTML(
    "beforeend",
    list
      .slice(from, S.more)
      .map((x) => jobRow(x, String(x.id) === on))
      .join("") + moreRow(list),
  );
  watchMore();
}
function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "the site";
  }
}
const webLink = (url) => (/^https?:\/\//.test(url || "") ? esc(url) : "#");
function posted(job) {
  if (job.postedAt) return `Posted ${since(Date.parse(job.postedAt))}`;
  const why = job.parts.find((p) => p.name === "recency")?.why || "";
  return /posted/.test(why) ? cap(why) : "They don't say when it was posted";
}
const intelOf = (job) =>
  job.intel
    .replace(/\bGD\b/g, "Glassdoor")
    .replace(/\bAB\b/g, "AmbitionBox")
    .replace(/(\d\.\d)\/(\d+)/g, "$1 from $2 reviews")
    .split(/;\s*/)
    .filter(Boolean)
    .map(cap);
const andList = (words) => (words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words.at(-1)}` : words[0]);

function jobView(job) {
  const full = job.parts.filter((p) => p.got === p.of).map((p) => p.name),
    low = job.parts.filter((p) => p.got / p.of <= 0.6).map((p) => p.name);
  const ratings =
    job.ratings
      .map(
        (r) =>
          `${r.rating} on ${esc(SITE_NAMES[r.source] || cap(r.source))} <span class="soft small">(${(r.reviews || 0).toLocaleString("en-IN")})</span>`,
      )
      .join("<br>") ||
    job.rating ||
    (unchecked(job) ? "Not looked up yet" : "No rating found");
  return `<header class="label ${colour(job.company)}"><a class="btn bare only-p tojobs" href="#/jobs">${icon("back")}Jobs</a>
      <div class="head"><div class="names"><h1>${esc(job.title)}</h1><p>${esc(job.company)}, ${esc(job.where)}${job.also?.length ? `, also ${esc(job.also.join(", "))}` : ""}${job.remote && !AT_HOME.test(job.where) ? ". Remote is fine" : ""}</p></div><p class="big" aria-label="Fit ${job.fit} out of 100">${job.fit}<small>fit of 100</small></p></div>
      <div class="acts not-p">${jobButtons(job)}</div></header>
    <div class="body">${unchecked(job) ? `<p class="note"><b>Found, not checked yet:</b> whether it's open, what employees say, how well it fits. You can save it, ask for a referral or have me prepare it now.</p>` : ""}
    ${job.problem ? `<p class="note">I couldn't read its page: ${esc(job.problem)}.</p>` : ""}
    ${tooSenior(job) ? `<p class="note bad"><b>They ask for ${esc(job.asks)}.</b> That's more than you have.${job.expMissed ? " My score missed that, so read it as lower." : ""}</p>` : ""}
    ${elsewhere(job) ? `<p class="note">This is in ${esc(job.where)}, which isn't one of your places (${esc(D.settings.places.join(", "))}).</p>` : ""}
    <dl class="facts"><div><dt>Pay</dt><dd>${esc(job.pay || "Not stated")}</dd></div><div><dt>Experience</dt><dd>${esc(job.asks || "Not stated")}</dd></div>
      <div><dt>Employees say</dt><dd>${ratings}</dd>${job.culture ? `<dd class="soft small">My reading: culture ${job.culture} of 5, outlook ${job.outlook} of 5</dd>` : ""}</div>
      <div><dt>Still open</dt><dd>${job.checked ? `Yes, checked ${day(job.checked)}` : "Not checked"}</dd><dd class="soft small">${posted(job)}</dd>${job.sources?.length ? `<dd class="soft small">Found on ${esc(job.sources.join(", "))}</dd>` : ""}<dd><a class="small" href="${webLink(job.url)}" target="_blank" rel="noreferrer">Open on ${esc(hostOf(job.url))}</a></dd></div></dl>
    ${whoToAsk(job)}
    ${
      job.intel
        ? `<section><h2>What I found about ${esc(job.company)}</h2><ul class="intel">${intelOf(job)
            .map((t) => `<li>${esc(t)}</li>`)
            .join("")}</ul></section>`
        : ""
    }
    ${job.parts.length || job.note ? whyPicked(job, full, low) : ""}
    <section><h2>The posting</h2><div class="prose posting" data-id="${job.id}">${esc(postingOf(job)) || "I don't have the text of this one."}</div>${job.cut && POSTINGS[job.id] === undefined ? `<p class="small soft" id="more-posting">Fetching the rest of it</p>` : ""}</section></div>
    <div class="dock only-p">${jobButtons(job)}</div>`;
}
/* the people who could put in a word, the ones already connected first */
function whoToAsk(job) {
  const people = [...job.people].sort((a, b) => connected(b) - connected(a));
  if (!people.length)
    return `<section class="people"><h2>People to ask</h2><p class="soft">I don't know anyone at ${esc(job.company)} yet. <button class="link" data-do="findref" data-id="${job.id}">Find someone who could refer me</button></p></section>`;
  return `<section class="people"><h2>People to ask</h2><ul class="rows">${people.map((p) => personRow(job, p)).join("")}</ul></section>`;
}
const whyPicked = (job, full, low) =>
  `<section><h2>Why I picked it</h2>${job.note ? `<p>${esc(job.note)}</p>` : ""}${
    job.parts.length
      ? `<p class="mynote">${full.length ? `Full marks for ${esc(andList(full))}.` : ""}${low.length ? ` Weakest on ${esc(andList(low))}.` : ""}</p><div class="fits">${fitLine(job)}</div>
      <table class="parts"><tbody>${job.parts.map((p) => `<tr><th scope="row">${esc(p.name)}</th><td class="num">${p.got} of ${p.of}</td><td class="soft">${esc(p.why)}</td></tr>`).join("")}</tbody></table>`
      : ""
  }</section>`;
const askedAbout = (job) => everyItem().filter((x) => !isApp(x) && x.job?.id === job.id);
function personRow(job, person) {
  const how = connected(person)
      ? "You're connected"
      : person.connected === "pending"
        ? "Request sent"
        : person.kind.startsWith("recruiter")
          ? "Recruiter"
          : "Not connected",
    asked = askedAbout(job).find((x) => x.who === person.name);
  const button = asked
    ? `<a class="btn" href="#/approve/${asked.id}">${asked.state === "proposed" ? "See the note" : stateOf(asked)}</a>`
    : person.connected === "pending"
      ? ""
      : `<button class="btn" data-do="askfor" data-id="${job.id}" data-person="${person.id}">${connected(person) ? "Ask for a referral" : "Connect"}</button>`;
  return `<li><div><b>${esc(person.name)}</b><br><span class="small">${esc(person.title)}</span></div><div class="ask"><span class="small">${how}</span>${button}</div></li>`;
}
function jobButtons(job) {
  const mine = waitingFor(job),
    refer = `<button class="btn" data-do="referral" data-id="${job.id}">Ask for a referral</button>`,
    save = `<button class="btn" data-do="keep" data-id="${job.id}" aria-pressed="${job.saved}">${job.saved ? "Saved" : "Save"}</button>`;
  if (applied(job))
    return `<b class="good">Applied, ${ago(sentFor(job)?.at || Date.parse(job.stageAt)).toLowerCase()}</b>${refer}<a class="btn" href="#/sent">Everything I carried</a>`;
  if (job.no) return `<b>Turned down</b><button class="btn" data-do="unno" data-id="${job.id}">Put it back</button>`;
  const first = mine
    ? `<a class="btn go" href="#/approve/${mine.id}">Read the application</a>`
    : isPreparing(job)
      ? `<span class="btn go busy" aria-disabled="true">Preparing it</span>`
      : `<button class="btn go" data-do="prepare" data-id="${job.id}">Prepare application</button>`;
  return `${first}${refer}<button class="btn" data-do="notme" data-id="${job.id}">Not for me</button>${save}`;
}

/* Ask for a referral: who is there (connected first), what was asked already, or both at once with the bot */
function referralSheet(job) {
  const people = [...job.people].sort((a, b) => connected(b) - connected(a)),
    asked = [
      ...new Map(
        askedAbout(job)
          .sort((a, b) => a.at - b.at)
          .map((x) => [nameOf(x), x]),
      ).values(),
    ].reverse(), // the newest ask to each person
    known = friends(job);
  const askedRows = asked.map(
    (x) =>
      `<li class="it"><div><b><a href="#/approve/${x.id}">${esc(nameOf(x))}</a></b><p class="small soft">${kindName(x)}, ${x.state === "proposed" ? (textOf(x) ? "waiting for your yes" : "no words yet") : stateOf(x).toLowerCase()}, ${ago(x.at).toLowerCase()}</p></div></li>`,
  );
  const both =
    known.length && !applied(job)
      ? `<button class="btn go" data-do="both" data-id="${job.id}">Do both: referral first, application ready behind it</button>`
      : "";
  sheet(`<div class="stack"><h2 id="sheet-title">A referral at ${esc(job.company)}</h2>${both ? `<div class="row">${both}</div>` : ""}
    ${people.length ? `<ul class="rows">${people.map((p) => personRow(job, p)).join("")}</ul>` : `<p>I don't know anyone at ${esc(job.company)} yet.</p>`}
    ${asked.length ? `<h3>Already asked</h3><ul class="rows">${askedRows.join("")}</ul>` : ""}
    <div class="row"><button class="btn ${known.length ? "" : "go"}" data-do="findref" data-id="${job.id}">${people.length ? "Find someone else" : "Find someone who could refer me"}</button><button class="btn bare" data-do="close">Close</button></div>
    <p class="small soft">Nothing goes out without your yes.</p></div>`);
}
const bothWords = (job) =>
  `Write to ${andList(
    friends(job)
      .slice(0, 2)
      .map((p) => p.name),
  )} for a referral for this job first. Then prepare the application, so it's ready behind it. I'll read and approve each one.`;

/* the filters of the jobs list, in a sheet so the list keeps its room */
function filterSheet() {
  const pool = jobPool(),
    f = S.filter,
    by = (pick) =>
      [
        ...pool.reduce(
          (n, job) =>
            [pick(job)]
              .flat()
              .filter(Boolean)
              .reduce((m, v) => m.set(v, (m.get(v) || 0) + 1), n),
          new Map(),
        ),
      ].sort((a, b) => b[1] - a[1]),
    options = (key, list, any) =>
      `<select id="f-${key}" data-filter="${key}"><option value="">${any}</option>${list.map(([v, n]) => `<option value="${esc(v)}" ${f[key] === v ? "selected" : ""}>${esc(v)} (${n})</option>`).join("")}</select>`;
  const sources = by((job) => job.sources || []);
  sheet(`<div class="stack"><h2 id="sheet-title">Filters</h2>
    ${sources.length ? `<div class="q"><label for="f-source">Where I found it</label>${options("source", sources, "Anywhere")}</div>` : ""}
    <div class="q"><label for="f-place">Place</label>${options("place", by(townOf), "Any place")}</div>
    <label class="switch"><input type="checkbox" data-filter="remote" ${f.remote ? "checked" : ""}><span><b>Remote only</b></span></label>
    <div class="q"><label for="f-company">Company</label>${options(
      "company",
      by((job) => job.company),
      "Any company",
    )}</div>
    <div><b>Posted</b><div class="chips">${POSTED.map(([n, t]) => `<button class="chip" data-posted="${n}" aria-pressed="${f.posted === n}">${t}</button>`).join("")}</div></div>
    <div class="row"><button class="btn go" data-do="close">Show ${jobList().length} jobs</button><button class="btn bare" data-do="nofilters">Clear all</button></div></div>`);
}
function setFilter(key, value) {
  S.filter[key] = value;
  S.more = 40;
  jobs(location.hash.split("/")[2]);
  filterSheet();
}
/* where the bot looks for jobs, and how its last rounds went */
function coverageSheet() {
  const c = D.coverage || {},
    w = c.week || {},
    n = (x) => (x ?? 0).toLocaleString("en-IN"),
    week = (k) => w[k]?.week ?? 0;
  const said = w.found
    ? `This week I ran ${n(week("asked"))} searches and saw ${n(week("found"))} postings, ${n(week("new"))} of them new. I read ${n(week("read"))} in full${week("unreadable") ? ` (${n(week("unreadable"))} pages wouldn't open)` : ""} and judged ${n(week("judged"))}, ${n(w.judged?.today)} of them today.${week("failed") ? ` ${n(week("failed"))} searches failed.` : ""}`
    : "";
  const tiles = Object.entries(c.counts || {})
    .map(([k, v]) => `<li><b>${n(v)}</b><span>${esc(cap(k))}</span></li>`)
    .join("");
  const repairs = (c.repairs || [])
    .map((r) => `<li>${esc(r.what)} <span class="soft small">Since ${esc(day(r.since))}${r.days ? `, ${plural(r.days, "day")}` : ""}</span></li>`)
    .join("");
  const rows = (c.sweeps || [])
    .map(
      (s) =>
        `<tr><th scope="row">${esc(s.source)}</th><td class="num">${n(s.searches)}</td><td>${s.at ? esc(ago(Date.parse(s.at))) : "Never"}</td><td class="num">${n(s.found)}</td><td class="num">${n(s.new)}</td><td class="${s.error ? "warn" : "soft"}">${esc(s.error || (s.failing ? `${s.failing} failing` : "Fine"))}</td></tr>`,
    )
    .join("");
  sheet(`<div class="stack"><h2 id="sheet-title">Where I look</h2>${said ? `<p>${said}</p>` : ""}
    ${tiles ? `<ul class="tiles">${tiles}</ul>` : ""}
    ${repairs ? `<h3>What I'm repairing</h3><ul class="repairs">${repairs}</ul>` : ""}
    ${rows ? `<h3>Each place</h3><div class="scroll-x"><table class="parts"><thead><tr><th>Where</th><th>Searches</th><th>Last looked</th><th>Found</th><th>New</th><th>How it went</th></tr></thead><tbody>${rows}</tbody></table></div>` : "<p>I haven't kept a record of my rounds yet.</p>"}
    <div class="row"><button class="btn" data-do="close">Close</button></div></div>`);
}

/* a request was replaced by a newer version while it was on screen: go to the new one, the earlier words kept */
function followNewer(before) {
  const newer = waiting().find((x) => x.id !== before.id && x.what === before.what && x.target && x.target === before.target);
  if (!newer) return false;
  if (isApp(before))
    for (const field of before.form) {
      const typed = S.form[`${before.id}:${field.id}`],
        same = newer.form.find((other) => other.q === field.q);
      if (typed !== undefined && same && !String(same.a ?? "").trim()) S.form[`${newer.id}:${same.id}`] = typed;
    }
  save("form", S.form);
  const words = textOf(before);
  if (words.trim() && words !== textOf(newer)) {
    (S.was[newer.id] ??= []).push(words);
    save("was", S.was);
  }
  go(`#/approve/${newer.id}`);
  toast("I replaced this with a newer version. Your earlier words are under Earlier wording.", null, "", true);
  return true;
}

/* ---------- approve ---------- */
function approve(id) {
  if (id === "all") return everything();
  const asked = id && itemById(id);
  if (id && !asked) return missing();
  if (asked && asked.state !== "proposed") return gone(asked);
  const line = live(),
    m = asked || line[0] || waiting()[0];
  if (!m)
    return ($("#main").innerHTML =
      `<div class="wrap all"><section class="card"><h1>Nothing is waiting for you</h1>${inTheWorks() || "<p>When I have something to send, it waits here until you've read it and said yes.</p>"}<div class="row after"><a class="btn go" href="#/jobs">Look at the jobs</a><a class="btn" href="#/sent">Everything I carried</a></div></section></div>`);
  if (!line.includes(m)) line.unshift(m);
  const n = line.length;
  $("#main").innerHTML =
    `<div class="queue" aria-label="Waiting for you"><div class="wire" style="--w:calc(${n} * max(128px, 8rem) + 40px)">${sagLine}${line.map((x, i) => `<a class="bird ${old(x) ? "asleep" : ""}" data-id="${x.id}" href="#/approve/${x.id}" ${x === m ? 'aria-current="true"' : ""} style="${place(((i + 0.5) * 100) / n)}">${pg(poseOf(x))}${tie(x, true)}</a>`).join("")}</div></div>
    ${isApp(m) ? appView(m) : msgView(m)}`;
  const queue = $(".queue");
  queue.scrollLeft = $(".queue [aria-current]").offsetLeft - queue.clientWidth / 2;
  if (isApp(m) && $("#embed")) mountDoc($("#embed").dataset.doc, $("#embed"));
  if ($(".screen")) watchSite();
  if (S.draftNow === m.id && !textOf(m)) draft(m);
  S.draftNow = "";
}
const missing = () =>
  ($("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>That one is gone</h1><p>It was taken back, or replaced by a newer version.</p><div class="row after"><a class="btn go" href="#/approve">See what's waiting</a></div></section></div>`);

/* already decided: what went out, and while there is time, the way back */
const sentFiles = (x) =>
  `<p class="files">${[
    ["resume", "The resume"],
    ["letter", "The cover letter"],
  ]
    .filter(([k]) => x.sent?.[`${k}_pdf`])
    .map(([k, name]) => `<a class="btn" href="/api/sent/${x.id}/${k}" target="_blank" rel="noreferrer">${name}, PDF</a>`)
    .join(
      " ",
    )}</p>${x.goesTo ? `<p class="soft">${x.state === "done" ? "Sent" : "Goes"} to <a href="${webLink(x.goesTo)}" target="_blank" rel="noreferrer">${esc(hostOf(x.goesTo))}</a></p>` : ""}`;
function gone(x) {
  const yes = x.state !== "rejected",
    back = canCallBack(x) || !yes;
  const said = yes ? (x.state === "done" ? "This is what went out:" : "This is what goes out:") : "Nothing was sent.";
  const what = isApp(x)
    ? `<dl class="facts sentform">${x.form.map((f) => `<div><dt>${esc(f.q)}</dt><dd>${esc(f.a)}</dd></div>`).join("")}</dl>${sentFiles(x)}`
    : `${x.subject ? `<p class="soft">Subject: ${esc(x.subject)}</p>` : ""}<div class="prose note plain">${esc(x.text) || esc(x.about)}</div>`;
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><p class="soft">${kindName(x)}, ${stateOf(x).toLowerCase()} ${ago(x.at).toLowerCase()}</p><h1>${esc(titleOf(x))}</h1><p><b>${yes ? "You said yes." : "You skipped this."}</b> ${said}</p>${what}
    <div class="row after">${back ? `<button class="btn" data-do="back" data-id="${x.id}">${yes ? "Call it back" : "Put it back"}</button>` : ""}<a class="btn go" href="#/approve">Next one</a></div></section></div>`;
}

/* why it can't be sent as it is, or nothing */
function blocker(m, text = textOf(m)) {
  if (!WORDED.includes(m.kind)) return "";
  if (!text.trim()) return "It can't fly without a letter.";
  if (m.kind === "email" && !subjectOf(m).trim()) return "An email needs a subject.";
  if (m.kind === "connection" && text.length > CONNECT_LIMIT) return `Too heavy: ${text.length - CONNECT_LIMIT} characters over LinkedIn's limit.`;
  return "";
}
const perch = (x) => pg(poseOf(x), "perch").replace("<i ", '<i id="perch" style="view-transition-name:bird" ');
const yesButton = (x, label, why) =>
  old(x)
    ? `<button class="btn go" data-do="again" data-id="${x.id}">Look at it again</button>`
    : `<button class="btn go" data-do="yes" data-id="${x.id}" ${why ? "disabled" : ""}>${label}</button>`;
const verb = (m) => (m.kind === "other" ? "Yes, do it" : "Approve and send");

function msgView(m) {
  const text = textOf(m),
    limit = m.kind === "connection" ? ` of ${CONNECT_LIMIT}` : "",
    first = nameOf(m).split(" ")[0],
    earlier = S.was[m.id]?.length || (m.text && text !== m.text);
  const letter =
    m.kind === "other" && !m.text
      ? `<div class="prose note plain">${esc(m.about)}</div>`
      : `${m.kind === "email" ? emailHead(m) : ""}<label for="msg">Exactly what I'll send</label><textarea id="msg" data-msg="${m.id}" placeholder="No words yet. Write them here, or press Write it for me.">${esc(text)}</textarea>
        <div class="row under"><button class="btn" data-do="draft" data-id="${m.id}">${text ? "Ask me to change it" : "Write it for me"}</button>${earlier ? `<button class="btn bare" data-do="wasback" data-id="${m.id}">${icon("undo")}Earlier wording</button>` : ""}<span class="small num ${blocker(m, text) && text ? "warn" : "soft"}" id="len">${text.length}${limit} characters</span></div><p class="small warn" id="odd">${oddFigures(m, text)}</p>`;
  return `<div class="wrap desk"><section class="card letter"><p class="what">${kindName(m)}</p><h1>${esc(nameOf(m))}</h1><p class="because">${esc(m.reason || m.about)}</p>
      ${old(m) ? `<p class="note">This one fell asleep on ${day(m.expires)}. If you still want it, I check that it makes sense and bring it back.</p>` : ""}${letter}</section>
    ${whyView(m, first)}</div>
    <div class="wrap dock card">${yesButton(m, verb(m), blocker(m, text))}<button class="btn" data-do="no" data-id="${m.id}">Skip</button><span class="grow">${old(m) ? "" : blocker(m, text)}</span>${perch(m)}</div>`;
}
const emailHead = (
  m,
) => `<dl class="mail"><div><dt>To</dt><dd>${esc((m.to || m.who).replace(/^email:/, "")).replace("@", "@<wbr>")}</dd></div><div><dt><label for="subj">Subject</label></dt><dd><input type="text" id="subj" data-subject="${m.id}" value="${esc(subjectOf(m))}"></dd></div>
  ${m.attached.length ? `<div><dt>Attached</dt><dd>${esc(m.attached.map((path) => path.split("/").at(-1)).join(", "))}</dd></div>` : ""}</dl>`;
function whyView(m, first) {
  const p = m.person,
    job = m.job && (D.jobs.find((x) => x.id === m.job.id) || m.job);
  const who = p
    ? `<div><dt>Who</dt><dd>${esc(p.title || "Their title isn't known")}${orgOf(m) ? `, ${esc(orgOf(m))}` : ""}</dd><dd class="soft small">${ROLE[p.role] || ""}</dd></div>`
    : "";
  const link =
    m.kind === "email" || !p
      ? ""
      : `<div><dt>On LinkedIn</dt><dd>${m.known !== null ? `Connected${m.known ? `, as of ${day(m.known)}` : ""}` : "Not connected when I last looked"}</dd></div>`;
  const how = {
      message: "As a LinkedIn message, from your account",
      connection: "As the note of a LinkedIn connection request, from your account",
      email: "By email, from your address",
    }[m.kind],
    way = how ? `<div><dt>How it goes</dt><dd>${how}</dd></div>` : "";
  const behind = job
    ? `<div><dt>The job behind it</dt><dd><a href="#/jobs/${job.id}">${esc(job.title)}</a>, ${esc(job.company || "")}</dd>${job.fit ? `<dd class="soft small">Fit ${job.fit} out of 100</dd>` : ""}</div>`
    : "";
  const nothing = m.expires
    ? `<div><dt>If you do nothing</dt><dd>${old(m) ? "It keeps sleeping. Nothing gets sent." : `It waits until ${day(m.expires)}, then falls asleep.`}</dd></div>`
    : "";
  return `<aside class="card why"><h2>Why ${esc(p ? first : "this")}</h2><dl>${who}${link}${way}${behind}${nothing}</dl>${m.link ? `<div class="row"><a class="btn" href="${webLink(m.link)}" target="_blank" rel="noreferrer">See their profile</a></div>` : ""}${m.about && m.reason ? `<details><summary>My own note</summary><p class="small">${esc(m.about)}</p></details>` : ""}</aside>`;
}
function oddFigures(m, text) {
  const known = JSON.stringify(D.resume?.data || {}) + (m.job?.title || "") + m.about + m.reason,
    odd = text ? newFigures(text, known) : [];
  return odd.length ? `${esc(odd.join(", "))} ${odd.length > 1 ? "aren't" : "isn't"} in your resume. Is it right?` : "";
}

/* an application: the form, its own copy of the resume, the letter, the posting */
function fromLine(app, field) {
  const now = String(answer(app, field)),
    changed = S.form[`${app.id}:${field.id}`] !== undefined && now !== String(field.a ?? ""),
    key = `data-id="${app.id}" data-field="${field.id}"`;
  if (!now.trim())
    return (
      esc(field.need || (field.optional ? "You can leave this empty." : "I don't know this, and I never guess.")) +
      (field.a ? ` <button class="link" data-do="mine" ${key}>Put mine back</button>` : "")
    );
  if (changed)
    return `You wrote this. <button class="link" data-do="remember" ${key}>Use it on every form</button>${field.a ? ` <button class="link" data-do="mine" ${key}>Put mine back</button>` : ""}`;
  return esc((field.a && field.from) || "You told me this once. I use it on every form.");
}
const oddIn = (text) => {
  const odd = newFigures(text || "", JSON.stringify(D.resume?.data || {}) + JSON.stringify(D.settings));
  return odd.length ? `<p class="small warn">${esc(odd.join(", "))} ${odd.length > 1 ? "aren't" : "isn't"} in your resume. Is it right?</p>` : "";
};
const CHECK_ME = "I wrote this from your resume and the posting. Check that every sentence is true of you.";
function formView(app) {
  const missingFirst = [...app.form].sort((a, b) => !String(b.a || "").trim() - !String(a.a || "").trim());
  return `<div class="form">${missingFirst
    .map((field) => {
      const value = String(answer(app, field)),
        id = `f-${field.id}`,
        need = !value.trim() && !field.optional,
        attributes = `id="${id}" data-f="${field.id}" data-app="${app.id}"`;
      const box = field.options?.length
        ? `<select ${attributes}><option value=""></option>${field.options.map((option) => `<option ${option === value ? "selected" : ""}>${esc(option)}</option>`).join("")}</select>`
        : field.long || value.length > 70
          ? `<textarea ${attributes}>${esc(value)}</textarea>`
          : `<input type="text" ${attributes} value="${esc(value)}">`;
      return `<div class="q ${need ? "need" : ""}"><label for="${id}">${esc(field.q)}</label>${box}<div class="from">${fromLine(app, field)}</div>${/^I wrote/i.test(field.from || "") ? `<p class="small soft">${CHECK_ME}</p>${oddIn(value)}` : ""}</div>`;
    })
    .join("")}</div>`;
}
const gapWords = (n) =>
  n ? `${count(n)} ${n === 1 ? "answer only you know is" : "answers only you know are"} missing.` : "What you see is what gets sent.";
const STEPS = ["Found", "Checked", "Tailored", "Your yes", "Sent", "Reply"];
function appView(app) {
  const job = D.jobs.find((x) => x.id === app.job?.id) || app.job || {},
    small = innerWidth <= 900,
    missing = gaps(app).length;
  if (!app.form.length) return emptyApp(app, job);
  const docs = [
    ["resume", "Resume", `app-${app.id}`],
    ["letter", "Cover letter", `letter-${app.id}`],
  ].filter(([, , id]) => D.docs[id]);
  const tabs = [...(small ? [["form", "Form"]] : []), ...docs, ["posting", "Posting"], ["browser", "Browser"]],
    tab = tabs.some(([k]) => k === S.tab) ? S.tab : tabs[0][0];
  const beside =
    tab === "form"
      ? formView(app)
      : tab === "posting"
        ? `<div class="prose">${esc(job.text || "I don't have the text of this one.")}</div>`
        : tab === "browser"
          ? browserPane(
              app.goesTo || job.url,
              `Open the application form for request ${app.id} in my browser and fill in every answer as it stands now. Don't submit.`,
            )
          : `${tab === "letter" ? `<div class="checkme"><p class="small soft">${CHECK_ME}</p>${oddIn(D.docs[`letter-${app.id}`].data.p.join(" "))}</div>` : ""}<div id="embed" data-doc="${docs.find(([k]) => k === tab)[2]}"></div>`;
  const best = (job.parts || [])
    .filter((p) => p.got === p.of)
    .map((p) => p.name)
    .slice(0, 3);
  return `<div class="wrap desk wide"><section class="card"><h1>${esc(job.title || app.about)}</h1><p class="what">${esc([job.company, job.where].filter(Boolean).join(", "))}</p>
      <dl class="mail">${job.fit ? `<div><dt>Fit</dt><dd><a href="#/jobs/${job.id}">${job.fit} out of 100</a>${best.length ? `. ${esc(cap(andList(best)))} fit fully.` : ""}</dd></div>` : ""}<div><dt>Goes to</dt><dd><a href="${webLink(app.goesTo || job.url)}" target="_blank" rel="noreferrer">${esc(hostOf(app.goesTo || job.url))}</a>${job.checked ? `, still open on ${day(job.checked)}` : ""}</dd></div>
      ${docs.length ? `<div><dt>With</dt><dd>${docs.map(([k, name]) => `<button class="link" data-tab="${k}">${name.toLowerCase()}</button>`).join(" and ")}</dd></div>` : ""}<div><dt>Until</dt><dd>${old(app) ? `It fell asleep on ${day(app.expires)}.` : `${day(app.expires)}. Then it falls asleep and nothing is sent.`}</dd></div></dl>
      <ol class="steps" aria-label="Progress">${STEPS.map((s, i) => `<li class="${i < 3 ? "done" : i === 3 ? "now" : ""}" ${i === 3 ? 'aria-current="step"' : ""}>${s}</li>`).join("")}</ol>${small ? "" : formView(app)}</section>
    <section class="card ${tab === "form" ? "" : "proof"}"><div class="chips" role="tablist">${tabs.map(([k, t]) => `<button class="chip" role="tab" data-tab="${k}" aria-selected="${tab === k}">${t}</button>`).join("")}</div>${beside}</section></div>
    <div class="wrap dock card">${yesButton(app, "Approve and apply", missing)}<button class="btn" data-do="no" data-id="${app.id}">Skip</button><span class="grow" id="gap">${old(app) ? "" : gapWords(missing)}</span>${perch(app)}</div>`;
}
const emptyApp = (
  app,
  job,
) => `<div class="wrap desk"><section class="card letter"><p class="what">Job application</p><h1>${esc(job.title || app.about)}</h1><p class="because">${esc(app.reason || app.about)}</p>
    <p class="note">I suggested this one but never filled in the form. Ask me to, and it comes back with every answer and a resume for you to read.</p></section>
    ${job.id ? `<aside class="card why"><h2>The job</h2><p><a href="#/jobs/${job.id}">${esc(job.title)}, ${esc(job.company || "")}</a></p></aside>` : ""}</div>
    <div class="wrap dock card">${job.id ? `<button class="btn go" data-do="prepare" data-id="${job.id}">Prepare it</button>` : `<button class="btn go" data-do="again" data-id="${app.id}">Prepare it</button>`}<button class="btn" data-do="no" data-id="${app.id}">Skip</button><span class="grow"></span>${perch(app)}</div>`;

function everything() {
  const all = waiting().filter((x) => S.kind === "all" || x.kind === S.kind),
    asleep = all.filter(old);
  const chips = [
    ["all", "All"],
    ["application", "Applications"],
    ["message", "Messages"],
    ["connection", "Connections"],
    ["email", "Emails"],
  ];
  const row = (x) =>
    `<li><a class="mrow" href="#/approve/${x.id}">${pg(poseOf(x))}<span><b>${esc(titleOf(x))}</b><p>${esc(isApp(x) ? (x.form.length ? "The form and the resume are ready to read." : "The form isn't filled in yet.") : x.reason || textOf(x) || x.about)}</p></span><span class="small soft">${x.expires ? `${old(x) ? "slept" : "until"} ${day(x.expires)}` : ""}</span></a>${old(x) ? `<button class="btn" data-do="no" data-id="${x.id}" data-stay="1" aria-label="Skip ${esc(nameOf(x))}">Skip</button>` : ""}</li>`;
  const part = (title, list, more = "") =>
    list.length ? `<div class="between"><h2>${title}</h2>${more}</div><ul class="rows">${list.map(row).join("")}</ul>` : "";
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>The whole flock</h1><div class="chips">${chips.map(([k, t]) => `<button class="chip" data-kind="${k}" aria-pressed="${S.kind === k}">${t}</button>`).join("")}</div>
    ${part(
      "Ready to fly",
      all.filter((x) => !old(x) && ready(x)),
    )}${part(
      "No letter yet",
      all.filter((x) => !old(x) && !ready(x)),
    )}${part("Asleep", asleep, asleep.length > 1 ? `<button class="btn" data-do="restall">Skip all ${asleep.length}</button>` : "")}
    <p class="decided"><a href="#/sent">What you already decided</a></p>${all.length ? "" : `<p class="empty">Nothing of this kind is waiting.</p>`}</section></div>`;
}

/* ---------- deciding: the next one is on screen at once; the bird flies over it, and the server hears of it meanwhile ---------- */
async function decide(id, yes, stay) {
  const x = itemById(id);
  if (!x || x.state !== "proposed") return;
  flushTyping();
  const list = old(x) ? waiting().filter(old) : live().filter((w) => ready(w) || w === x),
    i = list.indexOf(x),
    next = list[i + 1] || list[i - 1] || live().find((w) => w !== x);
  const body = isApp(x)
      ? JSON.stringify({ ...x.sent, fields: x.form.map(({ id: number, ...field }) => ({ ...field, a: answer(x, { ...field, id: number }) })) })
      : wordsOf(x),
    saving = D.docs[`app-${id}`]?.saving || D.docs[`letter-${id}`]?.saving;
  if (yes) takeOff($("#perch"));
  Object.assign(x, { state: yes ? "approved" : "rejected", at: Date.now(), hold: yes ? Date.now() + 30000 : 0 });
  toast(
    yes ? (x.kind === "other" ? "Right away." : `Off to ${nameOf(x)}.`) : `${nameOf(x)} skipped.`,
    () => undecide(id),
    yes ? "Call it back" : "Undo",
    true,
    yes ? 28000 : 15000,
  );
  draw.focus = !stay;
  if (stay) route();
  else go(next ? `#/approve/${next.id}` : "#/today");
  const send = async () => {
    await saving;
    if (isOwn(x)) await sendOwn(x, yes);
    else replaceItem((await api("decide", { id: +id, yes, ...(yes ? { body, subject: x.kind === "email" ? subjectOf(x) : undefined } : {}) })).event);
  };
  try {
    await (DECIDING[id] = send());
  } catch (error) {
    Object.assign(x, { state: "proposed", hold: 0 });
    toast(`${nameOf(x)} is back: ${error.message}`, null, "", true);
    if (yes) takeOff($("#nav"), true);
    route();
  }
}
const wordsOf = (x) => (WORDED.includes(x.kind) || x.text ? textOf(x) : undefined);
const isOwn = (x) => String(x.id).startsWith("ask-");
const DECIDING = {}, // answers on their way to the server, by request
  MOVED = {}; // a request started here gets its number once it is sent
function replaceItem(event) {
  const at = D.items.findIndex((x) => x.id === String(event.id));
  if (at < 0) D.items.unshift(itemOf(event));
  else D.items[at] = itemOf(event);
  relink();
}
async function undecide(id) {
  try {
    await DECIDING[id];
    const x = itemById(MOVED[id] || id);
    if (!x) return;
    const wasYes = x.state === "approved";
    if (x.state !== "proposed") replaceItem((await api("undecide", { id: +x.id })).event);
    if (wasYes) toast("Back on the wire. Nothing went out.", null, "", true);
    takeOff($("#perch") || $("#nav"), true);
    go(`#/approve/${x.id}`);
  } catch (error) {
    toast(error.message);
  }
}

/* a referral ask or a connection request, started from a job by the person */
function askFor(job, personId) {
  const person = job.people.find((p) => p.id === personId),
    known = connected(person),
    id = `ask-${job.id}-${person.id}`;
  if (!S.asks.some((x) => x.id === id)) {
    S.asks.unshift({
      id,
      state: "proposed",
      kind: known ? "message" : "connection",
      what: known ? "referral_ask" : "connect",
      contact: person.id,
      who: person.name,
      text: "",
      subject: "",
      to: "",
      attached: [],
      link: person.url,
      at: Date.now(),
      asked: Date.now(),
      hold: 0,
      about: known
        ? `Ask ${person.name} for a referral for ${job.title} at ${job.company}`
        : `Connect with ${person.name} (${person.title}) about ${job.title} at ${job.company}`,
      reason: known
        ? `${person.name} works at ${job.company}, and you're already connected. A referral there gets read before a cold application.`
        : `${person.name} is at ${job.company}, where you'd like the ${job.title} role.`,
      person: { title: person.title, company: person.company || job.company, role: person.kind },
      known: known ? person.asOf || "" : null,
      job: { id: job.id, title: job.title, company: job.company, url: job.url, fit: job.fit },
    });
    save("asks", S.asks);
  }
  S.draftNow = id; // its words are written at once
  go(`#/approve/${id}`);
}
async function sendOwn(x, yes) {
  const keepRest = () => {
    S.asks = S.asks.filter((other) => other !== x);
    save("asks", S.asks);
  };
  if (!yes) return keepRest();
  const card = {
    who: x.who,
    title: x.person.title,
    company: x.person.company,
    url: x.link,
    connected: x.known !== null ? "yes" : "no",
    contact: x.contact,
    job: x.job,
  };
  const { event } = await api("own", { kind: x.what, contact: x.contact, body: textOf(x), reason: x.reason, card });
  keepRest();
  MOVED[x.id] = String(event.id);
  replaceItem(event);
}
