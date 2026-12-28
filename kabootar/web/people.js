"use strict";
/* The people: who to write to next and why, who posted an opening, and good jobs where nobody is known yet. The list is made by
   the server when the page opens (it takes a second), and kept; it is made again when what was decided or found changed. */
const Net = { data: null, at: "", failed: "", asking: null };
const P = {
  tab: "write", // on a narrow screen one list at a time
  later: load("later", {}), // contact -> when the person said "Not now"
  drawn: 20,
};
const LATER_DAYS = 30;
const netStamp = () => `${KB.stamp}/${KB.jobsAt}`;
function network(again) {
  if (Net.data && !again && Net.at === netStamp()) return Promise.resolve(Net.data);
  Net.asking ??= api("network", {})
    .then(
      (data) => Object.assign(Net, { data, at: netStamp(), failed: "" }),
      (error) => (Net.failed = error.message),
    )
    .finally(() => (Net.asking = null));
  return Net.asking;
}
const putOff = (contact) => P.later[contact] > Date.now() - LATER_DAYS * 864e5;
/* a request to this person that was started here and not decided, or sent */
const askedOf = (contact) =>
  everyItem().find(
    (x) => (x.contact === contact || x.target === `contact:${contact}`) && ["proposed", "approved", "done"].includes(x.state) && !old(x),
  );
const toWrite = () => (Net.data?.write_to || []).filter((w) => !putOff(w.contact));
/* the newest first, but those with a writer to answer and a job that fits come before the rest */
const theirPosts = () =>
  (Net.data?.posts || []).filter((post) => !jobById(post.job)?.no && !post.no).sort((a, b) => !!b.by - !!a.by || (b.fit >= 55) - (a.fit >= 55));

const theirFace = (name) => `<span class="face ${colour(name || "?")}" aria-hidden="true">${esc(initials(name || "?"))}</span>`;
const profileLink = (url) => (url ? `<a class="btn bare" href="${webLink(url)}" target="_blank" rel="noreferrer">Profile</a>` : "");
const jobAt = (x) => (x.job ? `<a href="#/jobs/${x.job}">${esc(x.job_title || x.title)}</a>` : "");
/* one sentence: why this person, now */
function whyThem(w) {
  const at = w.job_company || w.company || "their company",
    first = esc(firstOf(w.name));
  if (w.kind === "referral_ask")
    return `${first} works at ${esc(at)}, where ${jobAt(w)} is open. ${w.checked ? "A referral gets read before a cold application." : "I'm still checking that one, so ask what the team is like first."}`;
  if (/post/.test(w.do)) return `${first} posted about ${jobAt(w)}${w.company ? ` at ${esc(w.company)}` : ""}.`;
  return `${first} is ${esc(w.title || "somebody useful")}${w.company ? ` at ${esc(w.company)}` : ""}, and you two have gone quiet.`;
}
function personCard(w, i) {
  const asked = askedOf(w.contact),
    tags = [
      w.connected === "yes" ? "You're connected" : w.connected === "pending" ? "Request sent" : "Not connected",
      w.last_contact ? `Last wrote ${day(w.last_contact)} ${new Date(w.last_contact).getFullYear()}` : "",
      w.others_there ? `${plural(w.others_there, "other")} you know there` : "",
    ].filter(Boolean);
  return `<li class="human" data-contact="${w.contact}">${theirFace(w.name)}<div><b>${personLink(w.contact, w.name)}</b><span class="soft small">${esc([w.title, w.company].filter(Boolean).join(", "))}</span>
      <p>${whyThem(w)}</p><p class="small soft tags">${tags.map((t) => `<span>${t}</span>`).join("")}</p>
      <div class="row">${noteButton(asked, `data-do="write" data-n="${i}"`, w.connected === "yes" ? "Write the note" : "Connect", true)}${asked ? "" : `<button class="btn bare" data-do="notnow" data-contact="${w.contact}">Not now</button>`}${profileLink(w.profile)}</div></div>
      ${w.fit ? `<span class="f" aria-label="The job fits ${w.fit} out of 100">${w.fit}</span>` : ""}</li>`;
}
/* the button that drafts the note, or the way to the note that is there */
const noteButton = (asked, attributes, label, main) =>
  asked
    ? `<a class="btn" href="#/approve/${asked.id}">${asked.state === "proposed" ? (textOf(asked).trim() ? "Read the note" : "Finish the note") : stateOf(asked)}</a>`
    : `<button class="btn ${main ? "go" : ""}" ${attributes}>${label}</button>`;
function postCard(post, i) {
  const job = jobById(post.job),
    asked = post.contact && askedOf(post.contact),
    name = post.by || "Someone on LinkedIn",
    words = post.text.trim();
  const write = post.never
    ? `<span class="small soft">Never contact</span>`
    : !post.contact
      ? `<button class="btn go" data-do="findposter" data-n="${i}">Find them for me</button>`
      : post.connected === "pending"
        ? `<span class="small soft">Request sent</span>`
        : noteButton(asked, `data-do="answerpost" data-n="${i}"`, post.connected === "yes" ? "Write to them" : "Connect, naming the post", true);
  const app = job && waitingFor(job);
  const prepare = app
    ? `<a class="btn" href="#/approve/${app.id}">Read the application</a>`
    : job && underWay(job)
      ? `<span class="small good">${applied(job) ? "Applied" : "Preparing it"}</span>`
      : `<button class="btn" data-do="prepare" data-id="${post.job}">Prepare application</button>`;
  return `<li class="said" data-job="${post.job}"><header>${theirFace(name)}<div><b>${post.contact ? personLink(post.contact, name) : esc(name)}</b><span class="soft small">${esc(post.about || "")}</span></div><span class="small soft when">${since(Date.parse(post.at))}</span></header>
    <a class="opening" href="#/jobs/${post.job}"><span><b>${esc(post.title)}</b><span class="small soft">${esc([post.company, post.where].filter(Boolean).join(", ") || "Company not named")}</span></span><span class="f" aria-label="Fit ${post.fit}">${post.fit ?? ""}</span></a>
    <div class="theirwords ${words.length > 330 ? "long" : ""}">${esc(words)}</div>${words.length > 330 ? `<button class="link small" data-do="allwords">Read all of it</button>` : ""}
    <div class="row">${write}${prepare}<a class="btn bare" href="${webLink(post.url)}" target="_blank" rel="noreferrer">Open the post</a><button class="btn bare" data-do="nopost" data-job="${post.job}">Not for me</button></div></li>`;
}
const strangerCard = (job) =>
  `<li class="human"><div><a href="#/jobs/${job.job}"><b>${esc(job.job_title)}</b></a><span class="soft small">${esc(job.job_company || "")}</span>
    <div class="row"><button class="btn" data-do="findref" data-id="${job.job}">Find someone</button></div></div><span class="f" aria-label="Fit ${job.fit}">${job.fit}</span></li>`;

/* ---------- the page ---------- */
function people() {
  if ($(".folk")) return paintPeople();
  $("#main").innerHTML = `<div class="wrap folk" data-tab="${P.tab}"><section class="card numbers" aria-label="In short"></section>
    <section class="card human-list" id="p-write" data-keep="p-write"></section><section class="card human-list" id="p-posts" data-keep="p-posts"></section><section class="card human-list" id="p-nobody" data-keep="p-nobody"></section></div>`;
  paintPeople();
  network().then(paintPeople);
}
const waitingFace = (text) => `<div class="patience">${pg("look")}<p class="soft">${text}</p></div>`;
function paintPeople() {
  if (!$(".folk")) return;
  const data = Net.data;
  if (!data) {
    $(".numbers").innerHTML =
      `<h1>People</h1>${waitingFace(Net.failed ? esc(Net.failed) : "Going through everyone you know")}${Net.failed ? `<button class="btn" data-do="netagain">Try again</button>` : ""}`;
    $$(".human-list").forEach((el) => (el.innerHTML = ""));
    return;
  }
  const t = data.totals || {},
    write = toWrite(),
    posts = theirPosts(),
    nobody = data.nobody_known || [],
    tab = (k, n, words) =>
      `<button role="tab" data-ptab="${k}" aria-selected="${P.tab === k}"><b>${n.toLocaleString("en-IN")}</b><span>${words}</span></button>`;
  fillIn(
    $(".numbers"),
    `<h1>People</h1><div class="sums" role="tablist" aria-label="Which people">
      ${tab("write", t.connections_at_hiring_companies ?? write.length, "hiring for you, and you know someone there")}
      ${tab("posts", posts.length, "posted an opening in the last ten days")}
      ${tab("nobody", t.companies_with_nobody ?? nobody.length, "hiring for you, nobody known yet")}</div>`,
  );
  fillIn(
    $("#p-write"),
    `<h2>Write to next</h2>${data.waiting_for_a_yes ? `<p class="note"><a href="#/approve">${plural(data.waiting_for_a_yes, "note")} already written</a>, waiting for your yes.</p>` : ""}<ul>${
      write
        .slice(0, P.drawn)
        .map((w) => personCard(w, data.write_to.indexOf(w)))
        .join("") || `<li class="empty">Nobody to write to right now. When a company you know someone at opens a job for you, they show up here.</li>`
    }</ul>${laterRow()}`,
  );
  fillIn(
    $("#p-posts"),
    `<h2>They posted</h2><ul>${
      posts
        .slice(0, P.drawn)
        .map((post) => postCard(post, data.posts.indexOf(post)))
        .join("") || `<li class="empty">No hiring posts that fit you in the last ten days.</li>`
    }</ul>${posts.length > P.drawn ? `<button class="link more-people" data-do="morepeople">Show more of ${posts.length}</button>` : ""}`,
  );
  $(".folk").classList.toggle("all-known", !nobody.length);
  fillIn(
    $("#p-nobody"),
    `<h2>Nobody known there</h2><p class="small soft">Good jobs where a name would help. I can look for one.</p><ul>${nobody.map(strangerCard).join("") || `<li class="empty">You know someone at every company with a good job.</li>`}</ul>`,
  );
}
/* drawn again only when it changed, and never moved */
function fillIn(el, html) {
  if (el._html === html) return;
  const y = el.scrollTop;
  el.innerHTML = el._html = html;
  el.scrollTop = y;
}
function laterRow() {
  const n = (Net.data.write_to || []).filter((w) => putOff(w.contact)).length;
  return n
    ? `<p class="small soft">${plural(n, "person").replace("persons", "people")} put off for a month. <button class="link" data-do="nolater">Bring them back</button></p>`
    : "";
}
/* where the three lists stand side by side, a number points at its list */
function showPile(tab) {
  $(`#p-${tab}`).scrollTop = 0;
  if (innerWidth >= 1180 && !CALM.matches)
    $(`#p-${tab}`).animate([{ outline: "5px solid var(--need-line)" }, { outline: "5px solid transparent" }], 900);
}
function peopleAgain() {
  network(true).then(paintPeople);
}

/* ---------- what a tap does ---------- */
/* a note to somebody, started by the person: it is drafted at once and waits in Approve like any other */
function startNote({ kind, contact, name, title, company, profile, role, connected: tie_, asOf, job, about, reason, post }) {
  const id = `ask-${job?.id || 0}-${contact}`;
  if (!S.asks.some((x) => x.id === id)) {
    S.asks.unshift({
      id,
      state: "proposed",
      kind: kind === "connect" ? "connection" : "message",
      what: kind,
      contact,
      who: name,
      text: "",
      subject: "",
      to: "",
      attached: [],
      link: profile,
      at: Date.now(),
      asked: Date.now(),
      hold: 0,
      about,
      reason,
      post,
      from: location.hash, // where to go back to once it is decided
      person: { title, company, role },
      known: tie_ === "yes" ? asOf || "" : null,
      job,
    });
    save("asks", S.asks);
  }
  S.draftNow = id;
  go(`#/approve/${id}`);
}
const jobOfNote = (x) =>
  x.job && { id: x.job, title: x.job_title || x.title, company: x.job_company || x.company || "", url: jobById(x.job)?.url || x.url, fit: x.fit };
function writeTo(w) {
  const job = jobOfNote(w),
    at = job?.company || w.company,
    post = Net.data.posts.find((other) => other.contact === w.contact && other.job === w.job);
  const about =
    w.kind === "referral_ask"
      ? w.checked
        ? `Ask ${w.name} for a referral for ${job.title} at ${at}`
        : `Ask ${w.name} what the team behind ${job.title} at ${at} is like, and whether they could refer me if it is still open`
      : post
        ? `${w.connected === "yes" ? "Write to" : "Connect with"} ${w.name} about their post: ${job.title}${at ? ` at ${at}` : ""}`
        : `Say hello to ${w.name}, with one real reason: ${D.settings.want || "I'm looking for my next job"}`;
  startNote({ ...w, job, about, reason: bareWords(whyThem(w)), post: post?.text });
}
function answerPost(post) {
  const job = { id: post.job, title: post.title, company: post.company || "", url: post.url, fit: post.fit },
    known = post.connected === "yes";
  startNote({
    kind: known ? "first_message_known" : "connect",
    contact: post.contact,
    name: post.by,
    title: post.company ? post.about.replace(` at ${post.company}`, "") : post.about,
    company: post.company,
    profile: post.profile,
    connected: post.connected,
    job,
    post: post.text,
    about: `${known ? "Write to" : "Connect with"} ${post.by}, who posted an opening I want: ${post.title}${post.company ? ` at ${post.company}` : ""}`,
    reason: `${post.by} posted this opening ${since(Date.parse(post.at))}. A note that names the post gets read.`,
  });
}
const bareWords = (html) => {
  const box = document.createElement("i");
  box.innerHTML = html;
  return box.textContent;
};
