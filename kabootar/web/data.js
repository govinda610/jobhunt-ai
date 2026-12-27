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
    who: card.who || card.to || "",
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
    changed: card.changed_by_person,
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

function take(all) {
  Object.assign(KB, { me: all.me, people: all.people, ways: all.ways, push: all.push, stamp: all.stamp });
  const items = (all.events || []).map(itemOf);
  Object.assign(D, {
    jobs: all.jobs || [],
    applied: all.applied || [],
    docs: Object.fromEntries((all.docs || []).map((doc) => [doc.id, doc])),
    settings: all.settings || {},
    looks: all.looks || [],
    chats: all.chats || [],
    coverage: all.coverage || null,
    items,
  });
  D.resume = Object.values(D.docs).find((doc) => doc.id === "cv-main") || Object.values(D.docs).find((doc) => doc.kind === "resume" && !doc.event);
  D.basics = D.resume?.data.basics || { name: KB.me.name };
}

/* Fetch it all again: something changed on the server, or an answer said so. */
async function refresh() {
  const all = await api("all");
  take(all);
  if (typeof relink === "function") relink();
}
take(KB);
