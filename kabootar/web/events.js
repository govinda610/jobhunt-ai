"use strict";
/* Everything a click, a key or a typed letter does, and moving between pages. */

/* ---------- small windows ---------- */
let undoTimer,
  toastStays = false; // a toast belongs to the page it appeared on, unless the page itself was changed by the same act
function toast(text, undo, label = "Undo", stay = false, ms = undo ? 15000 : 7000) {
  toastStays = stay;
  $("#toast").innerHTML = `<div><span>${esc(text)}</span>${undo ? `<button class="btn">${label}</button>` : "<span></span>"}</div>`;
  clearTimeout(undoTimer);
  const clear = () => ($("#toast").innerHTML = "");
  if (undo)
    $("#toast button").onclick = () => {
      clear();
      undo();
    };
  undoTimer = setTimeout(clear, ms);
}
function sheet(html) {
  const dialog = $("#sheet");
  dialog.innerHTML = html;
  if (!dialog.open) dialog.showModal();
}
const close = () => $("#sheet").close();
function places() {
  const chip = (k, t) => `<button class="chip" data-sky="${k}" aria-pressed="${City.mode === k}">${t}</button>`;
  sheet(`<div class="stack"><h2 id="sheet-title">Where should I live?</h2>${cityButtons()}
    <form id="town"><label for="from"><b>Where are you from?</b></label><div class="row tight"><input type="text" id="from" placeholder="Pune, Lucknow, Kochi" autocomplete="off"><button class="btn">Find the nearest</button></div><p class="small soft" id="near" role="status">I'll pick the painted city closest to home.</p></form>
    <div><b>Time of day</b><div class="chips">${chip("clock", "Follow the sun")}${chip("day", "Always day")}${chip("night", "Always night")}</div></div><div class="row"><button class="btn go" data-do="close">Done</button></div></div>`);
}
const REASONS = ["Too senior for me", "Too junior for me", "Wrong kind of work", "The company", "The pay", "The place", "Something else"];
const notMe = (job) =>
  sheet(
    `<div class="stack"><h2 id="sheet-title">What's wrong with it?</h2><p class="soft">I learn from this, and rank jobs like it lower.</p><div class="row">${REASONS.map((t) => `<button class="btn" data-why="${t}" data-id="${job.id}">${t}</button>`).join("")}</div><div class="row"><button class="btn bare" data-do="close">Cancel</button></div></div>`,
  );
function find() {
  sheet(
    `<div class="stack"><h2 id="sheet-title">Search</h2><input type="search" id="ff" aria-label="Search everything" placeholder="A job, company, person or document"><ul class="rows" id="fr"></ul></div>`,
  );
  const all = [
    ...D.jobs.map((job) => [`#/jobs/${job.id}`, job.title, job.company, job.text]),
    ...everyItem().map((x) => [`#/approve/${x.id}`, titleOf(x), x.state === "proposed" ? KINDS[x.kind] : stateOf(x)]),
    ...D.jobs.flatMap((job) => job.people.map((p) => [`#/jobs/${job.id}`, p.name, `${p.title.slice(0, 40)}, ${job.company}`])),
    ...D.applied.map((a) => [`#/sent/${encodeURIComponent(a.company || a.title)}`, `${a.title}, ${a.company || ""}`, `Applied ${day(a.at)}`]),
    ...Object.values(D.docs).map((doc) => [`#/docs/${doc.id}`, doc.name, "Document", JSON.stringify(doc.data)]),
  ];
  const show = () => {
    const words = $("#ff").value.toLowerCase().split(/\s+/).filter(Boolean);
    $("#fr").innerHTML =
      all
        .filter((a) => words.every((w) => `${a[1]} ${a[2]} ${a[3] || ""}`.toLowerCase().includes(w)))
        .slice(0, 7)
        .map((a) => `<li><a href="${a[0]}"><b>${esc(a[1])}</b><span class="small soft">${esc(a[2])}</span></a></li>`)
        .join("") || `<li class="empty">I haven't seen anything by that name.</li>`;
  };
  $("#ff").addEventListener("input", show);
  $("#ff").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("#fr a")?.click();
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
  if (D.resume) return mountDoc(D.resume.id, $("#main"), true);
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>No resume yet</h1><p>Send me any CV you have, PDF or Word. I turn it into one you can edit here.</p><input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden><div class="row after"><label class="btn go" for="file">Choose a file</label></div><p class="small" id="cvsay" role="status"></p></section></div>`;
}
const docRow = (doc) =>
  `<li><a href="#/docs/${doc.id}" ${doc.id === DOC ? 'aria-current="true"' : ""}><b>${esc(doc.name)}</b><span class="soft small">${doc.kind === "letter" ? "Letter" : "Resume"}</span></a></li>`;
const docMenu = () =>
  sheet(`<div class="stack"><h2 id="sheet-title">${esc(D.docs[DOC].name)}</h2><div class="row"><button class="btn" data-do="versions">History</button><button class="btn" data-do="word">Word file</button>${D.docs[DOC].event ? "" : `<button class="btn" data-do="looks">Design</button><button class="btn" data-do="copydoc">Make a copy</button>`}<button class="btn" data-do="chatdoc">Ask me about it</button></div>
    <h3>All documents</h3><ul class="rows">${Object.values(D.docs).map(docRow).join("")}</ul><div class="row"><input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden><label class="btn" for="file">Add a CV</label><button class="btn bare" data-do="close">Close</button></div><p class="small" id="cvsay" role="status"></p></div>`);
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
const jobOf = (d) => D.jobs.find((job) => String(job.id) === d.id);
const appOf = (d) => itemById(d.app || d.id);
async function markJob(job, act, why, change) {
  const before = { saved: job.saved, no: job.no };
  Object.assign(job, change);
  try {
    await api("job", { id: job.id, act, why });
  } catch (error) {
    Object.assign(job, before);
    toast(error.message);
    route();
  }
}
const DO = {
  night: () => (City.sky(City.dark ? "day" : "night"), nav()),
  places,
  find,
  close,
  yes: (d) => decide(d.id, true),
  no: (d) => decide(d.id, false, !!d.stay),
  back: (d) => undecide(d.id),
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
  keep(d, button) {
    const job = jobOf(d);
    markJob(job, job.saved ? "unsave" : "save", "", { saved: !job.saved });
    $$(`[data-do="keep"][data-id="${job.id}"]`).forEach((b) => {
      b.textContent = job.saved ? "Saved" : "Save";
      b.setAttribute("aria-pressed", job.saved);
    });
  },
  notme: (d) => notMe(jobOf(d)),
  unno: (d) => (markJob(jobOf(d), "yes", "", { no: false, ready: true }), route()),
  async prepare(d) {
    try {
      await api("prepare", { job: +d.id });
      S.preparing[d.id] = Date.now();
      save("preparing", S.preparing);
      route();
      toast("I'm on it: the resume, the form, the letter. It lands in Approve when it's ready.");
    } catch (error) {
      toast(error.message);
    }
  },
  askfor: (d) => (close(), askFor(jobOf(d), +d.person)),
  referral: (d) => referralSheet(jobOf(d)),
  both: (d) => (close(), say(bothWords(jobOf(d)))),
  findref: (d) => (close(), say(`Find someone at ${jobOf(d).company} who could refer me for this job, and tell me who and why.`)),
  chatjob: () => openAsk(),
  chatdoc: () => ($("#sheet").open && close(), openAsk()),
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
  openform: (d) => siteAct({ act: "open", url: d.url }),
  filters: filterSheet,
  coverage: coverageSheet,
  nofilters: () => (
    (S.filter = { source: "", place: "", remote: false, company: "", posted: 0 }),
    (S.more = 40),
    close(),
    jobs(location.hash.split("/")[2])
  ),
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
    route();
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
  looks: lookSheet,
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
  signout: () => api("signout", {}).then(() => location.replace("/in")),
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
function turnDown(job, why) {
  const list = D.jobs.filter((x) => x.ready && !x.no && !applied(x)),
    next = list[list.indexOf(job) + 1] || list[list.indexOf(job) - 1];
  markJob(job, "no", why, { no: true });
  close();
  toast(`${job.company} turned down: ${why.toLowerCase()}.`, () => (markJob(job, "yes", "", { no: false }), go(`#/jobs/${job.id}`)), "Undo", true);
  go(SMALL() || !next || next === job ? "#/jobs" : `#/jobs/${next.id}`);
}

document.addEventListener("click", (e) => {
  const picture = e.target.closest(".screen img");
  if (picture && Site.info) {
    const box = picture.getBoundingClientRect(),
      x = ((e.clientX - box.left) / box.width) * Site.info.width,
      y = ((e.clientY - box.top) / box.height) * Site.info.height;
    picture.animate([{ opacity: 0.6 }, { opacity: 1 }], 250);
    if (SMALL()) $("#typing").animate([{ outline: "4px solid var(--need-line)" }, { outline: "4px solid transparent" }], 900);
    else $("#keys").focus(); // what is typed next belongs to the box that was just tapped
    return flushKeys().then(() => siteAct({ act: "click", x, y }));
  }
  const button = e.target.closest("button, a");
  if (!button) return;
  const d = button.dataset;
  if (button.closest("#sheet") && button.tagName === "A" && !d.do) close();
  if (button.classList.contains("bird") || button.closest(".back")) carry(button);
  if (d.do && DO[d.do]) return DO[d.do](d, button);
  if (d.fit) return ((S.fit = d.fit), (S.more = 40), jobs(location.hash.split("/")[2]));
  if (d.view) return ((S.view = d.view), (S.fit = S.fit === "no" ? "all" : S.fit), (S.more = 40), jobs(location.hash.split("/")[2]));
  if (d.posted !== undefined) return setFilter("posted", +d.posted);
  if (d.kind) return ((S.kind = d.kind), approve("all"));
  if (d.tab) {
    const y = scrollY;
    S.tab = d.tab;
    save("tab", d.tab);
    approve(location.hash.split("/")[2]);
    return scrollTo(0, y);
  }
  if (d.why) return turnDown(jobOf(d), d.why);
  if (d.show && button.tagName === "BUTTON") return showSide(d.show);
  if (d.line !== undefined) return editLine(d.line);
  if (d.sky) return (City.sky(d.sky), $$("[data-sky]").forEach((x) => x.setAttribute("aria-pressed", x === button)));
  if (d.city) return (City.move(d.city), $$("[data-city]").forEach((x) => x.setAttribute("aria-pressed", x === button)));
  if (d.say) return say(d.say);
  if (d.add) return addPart(DOC, d.add);
  if (d.drop) return dropPart(DOC, d.drop);
  if (d.lineAdd) return addLine(DOC, d.lineAdd);
  if (d.look)
    return api("doc/look", { id: DOC, template: d.look })
      .then(refresh)
      .then(
        () => (delete PDF[DOC], close(), route()),
        (error) => toast(error.message),
      );
  if (d.key) return (d.key === "Backspace" ? Promise.resolve() : flushKeys()).then(() => siteAct({ act: "key", key: d.key }));
  if (d.site === "scroll") return siteAct({ act: "scroll", x: 300, y: 300, dy: 400 });
  if (d.site === "back") return siteAct({ act: "back" });
  if (d.btab) return siteAct({ act: "tab", id: d.btab });
  if (d.site === "big")
    return (
      (Site.big = !Site.big),
      (Site.centred = false),
      $(".screen").classList.toggle("big", Site.big),
      button.setAttribute("aria-pressed", Site.big)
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
let fingerDown = false;
function settle() {
  if (fingerDown) return;
  document.body.classList.toggle("typing", !!document.activeElement?.matches(TYPED_IN));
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
  settingTimers[key] = setTimeout(() => api("settings", { changes: { [key]: value } }).catch((error) => toast(error.message)), 900);
}
document.addEventListener("input", (e) => {
  const t = e.target,
    again = (id, draw) => {
      const at = t.selectionStart;
      draw();
      $(id).focus();
      $(id).setSelectionRange(at, at);
    };
  if (t.id === "q") ((S.q = t.value), (S.more = 40), again("#q", () => jobs()));
  if (t.id === "sq") ((S.sent = t.value), again("#sq", sent));
  if (t.dataset.set) setSetting(t);
  if (t.dataset.answer) setAnswer(t);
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
      $("#len").textContent = `${t.value.length}${m.kind === "connection" ? ` of ${CONNECT_LIMIT}` : ""} characters`;
      $("#odd").innerHTML = oddFigures(m, t.value);
      become($("#perch"), poseOf(m));
    }
    if (!old(m)) {
      $(".dock .grow").textContent = why;
      $('[data-do="yes"]').disabled = !!why;
    }
  }
  if (t.dataset.f) {
    const app = itemById(t.dataset.app),
      field = app.form[+t.dataset.f],
      box = t.closest(".q");
    S.form[`${app.id}:${field.id}`] = t.value;
    save("form", S.form);
    const n = gaps(app).length;
    if (!old(app)) {
      $('[data-do="yes"]').disabled = !!n;
      $("#gap").textContent = gapWords(n);
    }
    box.classList.toggle("need", !t.value.trim() && !field.optional);
    $(".from", box).innerHTML = fromLine(app, field);
  }
  if (t.classList?.contains("blk")) {
    clearTimeout(t._t);
    t._t = setTimeout(() => store(t), 350);
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "file" && e.target.files[0]) addCv(e.target.files[0]);
  if (e.target.id === "sort") ((S.sort = e.target.value), (S.more = 40), jobs(location.hash.split("/")[2]));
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
  async password() {
    $("#pwsay").textContent = "";
    try {
      await api("password", { email: $("#pw-mail").value, password: $("#pw-new").value });
      await refresh();
      route();
      toast("Saved. You can sign in with that now.");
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
  if (t.id === "keys" && (e.key === "Enter" || e.key === "Tab"))
    return (e.preventDefault(), flushKeys().then(() => siteAct({ act: "key", key: e.key })), e.key === "Enter" && t.blur());
  if (t.classList?.contains("blk")) {
    const path = t.dataset.p,
      isLine = /(highlights|^p)\.\d+$/.test(path);
    if (e.key === "Enter") return (e.preventDefault(), isLine && addLine(DOC, path.replace(/\.\d+$/, ""), +path.split(".").at(-1)));
    if (e.key === "Backspace" && isLine && !t.textContent) return (e.preventDefault(), dropLine(DOC, path));
  }
  if (t.matches("input, textarea, select, [contenteditable=true]") || command || e.altKey || $("#sheet").open) return;
  if ((e.key === "j" || e.key === "k") && $(".split, .queue")) {
    const list = $$(".side .job, .queue .bird"),
      to = list[list.findIndex((x) => x.hasAttribute("aria-current")) + (e.key === "j" ? 1 : -1)];
    if (to) location.hash = to.getAttribute("href");
  }
});

/* ---------- moving between pages ---------- */
let lastTop = "",
  lastHash = "",
  lastSmall = SMALL();
const SPOT = {}; // where a long list was left, so coming back lands there
const LONG = ["#/jobs", "#/approve/all", "#/sent"];
const NAMES = { sent: "Everything I carried", me: "What I go by", setup: "Welcome", site: "Sign in", browser: "Your browser" };
function draw() {
  flushTyping();
  let [, top = "today", id] = location.hash.split("/");
  if (KB.me.state !== "ready" && !(KB.me.state === "setup" && top === "site")) ((id = top === "setup" ? id : undefined), (top = "setup"));
  else if (top === "setup") top = "today";
  const here = location.hash || "#/today",
    moved = here !== lastHash,
    side = $(".side")?.scrollTop || 0;
  if (top !== lastTop) S.show = "page"; // a document always opens as the PDF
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
    approve: () => approve(id),
    docs: () => docsPage(id),
    chat: () => chatPage(id),
    browser: browserPage,
    me: () => meView(id),
    setup: () => setup(id),
    site: () => siteView(id),
    sent() {
      if (id && moved) S.sent = decodeURIComponent(id);
      sent();
    },
  };
  (pages[top] || today)();
  if (top === lastTop && $(".side")) $(".side").scrollTop = side;
  if (!(top === "me" && id)) scrollTo(0, moved && LONG.includes(here) ? SPOT[here] || 0 : 0);
  if (moved && !toastStays) $("#toast").innerHTML = "";
  toastStays = false;
  if (draw.focus) {
    draw.focus = false;
    const h = $("#main h1");
    if (h) ((h.tabIndex = -1), h.focus({ preventScroll: true }));
  }
  lastHash = here;
  City.go(top, !lastTop);
  residents();
  lastTop = top;
  askFollows();
  document.title = `${NAMES[top] || (NAV.find((n) => n[0] === top) || NAV[0])[1]}, Kabootar`;
}
addEventListener("scroll", () => (location.hash || "#/today") === lastHash && (SPOT[lastHash] = scrollY), { passive: true });
addEventListener("pagehide", () => document.activeElement?.classList.contains("blk") && store(document.activeElement));
function route() {
  if (document.startViewTransition && !CALM.matches && lastTop) document.startViewTransition(draw);
  else draw();
}
addEventListener("hashchange", route);
function turned() {
  if (SMALL() === lastSmall || document.body.classList.contains("typing")) return; // redrawing now would close the keyboard
  lastSmall = SMALL();
  draw();
}
addEventListener("resize", turned);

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
