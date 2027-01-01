"use strict";
/* The jobs: a list to work through (what passed every check, and what was found and is still being checked) beside one job.
   The list never moves by itself: it is put in order when the person asks for something else, and what the rounds bring in
   meanwhile waits behind a button. Each row is short; the rest of a job is fetched when it is opened, and kept. */
const NO_FILTER = { source: "", place: "", company: "", posted: 0, pay: 0, years: 0, rating: 0, remote: false, statedOnly: false };
const J = {
  view: "passed", // or "found": found, still being checked; or "out": ruled out
  only: "all",
  unseen: false, // hide what was opened before
  filter: { ...NO_FILTER, ...load("jobfilter", {}) }, // stays as it was left, on every device
  brought: { key: "", ids: new Set(), left: {} }, // what the server found for the filters beyond the list, and how many more there are
  sort: "fit",
  q: "",
  list: [], // ids, in the order they were put in
  key: "", // what the list was made for
  drawn: 40,
  picked: new Set(),
  hits: { words: "", ids: new Set() }, // what the server found for the words, in everything
  at: "", // the job that is open
  keys: 0, // when j or k was last pressed
};
const jobById = (id) => D.byId.get(String(id));

/* ---------- one job in words ---------- */
const AT_HOME = /remote|work from home|anywhere/i;
const flat = (text) =>
  text
    .toLowerCase()
    .replace(/bangalore/g, "bengaluru")
    .replace(/gurgaon/g, "gurugram");
function elsewhere(job) {
  const places = D.settings.places || [];
  return (
    places.length && !remoteOk(job) && ![job.where, ...(job.also || [])].some((where) => places.some((place) => flat(where).includes(flat(place))))
  );
}
/* a job that means living abroad: what it has to pay to leave them the same (jh/worth.py) */
function needed(job) {
  const there = job.needs && worthIn(job.needs[1]);
  return there
    ? `<dd class="soft small">Your lowest here: <b>${money(there.pay, there.currency)}</b> (${money(there.at_home)}), for the same savings and the same life. <a href="#/me">How I know</a></dd>`
    : "";
}
const tooSenior = (job) => job.asksN && job.asksN >= 8 && job.asksN > (D.settings.max_years < 60 ? D.settings.max_years : 7);
const open_ = (job) => job.ready === false && !!job.foundAt && !job.no && !applied(job);
const unchecked = (job) => open_(job) && !job.out;
const ruledOut = (job) => open_(job) && !!job.out;
const passed = (job) => !job.no && !open_(job) && (job.ready || job.saved || applied(job));
const underWay = (job) => !!(applied(job) || waitingFor(job) || isPreparing(job));
const newest = (job) => Date.parse(job.passedAt || job.foundAt || job.seenAt || 0) || 0;
const remoteOk = (job) => job.remote;
const postedDays = (job) => (job.postedAt ? (Date.now() - Date.parse(job.postedAt)) / 864e5 : null);
/* it came in after the last visit, and was not opened yet */
const isNew = (job) => !S.seen[job.id] && newest(job) > Visit.before;
const since = (t) => {
  const hours = (Date.now() - t) / 36e5;
  return hours < 1 ? "just now" : hours < 24 ? `${Math.round(hours)}\u00a0h\u00a0ago` : `${plural(Math.round(hours / 24), "day")} ago`;
};
const firstOf = (name) => name.split(" ")[0];
/* how a job stands with the person, or nothing */
function standingOf(job) {
  if (applied(job)) return `<span class="good">Applied</span>`;
  if (job.no) return "Turned down";
  if (waitingFor(job)) return `<span class="good">Ready for your yes</span>`;
  if (isPreparing(job)) return `<span class="good">Preparing it</span>`;
  if (job.saved) return "Saved";
  return isNew(job) ? `<span class="new">New</span>` : "";
}
/* what helps to decide without opening it */
function factsOf(job) {
  return [
    standingOf(job),
    tooSenior(job) && `<span class="warn">Asks for ${esc(job.asks)}</span>`,
    job.known.length &&
      `<span class="friend" title="${esc(job.known.join(", "))}">${esc(firstOf(job.known[0]))}${job.known.length > 1 ? ` +${job.known.length - 1}` : ""} there</span>`,
    job.pay ? esc(cut(job.pay, 26)) : J.filter.pay && "No pay stated",
    job.rating && `<span aria-label="Rated ${job.rating} of 5">${job.rating} &#9733;</span>`,
    unchecked(job) && `Found ${since(Date.parse(job.foundAt))}`,
    elsewhere(job) && "Other city",
  ].filter(Boolean);
}
const placeOfJob = (job) => `${esc(job.where)}${job.also?.length ? ` and ${plural(job.also.length, "more place")}` : ""}`;
const jobBox = (job) => `<span class="box ${colour(job.company)}" aria-hidden="true">${esc(initials(job.company))}</span>`;
const jobWords = (job) =>
  `<span><b class="t">${esc(job.title)}</b><span class="soft">${esc(job.company)}, ${placeOfJob(job)}</span><span class="tags">${factsOf(job)
    .map((fact) => `<span>${fact}</span>`)
    .join("")}</span></span><span class="f" aria-label="Fit ${job.fit}">${job.fit}</span>`;
/* a job on another page: only the way to it */
const jobLine = (job) => `<li><a class="job" href="#/jobs/${job.id}">${jobBox(job)}${jobWords(job)}</a></li>`;

/* ---------- which jobs, in which order ---------- */
const ONLY = [
  ["all", "To decide", (job) => !job.no && !underWay(job)],
  ["new", "New", (job) => !job.no && !underWay(job) && isNew(job)],
  ["people", "Know someone", (job) => !job.no && !underWay(job) && job.known.length],
  ["good", "Rated 4+", (job) => !job.no && !underWay(job) && job.rating >= 4],
  ["remote", "Remote", (job) => !job.no && !underWay(job) && remoteOk(job)],
  ["kept", "Saved", (job) => job.saved && !job.no],
  ["going", "Under way", (job) => !job.no && underWay(job)],
  ["no", "Turned down", (job) => job.no],
];
const ORDER = {
  fit: ["Best fit", (a, b) => b.fit - a.fit],
  new: ["Newest here", (a, b) => newest(b) - newest(a)],
  posted: ["Posted last", (a, b) => (Date.parse(b.postedAt) || 0) - (Date.parse(a.postedAt) || 0)],
  rating: ["Best rated", (a, b) => (b.rating || 0) - (a.rating || 0) || b.fit - a.fit],
};
const POSTED = [
  [0, "Any time"],
  [1, "Today"],
  [3, "3 days"],
  [7, "A week"],
  [30, "A month"],
];
const VIEWS = { passed: [passed, "passed my checks"], found: [unchecked, "still checking"], out: [ruledOut, "ruled out"] };
const ofView = (job, view = J.view) => VIEWS[view][0](job);
const viewOf = (job) => (ruledOut(job) ? "out" : unchecked(job) ? "found" : "passed");
function matches(job, words) {
  const f = J.filter;
  if (job.extra && !J.hits.ids.has(job.id) && !J.brought.ids.has(job.id) && !job.saved && !job.no && !underWay(job)) return false; // it came with another search
  return (
    (J.hits.ids.has(job.id) ||
      words.every((word) =>
        (job.hay ??= [job.title, job.company, job.where, ...(job.also || []), ...job.known].join(" ").toLowerCase()).includes(word),
      )) &&
    (!f.source || job.sources.includes(f.source)) &&
    (!f.place || job.towns.includes(f.place)) &&
    (!f.company || job.company === f.company) &&
    (!f.remote || job.remote) &&
    (!f.pay || (job.payTop ? job.payTop >= f.pay : !f.statedOnly)) &&
    (!f.years || (job.asksN === null ? !f.statedOnly : job.asksN <= f.years)) &&
    (!f.rating || (job.rating ? job.rating >= f.rating : !f.statedOnly)) &&
    (!f.posted || (postedDays(job) ?? 99) <= f.posted)
  );
}
/* the filters that are on, each in words: [its name, what it says] */
function filterWords(f = J.filter) {
  return [
    J.unseen && ["unseen", "Not opened yet"],
    f.pay && ["pay", `${payWords(f.pay)}+`],
    f.years && ["years", `Up to ${plural(f.years, "year")}`],
    f.rating && ["rating", `Rated ${f.rating}+`],
    f.remote && ["remote", "Remote"],
    f.place && ["place", f.place],
    f.company && ["company", f.company],
    f.source && ["source", `From ${f.source}`],
    f.posted && ["posted", f.posted === 1 ? "Posted today" : `Posted in ${f.posted} days`],
  ].filter(Boolean);
}
const payWords = (n) => ((D.settings.currency || "INR") === "INR" ? `${n / 1e5} LPA` : `${n / 1e3}k ${D.settings.currency}`);
/* what a filter asks about and a job may leave out */
const mayLeaveOut = (f = J.filter) => [f.pay && "pay", f.years && "experience", f.rating && "rating"].filter(Boolean);
const leavesOut = (job, f = J.filter) => (f.pay && !job.payTop) || (f.years && job.asksN === null) || (f.rating && !job.rating);
const filtering = () => Object.entries(J.filter).some(([k, v]) => v && k !== "statedOnly");
const filterKey = () => JSON.stringify(J.filter);
/* how many jobs of a pile are not here: beyond the list, or beyond what the filters brought */
const notHere = (view) => (J.q.trim() ? 0 : filtering() ? (J.brought.key === filterKey() ? J.brought.left[view] : 0) : D.unlisted[view]);
/* the filters are held against every job there is, not only the ones the list carries */
async function bringMatching() {
  if (!filtering() || J.q.trim() || !Object.values(D.unlisted).some(Boolean)) return;
  const key = filterKey(),
    first = J.brought.key !== key,
    skip = first ? {} : J.brought.got;
  const { jobs: found, left } = await api("filter", { filter: J.filter, skip });
  if (key !== filterKey()) return;
  addExtra(found);
  const got = Object.fromEntries(Object.keys(VIEWS).map((view) => [view, (skip[view] || 0) + found.filter((job) => pileOf(job) === view).length]));
  J.brought = { key, got, left, ids: new Set([...(first ? [] : J.brought.ids), ...found.map((job) => job.id)]) };
}
/* the jobs the words and filters leave, of both views, before "New", "Know someone" and the rest */
function jobPool() {
  const words = J.q.toLowerCase().split(/\s+/).filter(Boolean);
  return D.jobs.filter((job) => matches(job, words));
}
const wantedBy = (only) => ONLY.find(([k]) => k === only)[2];
/* saved, under way, turned down: those are his own piles, checked or not */
const inPile = (job, only = J.only) => ["kept", "going", "no"].includes(only) || ofView(job);
function arranged(pool = jobPool()) {
  const wanted = wantedBy(J.only);
  return pool.filter((job) => inPile(job) && wanted(job) && (!J.unseen || !S.seen[job.id])).sort(ORDER[J.sort][1]);
}
const listKey = () => JSON.stringify([J.view, J.only, J.unseen, J.filter, J.sort, J.q.trim().toLowerCase(), J.hits.words]);
function putInOrder() {
  J.list = arranged().map((job) => job.id);
  J.key = listKey();
  J.drawn = 40;
  J.picked.clear();
}
/* what is listed now: a job that was turned down a moment ago steps out, its place is kept for Undo */
const listed = () => J.list.map(jobById).filter((job) => job && (J.only === "no" ? job.no : !job.no));
const filtersOn = () => filterWords().length;
/* what came in since the list was put in order */
function waitingOutside() {
  const have = new Set(J.list);
  return arranged().filter((job) => !have.has(job.id));
}
/* the words are looked for in everything ever found, not only in what the list carries */
async function searchAll() {
  const words = J.q.trim().toLowerCase();
  if (words.length < 3) return;
  try {
    const { jobs: found } = await api("find", { words, filter: J.filter });
    if (words !== J.q.trim().toLowerCase()) return;
    addExtra(found);
    J.hits = { words, ids: new Set(found.map((job) => job.id)) };
    if (onJobs()) (putInOrder(), paintHead(), paintList(true));
  } catch {
    /* offline for a moment: what the list carries was searched already */
  }
}
const onJobs = () => !!$(".split .side");

/* ---------- the list ---------- */
function jobRow(job, on) {
  const picked = J.picked.has(job.id),
    name = esc(`${job.title}, ${job.company}`);
  return `<li data-id="${job.id}" class="${S.seen[job.id] ? "seen" : ""}"><button class="pick-job" data-do="pick" data-id="${job.id}" aria-pressed="${picked}" aria-label="Choose ${name}" title="Choose (X)">${jobBox(job)}${icon("tick")}</button>
    <a class="job" href="#/jobs/${job.id}" ${on ? 'aria-current="true"' : ""}>${jobWords(job)}</a>
    <span class="quick"><button data-do="keep" data-id="${job.id}" aria-pressed="${job.saved}" aria-label="Save ${name}" title="Save (S)">${icon("keep")}</button><button data-do="nope" data-id="${job.id}" aria-label="Not for me: ${name}" title="Not for me (N)">${icon("x")}</button></span></li>`;
}
/* how many jobs there are, before anything else */
function tally(pool) {
  const c = D.coverage,
    seen = c?.week?.found?.week,
    fixing = c?.repairs?.length,
    n = (view) => pool.filter((job) => !job.no && !underWay(job) && ofView(job, view)).length + notHere(view),
    unread = (k) => (filtering() && !J.q.trim() && D.unlisted[k] && J.brought.key !== filterKey() ? "+" : ""), // the server is still counting
    tile = ([k, [, words]]) =>
      n(k) || unread(k) || k !== "out" || J.view === k
        ? `<button role="tab" data-view="${k}" aria-selected="${J.view === k}"><b>${n(k).toLocaleString("en-IN")}${unread(k)}</b><span>${words}</span></button>`
        : "";
  return `<div class="tally" role="tablist" aria-label="Which jobs">${Object.entries(VIEWS).map(tile).join("")}</div>
    ${c ? `<p class="small sweep"><span>${seen ? `${seen.toLocaleString("en-IN")} seen this week` : ""}</span>${fixing ? `<button class="link warn" data-do="coverage">Fixing ${plural(fixing, "place")}</button>` : ""}<button class="link" data-do="coverage">Where I look</button></p>` : ""}`;
}
/* the chip that is on stays in sight, and keeps the keyboard when the row is drawn again */
function paintChips(html) {
  const held = document.activeElement?.closest("#jhead")?.contains(document.activeElement) && document.activeElement.dataset.only;
  $("#jhead").innerHTML = html;
  const row = $("#jhead .chips"),
    on = $("#jhead .chip[data-only][aria-pressed=true]");
  if (held) $(`#jhead [data-only="${held}"]`)?.focus({ preventScroll: true });
  if (on.offsetLeft + on.offsetWidth > row.offsetLeft + row.clientWidth) row.scrollLeft = on.offsetLeft - row.offsetLeft - 12;
}
/* the counts and the filters; the search box itself is never drawn anew, so typing in it is never cut off */
function paintHead() {
  const pool = jobPool(),
    chips = ONLY.map(([k, name, wanted]) => [
      k,
      name,
      pool.filter((job) => inPile(job, k) && wanted(job) && (!J.unseen || !S.seen[job.id])).length,
    ]).filter(([k, , n]) => n || k === "all" || k === J.only),
    on = filtersOn();
  $("#jtally").innerHTML = tally(pool);
  paintChips(
    `<div class="fitrow"><div class="chips one-line">${chips.map(([k, name, n]) => `<button class="chip" data-only="${k}" aria-pressed="${J.only === k}">${name} <i class="num">${n}</i></button>`).join("")}</div><button class="chip" data-do="filters" aria-pressed="${!!on}">Filters${on ? ` ${on}` : ""}</button></div>${on ? filterLine(pool) : ""}`,
  );
}
/* what is asked for, each to be taken off with one tap */
function filterLine(pool) {
  const silent = mayLeaveOut().length ? pool.filter((job) => inPile(job) && wantedBy(J.only)(job) && leavesOut(job)).length : 0;
  return `<div class="asked">${filterWords()
    .map(([k, words]) => `<button data-do="unfilter" data-key="${k}" aria-label="Take off: ${esc(words)}">${esc(words)}${icon("x")}</button>`)
    .join(
      "",
    )}<button class="link" data-do="nofilters">Clear all</button>${silent ? `<p class="small soft">${silent} with no ${esc(mayLeaveOut().join(" or "))} stated. <button class="link" data-do="statedonly">Hide</button></p>` : ""}${J.filter.statedOnly && mayLeaveOut().length ? `<p class="small soft">Hidden: no ${esc(mayLeaveOut().join(" or "))} stated. <button class="link" data-do="statedonly">Show</button></p>` : ""}</div>`;
}
function emptyList() {
  const in_ = (view) => jobPool().filter((job) => !job.no && !underWay(job) && ofView(job, view)).length,
    among = { passed: "that passed", found: "I'm still checking", out: "I ruled out" },
    elsewhere = J.q.trim() || filtersOn() ? Object.keys(VIEWS).filter((view) => view !== J.view && in_(view)) : [];
  if (elsewhere.length)
    return `Nothing here matches. ${elsewhere.map((view) => `<button class="link" data-view="${view}">${plural(in_(view), "match").replace("matchs", "matches")} among the ones ${among[view]}</button>`).join("<br>")}`;
  if (notHere(J.view)) return `<button class="link" data-do="further">Show the ${J.view === "out" ? "last" : "best"} ones</button>`;
  if (J.q.trim() || filtersOn()) return `Nothing matches that. <button class="link" data-do="nothingasked">Clear the search and filters</button>`;
  return (
    {
      new: "Nothing new since you were last here.",
      kept: "Nothing saved yet. Save a job and it waits here.",
      people: "You don't know anyone at these companies yet.",
      good: "None of these is rated 4 or higher.",
      no: "You haven't turned any down.",
      going: "Nothing under way. Prepare an application and it shows here.",
      remote: "None of these is remote.",
    }[J.only] ||
    (J.view === "out"
      ? "I haven't ruled any out."
      : J.view === "found"
        ? "Nothing waits to be checked."
        : "No jobs have passed my checks yet. I look every few hours, so come back later today.")
  );
}
/* long lists are drawn 40 at a time: the next ones when the end comes into view */
const moreRow = (n) => (n > J.drawn ? `<li class="more-jobs"><button class="link" data-do="morejobs">Show more of ${n}</button></li>` : endOfList());
const endOfList = () =>
  notHere(J.view) && !["kept", "going", "no"].includes(J.only)
    ? `<li class="more-jobs"><button class="link" data-do="further">Show ${Math.min(filtering() ? 200 : 500, notHere(J.view))} more of the ${notHere(J.view).toLocaleString("en-IN")} after these</button></li>`
    : "";
function paintList(top) {
  const rows = listed(),
    ul = $("#jlist"),
    y = ul.scrollTop;
  ul.innerHTML =
    rows
      .slice(0, J.drawn)
      .map((job) => jobRow(job, String(job.id) === J.at))
      .join("") + (rows.length ? moreRow(rows.length) : `<li class="empty">${emptyList()}</li>`);
  ul.scrollTop = top ? 0 : y;
  watchMore();
  paintFresh();
  paintPicked();
}
function watchMore() {
  const last = $("#jlist .more-jobs [data-do=morejobs]");
  if (last && "IntersectionObserver" in window)
    new IntersectionObserver((seen, watch) => seen[0].isIntersecting && (watch.disconnect(), moreJobs()), { rootMargin: "600px" }).observe(last);
}
function moreJobs() {
  const rows = listed(),
    from = J.drawn;
  J.drawn += 40;
  $("#jlist .more-jobs")?.remove();
  $("#jlist").insertAdjacentHTML(
    "beforeend",
    rows
      .slice(from, J.drawn)
      .map((job) => jobRow(job, String(job.id) === J.at))
      .join("") + moreRow(rows.length),
  );
  watchMore();
}
/* what the rounds brought in while he works through the list */
function paintFresh() {
  const n = J.q.trim() ? 0 : waitingOutside().length;
  $("#jfresh").innerHTML = n
    ? `<button class="btn go" data-do="showfresh">${plural(n, "new job")} came in. Show ${n === 1 ? "it" : "them"}</button>`
    : "";
}
function paintPicked() {
  const n = J.picked.size;
  $("#jpicked").innerHTML = n
    ? `<b>${n}<span class="not-p"> chosen</span></b><button class="btn go" data-do="prepareall">Prepare</button><button class="btn" data-do="keepall">Save</button><button class="btn" data-do="nopeall">Not for me</button><button class="btn bare" data-do="picknone" aria-label="Choose none">${icon("x")}</button>`
    : "";
  document.body.classList.toggle("picking", !!n);
}
/* past the first rows of a pile: fetched when asked for, and put where they belong */
async function moreOfPile(button) {
  button.disabled = true;
  button.textContent = "Fetching them";
  const drawn = J.drawn;
  try {
    await (filtering() ? bringMatching() : further(J.view));
  } catch (error) {
    toast(error.message);
  }
  if (!onJobs()) return;
  const chosen = [...J.picked];
  putInOrder();
  J.picked = new Set(chosen);
  J.drawn = drawn + 40;
  paintHead();
  paintList();
  openFirst();
}
/* beside a list, one of its jobs is open: the first one, when the open job isn't among them */
function openFirst() {
  if (SMALL() || J.list.includes(+J.at)) return;
  const first = listed()[0];
  if (first) toJob(first);
  else ((J.at = ""), openJob());
}
/* one row again, after something was done to its job */
function paintRow(job) {
  const li = $(`#jlist li[data-id="${job.id}"]`);
  if (!li) return;
  if (job.no && J.only !== "no") return li.remove();
  li.outerHTML = jobRow(job, String(job.id) === J.at);
}

/* ---------- the page: built once, then only the part that changed is drawn ---------- */
function jobs(id) {
  if (id && !jobById(id)) return fetchJob(id);
  if (!J.key) startList();
  if (J.key !== listKey()) putInOrder();
  const rows = listed();
  J.at = id || (SMALL() ? "" : String((rows.find((job) => String(job.id) === J.at) || rows[0])?.id || "")); // back where he was
  if (id && !J.list.includes(+id) && !onJobs()) showItsView(jobById(id));
  if (!onJobs()) {
    $("#main").innerHTML =
      `<div class="wrap split"><section class="side card" aria-label="Jobs"><div id="jtally"></div><header><div class="row tight"><input type="search" id="q" placeholder="Search jobs" aria-label="Search every job by title, company, place or posting, or paste a link to add one" value="${esc(J.q)}" enterkeyhint="search">
      <select id="sort" aria-label="Order">${Object.entries(ORDER)
        .map(([k, [name]]) => `<option value="${k}" ${J.sort === k ? "selected" : ""}>${name}</option>`)
        .join(
          "",
        )}</select><a class="btn plus" href="#/add" aria-label="Add a job by its link" title="Add a job by its link">${icon("plus")}</a></div><div id="jhead"></div></header>
      <div id="jfresh"></div><ul id="jlist"></ul><p class="keys-hint small soft">${KEYS_HINT}</p><div id="jpicked"></div></section>
      <section class="detail card" aria-label="Job"></section></div>`;
    paintHead();
    paintList();
  }
  $(".split").classList.toggle("has-one", !!id);
  openJob(jobById(J.at));
}
const KEYS_HINT = ["J K move", "S save", "N no", "P prepare", "X choose"]
  .map((k) => `<span>${k.replace(/^[JKSNPX]( K)?/, "<kbd>$&</kbd>")}</span>`)
  .join("");
/* the first time: the view with something in it */
function startList() {
  if (!D.jobs.some((job) => ofView(job, "passed") && !job.no)) J.view = "found";
  if (filtering()) setTimeout(showMatching); // they stay on from the last visit; first the page
}
/* a job opened from somewhere else: the list it belongs to */
function showItsView(job) {
  const view = viewOf(job);
  if (job.no || underWay(job)) return void (Object.assign(J, { only: job.no ? "no" : "going" }), putInOrder());
  if (J.view === view) return;
  Object.assign(J, { view, only: "all" });
  putInOrder();
}
/* only the job changes: the list keeps its place */
function openJob(job) {
  $$("#jlist [aria-current]").forEach((row) => row.removeAttribute("aria-current"));
  const pane = $(".detail");
  if (!job) return void (pane.innerHTML = "");
  clearTimeout(openJob.seen);
  openJob.seen = setTimeout(() => sawJob(job), 1200); // passing over it with J is not reading it
  const row = $(`#jlist li[data-id="${job.id}"] .job`);
  row?.setAttribute("aria-current", "true");
  if (!SMALL()) row?.scrollIntoView({ block: "nearest" });
  pane.scrollTop = 0;
  paintJob(job);
  wholeJob(job).then(() => {
    const next = jobById(listed()[listed().indexOf(job) + 1]?.id); // the next one is likely to be opened next
    if (next && !SMALL()) wholeJob(next);
  });
}
function sawJob(job) {
  if (S.seen[job.id] || J.at !== String(job.id) || !onJobs()) return;
  S.seen[job.id] = 1;
  save("seen", S.seen);
  $(`#jlist li[data-id="${job.id}"]`)?.classList.add("seen");
}
function paintJob(job = jobById(J.at)) {
  const pane = $(".detail");
  if (!pane || !job || String(job.id) !== J.at) return;
  const html = jobView(job);
  if (pane._html === html && pane.firstChild) return;
  const y = pane.scrollTop;
  pane.innerHTML = pane._html = html;
  pane.scrollTop = y;
}
/* what the list leaves out about a job: fetched once, and again when the jobs changed since */
const fetching = new Map();
async function wholeJob(job) {
  if (REST.get(job.id)?.at === KB.jobsAt && job.parts) return job;
  if (!fetching.has(job.id))
    fetching.set(
      job.id,
      api("more", { id: job.id })
        .then((rest) => {
          delete rest.also; // the list knows the other places
          REST.set(job.id, { at: KB.jobsAt, rest });
          Object.assign(jobById(job.id) || job, rest);
          paintJob();
        })
        .catch((error) => {
          const box = $(".detail .fetching");
          if (box && J.at === String(job.id)) box.textContent = `I couldn't fetch the rest: ${error.message}`;
        })
        .finally(() => fetching.delete(job.id)),
    );
  await fetching.get(job.id);
  return jobById(job.id) || job;
}
/* a job the list doesn't carry (a link from a chat, an old one) */
async function fetchJob(id) {
  $("#main").innerHTML = `<div class="wrap all"><section class="card"><p class="empty">Fetching that job</p></section></div>`;
  try {
    const job = await api("more", { id: +id });
    REST.set(job.id, { at: KB.jobsAt, rest: job });
    addExtra([job]);
    if (location.hash === `#/jobs/${id}`) draw();
  } catch {
    if (location.hash === `#/jobs/${id}`)
      $("#main").innerHTML =
        `<div class="wrap all"><section class="card"><h1>I don't have that job</h1><p>It may have closed, or been merged with another one.</p><div class="row after"><a class="btn go" href="#/jobs">See all jobs</a></div></section></div>`;
  }
}
/* new data came from the server while the page is open: nothing he reads moves */
function jobsAgain() {
  paintHead();
  const fresh = document.createElement("ul");
  for (const li of $$("#jlist li[data-id]")) {
    const job = jobById(li.dataset.id);
    if (!job) continue;
    fresh.innerHTML = jobRow(job, li.dataset.id === J.at);
    if (fresh.firstChild.outerHTML !== li.outerHTML) li.replaceWith(fresh.firstChild);
  }
  paintFresh();
  const job = jobById(J.at);
  if (job) wholeJob(job).then(() => paintJob());
}

/* ---------- one job ---------- */
function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "the site";
  }
}
const webLink = (url) => (/^https?:\/\//.test(url || "") ? esc(url) : "#");
const posted = (job) => (job.postedAt ? `Posted ${since(Date.parse(job.postedAt))}` : "They don't say when it was posted");
const intelOf = (job) =>
  job.intel
    .replace(/\bGD\b/g, "Glassdoor")
    .replace(/\bAB\b/g, "AmbitionBox")
    .replace(/(\d\.\d)\/(\d+)/g, "$1 from $2 reviews")
    .split(/;\s*/)
    .filter(Boolean)
    .map(cap);
const andList = (words) => (words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words.at(-1)}` : words[0] || "");
const FETCHING = `<p class="fetching soft">Fetching the rest</p>`;

function jobView(job) {
  const ratings =
    (job.ratings || [])
      .map(
        (r) =>
          `${r.rating} on ${esc(SITE_NAMES[r.source] || cap(r.source))} <span class="soft small">(${(r.reviews || 0).toLocaleString("en-IN")})</span>`,
      )
      .join("<br>") ||
    job.rating ||
    (unchecked(job) ? "Not looked up yet" : "No rating found");
  return `<header class="label ${colour(job.company)}"><a class="btn bare only-p tojobs" href="#/jobs">${icon("back")}Jobs</a>
      <div class="head"><div class="names"><h1>${esc(job.title)}</h1><p>${companyLink(job)}, ${esc(job.where)}${job.also?.length ? `, also ${esc(job.also.join(", "))}` : ""}${job.remote && !AT_HOME.test(job.where) ? ". Remote is fine" : ""}</p></div><p class="big" aria-label="Fit ${job.fit} out of 100">${job.fit}<small>fit of 100</small></p></div>
      <div class="acts not-p">${jobButtons(job)}</div></header>
    <div class="body">
    ${job.problem ? `<p class="note">I couldn't read its page: ${esc(job.problem)}.</p>` : ""}
    ${tooSenior(job) ? `<p class="note bad"><b>They ask for ${esc(job.asks)}.</b> That's more than you have.${job.expMissed ? " My score missed that, so read it as lower." : ""}</p>` : ""}
    ${elsewhere(job) ? `<p class="note">This is in ${esc(job.where)}, which isn't one of your places (${esc(D.settings.places.join(", "))}).</p>` : ""}
    <dl class="facts"><div><dt>Pay</dt><dd>${esc(job.pay || "Not stated")}</dd>${needed(job)}</div><div><dt>Experience</dt><dd>${esc(job.asks || "Not stated")}</dd></div>
      <div><dt>Employees say</dt><dd>${ratings}</dd>${job.culture ? `<dd class="soft small">My reading: culture ${job.culture} of 5${job.outlook ? `, outlook ${job.outlook} of 5` : ""}</dd>` : ""}</div>
      <div><dt>Still open</dt><dd>${job.checked ? `Yes, checked ${day(job.checked)}` : "Not sure yet"}</dd><dd class="soft small">${posted(job)}</dd>${job.sources.length ? `<dd class="soft small">Found on ${esc(job.sources.join(", "))}</dd>` : ""}<dd><a class="small" href="${webLink(job.url)}" target="_blank" rel="noreferrer">Open on ${esc(hostOf(job.url))}</a></dd></div></dl>
    ${leftToCheck(job)}
    ${job.people ? restOfJob(job) : FETCHING}</div>
    <div class="dock only-p">${jobButtons(job)}</div>`;
}
const restOfJob = (job) => `${applied(job) ? "" : withSomebody(job)}${whoToAsk(job)}
    ${
      job.intel
        ? `<section><h2>What I found about ${esc(job.company)}</h2><ul class="intel">${intelOf(job)
            .map((t) => `<li>${esc(t)}</li>`)
            .join("")}</ul></section>`
        : ""
    }
    ${job.parts.length || job.note ? whyPicked(job) : ""}
    <section><h2>The posting</h2><div class="prose posting">${esc(job.text) || "I don't have the text of this one."}</div></section>`;
/* why a job has not passed yet: the five checks, the ones done and the ones left */
const CHECKS = [
  ["read", "Read the whole posting"],
  ["open", "See that it's still open"],
  ["rating", "Look up what employees say"],
  ["employer", "Judge the company"],
  ["judged", "Hold it against what you want"],
];
function leftToCheck(job) {
  if (!open_(job) || !job.left.length) return "";
  const why = job.left.filter((word) => !CHECKS.some(([k]) => k === word));
  const now = Add.doing(job.id);
  if (job.out)
    // the score's own words for it, in plain ones
    return `<section class="left"><h2>Why I ruled it out</h2><p>${why.length ? `${esc(cap(why.join("; ").replace(/judged irrelevant.*/, "I read it, and the work isn't what you look for")))}.` : "It scored nothing against what you want."}</p>
    <p class="small soft">If I'm wrong, save it or have me prepare it. <button class="link" data-do="checknow" data-id="${job.id}">Look at this one again</button></p></section>`;
  return `<section class="left"><h2>Why it hasn't passed yet</h2>${why.length ? `<p class="note bad">${esc(cap(why.join("; ")))}.</p>` : ""}
    <ul class="checks">${CHECKS.map(([k, words]) => `<li class="${job.left.includes(k) ? (now.includes(k) ? "now" : "") : "done"}">${icon(job.left.includes(k) ? "wait" : "tick")}<span>${words}${job.left.includes(k) ? (now.includes(k) ? '<span class="wait"></span>' : "") : ' <span class="sr">done</span>'}</span></li>`).join("")}</ul>
    ${now.length ? `<p class="small soft" role="status">I'm on it now. It takes a minute or two, and you needn't wait here.</p></section>` : `<p class="small soft">I get to the best ones first. You can save it, ask for a referral or have me prepare it without waiting. <button class="link" data-do="checknow" data-id="${job.id}">Check this one now</button></p></section>`}`;
}

/* Somebody inside before a cold application: whom they asked, and whether to wait for the answer (jh/referral.py). Looked up when it is shown, for what was asked changes the advice. */
const THERE = new Map(); // job -> {at, found}
function withSomebody(job) {
  if (!job?.id) return "";
  const kept = THERE.get(job.id);
  if (!kept || Date.now() - kept.at > 60_000) lookThere(job.id);
  return `<div class="insider" data-there="${job.id}">${kept?.found ? thereWords(job, kept.found) : ""}</div>`;
}
async function lookThere(id) {
  THERE.set(id, { found: THERE.get(id)?.found, at: Date.now() });
  const found = await api("inside", { job: id }).catch(() => null);
  if (!found) return THERE.delete(id);
  THERE.set(id, { found, at: Date.now() });
  for (const box of $$(`[data-there="${id}"]`)) box.innerHTML = thereWords(jobById(id) || waitingFor({ id })?.job || { id }, found);
}
function thereWords(job, { advice, inside, more, asked, until, aging }) {
  const who = asked ? personLink(asked.contact, asked.name) : "",
    first = inside[0],
    sent = asked && `${asked.state === "done" ? "You wrote to" : "Your words are on their way to"} ${who} ${ago(Date.parse(asked.at)).toLowerCase()}`;
  if (advice === "answered")
    return `<p class="note"><b>${who} wrote back.</b> Read that first: a referral often has a link of its own to apply with.</p>`;
  if (advice === "wait")
    return `<p class="note"><b>${sent}.</b> ${aging ? "No answer yet, and this opening is old enough to close any day. I'd apply now." : `I'd give it until ${day(Date.parse(until))}, then apply without it. It's ready either way.`}</p>`;
  if (advice === "yours")
    return `<p class="note"><b>Your note to ${who} waits for your yes.</b> ${aging ? "This opening is old and may close any day, so send both." : "Send that one first and give it a few days: with a name behind it, an application is read far more often."} <a href="#/approve/${asked.id}">Read the note</a></p>`;
  if (advice === "ask")
    return `<div class="note"><p><b>You know ${inside.length + more === 1 ? "one person" : `${inside.length + more} people`} there.</b> ${aging ? "This opening is old and may close any day, so I'd apply now and write to them as well." : `I'd write to ${inside.length + more === 1 ? "them" : "one of them"} first: with a name behind it, an application is read far more often.`}</p>
      <ul class="rows">${inside.map((one) => `<li class="it"><div><b>${personLink(one.contact, one.name)}</b><p class="small soft">${esc([one.title, one.why].filter(Boolean).join(" · "))}</p></div><button class="btn ${one === first ? "go" : ""}" data-do="askfor" data-id="${job.id}" data-person="${one.contact}">Ask ${esc(firstOf(one.name))}</button></li>`).join("")}</ul></div>`;
  return asked && asked.state !== "rejected" ? `<p class="note">${asked.state === "done" ? `${sent} and heard nothing in five days.` : `Your words to ${who} never went out.`} I'd apply without it.</p>` : "";
}

/* the people who could put in a word, the ones already connected first */
function whoToAsk(job) {
  const people = [...job.people].sort((a, b) => connected(b) - connected(a));
  if (!people.length)
    return `<section class="people"><h2>People to ask</h2><p class="soft">I don't know anyone at ${esc(job.company)} yet. <button class="link" data-do="findref" data-id="${job.id}">Find someone who could refer me</button></p></section>`;
  return `<section class="people"><h2>People to ask</h2><ul class="rows ${people.length > 4 ? "some" : ""}">${people.map((p) => personRow(job, p)).join("")}</ul>${people.length > 4 ? `<button class="link" data-do="allthere">Show all ${people.length}</button>` : ""}</section>`;
}
function whyPicked(job) {
  const full = job.parts.filter((p) => p.got === p.of).map((p) => p.name),
    low = job.parts.filter((p) => p.got / p.of <= 0.6).map((p) => p.name);
  return `<section><h2>${job.out ? "What I made of it" : "Why I picked it"}</h2>${job.note ? `<p>${esc(job.note)}</p>` : ""}${
    job.parts.length
      ? `<p class="mynote">${full.length ? `Full marks for ${esc(andList(full))}.` : ""}${low.length ? ` Weakest on ${esc(andList(low))}.` : ""}</p><div class="fits">${fitLine(job)}</div>
      <table class="parts"><tbody>${job.parts.map((p) => `<tr><th scope="row">${esc(p.name)}</th><td class="num">${p.got} of ${p.of}</td><td class="soft">${esc(p.why)}</td></tr>`).join("")}</tbody></table>`
      : ""
  }</section>`;
}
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
  return `<li><div><b>${personLink(person.id, person.name)}</b><br><span class="small">${esc(person.title)}</span></div><div class="ask"><span class="small">${how}</span>${button}</div></li>`;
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
  return `${first}${refer}<button class="btn" data-do="nope" data-id="${job.id}">Not for me</button>${save}`;
}

/* Ask for a referral: who is there (connected first), what was asked already, or both at once with the bot */
async function referralSheet(job) {
  job = await wholeJob(job);
  if (!job.people) return toast("I can't look up who's there right now. Try again in a minute.");
  const people = [...job.people].sort((a, b) => connected(b) - connected(a)),
    asked = [
      ...new Map(
        askedAbout(job)
          .sort((a, b) => a.at - b.at)
          .map((x) => [nameOf(x), x]),
      ).values(),
    ].reverse(), // the newest ask to each person
    known = job.known;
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
  `Write to ${andList(job.known.slice(0, 2))} for a referral for this job first. Then prepare the application, so it's ready behind it. I'll read and approve each one.`;

/* the filters of the jobs list, in a sheet so the list keeps its room */
const PAY = [0, 10e5, 15e5, 20e5, 30e5, 40e5, 60e5]; // a year, in rupees; in another currency, these:
const PAY_ELSEWHERE = [0, 40e3, 60e3, 80e3, 100e3, 150e3, 200e3];
const YEARS = [0, 1, 3, 5, 8, 12];
const RATINGS = [0, 3.5, 4, 4.5];
function filterSheet() {
  const f = J.filter,
    allHere = !Object.values(D.unlisted).some(Boolean),
    /* one tap each */
    taps = (key, title, values, say) =>
      `<div class="q" role="group" aria-label="${title}"><b>${title}</b><div class="chips">${values.map((v) => `<button class="chip" data-tap="${key}" data-value="${v}" aria-pressed="${f[key] === v}">${v ? say(v) : "Any"}</button>`).join("")}</div></div>`,
    /* each choice counts what it would leave, with the words and the other filters as they are; no count when not every job is here */
    options = (key, name, any, of) => {
      const n = new Map((D.choices[key] || []).map((v) => [v, 0])),
        kept = f[key],
        words = J.q.toLowerCase().split(/\s+/).filter(Boolean);
      f[key] = "";
      for (const job of D.jobs)
        if (matches(job, words) && inPile(job) && wantedBy(J.only)(job)) for (const v of of(job)) n.set(v, (n.get(v) || 0) + 1);
      f[key] = kept;
      const list = [...n].sort((a, b) => b[1] - a[1]);
      return `<div class="q"><label for="f-${key}">${name}</label><select id="f-${key}" data-filter="${key}"><option value="">${any}</option>${list.map(([v, many]) => `<option value="${esc(v)}" ${kept === v ? "selected" : ""}>${esc(v)}${allHere ? ` (${many})` : ""}</option>`).join("")}</select></div>`;
    },
    pays = (D.settings.currency || "INR") === "INR" ? PAY : PAY_ELSEWHERE,
    silent = mayLeaveOut();
  const top = $("#sheet .filters")?.parentElement.scrollTop || 0,
    held = document.activeElement?.closest("#sheet") && document.activeElement.dataset;
  sheet(`<div class="stack filters"><h2 id="sheet-title">Filters</h2>
    ${taps("pay", "Pays at least", pays, payWords)}
    ${taps("years", "Asks for no more than", YEARS, (v) => plural(v, "year"))}
    ${silent.length ? `<label class="switch"><input type="checkbox" data-filter="stated" ${f.statedOnly ? "" : "checked"}><span><b>Include jobs with no ${silent.join(" or ")} stated</b></span></label>` : ""}
    ${taps("rating", "Employees rate it", RATINGS, (v) => `${v}+`)}
    ${taps(
      "posted",
      "Posted within",
      POSTED.map(([days]) => days),
      (v) => POSTED.find(([days]) => days === v)[1],
    )}
    <label class="switch"><input type="checkbox" data-filter="remote" ${f.remote ? "checked" : ""}><span><b>Remote only</b></span></label>
    <label class="switch"><input type="checkbox" data-filter="unseen" ${J.unseen ? "checked" : ""}><span><b>Hide the ones I've opened</b></span></label>
    <div class="pair">${options("place", "Place", "Any place", (job) => job.towns)}${options("company", "Company", "Any company", (job) => [job.company])}</div>
    ${options("source", "Where I found it", "Anywhere", (job) => job.sources)}
    <div class="row foot"><button class="btn go" data-do="close" id="filtered">${showWords()}</button><button class="btn bare" data-do="nofilters">Clear all</button></div></div>`);
  $("#sheet .filters").parentElement.scrollTop = top;
  if (held?.tap) $(`#sheet [data-tap="${held.tap}"][data-value="${held.value}"]`)?.focus();
  if (held?.filter) $(`#sheet [data-filter="${held.filter}"]`)?.focus();
}
/* how many jobs the filters leave in the pile that is open */
function showWords() {
  const n = arranged().length + (J.only === "all" ? notHere(J.view) : 0),
    counting = filtering() && !J.q.trim() && D.unlisted[J.view] && J.brought.key !== filterKey();
  return counting
    ? `Show ${n.toLocaleString("en-IN")} or more jobs`
    : n
      ? `Show ${n === 1 ? "1 job" : `${n.toLocaleString("en-IN")} jobs`}`
      : "No job matches";
}
function setFilter(key, value) {
  if (key === "unseen") J.unseen = value;
  else if (key === "stated") J.filter.statedOnly = !value;
  else J.filter[key] = value;
  if (!mayLeaveOut().length) J.filter.statedOnly = false;
  filterChanged();
  if ($("#sheet .filters")) filterSheet();
}
function filterChanged() {
  save("jobfilter", J.filter);
  rearrange();
  return J.q.trim() ? searchAll() : showMatching();
}
async function showMatching() {
  try {
    await bringMatching();
  } catch (error) {
    return toast(error.message);
  }
  if (!onJobs()) return;
  putInOrder();
  paintHead();
  paintList();
  openFirst();
  if ($("#filtered")) $("#filtered").textContent = showWords();
}
/* something else was asked for: the list is put in order again */
function rearrange(change) {
  Object.assign(J, change);
  if (!J.q.trim()) J.hits = { words: "", ids: new Set() };
  putInOrder();
  paintHead();
  paintList(true);
  openFirst();
  if (!J.list.length && !filtering()) $("#jlist [data-do=further]")?.click(); // nothing of this pile is here yet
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

/* ---------- what he does with jobs ---------- */
async function markJob(job, act, why, change) {
  const before = { saved: job.saved, no: job.no };
  Object.assign(job, change);
  jobChanged(job);
  try {
    await api("job", { id: job.id, act, why });
  } catch (error) {
    Object.assign(job, before);
    toast(error.message);
    jobChanged(job, true);
  }
}
/* its row, the counts, and the job itself when it is open */
function jobChanged(job, back) {
  if (!onJobs()) return;
  paintHead();
  back ? paintList() : paintRow(job);
  paintJob();
}
const saveJob = (job, on = !job.saved) => {
  toast(on ? `${job.company} saved.` : `${job.company} is not saved any more.`);
  return markJob(job, on ? "save" : "unsave", "", { saved: on });
};
/* back among his jobs, saved if it was */
const takeBack = (job, saved = job.saved) => markJob(job, saved ? "save" : "yes", "", { no: false, saved });
/* not for me: at once, the reason can follow */
function turnDown(jobs, why = "") {
  const rows = listed(),
    kept = jobs.filter((job) => job.saved),
    here = jobs.some((job) => String(job.id) === J.at),
    last = Math.max(...jobs.map((job) => rows.indexOf(job))),
    next = rows.slice(last + 1).find((job) => !jobs.includes(job)) || rows.slice(0, Math.max(last, 0)).findLast((job) => !jobs.includes(job));
  for (const job of jobs) {
    J.picked.delete(job.id);
    markJob(job, "no", why, { no: true });
  }
  if (onJobs()) paintPicked();
  if (here && next && !SMALL()) toJob(next);
  else if (here) go("#/jobs");
  const undo = () => {
    for (const job of jobs) takeBack(job, kept.includes(job));
    if (onJobs()) (paintList(), jobs.length === 1 && !SMALL() && toJob(jobs[0]));
  };
  toast(
    `${jobs.length > 1 ? plural(jobs.length, "job") : jobs[0].company} turned down${why ? `: ${why.toLowerCase()}` : ". Why"}${why ? "." : "?"}`,
    undo,
    "Undo",
    true,
    15000,
    why ? [] : REASONS.map((reason) => [reason, () => sayWhy(jobs, reason, undo)]),
  );
}
/* to another job of the list, without a new page in the history for each */
function toJob(job) {
  history.replaceState(null, "", `#/jobs/${job.id}`);
  if (listed().indexOf(job) >= J.drawn) moreJobs();
  J.at = String(job.id);
  openJob(job);
  lookedAt();
}
async function prepareJobs(jobs) {
  const todo = jobs.filter((job) => !underWay(job));
  let sent = 0;
  for (const job of todo) {
    try {
      await api("prepare", { job: job.id });
    } catch (error) {
      toast(error.message);
      break;
    }
    sent++;
    S.preparing[job.id] = Date.now();
    jobChanged(job);
  }
  save("preparing", S.preparing);
  J.picked.clear();
  if (onJobs()) (paintPicked(), paintList());
  if (sent)
    toast(
      sent === 1
        ? "I'm on it: the resume, the form, the letter. It lands in Approve when it's ready."
        : `I'm preparing ${sent} applications, one after the other. Each lands in Approve when it's ready.`,
    );
  else if (!todo.length) toast("Those are under way already.");
}
/* single keys work after J, K or a click on this page: a word typed next to a box must not turn jobs down */
const JOB_KEYS = {
  s: (job) => saveJob(job),
  n: (job) => turnDown([job]),
  p: (job) => prepareJobs([job]),
  x: (job) => togglePick(job.id),
  r: (job) => referralSheet(job),
  o: (job) => /^https?:/.test(job.url) && open(job.url, "_blank", "noopener"),
};
function jobKey(key) {
  if (key === "/") return ($("#q")?.focus(), true);
  if (key === "j" || key === "k") {
    const rows = listed(),
      to = rows[rows.findIndex((job) => String(job.id) === J.at) + (key === "j" ? 1 : -1)];
    J.keys = Date.now();
    if (to) (toJob(to), $(`#jlist li[data-id="${to.id}"] .job`)?.focus({ preventScroll: true })); // the keyboard goes with it
    return true;
  }
  const job = jobById(J.at);
  if (!job || !JOB_KEYS[key] || Date.now() - J.keys > 300000) return false;
  J.keys = Date.now();
  JOB_KEYS[key](job);
  return true;
}
function togglePick(id) {
  J.picked.has(id) ? J.picked.delete(id) : J.picked.add(id);
  $(`#jlist .pick-job[data-id="${id}"]`)?.setAttribute("aria-pressed", J.picked.has(id));
  paintPicked();
}
const pickedJobs = () => listed().filter((job) => J.picked.has(job.id));
