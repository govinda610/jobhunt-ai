"use strict";
/* What the server sent, in the words the pages use. An event is a request the bot made; here it becomes a message or an application. */
const D = {};
const KIND_OF = {
  connect: "connection",
  email_send: "email",
  apply: "application",
  message: "message",
  first_message_known: "message",
  referral_ask: "message",
  follow_up: "message",
};
const WORDED = ["connection", "message", "email"]; // a yes to these is a yes to exact words
const ROLE = {
  "hiring-manager": "Hiring for this team",
  "recruiter-inhouse": "Recruiter at the company",
  "recruiter-agency": "Outside recruiter",
  "first-degree": "Your connection",
  "second-degree": "A connection of a connection",
  "ex-colleague": "You worked together",
  alumni: "From your college",
};

function itemOf(event) {
  const card = event.card || {},
    kind = KIND_OF[event.kind] || "other";
  const item = {
    id: String(event.id),
    kind,
    what: event.kind,
    target: event.target,
    state: event.state,
    site: event.site, // where they have to be signed in for it, if anywhere
    who: card.who || card.to || "",
    contact: card.contact,
    about: event.summary || "",
    reason: event.reason || "",
    text: event.body || "",
    subject: card.subject || "",
    to: card.to || "",
    attached: card.attachments || [],
    link: card.url,
    job: card.job,
    expires: event.expires_at,
    at: Date.parse(event.done_at || event.approved_at || event.created_at),
    asked: Date.parse(event.created_at),
    hold: event.hold_until ? Date.parse(event.hold_until) : 0,
    started: event.started_at,
    yesAt: event.approved_at ? Date.parse(event.approved_at) : 0,
    seen: card.seen || "",
    shot: card.shot,
    stuck: event.stuck || "",
    changed: card.changed_by_person,
    before: card.before, // the application to the same job that went out earlier
    byHand: event.approved_by === "app, by hand",
    person: card.who ? { title: card.title || "", company: card.company || "", role: card.role } : null,
    known: card.connected === "yes" ? card.as_of || "" : null,
  };
  if (kind === "application") Object.assign(item, formOf(event.body));
  return item;
}

function formOf(body) {
  let form = {};
  try {
    form = JSON.parse(body || "{}");
  } catch {
    /* an old request without a form */
  }
  return {
    form: (form.fields || []).map((field, i) => ({ ...field, id: String(i) })),
    goesTo: form.url,
    resume: form.resume,
    letter: form.letter,
    sent: form,
  };
}

/* what was fetched about jobs beyond their row in the list, kept while the app is open: id -> {at, rest} */
const REST = new Map();
/* jobs the list doesn't carry (found by a search, or opened from a link), kept when the list is fetched again */
const EXTRA = new Map();
/* rows asked for past the first ones of a pile, kept the same way */
const FURTHER = new Map();
/* rows for jobs; a row knows more once the job was opened */
function addExtra(rows) {
  const extra = rows.map((row) => ((D.byId.get(String(row.id))?.extra ?? true) ? { ...row, extra: true } : row));
  for (const row of extra) if (row.extra) EXTRA.set(row.id, row);
  addJobs(extra);
}
function addJobs(rows) {
  for (const row of rows) {
    const job = { ...REST.get(row.id)?.rest, ...row },
      known = D.byId.get(String(row.id));
    if (known) Object.assign(known, job);
    else (D.jobs.push(job), D.byId.set(String(row.id), job));
  }
}
const pileOf = (job) => (job.ready ? "passed" : job.out ? "out" : "found");
/* the next rows of a pile */
async function further(pile) {
  const have = D.jobs.filter((job) => pileOf(job) === pile && !job.extra && !job.saved && !job.no),
    last = have.sort(pile === "out" ? (a, b) => b.id - a.id : (a, b) => b.fit - a.fit || a.id - b.id).at(-1);
  const { jobs, left } = await api("rest", { pile, after: last?.id });
  for (const row of jobs) (FURTHER.set(row.id, row), EXTRA.delete(row.id));
  addJobs(jobs.map((row) => ({ ...row, extra: false })));
  D.unlisted[pile] = left;
}
/* which applications there are for a job: asked for every row of a long list */
function countApps() {
  D.apps = new Map();
  for (const x of D.items) if (x.kind === "application" && x.job) D.apps.set(x.job.id, [...(D.apps.get(x.job.id) || []), x]);
}

/* the applications: all of them, and those that went out */
function setTracked(rows) {
  D.tracked = rows;
  D.applied = rows.filter((a) => a.stage !== "preparing");
}

function take(all) {
  Object.assign(KB, { me: all.me, people: all.people, ways: all.ways, push: all.push, stamp: all.stamp });
  const items = (all.events || []).map(itemOf),
    unsaved = (doc) => doc && (doc.next || doc.saving || doc.unsaved); // what the person typed is still on its way: saving it takes in what the bot changed
  if (D.docs) flushTyping();
  Object.assign(D, {
    jobs: [],
    byId: new Map(),
    unlisted: { passed: 0, found: 0, out: 0, ...all.unlisted }, // how many jobs each pile has beyond the rows here
    choices: all.choices || {}, // places, companies and sources to filter by, of every job
    docs: Object.fromEntries((all.docs || []).map((doc) => [doc.id, unsaved(D.docs?.[doc.id]) ? D.docs[doc.id] : doc])),
    settings: all.settings || {},
    looks: all.looks || [],
    chats: all.chats || [],
    coverage: all.coverage || null,
    items,
  });
  setTracked(all.applied || []);
  addJobs(all.jobs || []);
  const further = [...FURTHER.values()].filter((row) => !D.byId.has(String(row.id)));
  addJobs(further);
  for (const row of further) D.unlisted[pileOf(row)] = Math.max(0, D.unlisted[pileOf(row)] - 1);
  addJobs([...EXTRA.values()].filter((row) => !D.byId.has(String(row.id))));
  countApps();
  D.resume = Object.values(D.docs).find((doc) => doc.id === "cv-main") || Object.values(D.docs).find((doc) => doc.kind === "resume" && !doc.event);
  D.basics = D.resume?.data.basics || { name: KB.me.name };
}

/* Fetch it all again: something changed on the server, or an answer said so. */
async function refresh(all) {
  all ??= await api("all");
  Last.keep({ ...all, state: KB.state });
  take(all);
  if (typeof relink === "function") relink();
}
take(KB);
