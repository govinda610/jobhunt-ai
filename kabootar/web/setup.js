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
  if (/^\d$/.test(said || "")) Setup.step = Math.min(+said, STEP.length - 1);
  else history.replaceState(null, "", `#/setup/${Setup.step}`); // each step has an address, so the phone's Back goes one step back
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
    `<form id="town"><label for="from">Your town</label><div class="row tight"><input type="text" id="from" list="towns" value="${esc(Setup.answers.home || "")}" placeholder="Pune, Lucknow, Kochi" autocomplete="off"><button class="btn">Find it</button></div><datalist id="towns">${towns}</datalist><p class="small soft" id="near" role="status">This is only the picture behind the app. Where you want to work comes later.</p></form>${cityButtons()}`,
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
       ${cv.unsure.length ? `<p class="note bad">I wasn't sure of ${plural(cv.unsure.length, "number")}: ${esc(cv.unsure.slice(0, 6).join(", "))}. You can check them in Documents later.</p>` : ""}<div class="row"><button class="btn" data-do="tookcv">See everything I took</button><button class="btn" data-do="pickcv">Use another file</button></div>`
    : `<label class="drop-here" for="file">${icon("clip")}<b>Choose your CV</b><span class="soft">PDF, Word or plain text, any age, any design</span></label>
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
function tookSheet() {
  const cv = D.resume?.data || {},
    part = (title, items) =>
      items?.length ? `<h3>${title}</h3><ul class="intel">${items.map((text) => `<li>${bold(text)}</li>`).join("")}</ul>` : "";
  const dates = (item) => [item.startDate, item.endDate || (item.startDate ? "now" : "")].filter(Boolean).join(" to ");
  sheet(`<div class="stack"><h2 id="sheet-title">What I took from your CV</h2><p class="soft">Something wrong or missing? You can correct every word under Documents once you're in.</p>${cv.basics?.summary ? `<p>${bold(cv.basics.summary)}</p>` : ""}
    ${(cv.work || []).map((job) => `<h3>${esc(job.position || "")}, ${esc(job.name || "")}</h3><p class="soft small">${esc(dates(job))}</p><ul class="intel">${(job.highlights || []).map((text) => `<li>${bold(text)}</li>`).join("")}</ul>`).join("")}
    ${part(
      "Projects",
      (cv.projects || []).map((p) => [p.name, p.description].filter(Boolean).join(": ")),
    )}${part(
      "Skills",
      (cv.skills || []).map((g) => `${g.name}: ${(g.keywords || []).join(", ")}`),
    )}
    ${part(
      "Education",
      (cv.education || []).map((e) => [e.studyType, e.area, e.institution, dates(e)].filter(Boolean).join(", ")),
    )}${part(
      "Certificates",
      (cv.certificates || []).map((c) => [c.name, c.issuer].filter(Boolean).join(", ")),
    )}
    <div class="row"><button class="btn go" data-do="close">Good</button></div></div>`);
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
    if (!a.roles?.length) a.roles = a.offered.slice(0, 3); // the closest three, to take away or add to
    a.places ??= Setup.cv.city ? [Setup.cv.city] : knownTown(a.home);
    keepSetup();
    await refresh();
    setup();
  } catch (error) {
    $$(".first button, .first label").forEach((el) => el.removeAttribute("disabled"));
    say(error.message);
    if ($(".guide")) become($(".guide"), "letter");
  }
}

const sameTown = (a) => a.places.length === 1 && a.places[0].toLowerCase() === (a.home || "").trim().toLowerCase();
/* only a town I know is offered as a place to work: anything else would be a guess at what they meant */
const knownTown = (town = "") => (TOWNS[town.trim().toLowerCase()] ? [cap(town.trim())] : []);
function wantStep() {
  const a = Setup.answers,
    picks = [...new Map([...(a.roles || []), ...(a.offered || [])].map((role) => [role.toLowerCase(), role])).values()];
  a.places ??= knownTown(a.home);
  return card(
    "tie",
    "What would you like to do next?",
    "Say it in your own words. I turn it into job titles. Tap the ones you want.",
    `<div class="q"><textarea id="s-want" data-answer="want" rows="2" aria-label="What you would like to do next" placeholder="For example: I want to move from support into data analysis, and I can't do night shifts">${esc(a.want || "")}</textarea>
      <button class="btn after" data-do="suggest">${picks.length ? "Suggest more jobs" : "Suggest jobs"}</button></div>
     <fieldset><legend>Jobs I look for</legend><div class="picks" id="roles">${picks.map((role) => `<button class="pick" data-role="${esc(role)}" aria-pressed="${(a.roles || []).includes(role)}">${esc(role)}</button>`).join("") || `<p class="soft">None yet. Let me suggest some, or type your own.</p>`}</div>
      <form id="addrole" class="row tight"><input type="text" id="role" placeholder="Type a job title" aria-label="Another job title" autocomplete="off"><button class="btn">Add</button></form></fieldset>
     <div class="q"><label for="s-places">Where do you want to work?</label><input type="text" id="s-places" data-answer="places" value="${esc((a.places || []).join(", "))}" placeholder="For example: Pune, Mumbai">${sameTown(a) ? `<div class="from">I started with your home town. Add others, or change it.</div>` : ""}<label class="switch"><input type="checkbox" data-answer="remote" ${a.remote === false ? "" : "checked"}><span>From home is fine too</span></label></div>
     <div class="pair"><div class="q"><label for="s-years">Years you've worked</label><input type="text" inputmode="numeric" id="s-years" data-answer="years" value="${a.years ?? ""}">${Setup.cv ? `<div class="from">Counted from your CV. Correct it if I'm off.</div>` : ""}</div>
     <div class="q"><label for="s-pay">Lowest pay a year</label><div class="unit"><input type="text" inputmode="decimal" id="s-pay" data-answer="pay" value="${a.pay ? +(a.pay / 1e5).toFixed(1) : ""}" placeholder="For example: 6"><span>lakh</span></div></div>
     <div class="q"><label for="s-pay-remote">Lowest pay if it's fully remote</label><div class="unit"><input type="text" inputmode="decimal" id="s-pay-remote" data-answer="pay_remote" value="${a.pay_remote ? +(a.pay_remote / 1e5).toFixed(1) : ""}" placeholder="The same"><span>lakh</span></div></div></div>
     <p class="small warn" id="wantsay" role="status"></p>`,
    next(),
  );
}
async function suggest(button) {
  const a = Setup.answers;
  if (!Setup.cv && !(a.want || "").trim()) return ($("#wantsay").textContent = "Tell me first what you'd like to do.");
  button.disabled = true;
  button.textContent = "Thinking";
  try {
    const { roles } = await api("roles", { want: a.want || "", now: (a.offered || []).join(", ") });
    a.offered = [...roles, ...(a.offered || [])];
    keepSetup();
    setup();
    $("#roles").scrollIntoView({ block: "center" });
  } catch (error) {
    button.disabled = false;
    button.textContent = "Suggest jobs";
    $("#wantsay").textContent = error.message;
  }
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
      ask("expected_pay", "What pay do you expect?", "20 to 24 lakh") +
      ask("authorised", "Are you allowed to work in India?", "Yes, I'm an Indian citizen"),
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
    "Shall I use your accounts?",
    "Connect Google and I do the other sign-ins for you: I read the code a site emails. Each one is optional, and you can undo it any time. LinkedIn may limit accounts it finds too busy, so I go slowly there.",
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
      row(
        SITES[key],
        SITE_USE[key],
        KB.status?.sites?.[key] || Setup.sites?.[key],
        KB.status?.google || KB.state.google
          ? `<span class="soft small">I'll sign in, you needn't</span>`
          : `<a class="btn" href="#/site/${key}">Sign in</a>`,
      );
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
  keepSetup();
  draw.focus = true;
  location.hash = `#/setup/${Math.max(0, Math.min(STEP.length - 1, Setup.step + by))}`;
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
      : key === "pay" || key === "pay_remote"
        ? Math.round(parseFloat(text.replace(/[^\d.]/g, "")) * 1e5) || 0
        : key === "years"
          ? parseInt(text, 10) || 0
          : text;
  keepSetup();
}

/* the CV can be dropped anywhere on its step */
document.addEventListener("dragover", (e) => $(".drop-here") && e.preventDefault());
document.addEventListener("drop", (e) => {
  if (!$(".drop-here")) return;
  e.preventDefault();
  if (e.dataTransfer.files[0]) addCv(e.dataTransfer.files[0]);
});
