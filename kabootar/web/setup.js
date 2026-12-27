"use strict";
/* The first visit: six short steps, each saved as it is answered, so it can be left and picked up on another device. */
const Setup = load("setup", null) || { step: 0, answers: {}, cv: null, sites: {} };
const keepSetup = () => save("setup", Setup);
const STEP = [homeStep, cvStep, wantStep, formStep, linkStep, goStep];
const card = (bird, title, line, body, buttons) =>
  `<div class="wrap first"><section class="card"><ol class="dots" aria-label="Step ${Setup.step + 1} of ${STEP.length}">${STEP.map((_, i) => `<li class="${i < Setup.step ? "done" : i === Setup.step ? "now" : ""}"></li>`).join("")}</ol>
    <div class="who">${pg(bird, "guide")}<div><h1>${title}</h1><p>${line}</p></div></div>${body}<div class="row foot">${Setup.step ? `<button class="btn bare" data-step="-1">Back</button>` : ""}<span class="grow"></span>${buttons}</div></section></div>`;
const next = (label = "Next", more = "") => `<button class="btn go" data-step="1" ${more}>${label}</button>`;

function setup(said) {
  if (KB.me.state === "new") return nest();
  if (["google-yes", "google-part"].includes(said)) Setup.step = 4;
  $("#main").innerHTML = STEP[Setup.step](said);
  $("#nav").innerHTML = `<div class="wrap"><span class="brand">Kabootar</span></div>`;
  if (Setup.step === 4) setupLinks();
  scrollTo(0, 0);
}
/* their account is being made on the server: a minute or two */
function nest() {
  $("#nav").innerHTML = `<div class="wrap"><span class="brand">Kabootar</span></div>`;
  $("#main").innerHTML =
    `<div class="wrap first"><section class="card"><div class="who">${pg("walk", "guide")}<div><h1>${KB.me.problem ? "The nest fell apart" : `Making your nest, ${esc(KB.me.name.split(" ")[0])}`}</h1>
    <p>${KB.me.problem ? "Something went wrong while I set up your place. The person who invited you has been told." : "Your own place on the server: your files, your own browser, your own bird. It takes about two minutes. You can leave this open."}</p></div></div></section></div>`;
  clearTimeout(nest.again);
  nest.again = setTimeout(async () => {
    await refresh().catch(() => {});
    if (KB.me.state === "new") nest();
    else draw();
  }, 4000);
}

function homeStep() {
  const towns = Object.keys(TOWNS)
    .map((town) => `<option value="${cap(town)}">`)
    .join("");
  return card(
    "post",
    `Hello, ${esc(KB.me.name.split(" ")[0])}`,
    "I'm a pigeon. I find jobs, write your applications, and carry them once you say yes. First, where's home?",
    `<form id="town"><label for="from">Your town</label><div class="row tight"><input type="text" id="from" list="towns" value="${esc(Setup.answers.home || "")}" placeholder="Pune, Lucknow, Kochi" autocomplete="off"><button class="btn">Find it</button></div><datalist id="towns">${towns}</datalist><p class="small soft" id="near" role="status">I'll live in the painted city nearest to you.</p></form>${cityButtons()}`,
    next(),
  );
}
const cityButtons = () =>
  `<div class="cities">${Object.entries(CITIES)
    .filter(([k]) => CITY[k])
    .map(([k, c]) => `<button data-city="${k}" aria-pressed="${k === City.id}"><img src="/img/city/${k}-thumb.webp" alt=""><b>${c.name}</b></button>`)
    .join("")}</div>`;

function cvStep() {
  const cv = Setup.cv;
  const body = cv
    ? `<div class="note plain"><p><b>${esc(cv.basics.name)}</b>${cv.basics.label ? `, ${esc(cv.basics.label)}` : ""}</p>${cv.work.map((w) => `<p class="soft">${esc([w.position, w.name].filter(Boolean).join(", "))}</p>`).join("")}</div>
       ${cv.unsure.length ? `<p class="note bad">I wasn't sure of ${plural(cv.unsure.length, "number")}: ${esc(cv.unsure.slice(0, 6).join(", "))}. You can check them in Documents later.</p>` : ""}<button class="btn" data-do="pickcv">Use another file</button>`
    : `<label class="drop-here" for="file">${icon("clip")}<b>Choose your CV</b><span class="soft">PDF or Word, any age, any design</span></label>
       <details class="paste"><summary>Or paste the text</summary><textarea id="cvtext" rows="6" aria-label="Your CV as text" placeholder="Paste your CV or your LinkedIn profile here"></textarea><button class="btn" data-do="pastecv">Read this</button></details>`;
  return card(
    cv ? "read" : "letter",
    cv ? "I read it" : "Show me your CV",
    cv
      ? "This is what I took from it. Nothing in it changes unless you say so."
      : "I learn what you've done from it, and I only ever claim what's in there.",
    `<input type="file" id="file" accept=".pdf,.docx,.txt,.md" hidden>${body}<p class="small" id="cvsay" role="status"></p>`,
    cv ? next() : `<button class="btn bare" data-step="1">I don't have one</button>`,
  );
}
async function sendCv(name, bytes) {
  const say = (text) => $("#cvsay") && ($("#cvsay").textContent = text);
  say("Putting on my glasses. This takes about half a minute.");
  if ($(".guide")) become($(".guide"), "read");
  $$(".first button, .first label").forEach((el) => el.toggleAttribute("disabled", true));
  try {
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    Setup.cv = await api("upload", { name, content: btoa(binary), first: true });
    const a = Setup.answers;
    a.years ??= Setup.cv.years;
    a.offered = Setup.cv.roles;
    a.roles ??= Setup.cv.roles.slice(0, 3);
    a.places ??= [Setup.cv.city || a.home].filter(Boolean);
    keepSetup();
    await refresh();
    setup();
  } catch (error) {
    $$(".first button, .first label").forEach((el) => el.removeAttribute("disabled"));
    say(error.message);
    if ($(".guide")) become($(".guide"), "letter");
  }
}

function wantStep() {
  const a = Setup.answers,
    offered = [...new Set([...(a.offered || []), ...(a.roles || [])])];
  return card(
    "tie",
    "What are you after?",
    "Pick as many as you like. I look for all of them.",
    `<fieldset><legend>Jobs</legend><div class="picks" id="roles">${offered.map((role) => `<button class="pick" data-role="${esc(role)}" aria-pressed="${(a.roles || []).includes(role)}">${esc(role)}</button>`).join("")}</div>
      <form id="addrole" class="row tight"><input type="text" id="role" placeholder="Another job title" aria-label="Another job title" autocomplete="off"><button class="btn">Add</button></form></fieldset>
     <div class="q"><label for="s-places">Where</label><input type="text" id="s-places" data-answer="places" value="${esc((a.places || []).join(", "))}" placeholder="Pune, Mumbai"><label class="switch"><input type="checkbox" data-answer="remote" ${a.remote === false ? "" : "checked"}><span>From home is fine too</span></label></div>
     <div class="pair"><div class="q"><label for="s-years">Years you've worked</label><input type="text" inputmode="numeric" id="s-years" data-answer="years" value="${a.years ?? ""}"></div>
     <div class="q"><label for="s-pay">Lowest pay a year</label><div class="unit"><input type="text" inputmode="decimal" id="s-pay" data-answer="pay" value="${a.pay ? +(a.pay / 1e5).toFixed(1) : ""}" placeholder="12"><span>lakh</span></div></div></div>
     <div class="q"><label for="s-want">Anything else I should know?</label><textarea id="s-want" data-answer="want" rows="2" placeholder="For example: I want to move from support into analysis, and I can't do night shifts">${esc(a.want || "")}</textarea></div><p class="small warn" id="wantsay" role="status"></p>`,
    next(),
  );
}
function formStep() {
  const a = Setup.answers,
    ask = (key, label, hint) =>
      `<div class="q"><label for="s-${key}">${label}</label><input type="text" id="s-${key}" data-answer="${key}" value="${esc(a[key] || "")}" placeholder="For example: ${hint}"></div>`;
  return card(
    "pencil",
    "Forms ask the same four things",
    "Answer once and I fill them in for you. Leave any empty and I'll ask when a form needs it. I never guess.",
    ask("notice", "Notice period", "60 days") +
      ask("current_pay", "What do you earn now?", "18 lakh, or: I'd rather discuss it later") +
      ask("expected_pay", "What do you expect?", "20 to 24 lakh") +
      ask("authorised", "Where may you work?", "Indian citizen"),
    next(),
  );
}

function linkStep(said) {
  const note =
    said === "google-part"
      ? `<p class="note">Google is connected, but some boxes were left empty, so I can't ${esc(andList(KB.state.google?.missing || ["do everything"]))}. You can connect it again.</p>`
      : "";
  return card(
    "radio",
    "Give me a few keys",
    "The more I can open, the more I can do. Each one is optional, and you can take it back any time.",
    `${note}<ul class="rows" id="slinks"></ul>`,
    next(),
  );
}
function setupLinks() {
  const done = '<span class="good">Connected</span>',
    row = (name, use, on, button) => `<li class="it"><div><b>${name}</b><p class="small soft">${use}</p></div>${on ? done : button}</li>`,
    status = KB.status;
  const show = () => {
    if (!$("#slinks")) return;
    const google = KB.ways.google
      ? row(
          "Google",
          "I read recruiter emails and put interviews in your calendar",
          KB.status?.google || KB.state.google,
          `<a class="btn" href="/google/connect?back=setup">Connect</a>`,
        )
      : "";
    const site = (key) =>
      row(SITES[key], SITE_USE[key], KB.status?.sites?.[key] || Setup.sites?.[key], `<a class="btn" href="#/site/${key}">Sign in</a>`);
    const telegram = KB.ways.telegram
      ? row("Telegram", "Say yes from your chats, with one tap", KB.me.telegram, `<button class="btn" data-do="telegram">Connect</button>`)
      : "";
    $("#slinks").innerHTML =
      google +
      site("linkedin") +
      site("naukri") +
      telegram +
      row("Notifications", Push.why(), Push.on, Push.possible() ? `<button class="btn" data-do="push">Turn on</button>` : "");
  };
  show();
  if (!status) checkStatus().then(show);
}
function goStep() {
  const a = Setup.answers,
    line = (label, value) => `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`;
  return card(
    "hop",
    "That's all I need",
    "I start looking now. The first jobs usually land within a few hours, and I ring when one is worth your time.",
    `<dl class="facts sum">${line("Jobs", (a.roles || []).join(", ") || "You'll tell me in Chat")}${line("Where", [...(a.places || []), a.remote === false ? "" : "from home"].filter(Boolean).join(", "))}${a.pay ? line("From", `${lakhs(a.pay)} a year`) : ""}</dl>
     <p class="note plain">Nothing goes out in your name until you've read it and said yes. That never changes.</p><p class="small warn" id="gosay" role="status"></p>`,
    `<button class="btn go" data-do="begin">Off you go</button>`,
  );
}
async function begin(button) {
  button.disabled = true;
  $("#gosay").textContent = "";
  try {
    await api("begin", { answers: { ...Setup.answers, name: KB.me.name } });
    KB.me.state = "ready";
    takeOff($(".guide"));
    await refresh();
    go("#/today");
    listen();
  } catch (error) {
    button.disabled = false;
    $("#gosay").textContent = error.message;
  }
}
function step(by) {
  if (Setup.step === 2 && by > 0 && !(Setup.answers.roles || []).length)
    return ($("#wantsay").textContent = "Pick at least one job, or add your own.");
  if (Setup.step === 0 && $("#from")?.value.trim()) Setup.answers.home = $("#from").value.trim();
  Setup.step = Math.max(0, Math.min(STEP.length - 1, Setup.step + by));
  keepSetup();
  if (location.hash !== "#/setup" && location.hash) history.replaceState(null, "", "#/setup");
  setup();
  const h = $("#main h1");
  h.tabIndex = -1;
  h.focus({ preventScroll: true });
}
function setAnswer(input) {
  const key = input.dataset.answer,
    text = input.type === "checkbox" ? input.checked : input.value;
  Setup.answers[key] =
    key === "places"
      ? text
          .split(",")
          .map((p) => p.trim())
          .filter(Boolean)
      : key === "pay"
        ? Math.round(parseFloat(text.replace(/[^\d.]/g, "")) * 1e5) || 0
        : key === "years"
          ? parseInt(text, 10) || 0
          : text;
  keepSetup();
}
