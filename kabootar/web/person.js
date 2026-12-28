"use strict";
/* One person: who they are, everything that passed between you, where they could help, and what to do next. What I know is filled
   in; the person corrects it. */
const PERSON = new Map(); // id -> what the server said, shown at once when the page is opened again
const KNOW = {
  "ex-colleague": "You worked together",
  alumni: "From your college",
  "first-degree": "Your connection",
  "second-degree": "A connection of a connection",
  "recruiter-inhouse": "Recruiter at the company",
  "recruiter-agency": "Outside recruiter",
  "hiring-manager": "Hires for this team",
  leader: "Leads there",
  stranger: "You don't know them yet",
};
const personLink = (id, name) => `<a class="who-link" href="#/people/${id}">${esc(name)}</a>`;
const tieWords = (p) =>
  p.connected === "yes"
    ? `Connected${p.asOf ? `, as of ${longAgo(p.asOf)}` : ""}`
    : p.connected === "pending"
      ? `Request sent${p.asOf ? `, ${longAgo(p.asOf)}` : ""}. They haven't answered`
      : p.connected === "no"
        ? `Not connected${p.asOf ? ` when I looked on ${longAgo(p.asOf)}` : ""}`
        : "I haven't checked if you're connected";

async function personPage(id) {
  const known = PERSON.get(id);
  if (known) paintPerson(known);
  else $("#main").innerHTML = `<div class="wrap track one"><section class="card"><p class="fetching soft">Fetching what I know</p></section></div>`;
  try {
    const p = await api("person", { id: +id });
    PERSON.set(id, p);
    if (location.hash !== `#/people/${id}` || document.activeElement?.id === "pnotes") return; // never under their hands
    paintPerson(p);
    askFollows();
  } catch (error) {
    if (location.hash === `#/people/${id}` && !known)
      $("#main").innerHTML =
        `<div class="wrap all"><section class="card"><h1>${error.status === 404 ? "I don't know that person" : "I can't fetch that right now"}</h1><p>${error.status === 404 ? "" : esc(error.message)}</p><div class="row after"><a class="btn go" href="#/people">People</a></div></section></div>`;
  }
}
function paintPerson(p) {
  const at = [esc(p.title), p.company && companyLink(p)].filter(Boolean).join(", "),
    items = p.requests.map(itemOf);
  $("#main").innerHTML =
    `<div class="wrap track one person"><section class="card"><a class="btn bare tojobs" href="#/people">${icon("back")}People</a>
    <header>${theirFace(p.name)}<div><h1>${esc(p.name)}</h1><p>${at || "I don't know where they work"}</p></div></header>
    ${p.never ? `<p class="note bad"><b>Never contact.</b> I don't write to ${esc(firstOf(p.name))}, whatever comes up. <button class="link" data-do="allowperson" data-id="${p.id}">Allow it again</button></p>` : ""}
    <div class="row">${writeButton(p)}${p.url ? `<a class="btn" href="${webLink(p.url)}" target="_blank" rel="noreferrer">Open their profile</a>` : ""}${p.never ? "" : `<button class="btn bare" data-do="neverperson" data-id="${p.id}">Never contact them</button>`}</div>
    <dl class="facts"><div><dt>On LinkedIn</dt><dd>${tieWords(p)}</dd></div>
      <div><dt><label for="pkind">How you know them</label></dt><dd><select id="pkind" data-person="${p.id}">${KNOW[p.kind] ? "" : `<option value="">I don't know</option>`}${Object.entries(
        KNOW,
      )
        .map(([k, words]) => `<option value="${k}" ${p.kind === k ? "selected" : ""}>${words}</option>`)
        .join("")}</select></dd></div>
      <div><dt>Last in touch</dt><dd>${lastTouch(p, items)}</dd></div></dl>
    ${nextStepOf(p)}
    <section><h2>Between you</h2>${between(p, items)}</section>
    <section><h2>Where they could help</h2>${
      p.jobs.length
        ? `<ul class="rows">${p.jobs.map(helpRow).join("")}</ul>`
        : `<p class="soft">${p.company ? `No open job for you at ${esc(p.company)} right now.` : "I don't know their company, so I can't tell."}</p>`
    }</section>
    <section><h2><label for="pnotes">Notes</label></h2><textarea id="pnotes" data-person="${p.id}" rows="4" maxlength="20000" placeholder="How you met, what they said, what to bring up">${esc(p.notes)}</textarea><p class="small soft" id="pnotesay" role="status">I read these before I write to ${esc(firstOf(p.name))}.</p></section></section></div>`;
  fitNotes();
}
const fitNotes = () => {
  const box = $("#pnotes");
  box.style.height = "auto";
  box.style.height = `${Math.min(box.scrollHeight + 6, innerHeight * 0.6)}px`;
};
function lastTouch(p, items) {
  const sent = items.filter((x) => x.state === "done").map((x) => x.at),
    seen = p.history.filter((item) => item.kind !== "app_note").map((item) => Date.parse(item.at)),
    last = Math.max(0, ...sent, ...seen, p.lastContact ? Date.parse(p.lastContact) : 0);
  return last ? longAgo(last) : "Never, as far as I know";
}
/* what helps to write to them now: a job they could help with, else a hello */
function writeButton(p) {
  if (p.never) return "";
  const asked = everyItem().find((x) => x.state === "proposed" && !old(x) && (x.contact === p.id || x.target === `contact:${p.id}`));
  if (asked) return `<a class="btn go" href="#/approve/${asked.id}">${textOf(asked).trim() ? "Read the note I wrote" : "Finish the note"}</a>`;
  if (p.connected === "pending") return "";
  return `<button class="btn go" data-do="writeperson" data-id="${p.id}">${connected(p) ? "Write to them" : "Ask to connect"}</button>`;
}
function writePerson(p) {
  const planned = Net.data?.write_to.find((w) => w.contact === p.id);
  if (planned) return writeTo(planned);
  const job = p.jobs[0] && {
      id: p.jobs[0].id,
      title: p.jobs[0].title,
      company: p.company || "",
      url: jobById(p.jobs[0].id)?.url,
      fit: p.jobs[0].fit,
    },
    known = connected(p);
  startNote({
    kind: known ? (job ? "referral_ask" : "first_message_known") : "connect",
    contact: p.id,
    name: p.name,
    title: p.title,
    company: p.company,
    role: p.kind,
    profile: p.url,
    connected: p.connected,
    asOf: p.asOf,
    job,
    about: `${known ? "Write to" : "Connect with"} ${p.name}${job ? ` about ${job.title} at ${job.company}` : `, with one real reason: ${D.settings.want || "I'm looking for my next job"}`}${p.notes ? `. My notes about them: ${p.notes.slice(0, 600)}` : ""}`,
    reason: job ? `${firstOf(p.name)} is at ${job.company}, where ${job.title} is open.` : `You wanted to write to ${firstOf(p.name)}.`,
  });
}
/* the next step: what waits for the person, else the one that was set */
function nextStepOf(p) {
  if (p.never) return "";
  const late = p.nextAt && daysTo(p.nextAt) < 0;
  return `<section><h2>Next</h2>${
    p.nextStep || p.nextAt
      ? `<p class="now"><b class="due">${p.nextAt ? `${late ? "Since " : ""}${cap(dayName(p.nextAt))}` : "No date"}</b><span>${esc(p.nextStep || "Get back to them")}</span></p><div class="row"><button class="btn" data-do="nextperson" data-id="${p.id}">Change it</button><button class="btn bare" data-do="nextdone" data-id="${p.id}">Done</button></div>`
      : `<p class="soft">Nothing planned. <button class="link" data-do="nextperson" data-id="${p.id}">Remind me of something</button></p>`
  }</section>`;
}
const helpRow = (job) =>
  `<li class="it"><div><b><a href="#/jobs/${job.id}">${esc(job.title)}</a></b><p class="small soft">${esc(job.where || "Place not stated")}${job.stage && job.stage !== "preparing" ? `. You applied: ${STAGE[job.stage].toLowerCase()}` : ""}</p></div><span class="f" aria-label="Fit ${job.fit}">${job.fit ?? ""}</span></li>`;
/* every message and request, and what came back, newest first */
function between(p, items) {
  const sent = items.map((x) => [x.at, sentRow(x)]),
    came = p.history
      .filter((item) => item.kind !== "contact_touch" || !items.some((x) => x.state === "done" && Math.abs(x.at - Date.parse(item.at)) < 2 * 864e5))
      .map((item) => [Date.parse(item.at), cameRow(p, item)]),
    rows = [...sent, ...came].sort((a, b) => b[0] - a[0]).map(([, row]) => row);
  return rows.length
    ? `<ul class="rows talked">${rows.join("")}</ul>`
    : `<p class="soft">Nothing yet. What I send ${esc(firstOf(p.name))} and what they answer is kept here.</p>`;
}
const standsAt = (x) =>
  x.state === "proposed" ? (old(x) ? "fell asleep waiting for you" : "waiting for your yes") : `${stateOf(x).toLowerCase()} ${agoIn(x.at)}`;
function sentRow(x) {
  return `<li class="went"><p class="small soft"><b>${kindName(x)}</b>, ${standsAt(x)}${x.job ? `, about <a href="#/jobs/${x.job.id}">${esc(x.job.title)}</a>` : ""}</p>${x.text ? `<div class="words">${esc(x.text)}</div>` : ""}${x.state === "proposed" ? `<a class="btn" href="#/approve/${x.id}">${x.text ? "Read it" : "Write it"}</a>` : ""}</li>`;
}
const CAME = { reply: "They answered", recruiter_reachout: "They wrote to you", contact_touch: "You were in touch" };
const cameRow = (p, item) =>
  `<li class="came"><p class="small soft"><b>${CAME[item.kind] || esc(cap(item.kind.replace(/_/g, " ")))}</b>, ${longAgo(item.at)}${item.mail ? `. <a href="${esc(mailLink(item.mail))}" target="_blank" rel="noreferrer">Read the email</a>` : ""}</p>${item.note && item.kind !== "contact_touch" ? `<div class="words">${esc(item.note)}</div>` : ""}</li>`;

/* ---------- what the person changes ---------- */
async function changePerson(id, change) {
  const answer = await api("contact", { id: +id, ...change });
  if (answer.rev) Object.assign(PERSON.get(String(id)), { rev: answer.rev, notes: change.notes });
  return answer;
}
let notesLater;
async function saveNotes(box) {
  clearTimeout(notesLater);
  const id = box.dataset.person,
    p = PERSON.get(id);
  if (box.value === p.notes) return;
  try {
    await changePerson(id, { notes: box.value, rev: p.rev });
    if ($("#pnotesay")) $("#pnotesay").textContent = "Saved.";
  } catch (error) {
    if ($("#pnotesay"))
      $("#pnotesay").textContent =
        error.status === 409 ? "I wrote here a moment ago too. Copy your words, open the page again and add them." : error.message;
  }
}
document.addEventListener("input", (e) => {
  if (e.target.id !== "pnotes") return;
  fitNotes();
  clearTimeout(notesLater);
  notesLater = setTimeout(() => saveNotes(e.target), 900);
});
document.addEventListener("focusout", (e) => e.target.id === "pnotes" && saveNotes(e.target));
document.addEventListener("change", (e) => {
  if (e.target.id !== "pkind") return;
  changePerson(e.target.dataset.person, { kind: e.target.value }).then(
    () => toast("Noted. I write to them with that in mind."),
    (error) => toast(error.message),
  );
});
async function neverPerson(id, on) {
  await api("never", { id: +id, on });
  Net.at = ""; // the list of who to write to is made again
  await refresh();
  nav(); // fewer may be waiting now
  await personPage(id);
}
const PERSON_DO = {
  writeperson: (d) => writePerson(PERSON.get(d.id)),
  neverperson(d) {
    const p = PERSON.get(d.id),
      waits = live().filter((x) => !isOwn(x) && (x.contact === p.id || x.target === `contact:${p.id}`)).length;
    sheet(`<div class="stack"><h2 id="sheet-title">Never contact ${esc(p.name)}?</h2><p>I won't write to them, ask to connect or suggest them again. ${waits ? `${waits === 1 ? "The note" : `The ${waits} notes`} waiting for your yes ${waits === 1 ? "is" : "are"} dropped too.` : ""}</p>
      <div class="row"><button class="btn go" data-do="neveryes" data-id="${p.id}">Never contact them</button><button class="btn" data-do="close">Cancel</button></div></div>`);
  },
  neveryes(d) {
    close();
    S.asks = S.asks.filter((x) => String(x.contact) !== d.id); // what was started here and not sent
    save("asks", S.asks);
    neverPerson(d.id, true).then(
      () => toast(`I leave ${PERSON.get(d.id).name} alone from now on.`),
      (error) => toast(error.message),
    );
  },
  allowperson: (d) =>
    neverPerson(d.id, false).then(
      () => toast(`I may write to ${PERSON.get(d.id).name} again, with your yes.`),
      (error) => toast(error.message),
    ),
  nextperson(d) {
    const p = PERSON.get(d.id);
    sheetForm(
      `What's next with ${esc(firstOf(p.name))}?`,
      `<div><label for="pnext"><b>What</b></label><input type="text" id="pnext" name="step" maxlength="300" placeholder="Ask how the first round went" value="${esc(p.nextStep || "")}"></div><div><label for="pnextday"><b>When</b></label><input type="date" id="pnextday" name="date" value="${(p.nextAt || "").slice(0, 10) || localDay(new Date(Date.now() + 7 * 864e5))}"></div>`,
      "Save",
      async ({ step, date }) => {
        if (!step.trim()) throw new Error("Say what to do.");
        await changePerson(d.id, { next_step: step, next_at: date });
        close();
        toast(date ? "I'll bring it up that day." : "Noted.");
        personPage(d.id);
      },
    );
    $("#pnext").focus();
  },
  nextdone: (d) =>
    changePerson(d.id, { next_step: "", next_at: "" }).then(
      () => personPage(d.id),
      (error) => toast(error.message),
    ),
};
