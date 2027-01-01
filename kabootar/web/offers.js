"use strict";
/* Every offer in the same terms, beside what the person earns now, and what to do so the other answers come in time. The figures
   are worked out by jh (jh/offers.py); asking for more or for time is a draft that waits in Approve. */
let OFFERS = null;
const hasOffer = () => D.tracked.some((a) => a.stage === "offer");
const offersPage = () => {
  const look = () =>
    fetchedPage(
      "#/offers",
      OFFERS,
      async () => (OFFERS = await api("offers", {})),
      (o) => (
        paintOffers(o),
        o.offers.some((x) => ["more", "time", "offer"].some((what) => beingAsked(what, x))) && watchFor("#/offers", () => refresh().then(look))
      ),
      "I can't find your offers",
    );
  return look();
};

/* ---------- one figure for each offer ---------- */
const cash = (o, amount) => (amount ? money(Math.round(amount), o.currency) : "");
const monthly = (o) => o.net?.in_hand_monthly;
function inHand(o, now) {
  if (!monthly(o)) return `<span class="soft small">${esc(o.why_not || "")}</span>`;
  const more = now && now !== o && monthly(now) && now.currency === o.currency ? monthly(o) - monthly(now) : 0;
  return `<b class="hand">${inFull(monthly(o), o.currency)}</b>${more ? `<span class="small">${inFull(Math.abs(more), o.currency)} ${more > 0 ? "more" : "less"} than now</span>` : ""}`;
}
/* [what it is, how an offer says it]; a line nobody has a figure for is left out */
const NOT_SAID = '<span class="soft">Not said</span>';
const LINES = [
  ["In hand a month", inHand],
  ["Fixed, a year", (o) => cash(o, o.terms.fixed)],
  [
    "Variable, a year",
    (o) =>
      cash(o, o.terms.variable) +
      (o.terms.variable ? `<span class="small soft">I count ${Math.round((o.terms.payout ?? 0.8) * 100)}% of it</span>` : ""),
  ],
  ["Joining bonus, once", (o) => cash(o, o.terms.joining_bonus)],
  [
    "Stock, a year",
    (o) =>
      cash(o, o.stock_year) +
      (o.stock_year
        ? `<span class="small soft">${cash(o, o.terms.stock)} over ${o.terms.stock_years ?? 4} years, counted at ${Math.round((o.terms.stock_discount ?? 0.5) * 100)}%</span>`
        : ""),
  ],
  ["Paid in the first year, stock not counted", (o) => cash(o, o.first_year)],
  ["Paid every year after", (o) => cash(o, o.steady_year)],
  [
    "Answer by",
    (o) =>
      o.until
        ? `<b class="${daysTo(o.until) <= SOON_DAYS ? "due" : ""}">${cap(dayName(o.until))}</b>`
        : o.id && o.stage === "offer"
          ? `<span class="soft small">They named no day</span>`
          : "",
  ],
  ["Start", (o) => (o.terms.start ? longAgo(`${o.terms.start}T12:00:00`) + startWords(o.terms.start) : "")],
  ["Their notice period", (o) => (o.terms.notice_days ? plural(o.terms.notice_days, "day") : "")],
  ["Buyout they pay", (o) => cash(o, o.terms.buyout)],
];
const noticeDays = () =>
  OFFERS?.present?.terms.notice_days ||
  +(/(\d+)\s*day/i.exec(D.settings.notice || "")?.[1] || 0) ||
  30 * +(/(\d+)\s*month/i.exec(D.settings.notice || "")?.[1] || 0);
/* the day they want, against the notice the person has to serve */
function startWords(start) {
  const free = noticeDays(),
    short = free - daysTo(`${start}T00:00:00Z`);
  return !free
    ? ""
    : `<span class="small ${short > 0 ? "warn" : "soft"}">${short > 0 ? `${plural(short, "day")} before your notice ends: ask for a later start, or for a buyout` : `fits your ${free} days of notice`}</span>`;
}

/* ---------- a draft of mine, or the work on it ---------- */
const draftFor = (o) => D.items.filter((x) => x.what === "negotiate" && x.target === `app:${o.id}`).sort((a, b) => b.asked - a.asked)[0];
const beingAsked = (what, o) => isAsked(what, o.id, what === "offer" ? Date.parse(o.terms.at || 0) || 0 : draftFor(o)?.asked || 0);
function askingWords(o) {
  const draft = draftFor(o);
  if (beingAsked("more", o) || beingAsked("time", o)) return `<p class="note">I'm writing it. You read it here before it goes anywhere.</p>`;
  if (draft?.state === "proposed") return `<p class="note">My draft waits for you. <a href="#/approve/${draft.id}">Read it</a></p>`;
  return draft && draft.state !== "rejected"
    ? `<p class="small soft"><a href="#/approve/${draft.id}">What I wrote to them</a>, ${agoIn(draft.at)}</p>`
    : "";
}
function offerActs(o) {
  const name = esc(o.company || o.title);
  if (o.stage === "accepted") return `<li><div><h3>${name}</h3><p>You accepted this one. Congratulations.</p></div></li>`;
  const missing = beingAsked("offer", o)
    ? `<p class="note">I'm looking for the rest in their emails.</p>`
    : !o.terms.fixed || o.terms.from === "note"
      ? `<p class="small">${o.terms.fixed ? "I took these figures from a short note." : "I don't have the figures yet."} <button class="link" data-do="askoffer" data-id="${o.id}">Fill in the rest from their email</button></p>`
      : "";
  return `<li><div><h3>${name}</h3>${askingWords(o)}${missing}<div class="row"><button class="btn go" data-do="offerask" data-what="more" data-id="${o.id}">Ask for more</button><button class="btn" data-do="offerask" data-what="time" data-id="${o.id}">Ask for time</button><button class="btn" data-do="offeredit" data-id="${o.id}">Correct the figures</button><button class="btn bare" data-do="appstage" data-id="${o.id}">I decided</button></div></div></li>`;
}

/* ---------- the others, so that every answer is there before the first deadline ---------- */
function paceRows(until) {
  const live = applications().filter((a) => ["screening", "assessment", "interview"].includes(a.stage) && !isOver(a));
  const advice = (a) => {
    const n = a.next,
      late = until && n && daysTo(n.at) >= daysTo(until);
    if (n?.what === "interview")
      return late ? "That is after your deadline. Ask them for an earlier day." : "Tell them you have an offer, so they decide quickly.";
    if (n?.what === "how_was_it") return "You've talked. Ask when they decide.";
    if (n?.what === "assessment")
      return late ? "That is after your deadline. Hand it in early and say why." : "Hand it in early, and tell them you have an offer.";
    return "Ask them when they decide.";
  };
  const row = (a) =>
    `<li class="it"><div><b><a href="${wayTo(a)}">${esc(a.company || a.title)}</a></b><p class="small soft">${esc(a.title)}. ${nextWords(a) || STAGE[a.stage]}</p><p>${advice(a)}</p></div>${isAsked("hurry", a.id) ? `<span class="small soft">I'm writing it. It lands in Approve.</span>` : `<button class="btn" data-do="hurry" data-id="${a.id}">Write to them</button>`}</li>`;
  const silent = applications().filter((a) => ["applied", "seen"].includes(a.stage) && !a.quiet).length;
  if (!live.length && !silent) return "";
  return `<section><h2>So the others answer in time</h2>${until ? "" : `<p>No offer names a last day. Ask for one before you hurry the others.</p>`}
    ${
      live.length
        ? `<ul class="rows">${live
            .sort((a, b) => urgency(a) - urgency(b))
            .map(row)
            .join("")}</ul>`
        : ""
    }${silent ? `<p class="small soft">${plural(silent, "more application")} ${silent === 1 ? "has" : "have"} no answer yet. I wouldn't wait for ${silent === 1 ? "it" : "them"}.</p>` : ""}</section>`;
}

/* ---------- the page ---------- */
function paintOffers({ offers, present }) {
  if (!offers.length)
    return ($("#main").innerHTML =
      `<div class="wrap all"><section class="card"><h1>No offer yet</h1><p>When one comes, I lay it out here in plain figures: what reaches your bank each month, and what it is worth.</p><div class="row after"><a class="btn go" href="#/applied">Your applications</a></div></section></div>`);
  const all = present ? [...offers, present] : offers,
    until = offers
      .map((o) => o.stage === "offer" && o.until)
      .filter(Boolean)
      .sort()[0],
    lines = LINES.map(([name, say_]) => [name, all.map((o) => say_(o, present) || (o === present ? "" : NOT_SAID))]).filter(([, cells]) =>
      cells.some((cell) => cell && cell !== NOT_SAID),
    );
  const worked = all.filter((o) => o.net);
  const mixed = new Set(all.map((o) => o.currency)).size > 1;
  $("#main").innerHTML =
    `<div class="wrap track one"><section class="card"><a class="btn bare tojobs" href="#/applied">${icon("back")}Applications</a><h1>${offers.length > 1 ? "Your offers" : "Your offer"}</h1>
    ${until ? `<p class="now"><b class="due">First answer due ${dayName(until)}</b></p>` : ""}
    <table class="offers" style="--n:${all.length}"><thead><tr><td></td>${all.map((o) => `<th scope="col">${o === present ? "What you earn now" : `<a href="#/applied/${o.id}">${esc(o.company || "Offer")}</a><span class="small soft">${esc(o.title)}</span>`}</th>`).join("")}</tr></thead>
    <tbody>${lines.map(([name, cells]) => `<tr><th scope="row">${name}</th>${cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table>
    <p class="row under"><button class="${present ? "link" : "btn"}" data-do="offeredit" data-id="present">${present ? "Correct what you earn now" : "Add what you earn now, to compare"}</button></p>
    ${mixed ? `<p class="small">These are in different currencies. The same money buys more in one city than in another, so don't compare them by the exchange rate alone. <button class="link" data-do="costs">Ask me what it costs to live there</button></p>` : ""}
    <ul class="rows offeracts">${offers.map(offerActs).join("")}</ul>
    ${paceRows(until)}
    ${worked.length ? `<details class="how"><summary><b>How I worked out what's in hand</b></summary>${worked.map((o) => `<p class="small"><b>${esc(o.company || "Now")}</b>${o.net.year ? `, tax year ${esc(o.net.year)}` : ""}: ${o.net.assumes.map(esc).join("; ")}.${(o.net.source || []).map((url) => ` <a href="${webLink(url)}" target="_blank" rel="noreferrer">${esc(hostOf(url))}</a>`).join("")}</p>`).join("")}<p class="small soft">The variable is counted in each month at the share I expect. Joining bonus and stock are not in it. A careful estimate, not tax advice.</p></details>` : ""}</section></div>`;
}

/* ---------- correcting the figures ---------- */
/* "24 lakh", "1.2 cr", "24,00,000", "95k" as a number in full */
function amountOf(text) {
  const said = text
    .trim()
    .toLowerCase()
    .replace(/[,\s₹$£€]/g, "");
  if (!said) return "";
  const m = /^(\d+(?:\.\d+)?)(lpa|lakhs?|lacs?|l|crores?|cr|k|m)?$/.exec(said);
  if (!m) throw new Error(`I can't read "${text.trim()}" as an amount. Write 24 lakh, or 2400000.`);
  return Math.round(+m[1] * ({ l: 1e5, c: 1e7, k: 1e3, m: 1e6 }[(m[2] || "")[0]] || 1));
}
const LANDS = {
    india: "India",
    uae: "United Arab Emirates",
    singapore: "Singapore",
    malaysia: "Malaysia",
    uk: "United Kingdom",
    usa: "United States",
    switzerland: "Switzerland",
    germany: "Germany",
    japan: "Japan",
  },
  MONEY_OF = { india: "INR", uae: "AED", singapore: "SGD", malaysia: "MYR", uk: "GBP", usa: "USD", switzerland: "CHF", germany: "EUR", japan: "JPY" },
  PLACE_OF = { usa: "State, or New York City", switzerland: "Canton" };
function offerSheet(id) {
  const o = id === "present" ? OFFERS.present || { terms: {}, country: "india", currency: "INR" } : OFFERS.offers.find((x) => String(x.id) === id),
    t = o.terms,
    now = id === "present",
    box = (name, words, value, more = "") =>
      `<div><label for="of-${name}"><b>${words}</b></label><input type="text" id="of-${name}" name="${name}" value="${esc(value ?? "")}" autocomplete="off" ${more}></div>`,
    worth = (name, words) =>
      box(
        name,
        words,
        t[name] ? (o.currency === "INR" && t[name] >= 1e5 ? money(t[name]).replace("₹", "") : t[name].toLocaleString("en")) : "",
        'placeholder="Not said"',
      );
  sheetForm(
    now ? "What do you earn now?" : `The offer from ${esc(o.company || "them")}`,
    `<div class="pair"><div><label for="of-country"><b>Where</b></label><select id="of-country" name="country">${Object.entries(LANDS)
      .map(([k, words]) => `<option value="${k}" ${k === o.country ? "selected" : ""}>${words}</option>`)
      .join(
        "",
      )}<option value="other" ${o.country && !LANDS[o.country] ? "selected" : ""}>Somewhere else</option></select></div>${worth("fixed", "Fixed, a year")}</div>
    <div class="pair" id="of-taxes"><div id="of-place">${box("state", "State", t.state || "").replace(/^<div>|<\/div>$/g, "")}</div><div><label for="of-status"><b>Taxed as</b></label><select id="of-status" name="status"><option value="single">Single</option><option value="married" ${t.status === "married" ? "selected" : ""}>Married, on one income</option></select></div></div>
    <p class="small warn" id="of-money" hidden></p>
    <div class="pair">${worth("variable", "Variable, a year")}${box("payout", "Share usually paid", `${Math.round((t.payout ?? 0.8) * 100)}%`, 'inputmode="numeric"')}</div>
    ${
      now
        ? box("notice_days", "Your notice period, in days", t.notice_days || noticeDays() || "", 'inputmode="numeric"')
        : `<div class="pair">${worth("joining_bonus", "Joining bonus")}${worth("stock", "Stock, in total")}</div>
    <div class="pair"><div><label for="of-until"><b>Answer by</b></label><input type="date" id="of-until" name="until" value="${o.until ? localDay(asDate(o.until)) : ""}"></div><div><label for="of-start"><b>Start</b></label><input type="date" id="of-start" name="start" value="${t.start || ""}"></div></div>
    <div class="pair">${worth("buyout", "Buyout they pay")}${box("notice_days", "Their notice, in days", t.notice_days || "", 'inputmode="numeric"')}</div>`
    }`,
    "Save",
    async (said) => {
      const share = parseFloat(said.payout);
      if (!(share >= 0 && share <= 200)) throw new Error("How much of the variable is paid is a share, like 80%.");
      const changes = {
        country: said.country === "other" ? (LANDS[o.country] ? "" : o.country || "") : said.country,
        currency: MONEY_OF[said.country] || (LANDS[o.country] ? "" : o.currency),
        payout: share / 100,
        notice_days: said.notice_days.replace(/\D/g, ""),
      };
      for (const name of ["fixed", "variable", ...(now ? [] : ["joining_bonus", "stock", "buyout"])]) changes[name] = amountOf(said[name]);
      if (!now) changes.start = said.start;
      if (PLACE_OF[said.country]) changes.state = said.state;
      if (PLACE_OF[said.country] || ["germany", "japan"].includes(said.country)) changes.status = said.status;
      OFFERS = await api("offer/change", { id, changes: changedOf(changes, t), until: said.until || "" });
      await refresh();
      close();
      paintOffers(OFFERS);
      scrollTo(0, 0);
      toast("Saved. I go by your figures now.");
    },
  );
  const taxes = () => {
    const land = $("#of-country").value;
    $("#of-taxes").hidden = !(PLACE_OF[land] || ["germany", "japan"].includes(land));
    $("#of-place").hidden = !PLACE_OF[land];
    const other = MONEY_OF[land] && MONEY_OF[land] !== o.currency && t.fixed;
    $("#of-money").hidden = !other;
    if (other) $("#of-money").textContent = `The figures were in ${o.currency}. I don't convert them: write each one in ${MONEY_OF[land]}.`;
    if (PLACE_OF[land]) $("#of-place b").textContent = PLACE_OF[land];
  };
  $("#of-country").addEventListener("change", taxes);
  taxes();
}
/* only what the person really changed is theirs; the rest stays the bot's to keep up to date */
const changedOf = (changes, before) =>
  Object.fromEntries(Object.entries(changes).filter(([key, value]) => String(value ?? "") !== String(before[key] ?? (key === "payout" ? 0.8 : ""))));

function askForSheet(id, what) {
  const o = OFFERS.offers.find((x) => String(x.id) === id);
  sheetForm(
    what === "more" ? `Ask ${esc(o.company || "them")} for more` : `Ask ${esc(o.company || "them")} for time`,
    `<p>${what === "more" ? "I look up what others in this role are paid, pick one number with a reason, and write it as you." : "I write a short, friendly message with the day you need."} Nothing goes out before you say yes.</p>
    <div><label for="ofsaid"><b>${what === "more" ? "What matters most to you?" : "Until when?"}</b> <span class="soft small">Optional</span></label><textarea id="ofsaid" name="said" rows="2" maxlength="300" placeholder="${what === "more" ? "A higher fixed, a joining bonus, a later start" : "A week more"}"></textarea></div>`,
    "Write it",
    async ({ said }) => {
      await askBot(what, id, said.trim());
      close();
      offersPage();
    },
  );
}
const OFFERS_DO = {
  offeredit: (d) => offerSheet(d.id),
  offerask: (d) => askForSheet(d.id, d.what),
  askoffer: (d) => askBot("offer", d.id).then(offersPage, (error) => toast(error.message)),
  hurry: (d) => askBot("hurry", d.id).then(offersPage, (error) => toast(error.message)),
  costs: () =>
    say("Compare my offers by what it costs to live in each place: rent, food, travel, for the way I live. Say where each figure is from."),
};
