"use strict";
/* The page of a document, typed in where it stands: the person's own design, filled by the server (kabootar/paper.py), with the fonts of
   the PDF. A design that isn't made of HTML is shown as pictures of its PDF, and a tapped line opens in a box of its own; on a phone every
   line does, large and at the bottom. */
const PAPER = {}; // document -> {html, css, size, margin, drawn: the words in it} or {pdf: true}
const labelOf = (place) => {
  const [part, i, key, n] = place.split("."),
    names = {
      position: "Job title",
      name: "Name",
      location: "Place",
      description: "What it is",
      keywords: "Skills, with commas",
      studyType: "Degree",
      area: "Subject",
      institution: "School",
      issuer: "From",
      summary: "Note",
    };
  if (part === "p") return `Paragraph ${+i + 1}`;
  if (part === "basics") return { summary: "Summary", label: "Headline", location: "City", profiles: "Link" }[i] || cap(i);
  const whose = at(docData(DOC), `${part}.${i}.name`) || at(docData(DOC), `${part}.${i}.institution`) || "";
  return key === "highlights" ? `${whose}, bullet ${+n + 1}` : `${names[key] || cap(key || "")}${whose && key !== "name" ? `, ${whose}` : ""}`;
};
/* the design's own rules, for the page only: a rule for "h1" becomes one for "#paper h1", which none of the app's rules can beat */
function onlyHere(css) {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(css.replace(/@import[^;]+;/g, ""));
  const near = (selector) =>
    selector
      .split(/,(?![^(]*\))/)
      .map((one) => (/^\s*(html|body|:root)\b/.test(one) ? one.replace(/^\s*(html\s+body|html|body|:root)/, "#paper") : `#paper ${one.trim()}`))
      .join(", ");
  const walk = (rules) =>
    [...rules]
      .map((rule) =>
        rule.selectorText && rule.style
          ? `${near(rule.selectorText)} { ${rule.style.cssText} }`
          : rule instanceof CSSMediaRule
            ? /print|all/.test(rule.conditionText)
              ? walk(rule.cssRules)
              : ""
            : rule instanceof CSSFontFaceRule
              ? rule.cssText
              : "",
      )
      .join("\n");
  return walk(sheet.cssRules);
}
/* the page on screen shows the document as it is now: not while a change of the bot still has to be drawn */
const isDrawn = (k) => !!PAPER[k]?.drawn && PAPER[k].drawn === JSON.stringify([D.docs[k].look, docData(k)]);
async function drawPaper(focus) {
  const k = DOC,
    doc = D.docs[k],
    words = JSON.stringify([doc.look, doc.data]);
  if (!$("#paper")) return;
  if (PAPER[k]?.drawn !== words) {
    const asked = (drawPaper.asked = {});
    try {
      const got = await api("doc/page", { id: k, data: doc.data });
      if (drawPaper.asked !== asked) return; // a newer one is on its way
      flushTyping(); // what was typed while the server drew
      if (!got.pdf && JSON.stringify([doc.look, docData(k)]) !== words) return drawPaper(focus);
      PAPER[k] = got.pdf ? got : { ...got, drawn: words };
    } catch (error) {
      if (DOC === k && $("#paper") && !PAPER[k]) $("#paper").innerHTML = `<p class="nopage">I couldn't draw this one: ${esc(error.message)}</p>`;
      return;
    }
    if (DOC !== k) return;
    if (PAPER[k].pdf) return remount(); // pictures of the PDF instead
    fillPaper(k);
  } else if (!$("#paper").firstChild) fillPaper(k);
  fitSheet();
  if (focus) SMALL() ? openLine(focus) : intoLine(focus);
  countPages(k);
}
/* the same document again, where it stands */
const remount = () => ($("#embed") ? mountDoc(DOC, $("#embed")) : mountDoc(DOC, $("#main"), true));
function fillPaper(k) {
  const paper = $("#paper"),
    { html, css, size, margin } = PAPER[k],
    typing_ = document.activeElement?.closest?.("#paper .blk"),
    caret = typing_ && caretIn(typing_),
    letters = caret && plain(rangeTo(typing_, caret)).replace(/\*\*/g, "").length;
  paper.innerHTML = html;
  deskWatch.disconnect();
  deskWatch.observe($(".desktop"));
  let style = $("#paperstyle");
  if (!style) document.head.append((style = Object.assign(document.createElement("style"), { id: "paperstyle" })));
  const own = `#paper, #paper * { all: revert; } #paper { display: block; position: relative; box-sizing: border-box; ${onlyHereReset(size, margin)} }\n${onlyHere(css)}\n#paper { width: ${size[0]}px !important; min-height: ${size[1]}px; padding: ${margin.map((n) => `${n}px`).join(" ")} !important; box-sizing: border-box !important; }`;
  if (style._css !== own) style.textContent = style._css = own;
  for (const el of $$("[data-p]", paper)) {
    const place = el.dataset.p;
    el.dataset.doc = k;
    if (!el.classList.contains("blk")) {
      Object.assign(el, { tabIndex: 0, role: "button", title: el.classList.contains("when") ? "Change the dates" : "Change the link" });
      continue;
    }
    el.setAttribute("aria-label", labelOf(place));
    if (SMALL()) continue;
    Object.assign(el, { contentEditable: "true", spellcheck: true, role: "textbox" });
  }
  const again = typing_ && $(`.blk[data-p="${typing_.dataset.p}"]`, paper);
  if (again && !SMALL()) caretTo(again, letters || 0); // they go on typing where they were
}
const onlyHereReset = () =>
  "background: #fff; color: #000; font: 16px/normal 'Times New Roman', serif; text-align: left; letter-spacing: normal; color-scheme: light;";
function intoLine(place) {
  const el = $(`#paper .blk[data-p="${place}"]`);
  if (!el) return openLine(place);
  el.focus({ preventScroll: true });
  getSelection().selectAllChildren(el);
  getSelection().collapseToEnd();
  seeLine(el);
}
/* the page keeps its real size and is only shown smaller, so what is on screen is what is printed */
function fitSheet() {
  if ($("#paper ins")) return; // both wordings stand there: not a page to measure
  const desk = $(".desktop"),
    paper = $("#paper");
  if (!paper?.firstChild || !PAPER[DOC]?.size) return;
  const { size, margin } = PAPER[DOC],
    small = Math.min(1.25, (desk.clientWidth - (SMALL() ? 0 : 28)) / size[0]);
  paper.style.transform = `scale(${small})`; // not "zoom": Safari makes small letters bigger with that
  paper.parentElement.style.cssText = `width:${size[0] * small}px;height:${paper.offsetHeight * small}px`;
  const top = paper.getBoundingClientRect().top,
    last = Math.max(0, ...[...paper.children].map((el) => (el.getBoundingClientRect().bottom - top) / small)), // to a part of a pixel, as the printer sees it
    left = size[1] - margin[2] - last,
    fold = $(".fold");
  fold.hidden = left >= 0;
  fold.style.top = `${(size[1] - margin[2]) * small}px`;
  Object.assign(PAPER[DOC], { left });
  sayFit();
}
function sayFit() {
  const say = $(".onepage"),
    { left, pages } = PAPER[DOC] || {};
  if (!say || left === undefined) return;
  const over = left < 0;
  say.classList.toggle("over", over);
  say.textContent = over
    ? `${plural(Math.ceil(-left / 15), "line")} over${SMALL() ? "" : " one page"}`
    : `Fits one page${left > 60 ? `, ${((left / 96) * 2.54).toFixed(1)} cm left` : ""}`;
  if (pages > 1 && !over) ((say.textContent = `The PDF has ${pages} pages`), say.classList.add("over"));
}
/* the PDF itself has the last word on how many pages it is: asked when the hands are still */
function countPages(k) {
  clearTimeout(countPages.soon);
  countPages.soon = setTimeout(async () => {
    const doc = D.docs[k];
    if (DOC !== k || !$("#paper") || doc.saving) return;
    if (PDF[k]?.rev !== doc.rev) PDF[k] = await api("doc/show", { id: k }).catch(() => PDF[k]);
    if (DOC !== k || !PDF[k] || !PAPER[k]) return;
    PAPER[k].pages = PDF[k].pages.length;
    sayFit();
  }, 2500);
}
/* only the desk moves, never the window around it */
function seeLine(el) {
  const desk = el?.closest(".desktop");
  if (!desk) return el?.scrollIntoView({ block: "center" });
  const box = el.getBoundingClientRect(),
    frame = desk.getBoundingClientRect();
  if (desk.scrollHeight <= desk.clientHeight + 2) return el.scrollIntoView({ block: "nearest" });
  if (box.top < frame.top + 40 || box.bottom > frame.bottom - 120)
    desk.scrollBy({ top: box.top - frame.top - desk.clientHeight * 0.35, behavior: CALM.matches ? "auto" : "smooth" });
}
/* the same text elsewhere on screen (the page, a field beside it, the box at the bottom) says the same */
function sameWords_(from, asDrawn) {
  const k = from.dataset.doc;
  for (const el of $$(`.blk[data-p="${from.dataset.p}"]`))
    if (el !== from && el.dataset.doc === k && !$("ins, mark", el)) el.innerHTML = bold([at(docData(k), el.dataset.p)].flat().join(", "));
  if (PAPER[k] && !PAPER[k].pdf && $("#paper")) {
    if (asDrawn && $(`#paper .blk[data-p="${from.dataset.p}"]`)) PAPER[k].drawn = JSON.stringify([D.docs[k].look, docData(k)]);
    fitSheet();
  }
  if (openForm()?.app.id === D.docs[k]?.event) paintRun();
}
document.addEventListener("input", (e) => {
  if (!e.target.classList?.contains("blk")) return;
  if (e.target.closest("#paper")) return fitSheet();
  const there = e.target.closest("#oneline") && $(`#paper .blk[data-p="${e.target.dataset.p}"]`);
  if (there) ((there.innerHTML = bold(plain(e.target))), fitSheet());
});

/* ---------- one line, large, at the bottom: on a phone, and for a design that is only a picture ---------- */
function openLine(place) {
  $("#oneline")?.remove();
  $("#paper .on")?.classList.remove("on");
  if (!place) return fitSheet();
  const there = $(`#paper .blk[data-p="${place}"]`),
    name = labelOf(place),
    isList = /(highlights|^p)\.\d+$/.test(place),
    el = Object.assign(document.createElement("section"), { id: "oneline", className: "card" }),
    tool = (does, words) => `<button class="btn" data-paper="${does}">${words}</button>`;
  there?.classList.add("on");
  el.setAttribute("aria-label", "Change this line");
  el.innerHTML = `<header><b>${esc(name)}</b><button class="btn go" data-paper="done">Done</button></header>
    <div class="one">${blk(place, at(docData(DOC), place) ?? "", name, "div")}</div>
    <div class="row">${tool("shorter", "Shorter")}${tool("plainer", "Plainer")}${tool("tell", "Change it...")}${isList ? tool("add", "Add one below") + tool("gone", "Remove") : ""}</div>`;
  document.body.append(el);
  const line = $(".blk", el);
  line.dataset.doc = DOC;
  line.focus();
  getSelection().selectAllChildren(line);
  getSelection().collapseToEnd();
  if (there) seeLine(there);
}
/* ---------- Enter and Backspace: a line is cut in two or joined to the one above, at once, without asking the server for the page ---------- */
const lineAt = (place) => [place.replace(/\.\d+$/, ""), +place.split(".").at(-1)];
const rangeTo = (el, caret) => {
  const range = document.createRange();
  range.selectNodeContents(el);
  range.setEnd(caret.startContainer, caret.startOffset);
  return range.cloneContents();
};
const partOf = (el, from, to) => {
  const range = document.createRange();
  range.selectNodeContents(el);
  if (from) range.setStart(from.endContainer, from.endOffset);
  if (to) range.setEnd(to.startContainer, to.startOffset);
  return tidy(plain(range.cloneContents()));
};
const caretIn = (el) => {
  const chosen = getSelection();
  return chosen.rangeCount && el.contains(chosen.anchorNode) ? chosen.getRangeAt(0) : null;
};
const atStart = (el) => {
  const caret = caretIn(el);
  return !el.textContent || (caret?.collapsed && !partOf(el, null, caret));
};
/* the caret after so many letters of a line */
function caretTo(el, letters) {
  const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node = walk.nextNode();
  while (node && letters > node.length) ((letters -= node.length), (node = walk.nextNode()));
  el.focus({ preventScroll: true });
  node ? getSelection().collapse(node, letters) : getSelection().collapse(el, 0);
}
function splitLine(el) {
  const caret = caretIn(el),
    [list, n] = lineAt(el.dataset.p),
    [head, tail] = caret ? [partOf(el, null, caret).trimEnd(), partOf(el, caret, null).trimStart()] : [tidy(plain(el)), ""];
  newLines(el, list, "Added a line", (lines) => lines.splice(n, 1, head, tail), n + 1, 0);
}
function joinLine(el) {
  const [list, n] = lineAt(el.dataset.p),
    lines = at(docData(DOC), list);
  const words = tidy(plain(el)),
    above = lines[n - 1] && (words && !/\s$/.test(lines[n - 1]) ? `${lines[n - 1]} ` : lines[n - 1]);
  if (n > 0)
    newLines(
      el,
      list,
      words ? "Joined two lines" : "Removed a line",
      (all) => all.splice(n - 1, 2, above + words),
      n - 1,
      above.replace(/\*\*/g, "").length,
    );
  else if (!el.textContent && lines.length > 1) newLines(el, list, "Removed a line", (all) => all.splice(0, 1), 0, 0);
  return n > 0 || !el.textContent; // the first line with words in it: nothing to join it to
}
function newLines(el, list, why, change, to, letters) {
  const k = DOC,
    place = `${list}.${to}`,
    onPaper = !!el.closest("#paper"),
    large = !!el.closest("#oneline");
  clearTimeout(el._t);
  el._t = 0; // its words are taken along here
  flushTyping();
  const inStep = isDrawn(k),
    next = structuredClone(docData(k)),
    lines = at(next, list);
  change(lines);
  const units = $$(`#paper .blk[data-p^="${list}."]`).map((line) => line.closest("li, p"));
  if (!inStep || !units.length || units.some((unit) => !unit || $$("[data-p]", unit).length > 1)) {
    changeParts(k, why, (d) => at(d, list).splice(0, Infinity, ...lines), place);
    return;
  }
  keep(k, next, why);
  while (units.length < lines.length) {
    const more = units.at(-1).cloneNode(true);
    units.at(-1).after(more);
    units.push(more);
  }
  while (units.length > lines.length) units.pop().remove();
  units.forEach((unit, i) => {
    const line = $(".blk", unit);
    line.dataset.p = `${list}.${i}`;
    line.setAttribute("aria-label", labelOf(line.dataset.p));
    if (plain(line) !== lines[i]) line.innerHTML = bold(lines[i]);
  });
  PAPER[k].drawn = JSON.stringify([D.docs[k].look, next]);
  if ($(".write > .in")) $(".write > .in").innerHTML = writeSide(k);
  $$(".write .blk").forEach((b) => (b.dataset.doc = k));
  $$('[data-do="undo"]').forEach((b) => (b.disabled = false));
  if (large) openLine(place);
  const line = onPaper ? $(`#paper .blk[data-p="${place}"]`) : large ? $("#oneline .blk") : $(`.write .blk[data-p="${place}"]`);
  if (line) (caretTo(line, letters), seeLine(line));
  fitSheet();
  countPages(k);
}
const wholeLine = (how) => {
  const el = $("#oneline .blk"),
    range = document.createRange();
  if ($("ins", el)) return;
  range.selectNodeContents(el);
  change({ el, range, text: el.textContent }, how);
};
addEventListener("hashchange", () => openLine());
/* the desk gets wider or narrower: the window, the canvas's edge, a page that is still being laid out */
const deskWatch = new ResizeObserver(([{ target }]) => target._wide !== target.clientWidth && ((target._wide = target.clientWidth), fitSheet()));

/* ---------- dates and links: two fields and one, because the page shows them in another form ---------- */
function whenSheet(place) {
  const one = at(docData(DOC), place),
    field = (id, name, value) =>
      `<label class="q"><span>${name}</span><input type="text" id="${id}" value="${esc(value || "")}" placeholder="2024-06" inputmode="numeric"></label>`;
  sheet(`<form class="stack"><h2 id="sheet-title">${esc(one.name || one.institution || "Dates")}</h2><p class="soft">Year and month, or only the year. No end means until today.</p>${field("from1", "From", one.startDate)}${field("to1", "Until", one.endDate)}
    <p class="small" id="whensay" role="status"></p><div class="row"><button class="btn go">Save</button><button type="button" class="btn" data-do="close">Close</button></div></form>`);
  $("#sheet form").onsubmit = (e) => {
    e.preventDefault();
    const [from, to] = [$("#from1").value.trim(), $("#to1").value.trim()];
    if (![from, to].every((text) => /^((19|20)\d\d(-(0[1-9]|1[0-2]))?)?$/.test(text))) return ($("#whensay").textContent = "Like 2024-06, or 2024.");
    close();
    keep(DOC, put(put(docData(DOC), `${place}.startDate`, from), `${place}.endDate`, to), "You changed the dates");
    drawPage();
  };
}
function linkSheet(place) {
  askName("The link", at(docData(DOC), place) || "", async (text) => {
    keep(DOC, put(docData(DOC), place, text), "You changed a link");
    drawPage();
  });
}

/* ---------- what I changed, one by one ---------- */
/* a letter as lines, a resume as in changes.js */
function editsOf(k) {
  const doc = D.docs[k],
    last = doc?.past.at(-1);
  if (last?.why !== "I changed it" || (local("botseen")?.[k] || 0) >= last.at) return [];
  if (doc.kind !== "letter") return resumeChanges(last.data, doc.data);
  const [was, now] = [last.data.p, doc.data.p];
  return Array.from({ length: Math.max(was.length, now.length) }, (_, i) => ({
    part: `Paragraph ${i + 1}`,
    whose: "",
    was: was[i] || "",
    now: now[i] || "",
    path: `p.${i}`,
  })).filter((c) => c.was !== c.now);
}
const editsHtml = (k) => {
  const list = editsOf(k);
  if (!list.length) return "";
  const row = (c, i) =>
    `<li><b>${esc([c.part, c.whose].filter(Boolean).join(", "))}</b>${c.claim ? ` <span class="odd small">A new fact. Is it true?</span>` : ""}${c.was && c.now ? wordByWord(bareLine(c.was), bareLine(c.now)) : c.now ? `<p><ins>${esc(bareLine(c.now))}</ins></p>` : `<p><del>${esc(bareLine(c.was))}</del></p>`}
      <div class="row">${c.path ? `<button class="link" data-paper="unedit" data-k="${k}" data-i="${i}">Undo this one</button><button class="link" data-paper="see" data-k="${k}" data-i="${i}">Show me</button>` : ""}</div></li>`;
  return `<header>${pg("pencil")}<b>I changed ${list.length === 1 ? "one line" : `${count(list.length).toLowerCase()} lines`}</b><span class="row"><button class="btn go" data-paper="keepall" data-k="${k}">Keep ${list.length === 1 ? "it" : "them"}</button><button class="btn" data-paper="undoall" data-k="${k}">Undo ${list.length === 1 ? "it" : "all"}</button></span></header><ul>${list.map(row).join("")}</ul>`;
};
function paintEdits() {
  const box = $(".sheetwrap .editsin"),
    html = box && DOC ? editsHtml(DOC) : "";
  if (box) Object.assign(box, { innerHTML: html, hidden: !html });
  for (const { path } of html ? editsOf(DOC) : []) $(`#paper [data-p="${path?.replace(/(keywords)\.\d+$/, "$1")}"]`)?.classList.add("mine");
}
const seenEdits = (k) => {
  try {
    localStorage.setItem("kb.botseen", JSON.stringify({ ...local("botseen"), [k]: D.docs[k].past.at(-1).at }));
  } catch {
    /* a private window */
  }
  $$("#paper .mine").forEach((el) => el.classList.remove("mine"));
  paintEdits();
  painted();
};
const PAPERDO = {
  fields(d, b) {
    flushTyping();
    if (b.tagName === "A") return void (S.show = "write");
    S.show = S.show === "write" ? "page" : "write";
    remount();
  },
  done: () => (flushTyping(), openLine()),
  shorter: () => wholeLine("Make it shorter. Keep every fact and number."),
  plainer: () => wholeLine("Say it in plainer words. Keep every fact and number."),
  tell: () => askSheet("Change this line", $("#oneline .blk").textContent, wholeLine),
  add() {
    const place = $("#oneline .blk").dataset.p;
    flushTyping();
    addLine(DOC, place.replace(/\.\d+$/, ""), +place.split(".").at(-1));
  },
  gone() {
    const k = DOC,
      place = $("#oneline .blk").dataset.p;
    openLine();
    dropLine(k, place, true);
    toast("Removed.", () => undoDoc(k), "Undo", true);
  },
  keepall: (d) => seenEdits(d.k),
  async undoall(d) {
    await undoDoc(d.k);
    seenEdits(d.k);
    toast("Undone. Your version is back.");
  },
  /* one of my changes back to their words; the others stay */
  unedit(d) {
    const c = editsOf(d.k)[+d.i],
      doc = D.docs[d.k],
      last = doc.past.at(-1);
    let next = c.was ? put(doc.data, c.path, c.was) : structuredClone(doc.data);
    if (!c.was) {
      const [, list, n] = /^(.*)\.(\d+)$/.exec(c.path) || [];
      if (list) at(next, list).splice(+n, 1);
      else next = put(next, c.path, "");
    }
    keep(d.k, next, "You took one of my changes back");
    /* what is left of my change stays on the list */
    doc.past = [...doc.past.filter((one) => one !== last), last];
    if (DOC === d.k) drawPage();
    paintEdits();
    painted();
  },
  see(d) {
    const place = editsOf(d.k)[+d.i].path.replace(/(keywords)\.\d+$/, "$1"),
      show = () => {
        const el = $(`#paper [data-p="${place}"]`);
        seeLine(el);
        el?.classList.add("mine");
      };
    if (DOC === d.k && $("#paper")) return show();
    WIDE() ? openCanvas(`#/docs/${d.k}`) : go(`#/docs/${d.k}`);
    setTimeout(show, 900);
  },
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-paper]");
  if (b) return Promise.resolve(PAPERDO[b.dataset.paper](b.dataset, b)).catch((error) => toast(error.message));
  const el = e.target.closest("#paper [data-p]");
  if (!el) return;
  if (el.classList.contains("when")) return whenSheet(el.dataset.p);
  if (el.classList.contains("link")) return linkSheet(el.dataset.p);
  if (SMALL()) (flushTyping(), openLine(el.dataset.p));
});
