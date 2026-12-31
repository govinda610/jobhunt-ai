"use strict";
/* What can be used where it stands in the conversation: a message to somebody, with its words to change; an application, with the
   answers it still lacks; the jobs the bot names. Everything else it names is a card that opens the page (placeOf in talk.js). */
const faceOf = (name) => `<span class="face ${colour(name)}" aria-hidden="true">${esc(initials(name))}</span>`;
function jobsCard(jobs) {
  const row = (job) => {
    const facts = [job.company, job.where, job.pay].filter((fact) => fact && typeof fact === "string").join(", ");
    return `<li><a class="jobin" href="#/jobs/${job.id}">${jobBox(job)}<span><b>${esc(job.title)}</b><span class="small soft">${esc(facts)}${job.known?.length ? `. You know ${esc(job.known[0])}` : ""}</span></span><span class="f" aria-label="Fit ${job.fit}">${job.fit}</span></a></li>`;
  };
  return `<ul class="incard jobsin">${jobs.map(row).join("")}</ul>`;
}

/* a request, where it was asked: read it, change it and answer it without leaving the conversation */
function askCard(x) {
  if (x.state !== "proposed" || old(x)) return closedCard(x);
  return `<div class="incard asked" data-ask-id="${x.id}">${isApp(x) ? appCard(x) : WORDED.includes(x.kind) ? letterCard(x) : taskCard(x)}</div>`;
}
const cardHead = (x, line) =>
  `<header>${isApp(x) && x.job ? jobBox(x.job) : faceOf(nameOf(x))}<span><b>${esc(isApp(x) ? titleOf(x) : nameOf(x))}</b><span class="small soft">${esc(line)}</span></span></header>`;
function closedCard(x) {
  const [title, line] = {
      approved: [`Off to ${nameOf(x)}`, x.stuck ? `Not sent: ${x.stuck}` : `${stateOf(x)}. You'll see here when it has arrived.`],
      done: [`Sent to ${nameOf(x)}`, x.seen || `${ago(x.at)}.`],
      rejected: [`${nameOf(x)}: skipped`, "Nothing was sent."],
      proposed: [`${nameOf(x)}: ran out of time`, "Nothing was sent."],
    }[x.state] || [nameOf(x), stateOf(x)],
    back = canCallBack(x) ? "Call it back" : x.state === "rejected" || (x.byHand && x.state === "done") ? "Undo" : "";
  return `<div class="incard asked over" data-ask-id="${x.id}"><header>${icon(x.state === "done" ? "tick" : x.state === "approved" ? "applied" : "x")}<span><b>${esc(title)}</b><span class="small soft">${kindName(x)}. ${esc(line)}</span></span></header><div class="row">${back ? `<button class="btn" data-do="backhere" data-id="${x.id}">${back}</button>` : ""}<a class="btn bare" href="#/approve/${x.id}">See it</a></div></div>`;
}
/* one of several: its head, and the rest with a tap */
const foldedCard = (x) =>
  x.state !== "proposed" || old(x)
    ? closedCard(x)
    : `<details class="ask-${x.id} folded"><summary>${cardHead(x, [kindName(x), isApp(x) && gaps(x).length ? `needs ${plural(gaps(x).length, "answer")}` : textOf(x) && !isApp(x) ? cut(bare(textOf(x)), 70) : ""].filter(Boolean).join(". "))}${icon("chev")}</summary>${askCard(x)}</details>`;
const taskCard = (x) =>
  `${cardHead(x, kindName(x))}<p>${esc(x.about)}</p>${x.text ? `<blockquote>${esc(x.text)}</blockquote>` : ""}<div class="row"><button class="btn go" data-do="yeshere" data-id="${x.id}">${verb(x)}</button><button class="btn" data-do="nohere" data-id="${x.id}">Skip</button></div>`;
const HOW_IT_GOES = { message: "On LinkedIn, you're connected", connection: "On LinkedIn, you aren't connected yet", email: "By email" };
function letterCard(x) {
  const text = textOf(x),
    was = S.was[x.id]?.length || 0,
    who = [x.person?.title, orgOf(x)].filter(Boolean).join(", "),
    bare_ = noNote(x),
    fix = (how, name) => `<button class="link" data-do="fixhere" data-id="${x.id}" data-how="${how}">${name}</button>`;
  return `${cardHead(x, [who, HOW_IT_GOES[x.kind]].filter(Boolean).join(". "))}
    ${x.kind === "email" ? `<input type="text" data-card-subject="${x.id}" value="${esc(subjectOf(x))}" aria-label="Subject" placeholder="Subject">` : ""}
    ${bare_ ? `<p class="small">This month's LinkedIn notes are used, so this goes without words. ${PREMIUM}</p>` : `<textarea class="ltext" data-card-text="${x.id}" aria-label="The message to ${esc(nameOf(x))}" placeholder="No words yet. Write them here, or let me.">${esc(text)}</textarea>`}
    <div class="fixes">${bare_ ? "" : text ? `${fix("Make it shorter. Keep the reason and the question.", "Shorter")}${fix("Make it warmer, like a person who means it. No flattery, nothing new claimed.", "Warmer")}${fix("", "Change it...")}` : fix("write", "Write it for me")}${was ? `<button class="link" data-do="wasback" data-id="${x.id}">Earlier wording</button>` : ""}<span class="small soft vers">${lettersIn(x)}</span></div>
    ${signLine(x)}<div class="row"><button class="btn go" data-do="${bare_ ? "plainhere" : "yeshere"}" data-id="${x.id}" ${!bare_ && blocker(x) ? "disabled" : ""}>${x.kind === "connection" ? "Connect" : "Send"}</button><button class="btn" data-do="nohere" data-id="${x.id}">Skip</button><a class="btn bare" href="#/approve/${x.id}">Why this one?</a></div>`;
}
const lettersIn = (x) => {
  const n = textOf(x).length;
  return x.kind === "connection" ? `${n} of ${noteLimit()} letters` : n ? "" : "";
};
/* an application: what is ready, and what only they know. The yes itself is on its page, beside the resume that goes with it. */
function appCard(x) {
  const lacks = gaps(x),
    check = toCheck(x),
    known = x.form.length - lacks.length;
  if (!x.form.length)
    return `${cardHead(x, "I suggested it, but haven't prepared it")}<div class="row">${x.job ? `<button class="btn go" data-do="prepare" data-id="${x.job.id}">Prepare it</button>` : ""}<button class="btn" data-do="nohere" data-id="${x.id}">Skip</button></div>`;
  const box = (field) => {
    const value = String(answer(x, field)),
      more = `data-card-answer="${field.id}" data-id="${x.id}"`;
    return `<label><span>${esc(field.q)}</span>${
      field.options?.length
        ? `<select ${more}><option value=""></option>${field.options.map((option) => `<option ${option === value ? "selected" : ""}>${esc(option)}</option>`).join("")}</select>`
        : `<input type="text" ${more} value="${esc(value)}">`
    }</label>`;
  };
  return `${cardHead(x, lacks.length + check.length ? `${known} of ${x.form.length} answers are ready. ${lacks.length ? `${lacks.length === 1 ? "One" : lacks.length} only you know` : "One to confirm"}` : `${plural(x.form.length, "answer")}, a resume of its own${x.letter ? " and a letter" : ""}`)}
    ${lacks.length + check.length ? `<div class="gapsin">${[...lacks.slice(0, 6).map(box), ...check.map((field) => `<div class="stillso"><span><b>${esc(field.q)}</b><br>${esc(answer(x, field))}</span><button class="btn" data-do="sure" data-id="${x.id}" data-field="${field.id}">Still right</button></div>`)].join("")}${lacks.length > 6 ? `<p class="small soft">And ${lacks.length - 6} more, on its page.</p>` : ""}</div>` : ""}
    <div class="row"><a class="btn go" href="#/approve/${x.id}">Read it</a><button class="btn" data-do="nohere" data-id="${x.id}">Skip</button></div>`;
}
/* what is typed into a card is kept as everywhere else; the card itself isn't drawn again under the cursor (patchLines) */
document.addEventListener("input", (e) => {
  const { cardText, cardSubject, cardAnswer, id } = e.target.dataset || {};
  if (cardAnswer !== undefined) typed(itemById(id), itemById(id).form[+cardAnswer], e.target.value);
  const x = (cardText || cardSubject) && itemById(cardText || cardSubject);
  if (!x) return;
  const kept = cardText ? "text" : "subject";
  S[kept][x.id] = e.target.value;
  save(kept, S[kept]);
  const card = e.target.closest(".asked");
  $(".vers", card).textContent = blocker(x) || lettersIn(x);
  $("[data-do=yeshere]", card).disabled = !!blocker(x);
});
document.addEventListener("change", (e) => e.target.dataset?.cardAnswer !== undefined && setTimeout(painted));
const CARDS_DO = {
  backhere: (d) => undecide(d.id, true),
  plainhere: (d) => decide(d.id, true, "chat", true),
  async fixhere(d) {
    const x = itemById(d.id);
    if (!d.how) return askSheet("Change this message", "", (how) => CARDS_DO.fixhere({ ...d, how }));
    const box = $(`[data-card-text="${d.id}"]`);
    if (box) box.disabled = true;
    mateDoes("pencil");
    try {
      const was = textOf(x),
        text = await reworded(x, d.how === "write" ? "" : d.how, was);
      keepText(x.id, was);
      S.text[x.id] = text;
      save("text", S.text);
    } catch (error) {
      toast(error.message);
    }
    if (box) box.disabled = false;
    mateDoes("chai");
    painted();
  },
};
