"use strict";
/* The next round of an interview, to read on the way there; and afterwards how it went, in three taps or by talking. */
const ROUND = new Map(); // application id -> what the server said
const isTalk = (a) => ["interview", "how_was_it"].includes(a.next?.what);
const talkName = (a) => (a.stage === "screening" ? "call" : "interview");
const theirZone = (at) =>
  asDate(at)
    .toLocaleTimeString("en-IN", { timeZoneName: "long" })
    .replace(/^[\d:]+\s*(am|pm)?\s*/i, "");
/* the button beside an interview, wherever it is shown */
const talkButton = (a) =>
  a.next?.what === "how_was_it"
    ? `<button class="btn" data-do="wentsheet" data-id="${a.id}">Say how it went</button>`
    : a.next?.what === "interview"
      ? `<a class="btn" href="#/round/${a.id}">Get ready</a>`
      : "";

function roundPage(id) {
  const a = applications().find((x) => String(x.id) === id);
  if (!a) return application(id); // it says that there is no such application
  const look = () =>
    fetchedPage(
      `#/round/${id}`,
      ROUND.get(id),
      async () => {
        const r = await api("round", { id: +id });
        ROUND.set(id, r);
        return r;
      },
      (r) => (paintRound(a, r), isAsked("brief", id, r.made || 0) && watchFor(`#/round/${id}`, look)),
      "I don't have that interview",
    );
  return look();
}
const PART = {
  round: "Good to know",
  asked: "What others were asked",
  stories: "Your stories that fit",
  points: "Say this about yourself",
  ask: "Ask them",
  company: "About them",
  needs: "What they need, and what you have",
  check: "Before you go",
};
/* the time stands at the top in the person's own zone; the brief's line says it a second time */
const isWhen = (line) => /^date and time:/i.test(line);
function roundPart({ part, title, lines, rows }) {
  const told = part === "round" ? lines.filter((line) => !isWhen(line)) : lines;
  if (!told.length && !rows.length) return "";
  return `<section class="part-${part}"><h2>${PART[part] || esc(title)}</h2>${part === "asked" ? `<p class="small soft">Reported by people who were there. Yours can be different.</p>` : ""}
    ${rows.map(([need, have, gap]) => `<div class="need"><b>${markedUp(need || "")}</b><p>${markedUp(have || "")}</p>${gap && !/^(none|no|-)?[.]?$/i.test(gap) ? `<p class="small soft">Missing: ${markedUp(gap)}</p>` : ""}</div>`).join("")}
    ${told.length ? linesOfCard(told) : ""}</section>`;
}
function paintRound(a, r) {
  const over = a.next?.what === "how_was_it",
    ahead = a.next?.what === "interview",
    asked = isAsked("brief", a.id, r.made || 0),
    brief = r.parts.map(roundPart).join("");
  const missing = asked
    ? `<p class="note">I'm writing your brief since ${clock(askedAt("brief", a.id))}. It shows here when it's done.</p>`
    : brief || over || !["interview", "screening"].includes(a.stage)
      ? ""
      : `<div class="note asknote"><p>${ahead ? "I write your brief the evening before. Want it now?" : "No day is set yet. I can write your brief already."}</p><button class="btn go" data-do="askbrief" data-id="${a.id}">Write my brief now</button></div>`;
  $("#main").innerHTML =
    `<div class="wrap track one round"><section class="card"><a class="btn bare tojobs" href="#/applied/${a.id}">${icon("back")}The application</a>
    <p class="soft">${a.company ? companyLink(a) : "Company not known yet"}</p><h1>${esc(a.title)}</h1>
    ${ahead || over ? `<p class="when"><b>${cap(dayName(a.next.at))}</b>${wholeDay(a.next.at) ? ` <span class="soft">No hour is known yet</span>` : ` <span class="soft">${esc(theirZone(a.next.at))}</span>`}</p>` : ""}
    ${r.note ? `<p>${esc(r.note)}</p>` : ""}
    <div class="row">${over || !ahead ? `<button class="btn ${over ? "go" : ""}" data-do="wentsheet" data-id="${a.id}">Say how it went</button>` : ""}${r.mail ? `<a class="btn" href="${esc(mailLink(r.mail))}" target="_blank" rel="noreferrer">Their email</a>` : ""}${ahead ? `<button class="btn" data-do="appstage" data-id="${a.id}">The time changed</button>` : ""}</div>
    ${missing}
    ${over && brief ? `<details class="brief"><summary><b>The brief for it</b></summary>${brief}</details>` : brief}
    ${!brief && r.reported.length ? `<section><h2>What others were asked</h2><p class="small soft">Reported by people who were there. Yours can be different.</p>${linesOfCard(r.reported)}</section>` : ""}
    ${r.earlier.length ? `<section><h2>Your rounds so far</h2><ul class="rows">${r.earlier.map((e) => `<li class="it"><div><b>Round ${e.round}: ${WENT[e.went].toLowerCase()}</b>${e.said ? `<p class="said">${esc(e.said)}</p>` : ""}<p class="small soft">${longAgo(e.at)}</p></div></li>`).join("")}</ul></section>` : ""}
    ${r.people.length ? `<section><h2>People there</h2><ul class="rows">${r.people.map(personThere).join("")}</ul></section>` : ""}
    ${r.made ? `<p class="small soft sourced">I wrote this brief ${agoIn(r.made)}. ${asked || over ? "" : `<button class="link" data-do="askbrief" data-id="${a.id}">Write it again</button>`}</p>` : ""}</section></div>`;
}

/* ---------- how did it go ---------- */
const WENT = { well: "It went well", mixed: "It went so-so", badly: "It went badly" };
const NEXT_IS = {
  wait: ["They'll let me know", "When do they answer, if they said?"],
  round: ["There's another round", "When is it, if you know?"],
  test: ["They'll send a test", "When is it due, if you know?"],
  offer: ["They made an offer", "Until when does it stand?"],
  no: ["They said no"],
  out: ["I don't want it"],
};
const pick = (name, value, words) => `<label class="pick"><input type="radio" name="${name}" value="${value}">${words}</label>`;
function wentSheet(a) {
  const form = sheetForm(
    "How did it go?",
    `<div class="picks three" role="radiogroup" aria-label="How it went">${Object.entries(WENT)
      .map(([k, words]) =>
        pick(
          "went",
          k,
          words.replace("It went ", "").replace(/^./, (c) => c.toUpperCase()),
        ),
      )
      .join("")}</div>
    <div><b id="nextis">What comes next?</b><div class="picks" role="radiogroup" aria-labelledby="nextis">${Object.entries(NEXT_IS)
      .map(([k, [words]]) => pick("next", k, words))
      .join("")}</div></div>
    <fieldset id="appwhen" hidden><legend></legend><div class="pair"><input type="date" name="date" aria-label="Day"><input type="time" name="hour" aria-label="Time, if you know it"></div></fieldset>
    <div><div class="between"><label for="wentsaid"><b>What did they ask?</b> <span class="soft small">Optional</span></label>${canHear ? `<button type="button" class="btn" data-do="speak" aria-pressed="false">Speak</button>` : ""}</div><textarea id="wentsaid" name="said" rows="4" maxlength="8000" placeholder="Anything you remember helps the next round"></textarea></div>`,
    "Save",
    async ({ went, next, date, hour, said }) => {
      if (!went) throw new Error("Tap how it went.");
      if (!next) throw new Error("Tap what comes next.");
      stopHearing();
      const asked = { act: "went", id: a.id, went, next, said, when: NEXT_IS[next][1] && date ? stampOf(date, hour) : "" };
      await changeApp(
        asked,
        { no: "Their loss. I keep looking.", out: "Noted. I keep looking.", offer: "An offer! I'll lay it out for you." }[next] ||
          "Noted. I take it from here.",
      );
      ROUND.clear();
      const next_ = next === "offer" ? "#/offers" : `#/applied/${a.id}`;
      if (location.hash === next_) return;
      toastStays = true; // Undo comes along
      go(next_);
    },
  );
  form.addEventListener("change", () => {
    $("#appsay").textContent = "";
    const question = NEXT_IS[form.next.value]?.[1];
    $("#appwhen").hidden = !question;
    $("#appwhen legend").textContent = question || "";
  });
}
/* the browser writes down what is said, where it can; the person sees the words and corrects them */
const Hears = window.SpeechRecognition || window.webkitSpeechRecognition,
  canHear = !!Hears;
let hearing = null;
const stopHearing = () => hearing?.stop();
function speak(button) {
  if (hearing) return stopHearing();
  const box = $("#wentsaid"),
    before = box.value ? `${box.value.trimEnd()} ` : "",
    show = (on) => {
      button.textContent = on ? "Stop" : "Speak";
      button.setAttribute("aria-pressed", on);
    };
  hearing = new Hears();
  Object.assign(hearing, { continuous: true, interimResults: true, lang: navigator.language || "en-IN" });
  hearing.onresult = (e) => (box.value = before + [...e.results].map((r) => r[0].transcript.trim()).join(" "));
  hearing.onerror = (e) => {
    if ($("#appsay"))
      $("#appsay").textContent = ["not-allowed", "service-not-allowed"].includes(e.error)
        ? "Your browser doesn't let me use the microphone. The microphone on your keyboard works too."
        : e.error === "aborted"
          ? ""
          : "I couldn't hear that. Try again, or type it.";
  };
  hearing.onend = () => {
    hearing = null;
    show(false);
  };
  hearing.start();
  show(true);
}
$("#sheet").addEventListener("close", stopHearing);

const INTERVIEW_DO = {
  wentsheet: (d) => wentSheet(appById(d)),
  speak: (d, button) => speak(button || $("[data-do=speak]")),
  askbrief: (d) =>
    askBot("brief", d.id).then(
      () => roundPage(d.id),
      (error) => toast(error.message),
    ),
};
