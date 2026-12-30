"use strict";
/* Their browser as it moves (kabootar/watch.py): its pictures, and what stands in the form on its page. From that comes one card, the same
   beside the chat and above the picture: what is being filled in, what only they know, and when it is ready for their Submit. */
const Watch = {
  line: null,
  how: "", // "all": with pictures, "still": only what the page says, "": nobody looks
  page: null, // {url, title, tab, tabs, bot, held, box, form}
  size: null, // {width, height} of the page in the picture
  drawn: null,
  none: false, // this server has no such line: pictures are asked for one by one (watchSite)
};
function followBrowser() {
  const busy = Talk.browser?.bot || Talk.browser?.held || Browse.filling,
    how = Watch.none || KB.me.state === "new" || document.hidden ? "" : $(".screen") ? "all" : chatting() && busy ? "still" : "";
  if (how === Watch.how && Watch.line) return;
  Watch.line?.close();
  Object.assign(Watch, { line: null, how });
  if (!how) return;
  const line = (Watch.line = new EventSource(`/api/watch${how === "still" ? "?still=1" : ""}`));
  line.onmessage = (e) => {
    const said = JSON.parse(e.data);
    if (said.at === "picture") return void drawShot(said);
    if (said.at === "none") {
      Watch.page = null;
      if (!said.why) ((Watch.none = true), line.close(), $(".screen") && watchSite());
      else if ($(".screen .empty")) $(".screen .empty").textContent = "Your browser is starting. A few seconds.";
      return;
    }
    Watch.page = said;
    Object.assign(Talk.browser ?? (Talk.browser = {}), {
      bot: said.bot,
      held: said.held,
      url: said.url,
      ...(said.ago === null ? {} : { ago: said.ago }),
      doing: said.doing,
    });
    paintBrowser(said);
    paintRun();
  };
  line.onerror = () => line.readyState === EventSource.CLOSED && Watch.line === line && (Watch.line = null); // opened again by the next listen()
}

/* ---------- the picture ---------- */
/* decoded before it is shown, so nothing flickers; a newer one that was faster wins */
async function drawShot(shot) {
  Watch.drawn = shot;
  const picture = new Image();
  picture.src = `data:image/jpeg;base64,${shot.picture}`;
  await picture.decode().catch(() => {});
  const screen = $(".screen");
  if (!screen || !picture.naturalWidth || Watch.drawn !== shot) return;
  let pic = $(".pic", screen);
  if (!pic) {
    screen.innerHTML = `<div class="pic"><canvas role="img" aria-label="What your browser shows. Tap to click."></canvas><span class="there" hidden><b></b></span></div>`;
    pic = $(".pic", screen);
  }
  const canvas = $("canvas", pic);
  if (canvas.width !== picture.naturalWidth || canvas.height !== picture.naturalHeight)
    Object.assign(canvas, { width: picture.naturalWidth, height: picture.naturalHeight });
  canvas.getContext("2d").drawImage(picture, 0, 0);
  Watch.size = { width: shot.width, height: shot.height, top: shot.top || 0 };
  if (!Site.centred) ((Site.centred = true), enlarge(screen));
  paintThere();
}
/* the box the bot is in, and where its answer comes from */
function paintThere() {
  const el = $(".there"),
    box = Watch.page?.box,
    now = openForm();
  if (!el || !Watch.size) return;
  const on = box && atWork() && Watch.page.tab === Watch.page.bot;
  el.hidden = !on;
  if (!on) return;
  const { width, height } = Watch.size,
    field = now?.app && fieldFor(now.app, box.q);
  const y = box.y + (box.top ?? 0) - (box.top === undefined ? 0 : Watch.size.top); // the page may have moved since it was read
  el.style.cssText = `left:${(100 * box.x) / width}%;top:${(100 * y) / height}%;width:${(100 * box.w) / width}%;height:${(100 * box.h) / height}%`;
  el.classList.toggle("low", y < 40);
  $("b", el).textContent = /resume|cv\b/i.test(box.q) ? "the one we made for this job" : sourceOf(now?.app, field);
  $("b", el).hidden = !$("b", el).textContent;
  const screen = $(".screen");
  if (Site.big && Watch.box !== box.q) {
    Watch.box = box.q; // a phone shows part of the page: that part
    const pic = $(".pic", screen);
    screen.scrollTo({
      left: ((box.x + box.w / 2) / width) * pic.offsetWidth - screen.clientWidth / 2,
      top: ((box.y + box.h / 2) / height) * pic.offsetHeight - screen.clientHeight / 2,
      behavior: CALM.matches ? "auto" : "smooth",
    });
  }
}

/* ---------- the application whose form it is ---------- */
const words_ = (text) =>
  (text || "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
/* is this page of theirs the page of that posting, or one below it (.../apply)? The number of the job often stands behind the "?" */
function samePosting(page, posting) {
  let here, there;
  try {
    [here, there] = [new URL(page), new URL(posting)];
  } catch {
    return false;
  }
  const path = (url) => url.pathname.replace(/\/+$/, ""),
    noise = /^(utm_.*|source|src|ref|referrer|gh_src|lever-.*|trk.*|refid|trackingid|lang|locale|from)$/i,
    asks = [...there.searchParams].filter(([name]) => !noise.test(name));
  if (here.host.replace(/^www\./, "") !== there.host.replace(/^www\./, "")) return false;
  if (path(here) !== path(there) && !path(here).startsWith(`${path(there)}/`)) return false;
  return (path(there).length > 1 || asks.length > 0) && asks.every(([name, value]) => here.searchParams.get(name) === value);
}
/* the field of the application that a question on the page stands for */
function fieldFor(app, q) {
  const asked = words_(q);
  return (
    app.form.find((field) => words_(field.q) === asked) ||
    (asked.length > 3
      ? app.form.find((field) => words_(field.q).length > 3 && (words_(field.q).includes(asked) || asked.includes(words_(field.q))))
      : undefined)
  );
}
function sourceOf(app, field) {
  if (!field) return "";
  if (S.form[`${app.id}:${field.id}`] !== undefined) return "your own words";
  return (
    { "Your resume": "from your resume", "I wrote this": "I wrote this one", "Your saved answers": "from your saved answers" }[field.from] ||
    (field.from ? cut(field.from, 40) : "")
  );
}
function sameAnswer(there, mine) {
  const [a, b] = [words_(there), words_(mine)],
    digits = (text) => text.replace(/\D/g, "");
  return (
    a === b ||
    (b.length > 1 && a.includes(b) && a.length < 80) ||
    (a.length > 1 && b.includes(a) && b.length < 80) ||
    (digits(a).length > 6 && (digits(a).endsWith(digits(b)) || digits(b).endsWith(digits(a))))
  );
}
/* found by the address of the page, and only when that leaves no doubt: the yes goes to what this names. A form of several pages stays the
   one I was asked to fill in while I work in that tab, or the only one that goes to this site. */
function runApp() {
  const page = Watch.page,
    host = /^https?:/.test(page?.url || "") ? new URL(page.url).host : "";
  if (!host) return Browse.filling ? itemById(Browse.filling) : null;
  const mine = everyItem().filter((x) => isApp(x) && ["proposed", "approved"].includes(x.state)),
    to = (x) => [x.goesTo, x.job?.url].filter(Boolean),
    found = mine.filter((x) => to(x).some((url) => samePosting(page.url, url))),
    asked = mine.find((x) => x.id === Browse.filling);
  if (found.length)
    return found.length === 1 ? (Browse.run = { id: found[0].id, host, tab: page.tab }) && found[0] : found.includes(asked) ? asked : null;
  if (asked && page.tab === page.bot) return asked;
  const here = mine.filter((x) => to(x).some((url) => url.includes(`//${host}/`)));
  return Browse.run?.host === host && Browse.run.tab === page.tab && here.length < 2 ? itemById(Browse.run.id) : null;
}
const atWork = () => botBrowses() && (Talk.busy || !!Live.now || !!Talk.browser.doing);
/* how it stands with the form: {app, state, all, done, lacks, odd}, or null when no form of an application is open */
function openForm() {
  const page = Watch.page,
    app = page && runApp();
  if (!app) return null;
  const fields = page.form.fields,
    all = fields.filter((field) => field.must),
    lacks = all.filter((field) => !field.v),
    done = fields.filter((field) => field.v).length,
    odd = fields
      .map((field) => ({ ...field, mine: fieldFor(app, field.q) }))
      .filter(
        ({ v, mine, kind }) => v && !["file", "secret"].includes(kind) && mine && answer(app, mine) && !sameAnswer(v, String(answer(app, mine))),
      );
  const state = LOOKS_SENT.test(`${page.title} ${page.url}`)
    ? "sent"
    : page.held
      ? "yours"
      : app.state === "approved"
        ? "sending"
        : atWork()
          ? fields.length
            ? "filling"
            : "opening"
          : !fields.length
            ? "waits"
            : !Browse.ran.has(app.id) && done < fields.length / 2
              ? "open"
              : lacks.length
                ? "asks"
                : page.form.send
                  ? "ready"
                  : "next";
  if (state === "filling") Browse.ran.add(app.id);
  return { app, state, all, lacks, done, odd, fields, older: olderFile(app, fields) };
}
/* the resume on the page is the one from before the last change: only noticed while this page is open; the bot attaches the approved one before Submit anyway */
function olderFile(app, fields) {
  const now = D.docs[`app-${app.id}`]?.rev,
    file = fields.find((field) => field.kind === "file" && !/letter/i.test(field.q));
  if (!file?.v || (atWork() && Watch.page.box?.q === file.q)) delete Browse.attached[app.id];
  else Browse.attached[app.id] ??= now;
  return !!file?.v && !!now && Browse.attached[app.id] !== now;
}

/* ---------- the card ---------- */
const lowFirst = (text) => (/^[A-Z][a-z' ]/.test(text) ? text[0].toLowerCase() + text.slice(1) : text);
/* [bird, what is happening, more about it] */
function runWords({ app, state, all, lacks, done, odd }) {
  const host = whereBot(),
    box = Watch.page.box?.q,
    of = all.length ? `${all.length - lacks.length} of ${all.length} needed answers are in, on ${host}` : `${plural(done, "answer")} in, on ${host}`,
    changed = Browse.changed?.length ? `You changed ${andList(Browse.changed.map((one) => lowFirst(cut(one.q, 40))))}. Yours stands.` : "";
  return {
    opening: ["look", "Opening the form", host],
    waits: ["look", "This page has no form yet", host],
    open: ["look", `The form of ${app.job?.company || nameOf(app)}`, "I can fill it in while you watch, or you do it yourself"],
    filling: [
      "pencil",
      !box ? "Filling in the form" : /resume|cv\b/i.test(box) ? "Attaching your resume" : `Filling in: ${cut(box, 60)}`,
      changed || of,
    ],
    asks: [
      "look",
      lacks.length === 1 ? "One thing only you know" : `${cap(count(lacks.length))} things only you know`,
      "Answer here, or type it into the form yourself",
    ],
    yours: ["chai", "It's all yours. My wings are folded.", "I can't touch the page until you give it back"],
    ready: [
      "letter",
      "Filled in. Nothing is sent.",
      `${titleOf(app)}${app.job?.company ? `, ${app.job.company}` : ""}. ${odd.length ? "Look at this before you say yes" : changed || `${plural(done, "answer")} on the page, and they match yours`}`,
    ],
    next: ["read", "This page is filled in", `There is another one after it. ${of}`],
    sending: ["letter", app.started ? "Pressing Submit" : canCallBack(app) ? "It leaves in a moment" : "Next in line", "Because you said so"],
    sent: [
      "fly",
      app.state === "done" ? "It arrived" : "Their page says it was received",
      app.state === "done" ? app.seen || "" : app.state === "approved" ? "I'm writing it down" : cut(Watch.page.title, 80),
    ],
  }[state];
}
function runButtons(now, card) {
  const b = (does, name, cls = "") => `<button class="btn ${cls}" data-run="${does}">${name}</button>`,
    watch = card && !$(".screen") ? b("watch", "Watch") : "",
    { app } = now;
  return {
    opening: watch + b("take", "Take over"),
    waits: watch + b("fill", "Fill it in", "go"),
    open: b("fill", "Fill it in for me", "go") + b("myself", "I'll do it") + watch,
    filling: watch + b("take", "Take over", "go") + b("stop", "Stop"),
    asks: (card ? b("answers", "Put these in", "go") : b("chat", "Answer in our chat", "go")) + watch,
    yours: b("back", "Give it back", "go") + watch,
    ready: b("submit", "Submit it for me", "go") + b("myself", "I'll press it") + (card ? b("resume", "See the resume", "bare") : "") + watch,
    next: b("on", "Go on", "go") + b("take", "Take over") + watch,
    sending: watch + (canCallBack(app) ? b("call", "Call it back") : ""),
    sent: app.state !== "proposed" ? watch : b("sent", "Yes, it was sent", "go") + watch,
  }[now.state];
}
const runHead = (now, card) => {
  const [bird, title, more] = runWords(now);
  return `<div class="runhead">${pg(bird)}<div><b>${esc(title)}</b><span class="small soft">${esc(!card && now.state === "asks" ? "Type them into the form, or answer in our chat" : more)}</span></div></div>`;
};
const typedFor = (now, field) =>
  Browse.typed[`${now.app.id}:${field.q}`] ?? String((fieldFor(now.app, field.q) && answer(now.app, fieldFor(now.app, field.q))) || "");
function askBox(now, field) {
  if (field.kind === "secret")
    return `<fieldset><legend>${esc(field.q)}</legend><p class="small">Type this one into the page itself. It never goes through our chat.</p></fieldset>`;
  const options =
      fieldFor(now.app, field.q)?.options || (EACH_TIME.test(field.q) && /notice/i.test(field.q) ? ["15 days", "30 days", "60 days"] : []),
    has = typedFor(now, field),
    closed = fieldFor(now.app, field.q)?.options?.length;
  return `<fieldset><legend>${esc(field.q)}</legend><div class="picks">${options.length > 6 ? "" : options.map((one) => `<button type="button" class="btn" data-run="say" data-q="${esc(field.q)}" data-v="${esc(one)}" aria-pressed="${has === one}">${esc(one)}</button>`).join("")}${closed && options.length <= 6 ? "" : field.kind === "file" ? '<span class="small">A file: put it in on the page.</span>' : `<input type="text" data-runbox="${esc(field.q)}" value="${esc(has)}" placeholder="${options.length ? "Or type it" : ""}" aria-label="${esc(field.q)}">`}</div></fieldset>`;
}
const oddList = (now) =>
  now.odd.length
    ? `<ul class="oddin">${now.odd
        .slice(0, 4)
        .map(
          ({ q, v, mine }) =>
            `<li><b>${esc(cut(q, 60))}</b>: the page says "${esc(cut(v, 60))}", your answer is "${esc(cut(String(answer(now.app, mine)), 60))}".</li>`,
        )
        .join("")}</ul><button class="link" data-run="fix">Put mine in</button>`
    : "";
const ticks = (now) => {
  const boxes = now.all.length ? now.all : now.fields;
  return boxes.length && boxes.length < 40
    ? `<div class="ticks" aria-hidden="true">${boxes.map((field) => `<i class="${field.v ? "in" : now.state === "filling" && field.q === Watch.page.box?.q ? "now" : ""}"></i>`).join("")}</div>`
    : "";
};
const olderNote = (now) =>
  now.older && ["asks", "ready", "next", "yours"].includes(now.state)
    ? `<p class="small">You changed your resume after I attached it. <button class="link" data-run="attach">Attach the new one</button></p>`
    : "";
const runBody = (now) =>
  `${runHead(now, true)}${["filling", "asks", "yours", "ready", "next"].includes(now.state) ? ticks(now) : ""}${
    now.state === "asks"
      ? now.lacks
          .slice(0, 8)
          .map((field) => askBox(now, field))
          .join("")
      : ""
  }${["ready", "next", "asks"].includes(now.state) ? oddList(now) : ""}${olderNote(now)}${now.state === "ready" && oddOf(now.app) ? `<p class="small">${oddOf(now.app)}</p>` : ""}<div class="row">${runButtons(now, true)}</div>`;
/* as a piece of the conversation (linesOf): the last thing in it while a form is open */
function runPiece(chat) {
  const now = openForm();
  if (!now || (Browse.chat && Browse.chat !== chat) || Browse.away === now.app.id) return [];
  return [{ key: "run", html: `<div class="msg bot run"><div class="words runcard">${runBody(now)}</div></div>` }];
}
/* above the picture */
function runStrip() {
  const now = openForm();
  return now ? `${runHead(now)}<div class="row">${runButtons(now)}</div>` : "";
}
function paintRun() {
  paintThere();
  paintDriver();
  if (!chatting()) return;
  const lines = $(".convo .lines"),
    now = JSON.stringify([
      openForm()?.state,
      openForm()?.done,
      openForm()?.lacks.length,
      openForm()?.odd.length,
      openForm()?.older,
      Watch.page?.box?.q,
      !!$(".screen"),
      openForm()?.app.state,
    ]);
  if (lines && lines._run !== now) ((lines._run = now), painted(), paintLive());
}

/* ---------- what a tap does ---------- */
const tellBot = (text) => send(Browse.chat || (Talk.at && Talk.at !== Ask.fresh ? Talk.at : HOME), text);
const RUNDO = {
  watch: () => (WIDE() ? openCanvas("#/browser") : go("#/browser")),
  chat: () => go(`#/chat/${Browse.chat || Talk.at || HOME}`),
  take: () => DRIVE.take(),
  back: () => DRIVE.back(),
  stop: () => stop(Browse.chat || Talk.at),
  fill: () => fillForm(openForm().app),
  on: () => tellBot("Go on with the form that is open: the next page of it. Don't submit."),
  call: () => undecide(openForm().app.id, true),
  sent: () => byHand(openForm().app.id),
  resume: () => (WIDE() ? openCanvas(`#/docs/app-${openForm().app.id}`) : go(`#/docs/app-${openForm().app.id}`)),
  say(d, b) {
    const box = $("input", b.parentElement);
    Browse.typed[`${openForm().app.id}:${d.q}`] = d.v;
    $$("button", b.parentElement).forEach((x) => x.setAttribute("aria-pressed", x === b));
    if (box) box.value = d.v;
  },
  /* kept as their answers too, so that the request says what the page says */
  answers() {
    const now = openForm(),
      said = now.lacks.filter((field) => !["file", "secret"].includes(field.kind)).map((field) => [field, typedFor(now, field).trim()]);
    if (said.some(([, v]) => !v)) return toast("One is still empty.");
    said.forEach(([field, v]) => keepAnswer(now.app, field.q, v));
    document.activeElement?.blur();
    tellBot(`Put these into the open form, then read it back: ${said.map(([field, v]) => `${field.q}: ${v}`).join("; ")}\n\nDon't submit.`);
  },
  attach() {
    const { app } = openForm();
    Browse.attached[app.id] = D.docs[`app-${app.id}`].rev;
    tellBot(
      "I changed the resume of this application. In the open form, take the old file out and attach the new one, then look that its name is there. Don't submit.",
    );
    paintRun();
  },
  fix() {
    const now = openForm();
    tellBot(
      `In the open form, put my answers in, then read it back: ${now.odd.map(({ q, mine }) => `${q}: ${answer(now.app, mine)}`).join("; ")}\n\nDon't submit.`,
    );
  },
  /* the yes to this form, as it stands on the page */
  submit() {
    const { app } = openForm(),
      open = gaps(app).length + toCheck(app).length;
    if (open || signedOut(app)) return (toast("First a look at the answers here."), go(`#/approve/${app.id}`));
    decide(app.id, true, "chat");
  },
  async myself() {
    await holdBrowser(true);
    if (!$(".screen")) RUNDO.watch();
    const { there } = await api("site", { act: "end" });
    toast(there ? "It's yours. Press Submit when you like: I'll see it and write it down." : "It's yours.");
  },
};
function keepAnswer(app, q, v) {
  const field = fieldFor(app, q);
  if (!field || app.state !== "proposed") return;
  S.form[`${app.id}:${field.id}`] = field.options?.find((option) => sameAnswer(option, v)) || v;
  save("form", S.form);
  if (location.hash === `#/approve/${app.id}` && !typing()) redraw();
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-run]");
  if (!b) return;
  Promise.resolve(RUNDO[b.dataset.run](b.dataset, b)).catch((error) => toast(error.message));
});
document.addEventListener("input", (e) => {
  if (e.target.dataset?.runbox === undefined) return;
  Browse.typed[`${openForm()?.app.id}:${e.target.dataset.runbox}`] = e.target.value;
  $$("button", e.target.parentElement).forEach((b) => b.setAttribute("aria-pressed", b.dataset.v === e.target.value));
});
document.addEventListener("visibilitychange", followBrowser);
addEventListener("hashchange", () => setTimeout(followBrowser, 60));
