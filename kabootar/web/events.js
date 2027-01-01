"use strict";
/* Everything a click, a key or a typed letter does, and moving between pages. */

/* ---------- small windows ---------- */
let undoTimer,
  toastStays = false; // a toast belongs to the page it appeared on, unless the page itself was changed by the same act
function toast(text, undo, label = "Undo", stay = false, ms = undo ? 15000 : 7000, more = []) {
  toastStays = stay;
  $("#toast").innerHTML =
    `<div class="${more.length ? "many" : ""}"><span>${esc(text)}</span>${more.map(([name]) => `<button class="btn">${name}</button>`).join("")}${undo ? `<button class="btn">${label}</button>` : ""}</div>`;
  clearTimeout(undoTimer);
  const clear = () => ($("#toast").innerHTML = "");
  [...more.map(([, act]) => act), undo].filter(Boolean).forEach((act, i) => {
    $$("#toast button")[i].onclick = () => {
      clear();
      act();
    };
  });
  undoTimer = setTimeout(clear, ms);
}
function sheet(html) {
  const dialog = $("#sheet");
  dialog.innerHTML = html;
  if (dialog.open) return;
  dialog.showModal();
  layer("sheet");
}
/* On a phone Back closes what lies over the page, and leaves the page alone: each such layer is a step of its own in the history. */
function layer(name) {
  if (matchMedia("(pointer: coarse)").matches && history.state?.layer !== name) history.pushState({ layer: name, at: location.hash }, "");
}
addEventListener("popstate", () => {
  const now = history.state?.layer;
  if ($("#sheet").open && now !== "sheet") $("#sheet").close();
  if ($("#chats") && now !== "chats") chats(false);
  if (Ask.open && !Ask.min && SMALL() && !now && Ask.hash === location.hash && !onChatPage()) closeAsk();
  Ask.hash = location.hash;
});
$("#sheet").addEventListener("close", () => history.state?.layer === "sheet" && history.back());
const close = () => $("#sheet").close();
const setPremium = (premium) =>
  api("policy", { premium }).then(
    ({ policy, notes }) => Object.assign(KB.me, { policy, notes }),
    (error) => toast(error.message),
  );
function places() {
  const chip = (k, t) => `<button class="chip" data-sky="${k}" aria-pressed="${City.mode === k}">${t}</button>`;
  sheet(`<div class="stack"><h2 id="sheet-title">Where should I live?</h2>${cityButtons()}
    <form id="town"><label for="from"><b>Where are you from?</b></label><div class="row tight"><input type="text" id="from" placeholder="Pune, Lucknow, Kochi" autocomplete="off"><button class="btn">Find the nearest</button></div><p class="small soft" id="near" role="status">I'll pick the painted city closest to home.</p></form>
    <div><b>Time of day</b><div class="chips">${chip("clock", "Follow the sun")}${chip("day", "Always day")}${chip("night", "Always night")}</div></div><div class="row"><button class="btn go" data-do="close">Done</button></div></div>`);
}
/* why a job is not for them: one tap, kept where the bot and its judge read it (profile/lessons.md) */
const REASONS = ["Too senior", "Too junior", "Wrong kind of work", "The company", "The pay", "The place"];
const sayWhy = (jobs, why, undo) =>
  Promise.all(jobs.map((job) => api("job", { id: job.id, act: "no", why }))).then(
    () => toast(`Noted: ${lower(why)}. I judge jobs like ${jobs.length > 1 ? "these" : "this"} with that in mind.`, undo),
    (error) => toast(error.message),
  );
/* everything by its name: at once in what the app has, then in everything ever found and everyone known */
function find() {
  sheet(
    `<div class="stack"><h2 id="sheet-title">Search</h2><input type="search" id="ff" aria-label="Search everything" placeholder="A job, company, person or document, or a job's link"><ul class="rows" id="fr"></ul></div>`,
  );
  const here = [
    ...everyItem().map((x) => [`#/approve/${x.id}`, titleOf(x), x.state === "proposed" ? KINDS[x.kind] : stateOf(x)]),
    ...Object.values(D.docs).map((doc) => [`#/docs/${doc.id}`, doc.name, "Document", JSON.stringify(doc.data)]),
    ...D.jobs.map((job) => [`#/jobs/${job.id}`, job.title, `${job.company}, ${job.where}, fit ${job.fit}`, `${job.where} ${job.known.join(" ")}`]),
    ...D.applied.map((a) => [`#/applied/${a.id}`, `${a.title}, ${a.company || ""}`, `Your application: ${STAGE[a.stage].toLowerCase()}`]),
  ];
  let more = [],
    late;
  const row = ([to, name, what]) =>
    `<li><a href="${esc(to)}" ${to.startsWith("#") ? "" : 'target="_blank" rel="noreferrer"'}><b>${esc(name)}</b><span class="small soft">${esc(what)}</span></a></li>`;
  const show = () => {
    if (isLink($("#ff").value))
      return void ($("#fr").innerHTML = row([
        addHash($("#ff").value),
        "Add this job",
        `I read it at ${hostOf(linkIn($("#ff").value))} and score it`,
      ]));
    const words = $("#ff").value.toLowerCase().split(/\s+/).filter(Boolean),
      hits = here.filter((a) => words.every((w) => `${a[1]} ${a[2]} ${a[3] || ""}`.toLowerCase().includes(w))).slice(0, 7),
      have = new Set(hits.map((a) => a[0]));
    $("#fr").innerHTML =
      [...hits, ...more.filter((a) => !have.has(a[0])).slice(0, 8)].map(row).join("") ||
      `<li class="empty">I haven't seen anything by that name.</li>`;
  };
  const everywhere = async () => {
    const words = $("#ff")?.value.trim();
    if (!words || words.length < 3 || isLink(words)) return;
    const found = await api("find", { words }).catch(() => ({ jobs: [], people: [] }));
    if ($("#ff")?.value.trim() !== words) return;
    addExtra(found.jobs);
    more = [
      ...found.people.map((p) => [
        `#/people/${p.id}`,
        p.name,
        `${[p.title, p.company].filter(Boolean).join(", ")}${p.never ? ". Never contact" : connected(p) ? ". You're connected" : ""}`,
      ]),
      ...found.jobs.map((job) => [`#/jobs/${job.id}`, job.title, `${job.company}, ${job.where}, fit ${job.fit}`]),
    ];
    show();
  };
  $("#ff").addEventListener("input", () => {
    more = [];
    show();
    clearTimeout(late);
    late = setTimeout(everywhere, 250);
  });
  $("#ff").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("#fr a")?.click();
    if (e.key === "ArrowDown") (e.preventDefault(), $("#fr a")?.focus());
  });
  $("#fr").addEventListener("keydown", (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const links = $$("#fr a");
    (links[links.indexOf(document.activeElement) + step] || $("#ff")).focus();
  });
  show();
  $("#ff").focus();
}
function askSheet(title, passage, then) {
  sheet(
    `<form class="stack"><h2 id="sheet-title">${title}</h2>${passage ? `<blockquote>${esc(passage)}</blockquote>` : ""}<div><label for="how"><b>What should change?</b></label><textarea id="how" rows="2" placeholder="For example: lead with the result"></textarea><p class="small warn" id="howsay" role="status"></p></div><div class="row"><button class="btn go">Rewrite</button><button type="button" class="btn" data-do="close">Cancel</button></div></form>`,
  );
  $("#sheet form").onsubmit = (e) => {
    e.preventDefault();
    const how = $("#how").value.trim();
    if (!how) return ($("#how").focus(), ($("#howsay").textContent = "Tell me what to change."));
    close();
    then(how);
  };
  $("#how").focus();
}

/* ---------- documents: switch, copy, look, take away ---------- */
function docsPage(id) {
  if (D.docs[id]) return mountDoc(id, $("#main"), true);
  if (id?.startsWith("made-")) return openMade(id);
  if (D.resume) return resumesPage();
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>No resume yet</h1><p>Send me any CV you have, PDF or Word. I turn it into one you can edit here.</p><input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden><div class="row after"><label class="btn go" for="file">Choose a file</label></div><p class="small" id="cvsay" role="status"></p></section></div>`;
}
/* one made for a job and not asked about, or long sent: fetched when it is opened */
async function openMade(id) {
  $("#main").innerHTML = `<p class="waking card">Getting that resume</p>`;
  try {
    D.docs[id] = { past: [], ...(await api("doc/open", { id })) };
    if (location.hash === `#/docs/${id}`) mountDoc(id, $("#main"), true);
  } catch (error) {
    $("#main").innerHTML = `<div class="card waking"><p>${esc(error.message)}</p><a class="btn" href="#/docs">All your resumes</a></div>`;
  }
}
/* every resume there is: their own, and each one written for a job, whatever became of it */
const Shelf = { got: null, q: "" };
async function resumesPage() {
  paintShelf();
  try {
    Shelf.got = await api("resumes", {});
  } catch (error) {
    if (!Shelf.got) return toast(error.message);
  }
  if (/^#\/docs\/?$/.test(location.hash)) paintShelf();
}
/* [where a tap leads, how it stands, is it waiting for them] */
function standing_(doc) {
  const asked = D.items.filter((x) => isApp(x) && x.resume === doc.path).sort((a, b) => b.asked - a.asked)[0];
  if (asked?.state === "proposed" && !old(asked)) return [`#/docs/app-${asked.id}`, "Waiting for your yes", asked];
  if (doc.applied_at) return [`#/docs/${doc.id}`, `Sent ${day(doc.applied_at)}`, null];
  return [`#/docs/${doc.id}`, "Made, not applied yet", null];
}
function paintShelf() {
  const { mine = [], made = [] } = Shelf.got || {},
    words = Shelf.q.toLowerCase().split(/\s+/).filter(Boolean),
    fits = made.filter((doc) => words.every((word) => `${doc.company} ${doc.title}`.toLowerCase().includes(word)));
  const card = (doc) => {
    const [to, how, asked] = standing_(doc);
    return `<li class="tailored"><a href="${to}">${doc.picture ? `<img src="/api/resume/${doc.id.slice(5)}" alt="" loading="lazy">` : `<span class="blank">${icon("docs")}</span>`}<b>${esc(asked?.job?.company || doc.company)}</b><span class="small">${esc(asked?.job?.title || doc.title || "")}</span></a><span class="small ${asked ? "good" : "soft"}">${how}, ${day(doc.at)}</span>
      <div class="row">${asked ? `<a class="btn" href="#/approve/${asked.id}">The application</a>` : !doc.applied_at && doc.job && jobById(doc.job) ? `<button class="btn" data-do="prepare" data-id="${doc.job}">Finish the application</button>` : ""}</div></li>`;
  };
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><div class="between"><h1>Your resumes</h1><input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden><label class="btn" for="file">Add a CV</label></div><p class="small" id="cvsay" role="status"></p>
    <h2>The ones I start from</h2><ul class="rows">${(mine.length ? mine : Object.values(D.docs).filter((doc) => doc.kind === "resume" && !doc.event)).map((doc) => `<li class="it"><a href="#/docs/${doc.id}"><b>${esc(doc.name)}</b></a>${doc.at ? `<span class="small soft">Changed ${day(doc.at)}</span>` : ""}</li>`).join("")}</ul></section>
    <section class="card"><div class="between"><h2>Written for one job${made.length ? ` (${made.length})` : ""}</h2>${made.length > 6 ? `<input type="search" id="resq" placeholder="Company or job" aria-label="Search your resumes" value="${esc(Shelf.q)}">` : ""}</div>
    ${Shelf.got ? (fits.length ? `<ul class="resumes">${fits.map(card).join("")}</ul>` : `<p class="soft">${made.length ? "None with those words." : "None yet. Every application gets one of its own, and it stays here."}</p>`) : `<p class="soft">Getting them<span class="wait"></span></p>`}</section></div>`;
}
const docMenu = () => {
  if (D.docs[DOC].event) return itsMenu(D.docs[DOC]);
  sheet(`<div class="stack"><h2 id="sheet-title">${esc(D.docs[DOC].name)}</h2><div class="row"><button class="btn" data-do="versions">History</button><button class="btn" data-do="word">Word file</button><button class="btn" data-do="looks">Design</button><button class="btn" data-do="copydoc">Make a copy</button><input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden><label class="btn" for="file">Add a CV</label></div>
    <div class="row"><button class="btn bare" data-do="close">Close</button></div><p class="small" id="cvsay" role="status"></p></div>`);
};
/* the resume of one application: every way to change it, or to send another one */
const itsMenu = (doc) =>
  sheet(`<div class="stack"><h2 id="sheet-title">${esc(doc.name)}</h2><p class="soft">Type in it, or highlight words, to change them yourself. What you see when you say yes is what gets sent.</p>
    <ul class="rows">${[
      ["askresume", "Tell me what to change", "I rewrite it, and you can undo that"],
      ["looks", "Pick another design", "Your words stay"],
      ["others", "Send another resume", "One of yours instead of this one"],
      ["word", "Get it as a Word file", ""],
    ]
      .map(
        ([act, label, note]) =>
          `<li><button class="pickline" data-do="${act}"><b>${label}</b>${note ? `<span class="small soft">${note}</span>` : ""}</button></li>`,
      )
      .join("")}</ul><div class="row"><button class="btn" data-do="close">Close</button></div></div>`);
const otherSheet = () =>
  sheet(`<div class="stack"><h2 id="sheet-title">Which one goes with it?</h2><p class="soft">Its words and its design replace what is here. You can undo it.</p>
    <ul class="rows">${Object.values(D.docs)
      .filter((doc) => doc.kind === "resume" && !doc.event)
      .map((doc) => `<li><button class="pickline" data-do="swap" data-id="${doc.id}"><b>${esc(doc.name)}</b></button></li>`)
      .join(
        "",
      )}</ul><p class="small soft">A new file goes in under <a href="#/docs">Documents</a> first.</p><div class="row"><button class="btn" data-do="close">Close</button></div></div>`);
const lookSheet = () =>
  sheet(
    `<div class="stack"><h2 id="sheet-title">Pick a design</h2><p class="soft">Only the look changes. Your words stay.</p><div class="looks">${D.looks.map((look) => `<button data-look="${look.id}" aria-pressed="${D.docs[DOC].look === look.id}">${look.picture ? `<img src="/api/look/${look.id}" alt="" loading="lazy">` : `<span class="mine">Yours</span>`}<b>${esc(look.name)}</b><span class="small soft">${esc(look.about)}</span></button>`).join("")}</div><div class="row"><button class="btn" data-do="close">Close</button></div></div>`,
  );
function history_() {
  const past = D.docs[DOC].past,
    now = docData(DOC);
  const rows = past.map(
    (v, i) =>
      `<li class="it"><div><b>${esc(cap(v.why))}</b><p class="small soft">${ago(v.at)}</p>${whatChanged(v.data, (past[i + 1] || { data: now }).data)}</div><button class="btn" data-back="${i}">Go back to before this</button></li>`,
  );
  sheet(
    `<div class="stack"><h2 id="sheet-title">History</h2>${rows.length ? `<ul class="rows">${rows.reverse().join("")}</ul>` : `<p class="soft">No changes yet. Every change will be listed here, and you can go back to any of them.</p>`}<div class="row"><button class="btn" data-do="close">Close</button></div></div>`,
  );
}
/* the passage that changed, old and new */
function whatChanged(before, after) {
  const walk = (x, y) => {
    if (typeof x === "string" || typeof y === "string" || !x || !y) return x === y ? null : [x ?? "", y ?? ""];
    if (Array.isArray(x) && Array.isArray(y) && x.length !== y.length) {
      const [longer, shorter] = x.length > y.length ? [x, y] : [y, x],
        extra = longer.find((v, i) => JSON.stringify(v) !== JSON.stringify(shorter[i])),
        words =
          typeof extra === "string"
            ? extra || "(an empty line)"
            : Object.values(extra || {})
                .filter((v) => typeof v === "string" && v)
                .join(", ") || "(an empty part)";
      return longer === x ? [words, ""] : ["", words];
    }
    if (Array.isArray(x) && x.every((v) => typeof v === "string")) return x.join() === y.join() ? null : [x.join(", "), y.join(", ")];
    for (const key of new Set([...Object.keys(x), ...Object.keys(y)])) {
      const found = walk(x[key], y[key]);
      if (found) return found;
    }
    return null;
  };
  const found = walk(before, after);
  if (!found) return "";
  const [x, y] = found.map((t) => (typeof t === "string" ? t : JSON.stringify(t)).replace(/\*\*/g, ""));
  let i = 0,
    j = 0;
  while (i < x.length && x[i] === y[i]) i++;
  while (j < Math.min(x.length, y.length) - i && x.at(-1 - j) === y.at(-1 - j)) j++;
  i = Math.max(0, x.lastIndexOf(" ", i - 1) + 1);
  const cut = (t) => {
    const s = t.slice(i, t.length - j) || "(nothing)";
    return esc(s.length > 130 ? `${s.slice(0, 130)}...` : s);
  };
  return `<p class="small"><del>${cut(x)}</del> <ins>${cut(y)}</ins></p>`;
}
async function takeWord() {
  try {
    const { file, name } = await api("doc/word", { id: DOC });
    location.href = `/api/made/${file}?name=${encodeURIComponent(name)}`;
  } catch (error) {
    toast(error.message);
  }
}
async function addCv(file) {
  if (KB.me.state === "setup") return sendCv(file.name, new Uint8Array(await file.arrayBuffer()));
  $("#cvsay").textContent = "Reading it. This takes about half a minute.";
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    const { doc } = await api("upload", { name: file.name, content: btoa(binary), first: !D.resume });
    await refresh();
    if ($("#sheet").open) close();
    go(`#/docs/${doc}`);
  } catch (error) {
    $("#cvsay").textContent = error.message;
  }
}

/* ---------- what each button does ---------- */
const jobOf = (d) => jobById(d.id);
const appOf = (d) => itemById(d.app || d.id);
const DO = {
  ...APP_DO,
  ...PERSON_DO,
  ...COMPANY_DO,
  ...INTERVIEW_DO,
  ...OFFERS_DO,
  ...WEEK_DO,
  ...CHANGES_DO,
  ...CARDS_DO,
  ...HOME_DO,
  ...AGENTS_DO,
  night: () => (City.sky(City.dark ? "day" : "night"), nav()),
  places,
  find,
  close,
  yes: (d) => decide(d.id, true),
  no: (d) => decide(d.id, false, !!d.stay),
  yeshere: (d, b) => (takeOff(b), decide(d.id, true, "chat")),
  nohere: (d) => decide(d.id, false, "chat"),
  back: (d) => undecide(d.id),
  reply: () => (WIDE() ? openAsk(HOME, true) : go("#/chat/home")),
  ringlater: () => (save("ringlater", Date.now() + 3 * 864e5), $$(".offer").forEach((box) => box.remove())),
  redraw: () => drawPage(),
  ringtest: () => api("push/test", {}).then(() => toast("On its way to this device.")),
  install: () => install?.prompt(),
  restall: () =>
    waiting()
      .filter((x) => old(x) && (S.kind === "all" || x.kind === S.kind))
      .reduce((before, x) => before.then(() => decide(x.id, false, true)), Promise.resolve()),
  async again(d) {
    const x = itemById(d.id);
    try {
      await api("again", { id: +d.id });
      toast(`I'm checking ${nameOf(x)} again. If it still makes sense, it comes back here.`);
    } catch (error) {
      toast(error.message);
    }
  },
  keep: (d) => saveJob(jobOf(d)),
  nope: (d) => turnDown([jobOf(d)]),
  unno: (d) => (takeBack(jobOf(d)), toast(`${jobOf(d).company} is back among your jobs.`), onJobs() || route()),
  pick: (d) => togglePick(+d.id),
  picknone: () => (J.picked.clear(), paintList()),
  prepareall: () => prepareJobs(pickedJobs()),
  keepall() {
    pickedJobs().forEach((job) => job.saved || saveJob(job, true));
    J.picked.clear();
    paintList();
  },
  nopeall: () => turnDown(pickedJobs()),
  showfresh: () => rearrange({ only: J.only }),
  checknow: () =>
    say("Check this job now: read the posting, see if it's still open, look up what employees say, and tell me whether it's worth my time."),
  async prepare(d) {
    const job = jobOf(d);
    if (job) return prepareJobs([job]).then(() => onJobs() || redraw());
    await api("prepare", { job: +d.id }).then(
      () => toast("I'm on it: the resume, the form, the letter. It lands in Approve when it's ready."),
      (error) => toast(error.message),
    );
  },
  write: (d) => writeTo(Net.data.write_to[+d.n]),
  answerpost: (d) => answerPost(Net.data.posts[+d.n]),
  findposter(d) {
    const post = Net.data.posts[+d.n];
    say(
      `Find ${post.by || "the person who posted this"}${post.about ? ` (${post.about})` : ""} on LinkedIn and write me a connection note that names their post about ${post.title}: ${post.url}`,
    );
  },
  notnow(d) {
    P.later[d.contact] = Date.now();
    save("later", P.later);
    paintPeople();
    toast("Put off for a month.", () => (delete P.later[d.contact], save("later", P.later), paintPeople()));
  },
  nolater: () => ((P.later = {}), save("later", P.later), paintPeople()),
  nopost(d) {
    const post = Net.data.posts.find((other) => String(other.job) === d.job),
      mark = (no) => {
        post.no = no;
        if (jobById(d.job)) jobById(d.job).no = no;
        paintPeople();
        return api("job", { id: +d.job, act: no ? "no" : "yes" }).catch((error) => toast(error.message));
      };
    mark(true);
    toast(`${post.title} turned down.`, () => mark(false));
  },
  allwords: (d, button) => (button.previousElementSibling.classList.remove("long"), button.remove()),
  allthere: (d, button) => (button.previousElementSibling.classList.remove("some"), button.remove()),
  morepeople: () => ((P.drawn += 40), paintPeople()),
  netagain: () => ((Net.failed = ""), paintPeople(), network().then(paintPeople)),
  async askfor(d) {
    close();
    const job = await wholeJob(jobOf(d) || { id: +d.id });
    job.people ? askFor(job, +d.person) : toast("I can't look up who's there right now. Try again in a minute.");
  },
  referral: (d) => referralSheet(jobOf(d)),
  both: (d) => (close(), say(bothWords(jobOf(d)))),
  findref(d) {
    const job = jobOf(d) || jobOfNote(Net.data.nobody_known.find((x) => String(x.job) === d.id));
    close();
    say(`Find someone at ${job.company} who could refer me for job ${job.id}, ${job.title}, and tell me who and why.`);
  },
  chatjob: () => openAsk(),
  ask: () => (Ask.open && !Ask.min && !onChatPage() ? closeAsk() : openAsk()),
  askchat() {
    const passage = PICK?.text.trim();
    $("#bar").hidden = true;
    openAsk(undefined, true);
    const box = $("#t");
    if (box && passage) {
      box.value = `> ${passage.replace(/\n+/g, " ")}\n\n`;
      Talk.drafts[Talk.at] = box.value;
      box.focus();
    }
  },
  further: (d, b) => moreOfPile(b),
  byhand: (d) => byHand(d.id),
  anew: (d) => anew(d.id),
  wayout: wayOut,
  "wayout-look": lookForWayOut,
  openform: (d) => siteAct({ act: "open", url: d.url }),
  filters: filterSheet,
  coverage: coverageSheet,
  nofilters: () => (close(), Object.assign(J, { filter: { ...NO_FILTER }, unseen: false }), filterChanged()),
  unfilter: (d) => setFilter(d.key, NO_FILTER[d.key] || false),
  statedonly: () => setFilter("stated", J.filter.statedOnly),
  nothingasked() {
    $("#q").value = J.q = "";
    DO.nofilters();
  },
  morejobs: () => moreJobs(),
  draft(d) {
    const m = itemById(d.id);
    if (textOf(m)) askSheet("Change this message", "", (how) => draft(m, how));
    else draft(m);
  },
  wasback(d) {
    const m = itemById(d.id),
      now = textOf(m),
      earlier = S.was[m.id]?.pop() ?? m.text;
    S.text[m.id] = earlier;
    if (now.trim() && now !== earlier) (S.was[m.id] ??= []).unshift(now);
    save("was", S.was);
    save("text", S.text);
    redraw();
  },
  mine(d) {
    delete S.form[`${d.id}:${d.field}`];
    save("form", S.form);
    approve(d.id);
  },
  async remember(d, button) {
    const app = itemById(d.id),
      field = app.form[+d.field];
    try {
      await api("settings", { changes: { [`answer:${field.q}`]: answer(app, field) } });
      button.replaceWith("I'll use it on every form.");
    } catch (error) {
      toast(error.message);
    }
  },
  async undo(d, button) {
    button.disabled = true;
    try {
      const what = await undoDoc(DOC);
      if (what) toast(`Undone: ${what}`, null, "", true);
    } catch (error) {
      toast(error.message);
    }
  },
  versions: history_,
  docmenu: docMenu,
  /* "that is still right today": the notice period on this form */
  sure(d) {
    const app = itemById(d.id),
      field = app.form[+d.field];
    saySure(app, field);
    redraw();
  },
  gap(d) {
    if (!$(`#f-${d.field}`)) $('[data-tab="form"]')?.click(); // on a phone the form is a tab
    $(`#f-${d.field}`)?.scrollIntoView({ block: "center" });
    $(`#f-${d.field}`)?.focus({ preventScroll: true });
  },
  fill: () => fillForm(itemById(location.hash.split("/")[2])),
  looks: lookSheet,
  others: otherSheet,
  /* another resume of theirs into this application, or the one the bot made back again */
  swap(d) {
    const id = DOC;
    close();
    api("doc/swap", { id, for: d.id })
      .then(() => refresh())
      .then(
        () => {
          delete PDF[id];
          route();
          toast(`${D.docs[d.id].name} goes with this application now.`, () => undoDoc(id));
        },
        (error) => toast(error.message),
      );
  },
  askresume() {
    const id = DOC;
    askSheet(esc(D.docs[id].name), "", (how) => say(`Change ${D.docs[id].name.replace(/^R/, "the r")}: ${how}`));
  },
  word: takeWord,
  copydoc() {
    const from = DOC;
    askName("Name the copy", `${D.docs[from].name} 2`, async (name) => {
      const { id } = await api("doc/copy", { id: from, name });
      await refresh();
      go(`#/docs/${id}`);
    });
  },
  telegram: connectTelegram,
  async tgoff() {
    try {
      await api("telegram/off", {});
      await refresh();
      close();
      route();
      toast("Telegram is off. From now on I write to you here.", null, "", true);
    } catch (error) {
      toast(error.message);
    }
  },
  "telegram-wait": () => waitForTelegram(),
  async push(d, button) {
    button.disabled = true;
    try {
      await Push.turn();
    } catch (error) {
      toast(error.message);
    }
    if ($("#links")) $("#links").innerHTML = connections();
    if ($("#slinks")) setupLinks();
  },
  sitedone: (d, button) => siteDone(button),
  /* the bot does it: in a chat of its own, with its browser beside it */
  signmein({ site }) {
    const chat = newChat();
    send(chat, `Sign me in to ${SITES[site]}, please.`);
    go(`#/chat/${chat}`);
  },
  /* signed in for one request: back to it afterwards (backToRequest) */
  signfor({ id }) {
    const site = siteOf(itemById(id));
    sessionStorage.setItem("kb.after", JSON.stringify({ id, site }));
    if (KB.status?.google) DO.signmein({ site });
    else go(`#/site/${site}`);
  },
  plain: (d) => decide(d.id, true, false, true),
  premium: () =>
    setPremium(true).then(() => (route(), toast("Good to know. I won't count your notes. You can change it under You.", null, "", true))),
  signout: () => api("signout", {}).then(async () => (localStorage.removeItem(mineHere()), await Last.forget(), location.replace("/in"))),
  "signout-others": () =>
    api("signout/others", {}).then(
      () => toast("Every other device is signed out."),
      (error) => toast(error.message),
    ),
  relink: (d) => invite({ person: d.id }, KB.people.find((p) => p.id === d.id).name),
  copy: () =>
    navigator.clipboard.writeText($("#link").value).then(
      () => toast("Copied."),
      () => $("#link").select(),
    ),
  share: () => navigator.share({ url: $("#link").value }).catch(() => {}),
  begin: (d, button) => begin(button),
  suggest: (d, button) => suggest(button),
  tookcv: tookSheet,
  pickcv: () => ((Setup.cv = null), setup()),
  pastecv() {
    const text = $("#cvtext").value.trim();
    if (text.length < 200) return ($("#cvsay").textContent = "That's a bit short for a CV. Paste all of it.");
    sendCv("pasted-cv.txt", new TextEncoder().encode(text));
  },
};
function askName(title, value, then) {
  sheet(
    `<form class="stack"><h2 id="sheet-title">${title}</h2><input type="text" id="name" aria-label="Name" value="${esc(value)}"><div class="row"><button class="btn go">Save</button><button type="button" class="btn" data-do="close">Cancel</button></div><p class="small warn" id="namesay" role="status"></p></form>`,
  );
  $("#name").select();
  $("#sheet form").onsubmit = (e) => {
    e.preventDefault();
    then($("#name").value.trim()).then(close, (error) => ($("#namesay").textContent = error.message));
  };
}
document.addEventListener("click", (e) => {
  const picture = e.target.closest(".screen .pic");
  if (picture && Watch.size) {
    const box = picture.getBoundingClientRect(),
      x = ((e.clientX - box.left) / box.width) * Watch.size.width,
      y = ((e.clientY - box.top) / box.height) * Watch.size.height;
    picture.animate([{ opacity: 0.6 }, { opacity: 1 }], 250);
    const direct = $("#driver") && matchMedia("(pointer: fine)").matches;
    if (direct)
      (sendTyped(), picture.closest(".screen").focus({ preventScroll: true })); // what is typed next goes to the box that was just clicked
    else if (SMALL()) $("#typing").animate([{ outline: "4px solid var(--need-line)" }, { outline: "4px solid transparent" }], 900);
    else $("#keys").focus();
    return handOn()
      .then(flushKeys)
      .then(() => siteAct({ act: "click", x, y }));
  }
  if (e.target.closest(".split")) J.keys = Date.now();
  const button = e.target.closest("button, a");
  if (!button) return;
  const d = button.dataset;
  if (button.closest("#sheet") && button.tagName === "A" && !d.do) close();
  if (button.classList.contains("bird") || button.closest(".back")) carry(button);
  if (d.do && DO[d.do]) return DO[d.do](d, button);
  if (d.only) return rearrange({ only: d.only });
  if (d.view) return rearrange({ view: d.view, only: "all" });
  if (d.ptab)
    return (
      (P.tab = d.ptab),
      ($(".folk").dataset.tab = d.ptab),
      $$("[data-ptab]").forEach((b) => b.setAttribute("aria-selected", b === button)),
      showPile(d.ptab)
    );
  if (d.tap) return setFilter(d.tap, +d.value);
  if (d.kind) return ((S.kind = d.kind), approve("all"));
  if (d.tab) {
    const y = scrollY;
    S.tab = d.tab;
    save("tab", d.tab);
    approve(location.hash.split("/")[2]);
    scrollTo(0, y);
    const strip = $(".proof [role=tablist], .desk [role=tablist]"),
      chosen = strip?.querySelector("[aria-selected=true]");
    if (chosen) strip.scrollLeft = chosen.offsetLeft - strip.offsetLeft - 40;
    return;
  }
  if (d.line !== undefined) return editLine(d.line);
  if (d.sky) return (City.sky(d.sky), $$("[data-sky]").forEach((x) => x.setAttribute("aria-pressed", x === button)));
  if (d.city) return (City.move(d.city), $$("[data-city]").forEach((x) => x.setAttribute("aria-pressed", x === button)));
  if (d.say) return say(d.say);
  if (d.add) return addPart(DOC, d.add);
  if (d.drop) return dropPart(DOC, d.drop);
  if (d.lineAdd) return addLine(DOC, d.lineAdd);
  if (d.look)
    return api("doc/look", { id: DOC, template: d.look })
      .then(() => refresh())
      .then(
        () => (delete PDF[DOC], close(), route()),
        (error) => toast(error.message),
      );
  if (d.key) return (d.key === "Backspace" ? Promise.resolve() : flushKeys()).then(() => siteAct({ act: "key", key: d.key }));
  if (d.site === "scroll" || d.site === "scrollup") return siteAct({ act: "scroll", x: 300, y: 300, dy: d.site === "scroll" ? 400 : -400 });
  if (d.site === "back") return siteAct({ act: "back" });
  if (d.site === "big")
    return (
      (Site.big = (Site.big + 1) % 3), // as it is, large, larger
      (Site.centred = false),
      enlarge($(".screen")),
      (button.textContent = BIGGER[Site.big])
    );
  if (d.site === "show") {
    const hidden = $("#keys").classList.toggle("masked");
    button.textContent = hidden ? "Show typing" : "Hide typing";
    return;
  }
  if (d.step) return step(+d.step);
  if (d.role !== undefined) {
    const roles = (Setup.answers.roles ??= []);
    Setup.answers.roles = roles.includes(d.role) ? roles.filter((role) => role !== d.role) : [...roles, d.role];
    keepSetup();
    return button.setAttribute("aria-pressed", Setup.answers.roles.includes(d.role));
  }
  if (d.ask !== undefined && PICK) {
    const pick = PICK;
    if (d.ask) return change(pick, d.ask);
    $("#bar").hidden = true;
    return askSheet("Change only this", pick.text, (how) => change(pick, how));
  }
  if (d.back !== undefined) {
    keep(DOC, structuredClone(D.docs[DOC].past[+d.back].data), "Went back to an older version");
    close();
    route();
  }
});

/* ---------- typing ---------- */
/* On a phone the bars step aside while the keyboard is up (body.typing). They come back only once no finger is down: a button
   that moves between the touch and the click would not be pressed. */
const TYPED_IN = 'main :is(textarea, select, [contenteditable="true"], input:not([type="checkbox"], [type="file"]))';
let fingerDown = false,
  tall = { width: innerWidth, height: innerHeight }; // the window without a keyboard, the way the phone is held now
/* the box keeps the cursor when Back closes the keyboard: only the room that is left tells */
function keyboardUp() {
  if (tall.width !== innerWidth) tall = { width: innerWidth, height: 0 };
  tall.height = Math.max(tall.height, innerHeight);
  return (window.visualViewport?.height ?? innerHeight) < tall.height * 0.8;
}
visualViewport?.addEventListener("resize", () => settle());
function settle() {
  if (fingerDown) return;
  document.body.classList.toggle("typing", !!document.activeElement?.matches(TYPED_IN) && keyboardUp());
  if (SMALL() !== lastSmall) turned(); // the phone was turned while typing
}
document.addEventListener("focusin", (e) => {
  settle();
  if (e.target.id === "t") setTimeout(() => toBottom(true), 350); // the keyboard took half the room: show the last words
});
document.addEventListener("focusout", () => setTimeout(settle, 80));
document.addEventListener("pointerdown", () => (fingerDown = true), true);
for (const end of ["pointerup", "pointercancel"]) document.addEventListener(end, () => setTimeout(() => ((fingerDown = false), settle()), 120), true);
const settingTimers = {};
function paidElsewhere({ elsewhere }) {
  D.settings.elsewhere = elsewhere;
  if ($("#elsewhere")) $("#elsewhere").innerHTML = payElsewhere();
  for (const key of ["living_rent", "living_spend"]) if ($(`#p-${key}`)) $(`#p-${key}`).placeholder = assumed(key);
}
function setSetting(input) {
  const key = input.dataset.set,
    text = input.type === "checkbox" ? input.checked : input.value;
  const value = input.dataset.list
    ? text
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean)
    : input.dataset.money
      ? Math.round((parseFloat(String(text).replace(/[^\d.]/g, "")) || 0) * input.dataset.money)
      : text;
  D.settings[key] = value;
  clearTimeout(settingTimers[key]);
  settingTimers[key] = setTimeout(() => api("settings", { changes: { [key]: value } }).then(paidElsewhere, (error) => toast(error.message)), 900);
}
document.addEventListener("input", (e) => {
  const t = e.target,
    again = (id, draw) => {
      const at = t.selectionStart;
      draw();
      $(id).focus();
      $(id).setSelectionRange(at, at);
    };
  if (t.id === "q") {
    if (isLink(t.value)) return goAdd(t.value);
    J.q = t.value;
    J.hits = { words: "", ids: new Set() };
    putInOrder();
    paintList(true);
    clearTimeout(jobs.later);
    jobs.later = setTimeout(() => (paintHead(), searchAll()), 220);
  }
  if (t.id === "resq") ((Shelf.q = t.value), again("#resq", paintShelf));
  if (t.id === "sq") ((S.sent = t.value), again("#sq", sent));
  if (t.dataset.set) setSetting(t);
  if (t.dataset.answer) setAnswer(t);
  if (t.dataset.ring) save(t.dataset.ring, t.checked);
  if (t.dataset.premium !== undefined) setPremium(t.checked);
  if (t.dataset.mode)
    api("policy", { modes: { [t.dataset.mode]: t.checked ? "auto" : "ask" } }).then(
      ({ policy }) => (KB.me.policy = policy),
      (error) => ((t.checked = !t.checked), toast(error.message)),
    );
  if (t.dataset.subject || t.dataset.msg) {
    const m = itemById(t.dataset.subject || t.dataset.msg),
      store = t.dataset.subject ? "subject" : "text";
    S[store][m.id] = t.value;
    save(store, S[store]);
    const why = blocker(m);
    if (t.dataset.msg) {
      $("#len").textContent = `${t.value.length}${m.kind === "connection" ? ` of ${noteLimit()}` : ""} characters`;
      $("#odd").innerHTML = oddFigures(m, t.value);
      become($("#perch"), poseOf(m));
    }
    if (!old(m)) {
      $(".dock .grow").innerHTML = esc(why) || oddLine(oddFigures(m, textOf(m)));
      $('[data-do="yes"]').disabled = !!why;
    }
  }
  if (t.dataset.f) {
    const app = itemById(t.dataset.app),
      field = app.form[+t.dataset.f],
      box = t.closest(".q");
    typed(app, field, t.value);
    const n = gaps(app).length + toCheck(app).length;
    if (sure(app, field)) $(".check", box)?.remove();
    if (!old(app)) {
      $('[data-do="yes"]').disabled = !!n;
      $("#gap").innerHTML = gapWords(app) + oddOf(app) + changedWords(app);
    }
    box.classList.toggle("need", !t.value.trim() && !field.optional);
    $(".from", box).innerHTML = fromLine(app, field);
  }
  if (t.classList?.contains("blk")) {
    clearTimeout(t._t);
    t._t = setTimeout(() => store(t), 250);
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "file" && e.target.files[0]) addCv(e.target.files[0]);
  if (e.target.id === "btab") {
    Browse.follow = e.target.value === Browse.bot; // looking at another tab: the picture stays there
    siteAct({ act: "tab", id: e.target.value });
  }
  if (e.target.id === "sort") rearrange({ sort: e.target.value });
  if (e.target.dataset.filter) setFilter(e.target.dataset.filter, e.target.type === "checkbox" ? e.target.checked : e.target.value);
});
document.addEventListener("focusout", (e) => {
  if (e.target.classList?.contains("blk") && e.target._t) {
    clearTimeout(e.target._t);
    store(e.target);
  }
});
document.addEventListener("paste", (e) => {
  if (!e.target.closest?.(".blk")) return;
  e.preventDefault();
  document.execCommand("insertText", false, e.clipboardData.getData("text/plain").replace(/\s*\n\s*/g, " "));
});
document.addEventListener("selectionchange", () => {
  clearTimeout(picked.t);
  picked.t = setTimeout(picked, 180);
});
const SUBMIT = {
  town() {
    const town = $("#from").value,
      near = nearestCity(town);
    if (!town.trim()) return;
    if (KB.me.state === "setup") ((Setup.answers.home = town.trim()), keepSetup());
    if (!near) return ($("#near").textContent = "I don't know that town yet. Pick the city you like best.");
    City.move(near.id);
    $$("[data-city]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.city === near.id));
    $("#near").textContent = near.km < 30 ? `Home it is: ${near.name}.` : `${near.name} it is, about ${near.km} km from home. It's only the picture.`;
  },
  goto: () => openAddress($("#where").value),
  addrole() {
    const role = $("#role").value.trim();
    if (!role) return;
    const a = Setup.answers;
    const known = (a.offered || []).find((other) => other.toLowerCase() === role.toLowerCase()) || role;
    a.roles = [...new Set([...(a.roles || []), known])];
    a.offered = [...new Set([...(a.offered || []), known])];
    keepSetup();
    setup();
    $("#role").focus();
  },
  typing: () => flushKeys(),
  invite: () => invite({ name: $("#who").value.trim() }, $("#who").value.trim() || "someone new"),
  newagent: () => letAgentIn($("#agentname").value.trim()).catch((error) => toast(error.message)),
  async password() {
    $("#pwsay").textContent = "";
    try {
      await api("password", { email: $("#pw-mail").value, old: $("#pw-old")?.value, password: $("#pw-new").value });
      await refresh();
      route();
      toast("Saved. Your other devices are signed out.");
    } catch (error) {
      $("#pwsay").textContent = error.message;
    }
  },
};
document.addEventListener("submit", (e) => {
  if (!SUBMIT[e.target.id]) return;
  e.preventDefault();
  SUBMIT[e.target.id]();
});
document.addEventListener("keydown", (e) => {
  const t = e.target,
    command = e.metaKey || e.ctrlKey;
  if (command && e.key === "e" && PICK && !$("#bar").hidden) {
    e.preventDefault();
    $("#bar").hidden = true;
    const pick = PICK;
    return askSheet("Change only this", pick.text, (how) => change(pick, how));
  }
  if (command && e.key === "k" && KB.me.state === "ready") {
    e.preventDefault();
    return $("#sheet").open ? close() : find();
  }
  if (t.id === "q" && e.key === "Enter" && listed()[0]) {
    J.keys = Date.now();
    t.blur();
    return SMALL() || toJob(listed()[0]);
  }
  if (t.id === "keys" && (e.key === "Enter" || e.key === "Tab"))
    return (e.preventDefault(), flushKeys().then(() => siteAct({ act: "key", key: e.key })), e.key === "Enter" && t.blur());
  if (t.classList?.contains("blk")) {
    const path = t.dataset.p,
      isLine = /(highlights|^p)\.\d+$/.test(path);
    if (command && e.key === "z" && !e.shiftKey && $("#paper")) return (e.preventDefault(), $('[data-do="undo"]')?.click());
    if (e.key === "Enter") return (e.preventDefault(), isLine && !$("ins", t) && splitLine(t));
    if (e.key === "Backspace" && isLine && atStart(t) && !$("ins", t)) return joinLine(t) && e.preventDefault();
  }
  if (t.matches("input, textarea, select, [contenteditable=true]") || command || e.altKey || $("#sheet").open) return;
  if (onJobs()) return void (jobKey(e.key.toLowerCase()) && e.preventDefault());
  if ((e.key === "j" || e.key === "k") && $(".queue")) {
    const list = $$(".queue .bird"),
      to = list[list.findIndex((x) => x.hasAttribute("aria-current")) + (e.key === "j" ? 1 : -1)];
    if (to) location.hash = to.getAttribute("href");
  }
});

/* ---------- moving between pages ---------- */
let lastTop = "",
  lastHash = "",
  lastSmall = SMALL();
const SPOT = {}; // where a long list was left, so coming back lands there
const LONG = ["#/jobs", "#/people", "#/applied", "#/approve/all", "#/sent"];
const NAMES = {
  add: "Add a job",
  sent: "Everything I carried",
  me: "What I go by",
  setup: "Welcome",
  site: "Sign in",
  browser: "Your browser",
  canvas: "Canvas",
  company: "Company",
  round: "Interview",
  offers: "Your offers",
  week: "Your week",
};
function draw() {
  flushTyping();
  let [, top = "today", id] = location.hash.split("/");
  if (KB.me.state !== "ready" && !(KB.me.state === "setup" && top === "site")) ((id = top === "setup" ? id : undefined), (top = "setup"));
  else if (top === "setup") top = "today";
  const here = location.hash || "#/today",
    moved = here !== lastHash;
  if (top !== lastTop) S.show = "page"; // a document always opens as its page
  if (moved && top === "approve") S.tab = "form"; // each application opens on what still needs an answer
  if (moved && $("#sheet").open) close();
  clearTimeout(Site.timer); // a page with a browser on it starts it again
  DOC = null;
  $("#bar").hidden = true;
  if (top !== "setup" && KB.me.state === "ready") nav();
  document.body.dataset.page = top;
  const pages = {
    today,
    jobs: () => jobs(id),
    add: () => addPage(id),
    shared: () => addShared(),
    people: () => (id ? personPage(id) : (people(), putBack())),
    approve: () => approve(id),
    applied: () => (id ? application(id) : applied_()),
    company: () => companyPage(id),
    round: () => roundPage(id),
    offers: offersPage,
    week: weekPage,
    docs: () => docsPage(id),
    chat: () => chatPage(id),
    browser: browserPage,
    canvas: canvasPage,
    me: () => meView(id),
    setup: () => setup(id),
    site: () => siteView(id),
    sent() {
      if (id && moved) S.sent = decodeURIComponent(id);
      sent();
    },
  };
  (pages[top] || today)();
  if (!(top === "me" && id)) scrollTo(0, moved && LONG.includes(here) ? SPOT[here] || 0 : 0);
  if (moved && !toastStays) $("#toast").innerHTML = "";
  toastStays = false;
  if (draw.focus) {
    draw.focus = false;
    const h = $("#main h1");
    if (h) ((h.tabIndex = -1), h.focus({ preventScroll: true }));
  }
  lastHash = here;
  City.go(inCanvas() ? "chat" : $(".home.rest") ? "today" : top, !lastTop); // tabs of the canvas don't move the city
  residents();
  lastTop = top;
  askFollows();
  document.title = `${NAMES[top] || (NAV.find((n) => n[0] === top) || NAV[0])[1]}, Kabootar`;
}
addEventListener("scroll", () => (location.hash || "#/today") === lastHash && (SPOT[lastHash] = scrollY), { passive: true });
addEventListener("pagehide", () => document.activeElement?.classList.contains("blk") && store(document.activeElement));
/* the lists beside something else scroll on their own: where each was left */
const INNER = {};
document.addEventListener("scroll", (e) => e.target.dataset?.keep && (INNER[e.target.dataset.keep] = e.target.scrollTop), {
  capture: true,
  passive: true,
});
const putBack = () => $$("[data-keep]").forEach((el) => (el.scrollTop = INNER[el.dataset.keep] || 0));
/* the open job changed without a new page: the chat beside it follows */
function lookedAt() {
  lastHash = location.hash;
  askFollows();
}
function route() {
  if (onJobs() && location.hash.startsWith("#/jobs") && !SMALL()) return draw(); // only the job beside the list changes
  const moved = lastTop && lastHash !== (location.hash || "#/today");
  document.documentElement.classList.remove("turned");
  draw();
  if (!moved) return;
  void document.body.offsetWidth; // starts the fade again
  document.documentElement.classList.add("turned");
}
addEventListener("hashchange", route);
function turned() {
  if (SMALL() === lastSmall || document.body.classList.contains("typing")) return; // redrawing now would close the keyboard
  lastSmall = SMALL();
  draw();
}
addEventListener("resize", turned);

if (sessionStorage.getItem("kb.to") && KB.me.state === "ready")
  (history.replaceState(null, "", sessionStorage.getItem("kb.to")), sessionStorage.removeItem("kb.to"));
relink();
City.start();
if (KB.state.city && KB.state.city !== City.id && CITIES[KB.state.city]) City.move(KB.state.city); // chosen on another device
draw();
City.el.addEventListener("flip", () => {
  if (KB.me.state === "ready") nav();
  residents();
});
listen();
setTimeout(() => KB.me.state === "ready" && checkStatus().then(() => location.hash.replace("#/today", "") === "" && !typing() && redraw()), 4000);
