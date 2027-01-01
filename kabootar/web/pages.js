"use strict";
/* The pages where you read and decide: Today, Approve, Everything I carried. Jobs and People have files of their own. */

/* ---------- state: what is on screen, and what was typed but not decided yet ---------- */
const S = {
  text: load("text", {}), // wording being edited, by request
  form: load("form", {}), // answers being edited, "request:question"
  subject: load("subject", {}),
  sure: load("sure", {}), // answers of the day they said are still right: "request:question" -> {v, at}
  was: load("was", {}), // earlier wordings
  asks: load("asks", []), // started here, from a job, and not sent yet
  seen: load("seen", {}),
  preparing: load("preparing", {}), // jobs the bot was asked to prepare, and when
  tab: load("tab", "form"),
  draftNow: "", // a request started from a job: its words are written at once
  kind: "all",
  sent: "",
  show: "page",
};
/* New since the last visit. A visit lasts while something is touched, and ends after two hours without. */
const AWAY = 72e5;
const Visit = (() => {
  const was = load("visit", null);
  return was ? { ...was } : { before: Date.now() - 864e5, at: Date.now() };
})();
let visitSaved = 0;
function stillHere() {
  const now = Date.now();
  if (now - Visit.at > AWAY) Visit.before = Visit.at;
  Visit.at = now;
  if (now - visitSaved < 6e5) return;
  visitSaved = now;
  save("visit", { ...Visit });
}
stillHere();
for (const touch of ["pointerdown", "keydown"]) document.addEventListener(touch, stillHere, { capture: true, passive: true });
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
/* a connection request's note, by LinkedIn's rules (ledger.py): how long, and how many are left this month (Infinity with Premium) */
const noteLimit = () => KB.me.notes.characters;
const notesLeft = () => (KB.me.notes.most === null ? Infinity : Math.max(0, KB.me.notes.most - KB.me.notes.used));
/* a request that goes through an account the browser is not signed in to */
const siteOf = (x) => x.site ?? (["connection", "message"].includes(x.kind) && isOwn(x) ? "linkedin" : null);
const signedOut = (x) => !!siteOf(x) && KB.status?.sites?.[siteOf(x)] === false;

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
  [/^(home |street |current |permanent )?address( line 1| \(.*\))?$|street/i, "address"],
  [/address line 2|locality/i, "address2"],
  [/post(al)? ?code|pin ?code|^zip/i, "postcode"],
  [/^(city|town)\b/i, "town"],
  [/^(state|province)\b/i, "state"],
];
/* what they told us once, for a question the bot left empty; a drop-down takes it only when it is one of its choices */
function standing(field) {
  const known = D.settings.questions?.[field.q] ?? D.settings[STANDING.find(([ask]) => ask.test(field.q))?.[1]] ?? "";
  return field.options?.length && !field.options.includes(known) ? "" : known;
}
const answer = (app, field) => S.form[`${app.id}:${field.id}`] ?? (field.a || standing(field));
const gaps = (app) => app.form.filter((field) => !field.optional && !String(answer(app, field)).trim());
/* the notice period, the day they can start: said anew on every form, because what they decide about it can change (EACH_TIME in ledger.py) */
const EACH_TIME =
  /notice[ -]?period|notice \(|days?.{0,12}notice|how soon|when (can|could|would) you (start|join|be available)|(earliest|available|availability|preferred|expected|proposed|desired).{0,25}(start|join)|days to join/i;
const eachTime = (field) => EACH_TIME.test(field.q) && !/privacy/i.test(field.q);
const SURE_FOR = 3 * 864e5; // what they said about it is good for so long
const sure = (app, field) => {
  const said = S.sure[`${app.id}:${field.id}`];
  return !eachTime(field) || (said?.v === String(answer(app, field)) && Date.now() - said.at < SURE_FOR);
};
function saySure(app, field) {
  S.sure[`${app.id}:${field.id}`] = { v: String(answer(app, field)), at: Date.now() };
  save("sure", S.sure);
}
/* what they typed as an answer, wherever the box stands */
function typed(app, field, value) {
  S.form[`${app.id}:${field.id}`] = value;
  save("form", S.form);
  if (eachTime(field)) saySure(app, field); // typed on this very form: that is an answer
}
/* an application to the same job that went out before this one: from here, or known from their mail or a site */
const sameTitle = (a, b) =>
  !!a &&
  !!b &&
  a
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim() ===
    b
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, " ")
      .trim();
function earlier(app) {
  const other = D.tracked.find(
    (a) => a.stage !== "preparing" && (a.job === app.job?.id || (sameTitle(a.title, app.job?.title) && sameTitle(a.company, app.job?.company))),
  );
  return app.before
    ? { at: app.before.at, to: `#/approve/${app.before.id}` }
    : other
      ? { at: other.sentAt || other.at, to: `#/applied/${other.id}` }
      : null;
}
const toCheck = (app) => app.form.filter((field) => String(answer(app, field)).trim() && !sure(app, field));
const old = (x) => x.expires && Date.parse(x.expires) < Date.now();
const waiting = () => everyItem().filter((x) => x.state === "proposed");
/* 2: a filled form, 1: words to read, 0: nothing to say yes to yet */
const ready = (x) => (isApp(x) ? (x.form.length ? 2 : 0) : x.kind === "other" || textOf(x).trim() ? 1 : 0);
const live = () =>
  waiting()
    .filter((x) => !old(x))
    .sort((a, b) => ready(b) - ready(a) || b.asked - a.asked);
/* what they can say yes to now: the one count, wherever it is shown */
const forYou = () => live().filter(ready);
const decidedOf = (yes) => D.items.filter((x) => (yes ? ["approved", "done"] : ["rejected"]).includes(x.state)).sort((a, b) => b.at - a.at);
const appsFor = (job) => D.apps.get(job.id) || [];
const sentFor = (job) => appsFor(job).find((x) => ["approved", "done"].includes(x.state));
const applied = (job) => (job.stage && job.stage !== "preparing") || sentFor(job);
const waitingFor = (job) => appsFor(job).find((x) => x.state === "proposed" && !old(x));
const connected = (person) => person.connected === "yes";
const canCallBack = (x) => x.state === "approved" && !x.started && (x.hold > Date.now() || signedOut(x)); // without a sign-in it waits here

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
  ["today", "Home"],
  ["jobs", "Jobs"],
  ["applied", "Applied"],
  ["people", "People"],
  ["approve", "Approve"],
  ["docs", "Documents"],
];
const UNDER = { chat: "today", add: "jobs", sent: "today", me: "", site: "", company: "jobs", round: "applied", offers: "applied", week: "applied" };
function nav() {
  const page = location.hash.split("/")[1] || "today",
    on = inCanvas() ? "" : (UNDER[page] ?? page),
    news = unreadCount(),
    badge = (n, words) => (n ? `<span class="count num" aria-label="${n} ${words}">${n}</span>` : ""),
    badges = { approve: badge(forYou().length, "waiting"), today: badge(news, "with news") };
  $("#nav").innerHTML =
    `<div class="wrap"><button class="allchats" data-talk="list" aria-expanded="${!!$("#chats")}" aria-label="All chats" title="All chats (Ctrl or Cmd + B)">${icon("side")}</button><a class="brand" href="#/today">Kabootar</a>
    <div class="tabs row">${NAV.map(([k, t]) => `<a class="to ${k === "docs" ? "not-p" : ""}" href="#/${k}" ${on === k ? 'aria-current="page"' : ""}>${icon(k)}<span>${t}</span>${badges[k] || ""}</a>`).join("")}</div>
    <div class="end"><button class="ask-open" data-do="ask" aria-expanded="${document.body.classList.contains("asking")}" aria-keyshortcuts="Control+J Meta+J" aria-label="Chat beside this page" title="Chat beside this page (Ctrl or Cmd + J)" ${onChatPage() ? "hidden" : ""}>${icon("chat")}<span>Chat here</span></button><button data-do="find" aria-label="Search">${icon("search")}</button>
      <a class="to only-p" href="#/docs" aria-label="Documents" ${page === "docs" ? 'aria-current="page"' : ""}>${icon("docs")}</a>
      <button class="not-p" data-do="places" aria-label="The painted city: ${City.name}" title="Change the painted city">${icon("place")}</button>
      <button data-do="night" aria-label="${City.dark ? "Make it day" : "Make it night"}">${icon(City.dark ? "day" : "night")}</button>
      <a class="to" href="#/me" aria-label="You: settings and connections" ${page === "me" ? 'aria-current="page"' : ""}>${icon("me")}</a></div></div>`;
}

/* ---------- pieces ---------- */
/* from the name itself, so a company keeps its colour */
const colour = (company) => `c${[...company].reduce((sum, letter) => (sum * 31 + letter.codePointAt(0)) % 9973, 7) % 6}`;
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
const isPreparing = (job) => S.preparing[job.id] > Date.now() - 864e5 && !appsFor(job).some((x) => x.asked > S.preparing[job.id] - 60000);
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
const restOfToday = () => {
  if (!Net.data && !Net.failed) network().then(() => $("#next-people") && ($("#next-people").outerHTML = nextPeople()));
  return `${Push.offer()}${latest()}${weekCard()}${comingUp()}${bestJob()}<div class="two">${otherJobs()}${nextPeople()}</div>${delivered()}`;
};
/* what I last said or did, in my own words: the newest line of our conversation, from today or yesterday */
function latest() {
  const line = (Talk.lines[HOME] || []).findLast((one) => !one.me);
  if (!line || Date.now() - line.at > 2 * 864e5) return "";
  return `<section class="card latest"><div class="between"><h2>From me, ${ago(line.at).toLowerCase()}</h2><a href="#/chat/home">Our chat</a></div><p class="lately">${linked(rich(cut(line.t, 420)))}</p><div class="row"><button class="btn" data-do="reply">Answer</button></div></section>`;
}
/* the first three people worth a note */
function nextPeople() {
  const next = toWrite().filter((w) => !askedOf(w.contact)),
    n = Net.data?.totals?.connections_at_hiring_companies,
    row = (w) =>
      `<li class="it"><div><b>${personLink(w.contact, w.name)}</b><br><span class="small soft">${esc([w.title, w.company].filter(Boolean).join(", "))}</span></div><button class="btn" data-do="write" data-n="${Net.data.write_to.indexOf(w)}">${w.connected === "yes" ? "Write" : "Connect"}</button></li>`;
  return `<section class="card" id="next-people"><div class="between"><h2>Write to next</h2><a href="#/people">Everyone</a></div>${n ? `<p class="soft">${plural(n, "company").replace("companys", "companies")} with a job for you ${n === 1 ? "has" : "have"} somebody you know.</p>` : ""}
    <ul class="rows">${next.slice(0, 4).map(row).join("") || `<li class="it soft">${Net.data ? "Nobody right now." : "Going through everyone you know"}</li>`}</ul></section>`;
}
/* [title, a line under it, the same in fewer words for a phone, buttons] */
function greeting(front) {
  const found = openJobs().filter((job) => !S.seen[job.id]).length,
    link = (to, text, main) => `<a class="btn ${main ? "go" : "sky"}" href="#/${to}">${text}</a>`;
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
      "I read every posting and checked it's still open. I prepare the best ones by myself. Tell me which others you want.",
      "All checked and still open.",
      link("jobs", `Look at ${found === 1 ? "it" : "them"}`, true),
    ];
  if (D.items.length)
    return [
      "Nothing is waiting for you",
      "Nothing needs your yes. I'm out looking for more.",
      "I'm out looking for more.",
      link("jobs", "Look at the jobs", true),
    ];
  return [
    "I'm out looking for you",
    "When I find something worth your time, I bring it here and ring. You can close the app; I don't sleep much.",
    "I ring when I find something. You can close the app.",
    link("docs", "See your resume", true),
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
  const known = best.known.slice(0, 2).map(esc).join(" and ");
  if (!best.parts) wholeJob(best).then((job) => $("#best-fit") && job.parts && ($("#best-fit").innerHTML = fitLine(job)));
  return `<section class="card find"><figure>${pg("read", "keen", "The pigeon in reading glasses, going through the job listings")}</figure><div><p class="soft">${pool.length > 1 ? `${pool.length} jobs passed my checks. Start with this one.` : "One job passed my checks."}</p>
      <h2>${esc(best.title)}</h2><p>${esc(best.company)}, ${esc(best.where)}${best.rating ? `. Employees rate it ${best.rating}` : ""}</p><div id="best-fit">${best.parts ? fitLine(best) : ""}</div>
      <p><b>${best.fit} out of 100.</b> ${known ? `You already know ${known} there.` : "You don't know anyone there yet."}</p>
      <div class="row"><a class="btn go" href="#/jobs/${best.id}">Look closer</a></div></div></section>`;
}
function otherJobs() {
  const rest = openJobs().slice(1, 6);
  return rest.length
    ? `<section class="card"><div class="between"><h2>Also worth a look</h2><a href="#/jobs">All ${openJobs().length} jobs</a></div><ul class="rows">${rest.map(jobLine).join("")}</ul></section>`
    : "";
}
function delivered() {
  const flown = decidedOf(true).slice(0, 4);
  if (!flown.length && !D.applied.length) return "";
  return `<section class="card sent"><div class="between"><h2>Delivered</h2><a href="#/sent">Everything I carried</a></div><ul class="rows">
    ${flown.map((x) => `<li><a href="#/approve/${x.id}">${esc(isApp(x) ? `Application to ${titleOf(x)}` : `${kindName(x)} to ${nameOf(x)}`)}</a><br><span class="small soft">${x.state === "done" ? `Sent, ${ago(x.at).toLowerCase()}` : stateOf(x)}</span></li>`).join("")}
    ${D.applied.length ? `<li><a href="#/applied"><b>${plural(D.applied.length, "application")}</b></a> out in the world</li>` : ""}</ul></section>`;
}
/* birds that live on the roofs and the pavement, on every page. On Home ours has his tea where nothing covers him. */
function residents() {
  const spots = City.spots,
    home = onChatPage(),
    put = ([x, y], kind, cls = "") => `<span class="regular ${cls}" style="left:${x * 100}%;top:${y * 100}%">${pg(kind)}</span>`;
  $$("#city .regular").forEach((bird) => bird.remove());
  $(".roof").insertAdjacentHTML(
    "beforeend",
    City.dark
      ? put(spots.roof[0], "sleep", "up") + put(spots.roof[1], "radio", "up")
      : put(spots.roof[0], "bath", "up") + put(spots.roof[1], "dance", "up"),
  );
  if (home && waiting().some(old)) $(".roof").insertAdjacentHTML("beforeend", put(spots.nap, "sleep", "up")); // one of those that ran out of time
  $(".street").insertAdjacentHTML(
    "beforeend",
    put(spots.street[0], "radio") +
      (home && !SMALL() ? put(spots.street[1], "chai", "tea") : put(spots.tea, "chai", "tea") + put(spots.street[1], City.dark ? "sleep" : "seed")),
  );
  clearTimeout(residents.soon);
  if (home) residents.soon = setTimeout(besideTheBox, $("#city").classList.contains("pan") ? 1300 : 0);
}
/* nobody sits behind the message box */
function besideTheBox() {
  const box = $(".home .boxdock")?.getBoundingClientRect();
  if (!box) return;
  for (const bird of $$("#city .regular")) {
    const at = bird.getBoundingClientRect();
    bird.hidden = at.right > box.left && at.left < box.right && at.bottom > box.top && at.top < box.bottom;
  }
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
    `<li class="it"><div><b><a href="#/approve/${x.id}">${esc(titleOf(x))}</a></b><p class="soft">${kindName(x)}, ${lower(stateOf(x))}${x.state === "approved" ? "" : ` ${ago(x.at).toLowerCase()}`}</p>${!isApp(x) && x.text ? `<details><summary>What it said</summary><p>${esc(x.text)}</p></details>` : ""}</div>${canCallBack(x) || x.state === "rejected" ? `<button class="btn" data-do="back" data-id="${x.id}">${x.state === "rejected" ? "Put it back" : "Call it back"}</button>` : ""}</li>`;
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
          `<li class="it"><div><b><a href="#/applied/${a.id}">${esc(a.title)}</a></b><p class="soft">${esc(a.company || "")}${a.stage === "applied" ? "" : `, ${STAGE[a.stage].toLowerCase()}`}</p></div><span class="small soft">${day(a.at)}</span></li>`,
      ),
    )}
    ${yes.length + no.length + jobsNo.length + apps.length ? "" : `<p class="empty">${words.length ? "I never carried anything by that name." : "Nothing yet. What you say yes to will be listed here, word for word."}</p>`}</section></div>`;
}
const lower = (words) => words[0].toLowerCase() + words.slice(1);
const stateOf = (x) =>
  ({
    done: "Sent",
    approved: signedOut(x)
      ? `Waits for you to sign in to ${SITES[siteOf(x)]}. You said yes`
      : canCallBack(x)
        ? "Leaving"
        : x.stuck
          ? "Not sent"
          : x.started
            ? "Sending now"
            : "Next in line",
    rejected: "You skipped it",
    expired: "Closed",
  })[x.state];

/* a request was replaced by a newer version while it was on screen: go to the new one, the earlier words kept */
function followNewer(before) {
  const newer = waiting().find((x) => x.id !== before.id && x.what === before.what && x.target && x.target === before.target);
  if (!newer) return false;
  if (isApp(before))
    for (const field of before.form) {
      const mine = S.form[`${before.id}:${field.id}`],
        same = newer.form.find((other) => other.q === field.q);
      if (mine !== undefined && same && !String(same.a ?? "").trim()) S.form[`${newer.id}:${same.id}`] = mine;
    }
  save("form", S.form);
  const words = textOf(before);
  if (words.trim() && words !== textOf(newer)) {
    (S.was[newer.id] ??= []).push(words);
    save("was", S.was);
  }
  go(`#/approve/${newer.id}`);
  toast(
    `This is the newer version. ${isApp(before) ? "What you typed came along." : "Your earlier words are under Earlier wording."}`,
    null,
    "",
    true,
  );
  return true;
}

/* ---------- approve ---------- */
function approve(id) {
  if (id === "all") return everything();
  const asked = id && itemById(id);
  if (id && !asked) return lookUp(id);
  if (asked && asked.state !== "proposed") return gone(asked);
  const line = live(),
    m = asked || line[0] || waiting()[0];
  if (!m)
    return ($("#main").innerHTML =
      `<div class="wrap all">${Push.offer()}<section class="card"><h1>Nothing is waiting for you</h1>${inTheWorks() || "<p>When I have something to send, it waits here until you've read it and said yes.</p>"}<div class="row after"><a class="btn go" href="#/jobs">Look at the jobs</a><a class="btn" href="#/sent">Everything I carried</a></div></section></div>`);
  if (!id) history.replaceState(null, "", `#/approve/${m.id}`); // what is typed here belongs to this one
  if (!line.includes(m)) line.unshift(m);
  const n = line.length;
  $("#main").innerHTML =
    `<div class="queue" aria-label="Waiting for you"><div class="wire" style="--w:calc(${n} * max(128px, 8rem) + 40px)">${sagLine}${line.map((x, i) => `<a class="bird ${old(x) ? "asleep" : ""}" data-id="${x.id}" href="#/approve/${x.id}" ${x === m ? 'aria-current="true"' : ""} style="${place(((i + 0.5) * 100) / n)}">${pg(poseOf(x))}${tie(x, true)}</a>`).join("")}</div></div>
    ${isApp(m) ? appView(m) : msgView(m)}`;
  const queue = $(".queue");
  queue.scrollLeft = $(".queue [aria-current]").offsetLeft - queue.clientWidth / 2;
  if (isApp(m) && $("#embed")) mountDoc($("#embed").dataset.doc, $("#embed"));
  if ($(".screen")) watchSite();
  putBack();
  if (!KB.status) checkStatus();
  if (S.draftNow === m.id && !textOf(m) && !noNote(m)) draft(m);
  S.draftNow = "";
}
/* a link to a request that isn't in the list: an old one, or one that a newer version took the place of */
async function lookUp(id) {
  $("#main").innerHTML = '<div class="wrap all"><section class="card"><p class="soft">Looking it up...</p></section></div>';
  const { event, newer } = await api(`request/${encodeURIComponent(id)}`).catch(() => ({}));
  if (location.hash !== `#/approve/${id}`) return;
  if (!event) return missing();
  if (newer && !itemById(newer)) replaceItem((await api(`request/${newer}`)).event);
  if (event.state === "done" || !newer || !followNewer(itemOf(event))) {
    if (newer && event.state !== "done") return go(`#/approve/${newer}`);
    replaceItem(event);
    route();
  }
}
const missing = () =>
  ($("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>I can't find that one</h1><p>There is no request with this number.</p><div class="row after"><a class="btn go" href="#/approve">See what's waiting</a></div></section></div>`);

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
  const yes = ["approved", "done"].includes(x.state),
    back = canCallBack(x)
      ? "Call it back"
      : x.state === "rejected"
        ? "Put it back"
        : x.byHand && x.state === "done"
          ? "I didn't send it after all"
          : "";
  const said = yes
      ? x.byHand
        ? "These are the answers I had ready:"
        : x.state === "done"
          ? "This is what went out:"
          : "This is what goes out:"
      : "Nothing was sent.",
    decided = x.byHand
      ? "You sent this one yourself."
      : yes
        ? "You said yes."
        : x.state === "expired"
          ? "It was closed without an answer."
          : "You skipped this.";
  const what = isApp(x)
    ? `<dl class="facts sentform">${x.form.map((f) => `<div><dt>${esc(f.q)}</dt><dd>${esc(f.a)}</dd></div>`).join("")}</dl>${sentFiles(x)}`
    : `${x.subject ? `<p class="soft">Subject: ${esc(x.subject)}</p>` : ""}<div class="prose note plain">${esc(x.text) || esc(x.about)}</div>`;
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><p class="soft">${kindName(x)}, ${lower(stateOf(x))}${x.state === "approved" ? "" : ` ${ago(x.at).toLowerCase()}`}</p><h1>${esc(titleOf(x))}</h1><p><b>${decided}</b> ${said}</p>${what}
    ${yes && !x.byHand ? wentSoFar(x) : ""}${x.state === "approved" ? signLine(x) : ""}<div class="row after">${x.state === "approved" && x.started && !x.stuck ? '<a class="btn" href="#/browser">Watch me do it</a>' : ""}${back ? `<button class="btn" data-do="back" data-id="${x.id}">${back}</button>` : ""}${isApp(x) && x.state === "done" ? `<button class="btn" data-do="anew" data-id="${x.id}">Apply again</button>` : ""}<a class="btn go" href="#/approve">Next one</a></div></section></div>`;
}

/* where an approved one is: each step with its hour, and at the end what I saw, with the picture */
function wentSoFar(x) {
  const at = (when) => (when ? `, ${clock(new Date(when))}` : ""),
    sent = x.state === "done",
    row = (state, words) => `<li class="${state}">${words}</li>`;
  const last = sent
    ? row("ok", `<b>Sent${at(x.at)}.</b> ${esc(x.seen) || "I didn't write down what I saw."}`)
    : x.stuck
      ? row("bad", `<b>Not sent.</b> ${esc(x.stuck)}`)
      : row(
          x.started ? "now" : "",
          isApp(x)
            ? "Press Submit, and look that it arrived"
            : x.kind === "email"
              ? "Send it, and look that it's in your sent folder"
              : "Press Send, and look that it's with the right person",
        );
  return `<ol class="went">${row("ok", `You said yes${at(x.yesAt)}`)}${sent || x.started ? row("ok", `I started${at(x.started)}`) : x.stuck ? "" : row("now", signedOut(x) ? "Waiting for you to sign in" : canCallBack(x) ? "Leaving in a moment" : "Next in line")}${last}</ol>
    ${x.shot ? `<a class="proofshot" href="/api/proof/${x.id}" target="_blank" rel="noreferrer"><img src="/api/proof/${x.id}" alt="What the page looked like right after" loading="lazy"></a>` : ""}`;
}

/* why it can't be sent as it is, or nothing */
function blocker(m, text = textOf(m)) {
  if (!WORDED.includes(m.kind)) return "";
  if (!text.trim()) return "It can't fly without a letter.";
  if (m.kind === "email" && !subjectOf(m).trim()) return "An email needs a subject.";
  if (m.kind === "connection" && text.length > noteLimit()) return `Too heavy: ${text.length - noteLimit()} characters over LinkedIn's limit.`;
  return "";
}
/* said before the yes, beside the button: it can't go out before they sign in */
const signLine = (x) =>
  signedOut(x)
    ? `<p class="signline"><span>${SITES[siteOf(x)]} is signed out. ${x.state === "approved" ? "This goes" : "After your yes it goes"} once you sign in.</span><button class="btn" data-do="signfor" data-id="${x.id}">Sign me in</button></p>`
    : "";
/* LinkedIn's few notes a month: how many are left, and what goes out when none are */
const noNote = (m) => m.kind === "connection" && !notesLeft() && !old(m);
const PREMIUM = '<button class="link" data-do="premium">I have Premium</button>';
const notesLine = (m) =>
  m.kind !== "connection" || old(m) || notesLeft() === Infinity
    ? ""
    : `<p class="small notes">LinkedIn allows ${KB.me.notes.month} notes a month. ${KB.me.notes.used ? `${notesLeft()} left` : "None used yet"}. ${PREMIUM}</p>`;
const perch = (x) => pg(poseOf(x), "perch").replace("<i ", '<i id="perch" ');
const yesButton = (x, label, why) =>
  old(x)
    ? `<button class="btn go" data-do="again" data-id="${x.id}">Look at it again</button>`
    : `<button class="btn go" data-do="yes" data-id="${x.id}" ${why ? "disabled" : ""}>${label}</button>`;
const verb = (m) => (m.kind === "other" ? "Yes, do it" : "Approve and send");

function msgView(m) {
  const text = textOf(m),
    limit = m.kind === "connection" ? ` of ${noteLimit()}` : "",
    first = nameOf(m).split(" ")[0],
    earlier = S.was[m.id]?.length || (m.text && text !== m.text);
  const letter =
    m.kind === "other" && !m.text
      ? `<div class="prose note plain">${esc(m.about)}</div>`
      : noNote(m)
        ? `<p class="note">This month's ${KB.me.notes.month} LinkedIn notes are used, so this goes as a plain request, without any words. ${PREMIUM}</p>`
        : `${m.kind === "email" ? emailHead(m) : ""}<label for="msg">Exactly what I'll send</label><textarea id="msg" data-msg="${m.id}" placeholder="No words yet. Write them here, or press Write it for me.">${esc(text)}</textarea>
        <div class="row under"><button class="btn" data-do="draft" data-id="${m.id}">${text ? "Ask me to change it" : "Write it for me"}</button>${earlier ? `<button class="btn bare" data-do="wasback" data-id="${m.id}">${icon("undo")}Earlier wording</button>` : ""}<span class="small num ${blocker(m, text) && text ? "warn" : "soft"}" id="len">${text.length}${limit} characters</span></div>${notesLine(m)}<p class="small warn" id="odd">${oddFigures(m, text)}</p>`;
  return `<div class="wrap desk"><section class="card letter"><p class="what">${kindName(m)}</p><h1>${esc(nameOf(m))}</h1><p class="because">${esc(m.reason || m.about)}</p>
      ${old(m) ? `<p class="note">This one fell asleep on ${day(m.expires)}. If you still want it, I check that it makes sense and bring it back.</p>` : ""}${letter}</section>
    ${whyView(m, first)}
    <div class="dock card">${noNote(m) ? `<button class="btn go" data-do="plain" data-id="${m.id}">Send without a note</button>` : yesButton(m, verb(m), blocker(m, text))}<button class="btn" data-do="no" data-id="${m.id}">Skip</button><span class="grow">${old(m) || noNote(m) ? "" : esc(blocker(m, text)) || oddLine(oddFigures(m, text))}</span>${perch(m)}${old(m) ? "" : signLine(m)}</div></div>`;
}
const emailHead = (
  m,
) => `<dl class="mail"><div><dt>To</dt><dd>${esc((m.to || m.who).replace(/^email:/, "")).replace("@", "@<wbr>")}</dd></div><div><dt><label for="subj">Subject</label></dt><dd><input type="text" id="subj" data-subject="${m.id}" value="${esc(subjectOf(m))}"></dd></div>
  ${m.attached.length ? `<div><dt>Attached</dt><dd>${esc(m.attached.map((path) => path.split("/").at(-1)).join(", "))}</dd></div>` : ""}</dl>`;
function whyView(m, first) {
  const p = m.person,
    job = m.job && (jobById(m.job.id) || m.job);
  const who = p
    ? `<div><dt>Who</dt><dd>${esc(p.title || "Their title isn't known")}${orgOf(m) ? `, ${esc(orgOf(m))}` : ""}</dd><dd class="soft small">${ROLE[p.role] || ""}</dd></div>`
    : "";
  const link =
    m.kind === "email" || !p
      ? ""
      : `<div><dt>On LinkedIn</dt><dd>${m.known !== null ? `Connected${m.known ? `, as of ${day(m.known)}` : ""}` : "Not connected when I last looked"}</dd></div>`;
  const how = {
      message: "As a LinkedIn message, from your account",
      connection: `As ${noNote(m) ? "" : "the note of "}a LinkedIn connection request, from your account`,
      email: "By email, from your address",
    }[m.kind],
    way = how ? `<div><dt>How it goes</dt><dd>${how}</dd></div>` : "";
  const behind = job
    ? `<div><dt>The job behind it</dt><dd><a href="#/jobs/${job.id}">${esc(job.title)}</a>, ${esc(job.company || "")}</dd>${job.fit ? `<dd class="soft small">Fit ${job.fit} out of 100</dd>` : ""}</div>`
    : "";
  const nothing = m.expires
    ? `<div><dt>If you do nothing</dt><dd>${old(m) ? "It keeps sleeping. Nothing gets sent." : `It waits until ${day(m.expires)}, then falls asleep.`}</dd></div>`
    : "";
  return `<aside class="card why"><h2>Why ${esc(p ? first : "this")}</h2><dl>${who}${link}${way}${behind}${nothing}</dl>${m.contact || m.link ? `<div class="row">${m.contact ? `<a class="btn" href="#/people/${m.contact}">All about ${esc(first)}</a>` : ""}${m.link ? `<a class="btn ${m.contact ? "bare" : ""}" href="${webLink(m.link)}" target="_blank" rel="noreferrer">Their profile</a>` : ""}</div>` : ""}${m.about && m.reason ? `<details><summary>My own note</summary><p class="small">${esc(m.about)}</p></details>` : ""}</aside>`;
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
/* a figure that isn't in the resume is said beside the button: under the text it can be off the screen */
const oddLine = (words) => (words ? `<b class="warn">${words}</b>` : "");
const oddOf = (app) => {
  const mine = app.form.filter((field) => /^I wrote/i.test(field.from || "")).map((field) => String(answer(app, field))),
    odd = newFigures(
      [...mine, ...(D.docs[`letter-${app.id}`]?.data.p || [])].join(" "),
      JSON.stringify(D.resume?.data || {}) + JSON.stringify(D.settings),
    );
  return odd.length ? ` ${oddLine(`${esc(odd.join(", "))} ${odd.length > 1 ? "aren't" : "isn't"} in your resume. Is it right?`)}` : "";
};
/* what I wrote anew for this posting, each line beside what it was made from: read in ten seconds, before the yes */
function freshIn(doc) {
  const fresh = doc?.fresh || [],
    lost = fresh.filter((one) => !one.nearest).length;
  if (!fresh.length) return "";
  return `<details class="fresh" ${lost ? "open" : ""}><summary>${fresh.length === 1 ? "1 line is" : `${fresh.length} lines are`} new or reworded for this job${lost ? `. <b class="warn">${lost === 1 ? "1 has" : `${lost} have`} no source I can point to</b>` : ""}</summary><ul>${[...fresh]
    .sort((a, b) => !!a.nearest - !!b.nearest)
    .map((one) => `<li><p>${esc(one.line)}</p><p class="small ${one.nearest ? "soft" : "warn"}">${one.nearest ? `From: ${esc(one.nearest)}` : "I don't find this in your resume or your master CV. Is it true?"}</p></li>`)
    .join("")}</ul></details>`;
}
const CHECK_ME = "I wrote this from your resume and the posting. Check that every sentence is true of you.";
function formView(app) {
  const first = (field) => !String(field.a || "").trim() || eachTime(field),
    missingFirst = [...app.form].sort((a, b) => first(b) - first(a));
  return `<div class="form">${missingFirst
    .map((field) => {
      const value = String(answer(app, field)),
        id = `f-${field.id}`,
        need = !value.trim() && !field.optional,
        check = value.trim() && !sure(app, field),
        attributes = `id="${id}" data-f="${field.id}" data-app="${app.id}"`;
      const box = field.options?.length
        ? `<select ${attributes}><option value=""></option>${field.options.map((option) => `<option ${option === value ? "selected" : ""}>${esc(option)}</option>`).join("")}</select>`
        : field.long || value.length > 70
          ? `<textarea ${attributes}>${esc(value)}</textarea>`
          : `<input type="text" ${attributes} value="${esc(value)}">`;
      return `<div class="q ${need || check ? "need" : ""}"><label for="${id}">${esc(field.q)}</label>${box}<div class="from">${fromLine(app, field)}</div>${check ? `<div class="row under check"><button class="btn" data-do="sure" data-id="${app.id}" data-field="${field.id}">Yes, say ${esc(cut(value, 30))}</button><span class="small">I ask on every form. Or write something else.</span></div>` : ""}${/^I wrote/i.test(field.from || "") ? `<p class="small soft">${CHECK_ME}</p>${oddIn(value)}` : ""}</div>`;
    })
    .join("")}</div>`;
}
/* what is missing, by name, beside the button that waits for it: a tap goes there */
function gapWords(app) {
  if (filling(app)) return `I'm filling in the form. ${S.tab === "browser" ? "" : '<button class="btn" data-tab="browser">Watch</button>'}`;
  const missing = gaps(app),
    named = missing.slice(0, missing.length > 3 ? 2 : 3),
    check = toCheck(app);
  if (!missing.length && check.length)
    return `Still right? <button class="link" data-do="gap" data-field="${check[0].id}">${esc(cut(`${check[0].q}: ${answer(app, check[0])}`, 60))}</button>.`;
  return missing.length
    ? `Missing: ${named.map((field) => `<button class="link" data-do="gap" data-field="${field.id}">${esc(cut(field.q, 34))}</button>`).join(", ")}${missing.length > named.length ? ` and ${missing.length - named.length} more` : ""}`
    : "What you see is what gets sent.";
}
/* the posting beside an application: fetched when it is looked at */
function postingIn(job) {
  if (job.text || !jobById(job.id)) return esc(job.text || "I don't have the text of this one.");
  wholeJob(job).then((whole) => $("#itsposting") && ($("#itsposting").textContent = whole.text || "I don't have the text of this one."));
  return FETCHING;
}
const STEPS = ["Found", "Checked", "Tailored", "Your yes", "Sent", "Reply"];
function appView(app) {
  const job = jobById(app.job?.id) || app.job || {},
    small = innerWidth <= 900,
    missing = gaps(app).length + toCheck(app).length,
    sent = earlier(app);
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
        ? `<div class="prose" id="itsposting">${postingIn(job)}</div>`
        : tab === "browser"
          ? browserPane(app.goesTo || job.url)
          : `${tab === "letter" ? `<div class="checkme"><p class="small soft">${CHECK_ME}</p>${oddIn(D.docs[`letter-${app.id}`].data.p.join(" "))}</div>` : freshIn(D.docs[`app-${app.id}`])}<div id="embed" data-doc="${docs.find(([k]) => k === tab)[2]}"></div>`;
  const best = (job.parts || [])
    .filter((p) => p.got === p.of)
    .map((p) => p.name)
    .slice(0, 3);
  return `<div class="wrap desk wide"><section class="card letter-of-form" data-keep="form-${app.id}"><h1>${esc(job.title || app.about)}</h1><p class="what">${esc([job.company, job.where].filter(Boolean).join(", "))}</p>
      <dl class="mail">${job.fit ? `<div><dt>Fit</dt><dd><a href="#/jobs/${job.id}">${job.fit} out of 100</a>${best.length ? `. ${esc(cap(andList(best)))} fit fully.` : ""}</dd></div>` : ""}<div><dt>Goes to</dt><dd><a href="${webLink(app.goesTo || job.url)}" target="_blank" rel="noreferrer">${esc(hostOf(app.goesTo || job.url))}</a>${job.checked ? `, still open on ${day(job.checked)}` : ""}</dd></div>
      <div><dt>Until</dt><dd>${old(app) ? `It fell asleep on ${day(app.expires)}.` : `${day(app.expires)}. Then it falls asleep and nothing is sent.`}</dd></div></dl>
      ${sent ? `<p class="note">You applied to this job on ${day(sent.at)}. <a href="${sent.to}">See what went out</a></p>` : ""}${job.closed ? `<p class="note">This posting was closed when I looked on ${day(job.closed)}.</p>` : ""}${D.docs[`app-${app.id}`] ? "" : '<p class="note">No resume goes with this one.</p>'}${sent ? "" : withSomebody(job)}<ol class="steps" aria-label="Progress">${STEPS.map((s, i) => `<li class="${i < 3 ? "done" : i === 3 ? "now" : ""}" ${i === 3 ? 'aria-current="step"' : ""}>${s}</li>`).join("")}</ol>${small ? "" : formView(app)}</section>
    <section class="card ${tab === "form" ? "" : "proof"} ${tab === "browser" ? "live" : ""}" data-keep="${tab}-${app.id}"><div class="chips" role="tablist">${tabs.map(([k, t]) => `<button class="chip" role="tab" data-tab="${k}" aria-selected="${tab === k}">${t}</button>`).join("")}</div>${beside}</section>
    <div class="dock card">${yesButton(app, sent ? "Apply again" : "Approve and apply", missing)}<button class="btn" data-do="no" data-id="${app.id}">Skip</button><button class="btn bare" data-do="byhand" data-id="${app.id}">I sent it myself</button><span class="grow" id="gap">${old(app) ? "" : gapWords(app) + oddOf(app) + changedWords(app)}</span>${perch(app)}${old(app) ? "" : signLine(app)}</div></div>`;
}
const emptyApp = (
  app,
  job,
) => `<div class="wrap desk"><section class="card letter"><p class="what">Job application</p><h1>${esc(job.title || app.about)}</h1><p class="because">${esc(app.reason || app.about)}</p>
    <p class="note">I suggested this one but never filled in the form. Ask me to, and it comes back with every answer and a resume for you to read.</p></section>
    ${job.id ? `<aside class="card why"><h2>The job</h2><p><a href="#/jobs/${job.id}">${esc(job.title)}, ${esc(job.company || "")}</a></p></aside>` : ""}
    <div class="dock card">${job.id ? `<button class="btn go" data-do="prepare" data-id="${job.id}">Prepare it</button>` : `<button class="btn go" data-do="again" data-id="${app.id}">Prepare it</button>`}<button class="btn" data-do="no" data-id="${app.id}">Skip</button><span class="grow"></span>${perch(app)}</div></div>`;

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
async function decide(id, yes, stay, plain) {
  const x = itemById(id);
  if (!x || x.state !== "proposed") return;
  flushTyping();
  if (yes && [D.docs[`app-${id}`], D.docs[`letter-${id}`]].some((doc) => doc?.unsaved))
    return toast("Your last change to the resume isn't saved yet. Try again in a moment.");
  const list = old(x) ? waiting().filter(old) : live().filter((w) => ready(w) || w === x),
    i = list.indexOf(x),
    next = list[i + 1] || list[i - 1] || live().find((w) => w !== x);
  const body = isApp(x)
      ? JSON.stringify({
          ...x.sent,
          fields: x.form.map(({ id: number, ...field }) => ({
            ...field,
            a: answer(x, { ...field, id: number }),
            ...(eachTime(field) ? { sure: sure(x, { ...field, id: number }) } : {}),
          })),
        })
      : wordsOf(x),
    saving = D.docs[`app-${id}`]?.saving || D.docs[`letter-${id}`]?.saving;
  if (yes) takeOff($("#perch"));
  Object.assign(x, { state: yes ? "approved" : "rejected", at: Date.now(), hold: yes ? Date.now() + 30000 : 0 });
  if (stay !== "chat")
    // there the card itself says it
    toast(
      yes
        ? signedOut(x)
          ? `Approved. It goes once you're signed in to ${SITES[siteOf(x)]}.`
          : x.kind === "other"
            ? "Right away."
            : `Off to ${nameOf(x).replace(/\.$/, "")}.`
        : `${nameOf(x)} skipped.`,
      () => undecide(id),
      yes ? "Call it back" : "Undo",
      true,
      yes ? 28000 : 15000,
    );
  draw.focus = !stay;
  if (stay) stay === "chat" ? painted() : route();
  else go(x.from || (next ? `#/approve/${next.id}` : "#/today"));
  const send = async () => {
    await saving;
    if (yes && [D.docs[`app-${id}`], D.docs[`letter-${id}`]].some((doc) => doc?.unsaved))
      throw new Error("your last change to the resume could not be saved.");
    if (isOwn(x)) return sendOwn(x, yes, plain);
    const said = await api("decide", {
      id: +id,
      yes,
      plain,
      again: yes && isApp(x) && !!earlier(x),
      ...(yes
        ? {
            seen: { resume: D.docs[`app-${id}`]?.rev, letter: D.docs[`letter-${id}`]?.rev },
            body,
            subject: x.kind === "email" ? subjectOf(x) : undefined,
          }
        : {}),
    });
    KB.me.notes = said.notes;
    replaceItem(said.event);
  };
  try {
    await (DECIDING[id] = send());
  } catch (error) {
    Object.assign(x, { state: "proposed", hold: 0 });
    toast(`${nameOf(x)} is back: ${error.message}`, null, "", true);
    await refresh().catch(() => {}); // what they said yes to may have changed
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
  countApps();
  relink();
}
async function byHand(id) {
  const x = itemById(id);
  try {
    replaceItem((await api("byhand", { id: +id })).event);
    toast(`Good. ${nameOf(x)} is in Sent, and I won't send it again.`, () => undecide(id), "Undo", true, 15000);
    go("#/sent");
  } catch (error) {
    toast(error.message);
  }
}
/* a second application to the same job, because they want it: the form and the resume of the first, to change and to approve */
async function anew(id) {
  try {
    const { event } = await api("anew", { id: +id });
    await refresh();
    go(`#/approve/${event.id}`);
    toast("Here it is again, with the same answers and resume. Change what you like. Nothing goes until you say yes.", null, "", true);
  } catch (error) {
    toast(error.message);
  }
}
async function undecide(id, stay) {
  try {
    await DECIDING[id];
    const x = itemById(MOVED[id] || id);
    if (!x) return;
    const wasYes = ["approved", "done"].includes(x.state);
    if (x.state !== "proposed") replaceItem((await api("undecide", { id: +x.id })).event);
    if (wasYes) toast("Back on the wire. Nothing went out.", null, "", true);
    if (stay) return painted();
    takeOff($("#perch") || $("#nav"), true);
    go(`#/approve/${x.id}`);
  } catch (error) {
    toast(cap(error.message));
  }
}

/* a referral ask or a connection request, started from a job by the person */
function askFor(job, personId) {
  const person = job.people.find((p) => p.id === personId),
    known = connected(person);
  startNote({
    kind: known ? "referral_ask" : "connect",
    contact: person.id,
    name: person.name,
    title: person.title,
    company: person.company || job.company,
    role: person.kind,
    profile: person.url,
    connected: person.connected,
    asOf: person.asOf,
    job: { id: job.id, title: job.title, company: job.company, url: job.url, fit: job.fit },
    about: known
      ? `Ask ${person.name} for a referral for ${job.title} at ${job.company}`
      : `Connect with ${person.name} (${person.title}) about ${job.title} at ${job.company}`,
    reason: known
      ? `${person.name} works at ${job.company}, and you're already connected. A referral there gets read before a cold application.`
      : `${person.name} is at ${job.company}, where you'd like the ${job.title} role.`,
  });
}
async function sendOwn(x, yes, plain) {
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
  const { event, notes } = await api("own", { kind: x.what, contact: x.contact, body: textOf(x), reason: x.reason, card, plain });
  KB.me.notes = notes;
  keepRest();
  MOVED[x.id] = String(event.id);
  replaceItem(event);
}
