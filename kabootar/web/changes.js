"use strict";
/* What I changed in the resume of one application, against the person's usual one: line by line, old and new. A line whose facts are
   others (a figure, a title, a company, a date, a skill they never named) is a claim to check, and is said beside Approve. */

/* a resume as lines: [part of the resume, whose it is, the words, whether the whole line is a fact, where it stands in the document] */
function resumeLines(resume) {
  const lines = [],
    put = (part, whose, text, fact = false, path = "") =>
      String(text ?? "").trim() && lines.push({ part, whose, text: String(text).trim(), fact, path });
  const dates = (x) => [x.startDate, x.endDate].filter(Boolean).join(" to ");
  put("Under your name", "", resume.basics?.label, false, "basics.label");
  put("Summary", "", resume.basics?.summary, false, "basics.summary");
  for (const [key, entries] of Object.entries(resume)) {
    if (!Array.isArray(entries)) continue;
    const part = { work: "Work", skills: "Skills", education: "Education", projects: "Projects", certificates: "Certificates" }[key] || cap(key);
    for (const [i, x] of entries.entries()) {
      if (typeof x === "string") {
        put(part, "", x);
        continue;
      }
      const whose = x.name || x.institution || x.title || x.language || "";
      if (key !== "skills")
        put(
          part,
          whose,
          [x.position || x.studyType, x.area, whose, x.issuer || x.publisher, dates(x) || x.date, x.fluency].filter(Boolean).join(", "),
          true,
        );
      for (const [n, word] of (x.keywords || []).entries())
        put(key === "skills" ? "Skills" : part, whose, word, key === "skills", `${key}.${i}.keywords.${n}`);
      for (const name of ["summary", "description"]) put(part, whose, x[name], false, `${key}.${i}.${name}`);
      for (const [n, words] of (x.highlights || []).entries()) put(part, whose, words, false, `${key}.${i}.highlights.${n}`);
    }
  }
  return lines;
}
const bareLine = (text) => text.replace(/\*\*/g, "").replace(/\s+/g, " ").trim();
const wordsIn = (text) =>
  new Set(
    bareLine(text)
      .toLowerCase()
      .match(/[\p{L}\d]+/gu) || [],
  );
function alike(a, b) {
  const x = wordsIn(a),
    y = wordsIn(b),
    both = [...x].filter((w) => y.has(w)).length;
  return both / Math.max(1, Math.min(x.size, y.size));
}
const COUNTED =
  /\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|twenty|thirty|fifty|hundred|thousand|million|lakh|crore|half|double[ds]?|triple[ds]?)\b/gi;
const factsIn = (text) => [...figures(text), ...(text.toLowerCase().match(COUNTED) || [])];

/* [{part, whose, was, now, claim}]: a pair, or only one of them when a line was added or left out */
function resumeChanges(usual, its) {
  const whole = JSON.stringify(usual).replace(/\*\*/g, ""),
    before = resumeLines(usual),
    after = resumeLines(its),
    same = (a, b) => a.part === b.part && bareLine(a.text) === bareLine(b.text);
  const gone = before.filter((a) => !after.some((b) => same(a, b))),
    fresh = after.filter((b) => !before.some((a) => same(a, b)));
  const changes = fresh.map((b) => {
    const near = b.part === "Skills" ? [] : gone.filter((a) => a.part === b.part && a.fact === b.fact && (a.whose === b.whose || b.fact)),
      [best] = near.map((a) => [alike(a.text, b.text), a]).sort((x, y) => y[0] - x[0]),
      was =
        best && best[0] >= 0.4
          ? gone.splice(gone.indexOf(best[1]), 1)[0]
          : ["Summary", "Under your name"].includes(b.part)
            ? gone.splice(gone.indexOf(near[0]), near.length ? 1 : 0)[0]
            : null;
    const known = factsIn(was ? was.text : whole),
      newFact = factsIn(b.text).some((fact) => !known.includes(fact));
    const claim = b.fact ? !(b.part === "Skills" && whole.toLowerCase().includes(b.text.toLowerCase())) : newFact;
    return { part: b.part, whose: b.whose, was: was?.text || "", now: b.text, claim, path: b.path };
  });
  return [...changes, ...gone.map((a) => ({ part: a.part, whose: a.whose, was: a.text, now: "", claim: false }))];
}
/* whether the lines that stayed stand in another order */
function reordered(usual, its) {
  const texts = (resume) => resumeLines(resume).map((line) => `${line.part}: ${bareLine(line.text)}`),
    [a, b] = [texts(usual), texts(its)];
  return a.filter((t) => b.includes(t)).join("\n") !== b.filter((t) => a.includes(t)).join("\n");
}
/* the usual resume this one was made from: of several, the one it differs from least */
function usualFor(its) {
  const own = Object.values(D.docs).filter((doc) => doc.kind === "resume" && !doc.event);
  return own.map((doc) => ({ doc, changes: resumeChanges(doc.data, its) })).sort((a, b) => a.changes.length - b.changes.length)[0];
}
const changesOf = (app) => {
  const doc = D.docs[`app-${app.id}`];
  return doc?.data ? usualFor(doc.data) : null;
};
/* beside the button: what to check, or only that it was tailored */
function changedWords(app) {
  const found = changesOf(app);
  if (!found?.changes.length) return "";
  const claims = found.changes.filter((c) => c.claim).length,
    see = (text) => `<button class="link" data-do="changes" data-id="${app.id}">${text}</button>`;
  return claims
    ? ` <span class="odd">I changed ${claims === 1 ? "a fact" : `${count(claims).toLowerCase()} facts`} in your resume. ${see("Check it")}</span>`
    : ` ${see(`${plural(found.changes.length, "line")} in your resume ${found.changes.length === 1 ? "differs" : "differ"}`)}`;
}

/* the words beside the button follow a correction at once */
function retellChanges(k) {
  const app = itemById(k.replace(/^app-/, ""));
  if (app && $("#gap") && k.startsWith("app-") && !old(app)) $("#gap").innerHTML = gapWords(gaps(app).length) + oddOf(app) + changedWords(app);
}

/* ---------- old and new ---------- */
function changeRow(c, id) {
  const where = [c.part, c.whose].filter(Boolean).join(", ");
  const words =
    c.was && c.now
      ? wordByWord(bareLine(c.was), bareLine(c.now))
      : c.now
        ? `<p><ins>${esc(bareLine(c.now))}</ins></p>`
        : `<p><del>${esc(bareLine(c.was))}</del></p>`;
  return `<li><p class="small soft">${esc(where)}${c.was && c.now ? "" : c.now ? ": new" : ": left out"}</p>${words}${id && c.path ? `<button class="link" data-do="nottrue" data-id="${id}" data-path="${c.path}">${c.was ? "Not true, put the old line back" : "Not true, take it out"}</button>` : ""}</li>`;
}
/* the new line with what is gone struck through where it stood */
function wordByWord(was, now) {
  const a = was.split(" "),
    b = now.split(" "),
    long = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--) long[i][j] = a[i] === b[j] ? long[i + 1][j + 1] + 1 : Math.max(long[i + 1][j], long[i][j + 1]);
  const runs = [];
  const add = (kind, word) => (runs.at(-1)?.[0] === kind ? runs.at(-1)[1].push(word) : runs.push([kind, [word]]));
  let i = 0,
    j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) (add("", a[i++]), j++);
    else if (i < a.length && (j === b.length || long[i + 1][j] >= long[i][j + 1])) add("del", a[i++]);
    else add("ins", b[j++]);
  }
  return `<p>${runs.map(([kind, words]) => (kind ? `<${kind}>${esc(words.join(" "))}</${kind}>` : esc(words.join(" ")))).join(" ")}</p>`;
}
function changesSheet(id) {
  const app = itemById(id),
    { doc, changes } = changesOf(app),
    claims = changes.filter((c) => c.claim),
    rest = changes.filter((c) => !c.claim),
    list = (rows, theirs) => `<ul class="rows changed">${rows.map((c) => changeRow(c, theirs)).join("")}</ul>`;
  sheet(`<div class="stack"><h2 id="sheet-title" tabindex="-1" autofocus>What I changed for ${esc(app.job?.company || "this one")}</h2><p class="soft">Against "${esc(doc.name)}". <ins>New</ins> and <del>gone</del>.${reordered(doc.data, D.docs[`app-${id}`].data) ? " Some lines also stand in another order." : ""}</p>
    ${claims.length ? `<h3>Is this true?</h3>${list(claims, app.id)}` : ""}${rest.length ? `<h3>${claims.length ? "Only the wording" : "The wording"}</h3>${list(rest)}` : ""}
    <div class="row"><button class="btn go" data-do="close">I've read it</button><button class="btn" data-do="fixchanges" data-id="${app.id}">Correct it</button></div></div>`);
}
const CHANGES_DO = {
  nottrue(d) {
    const k = `app-${d.id}`,
      wrong = changesOf(itemById(d.id)).changes.find((c) => c.path === d.path);
    if (!wrong) return changesSheet(d.id);
    let next = wrong.was ? put(docData(k), d.path, wrong.was) : structuredClone(docData(k));
    if (!wrong.was) {
      const [, list, n] = /^(.*)\.(\d+)$/.exec(d.path) || [];
      if (list) at(next, list).splice(+n, 1);
      else next = put(next, d.path, "");
    }
    keep(k, next, "You put a line right");
    if (location.hash === `#/approve/${d.id}`) approve(d.id);
    if (changesOf(itemById(d.id)).changes.length) changesSheet(d.id);
    else close();
    toast(wrong.was ? "The old line is back." : "It's out.");
  },
  changes: (d) => changesSheet(d.id),
  fixchanges(d) {
    const first = changesOf(itemById(d.id)).changes.find((c) => c.claim && c.path);
    close();
    S.tab = "resume";
    S.show = "write";
    if (location.hash === `#/approve/${d.id}`) approve(d.id);
    else go(`#/approve/${d.id}`);
    const path = first?.path.replace(/(keywords)\.\d+$/, "$1"); // the skills of a group stand in one line
    if (path) setTimeout(() => $(`.blk[data-p="${path}"]`)?.scrollIntoView({ block: "center" }), 300);
  },
};
