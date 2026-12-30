"use strict";
/* ---------- documents ---------- */
const bold = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
const docData = (k) => D.docs[k].data;
const at = (o, p) => p.split(".").reduce((x, k) => x?.[k], o);
function put(o, p, v) {
  const c = structuredClone(o),
    ks = p.split("."),
    last = ks.pop();
  ks.reduce((x, k) => (x[k] ??= {}), c)[last] = v;
  return c;
}
/* ---------- saving: one change after the other, each on top of the version the server has ---------- */
function keep(k, next, why) {
  const doc = D.docs[k];
  doc.base ??= doc.data; // what the server has: needed when the bot changes it at the same time
  doc.data = next;
  doc.next = { data: next, why };
  doc.saving ??= sendChanges(k).finally(() => {
    doc.saving = null;
    if (DOC === k) drawPage();
  });
  retellChanges(k);
  if (doc.event && openForm()?.app.id === doc.event) paintRun();
  $$('[data-do="undo"]').forEach((button) => (button.disabled = false));
}
async function sendChanges(k) {
  const doc = D.docs[k];
  for (let tries = 0; doc.next;) {
    const { data, why } = doc.next;
    doc.next = null;
    try {
      Object.assign(doc, await api("doc/save", { id: k, data, why, rev: doc.rev }));
      doc.base = doc.next ? data : null;
      doc.unsaved = "";
      tries = 0;
    } catch (error) {
      if (error.status === 409) {
        await takeTheirs(k, data, why);
        continue;
      }
      doc.next ??= { data, why }; // it stays on the list until the server has it
      doc.unsaved = error.message;
      if (error.status >= 400 && error.status < 500) {
        doc.next = null; // the words themselves are the trouble: the next change tries again, with all of them
        return toast(error.message);
      }
      if (!tries++) toast("Not saved yet. I keep trying.");
      await new Promise((done) => setTimeout(done, Math.min(15000, 1500 * tries)));
    }
  }
}
/* the bot changed it meanwhile: theirs is the ground, and what the person did goes on top of it */
async function takeTheirs(k, sent, why) {
  const doc = D.docs[k],
    newest = await api("doc/open", { id: k }).catch(() => null);
  if (!newest) return void ((doc.next ??= { data: sent, why }), await new Promise((done) => setTimeout(done, 2000)));
  const moved = new Map(),
    mine = threeWay(doc.base || sent, doc.next?.data || sent, newest.data, "", moved);
  Object.assign(doc, newest, { kind: doc.kind, data: mine, base: newest.data, next: { data: mine, why } });
  /* a line on screen may have another number now: what is typed next goes to the right one */
  for (const el of $$(".blk")) if (el.dataset.doc === k) el.dataset.p = newPlace(el.dataset.p, moved);
  if (DOC === k) drawPage();
}
/* every text of a document with its place: [["work.0.name", "Lotus"], ...] */
const textsOf = (value, place = "") =>
  typeof value === "string"
    ? [[place, value]]
    : value && typeof value === "object"
      ? Object.entries(value).flatMap(([key, one]) => textsOf(one, place ? `${place}.${key}` : key))
      : [];
const equal_ = (a, b) => JSON.stringify(a) === JSON.stringify(b);
/* two people changed `was`: what each did, together. Where both changed the very same words, `mine` stands. `moved` gets, for every
   list, the new number of each of my lines. */
function threeWay(was, mine, theirs, place = "", moved = new Map()) {
  if (Array.isArray(mine) && Array.isArray(theirs)) return bothLists(Array.isArray(was) ? was : [], mine, theirs, place, moved);
  if (equal_(mine, was)) return theirs;
  if (equal_(theirs, was)) return mine;
  const parts = (value) => value && typeof value === "object" && !Array.isArray(value);
  if (!parts(mine) || !parts(theirs)) return mine;
  const all = {};
  for (const key of new Set([...Object.keys(theirs), ...Object.keys(mine)])) {
    const old_ = parts(was) ? was[key] : undefined,
      one = !(key in mine)
        ? equal_(theirs[key], old_)
          ? undefined
          : theirs[key]
        : !(key in theirs)
          ? equal_(mine[key], old_)
            ? undefined
            : mine[key]
          : threeWay(old_, mine[key], theirs[key], place ? `${place}.${key}` : key, moved);
    if (one !== undefined) all[key] = one;
  }
  return all;
}
/* what turned one list into another: [{from, to, lines, at}], `lines` in the place of the lines from..to; the same number of lines one by one */
function steps(was, now) {
  const long = Array.from({ length: was.length + 1 }, () => new Array(now.length + 1).fill(0)),
    same_ = (i, j) => equal_(was[i], now[j]);
  for (let i = was.length - 1; i >= 0; i--)
    for (let j = now.length - 1; j >= 0; j--) long[i][j] = same_(i, j) ? long[i + 1][j + 1] + 1 : Math.max(long[i + 1][j], long[i][j + 1]);
  const found = [];
  for (let i = 0, j = 0; i < was.length || j < now.length;) {
    if (i < was.length && j < now.length && same_(i, j)) {
      i++;
      j++;
      continue;
    }
    const [from, at_] = [i, j];
    while ((i < was.length || j < now.length) && !(i < was.length && j < now.length && same_(i, j)))
      j < now.length && (i === was.length || long[i][j + 1] >= long[i + 1][j]) ? j++ : i++;
    if (i - from === j - at_) for (let n = 0; n < i - from; n++) found.push({ from: from + n, to: from + n + 1, lines: [now[at_ + n]], at: at_ + n });
    else found.push({ from, to: i, lines: now.slice(at_, j), at: at_ });
  }
  return found;
}
function bothLists(was, mine, theirs, place, moved) {
  const [my, their] = [steps(was, mine), steps(was, theirs)],
    all = [],
    numbers = [],
    clash = (a, b) => a.from < b.to && b.from < a.to,
    left = their.filter((step) => !my.some((other) => clash(step, other)));
  let mineAt = 0; // the next of my lines that has no new number yet
  const put_ = (line, number) => {
    if (number !== undefined) numbers[number] = all.length;
    all.push(line);
  };
  for (let i = 0; i <= was.length;) {
    const add = left.find((step) => step.from === i && step.to === i && !step.used);
    if (add) {
      add.used = true;
      add.lines.forEach((line) => put_(line));
      continue;
    }
    const step = my.find((one) => one.from === i && !one.used);
    if (step) {
      step.used = true;
      const other =
        step.to - step.from === 1 &&
        step.lines.length === 1 &&
        their.find((one) => one.from === step.from && one.to === step.to && one.lines.length === 1);
      step.lines.forEach((line, n) => {
        const number = step.at + n;
        put_(other ? threeWay(was[i], line, other.lines[0], `${place}.${number}`, moved) : line, number);
      });
      mineAt = step.at + step.lines.length;
      i = step.to;
      if (step.to > step.from) continue;
      if (i === was.length) break;
    }
    if (i >= was.length) break;
    const change = left.find((one) => one.from === i && one.to > i);
    if (change) {
      const kept = change.to - change.from === change.lines.length;
      if (!kept)
        for (let n = 0; n < change.to - change.from; n++) numbers[mineAt + n] = Math.max(0, all.length + Math.min(n, change.lines.length - 1));
      change.lines.forEach((line, n) => put_(line, kept ? mineAt + n : undefined));
      mineAt += change.to - change.from;
      i = change.to;
    } else put_(was[i++], mineAt++);
  }
  moved.set(place, numbers);
  return all;
}
/* the new place of a line of mine: every list on the way to it may have moved it */
function newPlace(place, moved) {
  const way = [];
  place.split(".").reduce((before, key) => {
    const numbers = moved.get(before);
    way.push(numbers && /^\d+$/.test(key) ? (numbers[+key] ?? key) : key);
    return before ? `${before}.${key}` : key;
  }, "");
  return way.join(".");
}

const blk = (p, v, label, tag = "p") =>
  `<${tag} class="blk" contenteditable="true" spellcheck="true" role="textbox" aria-multiline="true" aria-label="${esc(label)}" data-p="${p}">${bold(Array.isArray(v) ? v.join(", ") : v)}</${tag}>`;
const bits = (...l) => `<div class="bits">${l.map(([p, v, label]) => blk(p, v ?? "", label, "span")).join("")}</div>`; // short facts side by side: title, company, dates
/* a list shown as "a, b (c, d)" goes back to a list: commas inside brackets stay */
const same = (was, v) =>
  Array.isArray(was)
    ? v
        .split(/,\s*(?![^(]*\))/)
        .map((x) => x.trim())
        .filter(Boolean)
    : v;
/* ---------- the text side: every part of the document, editable where it stands ---------- */
const NEW = {
  work: { position: "", name: "", startDate: "", endDate: "", highlights: [""] },
  projects: { name: "", description: "" },
  skills: { name: "", keywords: [] },
  education: { studyType: "", area: "", institution: "", startDate: "", endDate: "" },
  certificates: { issuer: "", name: "" },
  "basics.profiles": { network: "", url: "" },
};
const drop = (path, what) =>
  `<button class="drop" data-drop="${path}" aria-label="Remove ${esc(what || "this one")}" title="Remove">&times;</button>`;
const lines = (path, list, label) =>
  `<ul>${(list || []).map((text, n) => blk(`${path}.${n}`, text, `${label}, bullet ${n + 1}`, "li")).join("")}</ul><button class="link add" data-line-add="${path}">Add a bullet</button>`;

const PARTS = [
  [
    "work",
    "Experience",
    "Add a job",
    (w, i) =>
      bits(
        [`work.${i}.position`, w.position, "Job title"],
        [`work.${i}.name`, w.name, "Company"],
        [`work.${i}.location`, w.location, "Place"],
        [`work.${i}.startDate`, w.startDate, "Start"],
        [`work.${i}.endDate`, w.endDate, "End, or empty if now"],
      ) + lines(`work.${i}.highlights`, w.highlights, w.name || "New job"),
  ],
  [
    "projects",
    "Projects",
    "Add a project",
    (p, i) =>
      bits([`projects.${i}.name`, p.name, "Project"]) +
      blk(`projects.${i}.description`, p.description || "", "What it is") +
      (p.highlights ? lines(`projects.${i}.highlights`, p.highlights, p.name) : ""),
  ],
  [
    "skills",
    "Skills",
    "Add a group",
    (s, i) => bits([`skills.${i}.name`, s.name, "Group"]) + blk(`skills.${i}.keywords`, s.keywords || [], "Skills, with commas"),
  ],
  [
    "education",
    "Education",
    "Add a degree",
    (e, i) =>
      bits(
        [`education.${i}.studyType`, e.studyType, "Degree"],
        [`education.${i}.area`, e.area, "Subject"],
        [`education.${i}.institution`, e.institution, "School"],
        [`education.${i}.location`, e.location, "Place"],
        [`education.${i}.startDate`, e.startDate, "Start"],
        [`education.${i}.endDate`, e.endDate, "End"],
      ) + (e.summary ? blk(`education.${i}.summary`, e.summary, "Note") : ""),
  ],
  [
    "certificates",
    "Certificates",
    "Add a certificate",
    (c, i) => bits([`certificates.${i}.issuer`, c.issuer, "From"], [`certificates.${i}.name`, c.name, "Certificate"]),
  ],
];
function writeSide(k) {
  const d = docData(k);
  if (D.docs[k].kind === "letter")
    return (
      d.p.map((text, i) => blk(`p.${i}`, text, `Letter, paragraph ${i + 1}`)).join("") +
      `<button class="link add" data-line-add="p">Add a paragraph</button>`
    );
  const b = d.basics,
    home = b.location || {};
  return (
    bits(["basics.name", b.name, "Name"], ["basics.label", b.label, "Headline"]) +
    bits(["basics.email", b.email, "Email"], ["basics.phone", b.phone, "Phone"], ["basics.url", b.url, "Website"]) +
    bits(["basics.location.city", home.city, "City"], ...(home.region ? [["basics.location.region", home.region, "State"]] : []), [
      "basics.location.countryCode",
      home.countryCode,
      "Country",
    ]) +
    (b.profiles || [])
      .map(
        (link, i) =>
          `<div class="part">${drop(`basics.profiles.${i}`, link.network)}${bits([`basics.profiles.${i}.network`, link.network, "Site"], [`basics.profiles.${i}.url`, link.url, "Link"])}</div>`,
      )
      .join("") +
    `<button class="link add" data-add="basics.profiles">Add a link</button>` +
    `<h2>Summary</h2>${blk("basics.summary", b.summary || "", "Two or three sentences about you")}` +
    PARTS.map(
      ([key, title, add, show]) =>
        `<h2>${title}</h2>${(d[key] || []).map((item, i) => `<div class="part">${drop(`${key}.${i}`, item.name || item.institution)}${show(item, i)}</div>`).join("")}<button class="link add" data-add="${key}">${add}</button>`,
    ).join("")
  );
}
/* what was typed a moment ago is saved now: the text it belongs to is about to be drawn anew */
function flushTyping() {
  $$(".blk").forEach((el) => {
    if (!el._t) return;
    clearTimeout(el._t);
    store(el);
  });
}
function changeParts(k, why, change, focus) {
  flushTyping();
  const next = structuredClone(docData(k));
  change(next);
  keep(k, next, why);
  if ($(".write > .in")) $(".write > .in").innerHTML = writeSide(k);
  $$(".write .blk").forEach((el) => (el.dataset.doc = k));
  if ($("#paper")) return drawPaper(focus);
  if (SMALL() || !$(".write")?.offsetHeight) return void (focus && openLine(focus), drawPage());
  $(`.blk[data-p="${focus}"]`)?.focus();
}
const addPart = (k, key) =>
  changeParts(
    k,
    `Added to ${key.split(".").at(-1)}`,
    (d) => {
      const [last, ...above] = key.split(".").reverse(),
        parent = above.length ? at(d, above.reverse().join(".")) : d;
      (parent[last] ??= []).push(structuredClone(NEW[key]));
    },
    `${key}.${(at(docData(k), key) || []).length}.${Object.keys(NEW[key])[0]}`,
  );
const dropPart = (k, path) => {
  const list = path.slice(0, path.lastIndexOf("."));
  changeParts(k, "Removed a part", (d) => at(d, list).splice(+path.slice(list.length + 1), 1));
  toast("Removed.", () => undoDoc(k));
};
function addLine(k, path, after = Infinity) {
  const length = at(docData(k), path)?.length || 0,
    n = Math.min(after + 1, length);
  changeParts(
    k,
    "Added a line",
    (d) => {
      const parent = path.includes(".") ? at(d, path.split(".").slice(0, -1).join(".")) : d,
        key = path.split(".").at(-1);
      (parent[key] ??= []).splice(n, 0, "");
    },
    `${path}.${n}`,
  );
}
function dropLine(k, path, quiet) {
  const list = path.split(".").slice(0, -1).join("."),
    n = +path.split(".").at(-1);
  changeParts(k, "Removed a line", (d) => at(d, list).splice(n, 1), quiet ? "" : `${list}.${Math.max(0, n - 1)}`);
}
async function undoDoc(k) {
  const doc = D.docs[k];
  flushTyping();
  await doc.saving;
  const back = await api("doc/undo", { id: k });
  Object.assign(doc, back);
  if (DOC === k && $("#paper")) {
    if ($(".write > .in")) $(".write > .in").innerHTML = writeSide(k);
    $$(".write .blk").forEach((el) => (el.dataset.doc = k));
    $$('[data-do="undo"]').forEach((b) => (b.disabled = !doc.past.length));
    await drawPaper();
    paintEdits();
  } else if (DOC === k) route();
  return back.undone;
}
/* every document by name, beside the open one; on a narrow screen a row above it */
const shelf = (k) =>
  Object.keys(D.docs).length > 1
    ? `<nav class="shelf card" aria-label="All documents"><ul><li><a href="#/docs">All resumes</a></li>${Object.values(D.docs)
        .map((doc) => `<li><a href="#/docs/${doc.id}" ${doc.id === k ? 'aria-current="page"' : ""}>${esc(doc.name)}</a></li>`)
        .join("")}</ul></nav>`
    : "";
let DOC = null;
/* the page itself is what is edited (paper.js); "Every field" shows the parts beside it, where some are added or taken out */
function mountDoc(k, el, full) {
  DOC = k;
  const doc = D.docs[k],
    fields = full && S.show === "write",
    note = doc.event ? "Its own copy. Changes stay with this application." : "";
  el.innerHTML = `<div class="${full ? "doc" : ""}"><div class="tools ${full ? "card" : ""}">${full ? `<h1>${esc(doc.name)}${note ? `<span>${note}</span>` : ""}</h1>` : ""}<span class="onepage small" role="status"></span>
      <button class="btn bare" data-do="undo" ${doc.past.length ? "" : "disabled"}>${icon("undo")}Undo</button>
      ${full ? `<button class="btn bare" data-paper="fields" aria-pressed="${fields}">Every field</button>` : `<a class="btn bare" href="#/docs/${k}" data-paper="fields">Every field</a>`}
      <button class="btn bare not-p" data-do="versions">History</button><button class="btn bare" data-do="docmenu">More</button>${full && doc.event && itemById(doc.event) ? `<a class="btn go" href="#/approve/${doc.event}">Back to the application</a>` : ""}</div>
    ${full ? shelf(k) : ""}<div class="panes" data-show="${fields ? "write" : "page"}">${fields ? `<div class="write">${pg("pencil", "clerk")}<div class="in card">${writeSide(k)}</div></div>` : ""}
      <div class="sheetwrap"><div class="editsin" hidden></div>${PAPER[k]?.pdf ? `<p class="small" id="pdf-state"></p><div class="fitpage"></div>` : `<div class="desktop"><div class="table"><div id="paper"></div><i class="fold" hidden></i></div></div>`}</div></div></div>`;
  $$(".write .blk", el).forEach((b) => (b.dataset.doc = k));
  $(".shelf [aria-current]", el)?.scrollIntoView({ block: "nearest", inline: "center" });
  drawPage();
  paintEdits();
}
/* the page is the real PDF: the server fills the person's own template, prints it, and sends back pictures of its pages */
const PDF = {};
function paintPage() {
  const box = $(".fitpage"),
    p = PDF[DOC];
  if (!box || !p) return;
  box.innerHTML = p.pages
    .map(
      (src, n) =>
        `<div class="leaf"><img src="/api/made/${src}" alt="Page ${n + 1} of the PDF" width="1360" height="${Math.round(1360 * p.ratio)}">${p.lines
          .filter((l) => l.p === n)
          .map(
            (l) =>
              `<button class="line" tabindex="-1" aria-hidden="true" style="left:${l.x}%;top:${l.y}%;width:${l.w}%;height:${l.h}%" data-line="${esc(l.t)}"></button>`,
          )
          .join("")}</div>`,
    )
    .join("");
  const s = $("#pdf-state");
  if (s)
    s.innerHTML =
      p.pages.length > 1 && D.docs[DOC].kind === "resume"
        ? `<span class="warn">This now runs onto ${p.pages.length} pages.</span>`
        : `<a href="/api/made/${p.pdf}?name=${encodeURIComponent(`${D.basics.name}, ${D.docs[DOC].name}.pdf`)}" target="_blank" rel="noreferrer">Open the PDF</a>`;
}
function drawPage() {
  if ($(".desktop")) return drawPaper();
  const k = DOC,
    doc = D.docs[k],
    shown = PDF[k];
  if (!$(".fitpage") || !doc) return;
  if (shown) paintPage();
  if (doc.saving || shown?.rev === doc.rev) return; // drawn once the change is saved
  const say = (html) => $("#pdf-state") && DOC === k && ($("#pdf-state").innerHTML = html);
  say(shown ? "Updating the PDF" : "Making the PDF");
  clearTimeout(drawPage.soon);
  drawPage.soon = setTimeout(
    async () => {
      try {
        const made = await api("doc/show", { id: k });
        await Promise.allSettled(made.pages.map((src) => Object.assign(new Image(), { src: `/api/made/${src}` }).decode())); // no white blink between two pages
        PDF[k] = made;
        if (DOC === k) paintPage();
      } catch (error) {
        say("");
        if (DOC === k && $(".fitpage"))
          $(".fitpage").innerHTML =
            `<div class="nopage"><p><b>I couldn't draw this resume.</b></p><p class="soft">${esc(error.message)}</p><button class="btn" data-do="redraw">Try again</button></div>`;
      }
    },
    shown ? 100 : 0,
  );
}
/* a tap on a line of the PDF opens the text it came from */
function editLine(text) {
  const bare = (t) =>
      t
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, " ")
        .trim(),
    want = bare(text),
    words = want.split(" ").filter((w) => w.length > 2);
  let best = "",
    top = 0;
  for (const [place, said] of textsOf(docData(DOC))) {
    const has = bare(said),
      n = has.includes(want) ? 99 : words.filter((w) => has.includes(w)).length / (words.length || 1);
    if (n > top) ((top = n), (best = place));
  }
  if (!best || top < 0.6) return toast("I can't match that line to a text. Look for it in Every field.");
  openLine(best.replace(/(keywords)\.\d+$/, "$1")); // the skills of a group are one line
}
/* what the person sees in a block, back to **bold** text; a suggestion not yet accepted doesn't count */
const plain = (n) =>
  [...n.childNodes]
    .map((c) =>
      c.nodeType === 3
        ? c.data
        : c.tagName === "INS"
          ? ""
          : c.tagName === "BR"
            ? "\n"
            : /^(B|STRONG)$/.test(c.tagName) && c.textContent.trim()
              ? `**${plain(c)}**`
              : plain(c),
    )
    .join("");
/* two bold parts that touch become one, and a space never stands just inside the marks */
const tidy = (text) =>
  text
    .replace(/\u00a0/g, " ")
    .replace(/\*{4}/g, "")
    .replace(/\*\*(\s*)(.*?)(\s*)\*\*/g, (_, before, words, after) => (words ? `${before}**${words}**${after}` : before + after));
function store(el, why = `You changed: ${el.getAttribute("aria-label")}`) {
  // into the document this text belongs to, even if another page is already on screen
  const k = el.dataset.doc,
    was = at(docData(k), el.dataset.p),
    v = same(was, tidy(plain(el))),
    asDrawn = isDrawn(k);
  el._t = 0;
  if (JSON.stringify(v) !== JSON.stringify(was ?? "")) {
    keep(k, put(docData(k), el.dataset.p, v), why);
    if (k === DOC) {
      $$('[data-do="undo"]').forEach((b) => (b.disabled = false));
      sameWords_(el, asDrawn);
      drawPage();
    }
  }
}

/* ---------- highlight and ask ---------- */
let PICK = null;
function picked() {
  const s = getSelection(),
    bar = $("#bar");
  if (!s.rangeCount || s.isCollapsed || !s.toString().trim()) {
    if (!bar.contains(document.activeElement)) bar.hidden = true;
    return;
  }
  const r = s.getRangeAt(0),
    up = (n) => (n.nodeType === 1 ? n : n.parentElement)?.closest(".blk"),
    a = up(r.startContainer),
    b = up(r.endContainer);
  if (!a && !b) {
    bar.hidden = true;
    return;
  }
  PICK = a && a === b ? { el: a, range: r.cloneRange(), text: s.toString() } : null;
  if (PICK && $("ins", a)) {
    bar.hidden = true;
    return;
  }
  bar.innerHTML = PICK
    ? `<button data-ask="">Change this</button><button data-ask="Make it shorter. Keep every fact and number.">Shorter</button><button data-ask="Say it in plainer words. Keep every fact and number.">Plainer</button><button data-do="askchat">Ask in chat</button>`
    : `<span style="padding:8px 12px" class="small">Highlight inside one paragraph</span>`;
  bar.hidden = false;
  const box = r.getBoundingClientRect();
  bar.style.top = Math.max(8, box.top - 58) + "px";
  bar.style.left = Math.min(innerWidth - bar.offsetWidth - 12, Math.max(12, box.left)) + "px";
}
const post = async (body) => (await api("ask", body)).text;
function wholeWords(r) {
  // a highlight that starts or ends inside a word takes the whole word; loose spaces are left out
  const w = /[\p{L}\p{N}$%.,'’~+-]/u;
  let { startContainer: a, startOffset: i, endContainer: b, endOffset: j } = r;
  if (a.nodeType === 3) {
    while (i < a.length && /\s/.test(a.data[i]) && !(a === b && i + 1 >= j)) i++;
    while (i > 0 && w.test(a.data[i - 1]) && w.test(a.data[i] || " ")) i--;
    r.setStart(a, i);
  }
  if (b.nodeType === 3) {
    while (j > 1 && /\s/.test(b.data[j - 1])) j--;
    while (j < b.length && w.test(b.data[j]) && w.test(b.data[j - 1] || " ")) j++;
    r.setEnd(b, j);
  }
}
/* the model sometimes goes on into the words after the passage: drop what the text already says */
function trimRepeat(text, after) {
  const next = after.trim().split(/\s+/).slice(0, 12),
    said = text.trim().split(/\s+/),
    bare = (s) => s.replace(/\*\*/g, "").toLowerCase();
  for (let n = Math.min(next.length, said.length - 1); n >= 2; n--)
    for (let i = said.length - n; i >= 1; i--)
      if (next.slice(0, n).every((x, k) => bare(x) === bare(said[i + k])) && (i + n === said.length || n >= 3)) return said.slice(0, i).join(" ");
  return text;
}
const figures = (s) => (s.match(/\d[\d.,]*/g) || []).map((n) => n.replace(/[.,]+$/, ""));
const newFigures = (text, known) => {
  const k = figures(known);
  return [...new Set(figures(text).filter((n) => !k.includes(n)))];
};
const stuckWords = (text, was) => {
  const w = was.toLowerCase().match(/[a-z]+/g) || [],
    glued = new Set(w.slice(1).map((x, i) => w[i] + x));
  return (text.match(/[A-Za-z]+/g) || []).filter((x) => glued.has(x.toLowerCase()) && !w.includes(x.toLowerCase()));
};
/* the old words, the new ones and the buttons, all in view; when they don't fit, the words win */
function showChange(el, box) {
  if (el.closest("#paper")) return seeLine(el);
  box.scrollIntoView({ block: "nearest" });
  (el.querySelector("ins, mark") || el).scrollIntoView({ block: "nearest" });
}
/* under the line; over the page of a document, which has no room for it */
function placeVerdict(el, box) {
  const table = el.closest(".table");
  if (!table) return el.after(box);
  box.style.top = `${el.getBoundingClientRect().bottom - table.getBoundingClientRect().top + 10}px`;
  table.append(box);
}
async function change(pick, how) {
  $("#bar").hidden = true;
  getSelection().removeAllRanges();
  const { el, range } = pick;
  wholeWords(range);
  const cut = (a, b) => {
    const r = document.createRange();
    r.selectNodeContents(el);
    a ? r.setEnd(...a) : r.setStart(...b);
    return r.toString();
  };
  const before = cut([range.startContainer, range.startOffset]),
    after = cut(null, [range.endContainer, range.endOffset]);
  const context = plain(el),
    del = document.createElement("mark");
  del.append(range.extractContents());
  range.insertNode(del);
  el.contentEditable = "false";
  const passage = plain(del),
    box = document.createElement(el.tagName === "LI" ? "li" : "div");
  box.className = "verdict";
  const scribe = pg("pencil", "keen");
  box.innerHTML = `${scribe}<span role="status">Rewriting the highlighted words <span class="wait"></span></span>`;
  placeVerdict(el, box);
  showChange(el, box);
  const done = (accept) => {
    const ins = $("ins", el),
      old = $("del, mark", el);
    if (accept) {
      old.remove();
      ins.replaceWith(...ins.childNodes);
    } else {
      ins?.remove();
      old.replaceWith(...old.childNodes);
    }
    el.normalize();
    el.contentEditable = "true";
    box.remove();
    if (accept)
      store(
        el,
        /^Make it shorter/.test(how) ? "made it shorter" : /^Say it in plainer/.test(how) ? "made it plainer" : `rewrote it (${how.slice(0, 40)})`,
      );
    el.focus();
  };
  try {
    const lead = before.trim().match(/^[^:]{2,40}:/)?.[0],
      text = trimRepeat(
        (await post({ mode: "edit", passage, before: before.slice(-900), after: after.slice(0, 900), text: how })).replace(lead || /^$/, "").trim(),
        after,
      );
    if (text.trim() === passage.trim()) {
      box.innerHTML = `${scribe}<p>I tried, but I ended up with the same words. Yours stay.</p><div class="row"><button class="btn">Close</button></div>`;
      $("button", box).onclick = () => done(false);
      return;
    }
    const ins = document.createElement("ins");
    ins.innerHTML = bold(text);
    const cut = document.createElement("del");
    cut.append(...del.childNodes);
    del.replaceWith(cut, " ", ins);
    cut.nextSibling.remove();
    if (el.closest(".table")) placeVerdict(el, box); // the line is longer now
    const extra = newFigures(text, context),
      stuck = stuckWords(text, passage);
    box.innerHTML = `${scribe}${extra.length ? `<p class="note bad">This adds a figure that wasn't in your text: ${esc(extra.join(", "))}. Check it.</p>` : stuck.length ? `<p class="note bad">Two words ran together: ${esc(stuck.join(", "))}. Try again, or fix it after.</p>` : `<span>I only touched the highlighted words.</span>`}<div class="row"><button class="btn ${stuck.length ? "" : "go"}" data-v="1">Use this</button><button class="btn" data-v="0">Keep mine</button><button class="btn ${stuck.length ? "go" : "bare"}" data-v="2">Try again</button></div>`;
    $('[data-v="1"]', box).onclick = () => done(true);
    $('[data-v="0"]', box).onclick = () => done(false);
    $('[data-v="2"]', box).onclick = () => {
      const o = $("del", el),
        r = document.createRange();
      $("ins", el).remove();
      const kids = [...o.childNodes];
      o.replaceWith(...kids);
      r.setStartBefore(kids[0]);
      r.setEndAfter(kids.at(-1));
      box.remove();
      change({ el, range: r }, how + " Give a different version.");
    };
    $('[data-v="1"]', box).focus({ preventScroll: true });
    showChange(el, box);
  } catch (e) {
    box.innerHTML = `${scribe}<p>The rewrite didn't work (${esc(e.message)}). Your text is unchanged.</p><div class="row"><button class="btn">Close</button></div>`;
    $("button", box).onclick = () => done(false);
  }
}

/* ---------- the wording of one message ---------- */
/* the words of a message, written or changed by the model; it knows whom it is for and why */
async function reworded(m, how, was) {
  const short = m.kind === "connection",
    me = D.basics,
    context = [
      `What this ${m.kind} to ${m.who} is for: ${m.about}`,
      m.person && `Who they are: ${m.person.title}, ${m.person.company}`,
      m.job && `The job: ${m.job.title} at ${m.job.company}`,
      m.known !== null && "They are already connected.",
      m.post && `What they posted (name something in it):\n${m.post.slice(0, 900)}`,
      "The writer is looking for a job and wants this one. They never offer to refer or hire anybody.",
      `Who is writing: ${me.name}, ${me.label || ""}. ${me.summary || ""}`,
      D.settings.voice && `How they write: ${D.settings.voice.slice(0, 1500)}`,
    ],
    ask =
      (how || "Write the message itself, in first person, plain and friendly, naming the reason.") +
      (short ? ` At most ${noteLimit() - 30} characters.` : " At most 90 words.") +
      " Only the message text, no bold, no dashes between clauses.";
  const text = await post({ mode: "draft", passage: was, context: context.filter(Boolean).join("\n"), text: ask });
  if (!short || text.length <= noteLimit()) return text;
  return post({
    mode: "draft",
    passage: text,
    context: "Keep the same meaning.",
    text: `Shorten this to at most ${noteLimit() - 50} characters. Only the message text.`,
  });
}
async function draft(m, how) {
  const box = $("#msg"),
    was = textOf(m);
  if (!box) return;
  box.disabled = true;
  toast(was ? "Rewriting" : "Writing a draft");
  try {
    const text = await reworded(m, how, was);
    keepText(m.id, was);
    S.text[m.id] = text;
    save("text", S.text);
    route();
    toast("New wording is in.", () => {
      S.text[m.id] = was;
      save("text", S.text);
      route();
    });
  } catch (error) {
    box.disabled = false;
    toast(error.message);
  }
}
const go = (hash) => {
  if (location.hash === hash) route();
  else location.hash = hash;
};
