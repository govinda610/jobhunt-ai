"use strict";
/* One company: what it is like to work there, what it pays, how it interviews, who you know there and what is open. What I know is
   shown with where it is from and its day; what I don't know is one tap away. */
const COMPANY = new Map(); // id -> what the server said, shown at once when the page is opened again
const companyLink = (x) => (x.companyId ? `<a class="who-link" href="#/company/${x.companyId}">${esc(x.company)}</a>` : esc(x.company || ""));

/* ---------- where the person came from, for the way back ---------- */
let cameFrom = "";
addEventListener("hashchange", (e) => {
  const before = new URL(e.oldURL).hash;
  if (/^#\/(jobs|applied|people|approve|week|offers|today|chat)?/.test(before) && !/^#\/(company|round)/.test(before)) cameFrom = before;
});
const wayBack = (otherwise) => {
  const to = cameFrom || otherwise,
    name = { jobs: "Jobs", applied: "Applications", people: "People", approve: "Approve", week: "Your week", offers: "Offers", chat: "Chat" }[
      to.split("/")[1]
    ];
  return `<a class="btn bare tojobs" href="${esc(to)}">${icon("back")}${name || "Today"}</a>`;
};

/* ---------- a page that is fetched: what is known of it is shown at once, never under the person's hands ---------- */
async function fetchedPage(hash, known, fetch_, paint, gone) {
  if (known) paint(known);
  else $("#main").innerHTML = `<div class="wrap track one"><section class="card"><p class="fetching soft">Fetching what I know</p></section></div>`;
  try {
    const found = await fetch_();
    if (location.hash !== hash || $("#sheet").open) return;
    paint(found);
    askFollows();
  } catch (error) {
    if (location.hash === hash && !known)
      $("#main").innerHTML =
        `<div class="wrap all"><section class="card"><h1>${error.status === 404 ? gone : "I can't fetch that right now"}</h1><p>${error.status === 404 ? "" : esc(error.message)}</p><div class="row after"><a class="btn go" href="#/today">Today</a></div></section></div>`;
  }
}

/* ---------- work the bot was given with a button: it says so until the result is there ---------- */
const askedAt = (what, id) => load("asked", {})[`${what}:${id}`] || 0;
const isAsked = (what, id, madeAt = 0) => Date.now() - askedAt(what, id) < 6 * 36e5 && askedAt(what, id) > madeAt;
async function askBot(what, id) {
  await api("askbot", { what, id: +id });
  save("asked", { ...load("asked", {}), [`${what}:${id}`]: Date.now() });
}
/* looks again every 20 seconds while something was asked for on this page */
let lookAgain;
function watchFor(hash, look) {
  clearTimeout(lookAgain);
  lookAgain = setTimeout(() => location.hash === hash && !document.hidden && look(), 20000);
}

/* ---------- money ---------- */
const CURRENCY = { INR: "en-IN", USD: "en-US", GBP: "en-GB", EUR: "de-DE", CHF: "de-CH", SGD: "en-SG", AED: "en-AE", JPY: "ja-JP" };
function money(amount, currency = "INR") {
  if (currency === "INR" && Math.abs(amount) >= 1e5) {
    const [by, word] = Math.abs(amount) >= 1e7 ? [1e7, "crore"] : [1e5, "lakh"];
    return `₹${+(amount / by).toFixed(2)} ${word}`;
  }
  try {
    return new Intl.NumberFormat(CURRENCY[currency] ? "en-GB" : "en", {
      style: "currency",
      currency,
      currencyDisplay: "narrowSymbol",
      maximumFractionDigits: 0,
    }).format(amount);
  } catch {
    return `${Math.round(amount).toLocaleString("en-IN")} ${currency || ""}`.trim(); // a currency nobody knows
  }
}
const BASIS = { ctc: "a year, all included", in_hand: "in hand", net: "after tax", base: "a year, fixed" };

/* ---------- the page ---------- */
function companyPage(id) {
  const look = () =>
    fetchedPage(
      `#/company/${id}`,
      COMPANY.get(id),
      async () => {
        const c = await api("company", { id: +id });
        COMPANY.set(id, c);
        return c;
      },
      (c) => (paintCompany(c), isAsked("company", id, cardMade(c)) && watchFor(`#/company/${id}`, look)),
      "I don't know that company",
    );
  return look();
}
/* the card carries a day only: one from today counts as made after the asking when the text changed */
const cardMade = (c) => (c.card && c.card.at === localDay() ? Date.now() : c.card ? Date.parse(c.card.at) : 0);
const dated = (at) => (at ? longAgo(at.length === 10 ? `${at}T12:00:00` : at) : "");
const linesOfCard = (lines) => `<ul class="told">${lines.map((line) => `<li>${markedUp(line)}</li>`).join("")}</ul>`;
/* light markdown of a file the bot wrote: bold, and links to where it read it */
const markedUp = (text) =>
  bold(text)
    .replace(/^([A-Z][\w ,()-]{2,34}):(?= )/, "<b>$1:</b>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>')
    .replace(
      /(^|[\s(])(https?:\/\/[^\s<)]+)/g,
      (all, lead, url) => `${lead}<a href="${url}" target="_blank" rel="noreferrer">${esc(hostOf(url))}</a>`,
    );
const none = (lines) => !lines?.length || lines.every((line) => /^(none|no red flags?|nothing)\b/i.test(line));

function paintCompany(c) {
  const card = c.card,
    asked = isAsked("company", c.id, cardMade(c)),
    does = card?.does?.join(" ") || (c.about && cap(c.about.replace(/^listed as [^;]+; ?/, ""))),
    aged = card && Date.now() - Date.parse(card.at) > 60 * 864e5;
  const more = asked
    ? `<p class="note">I'm reading up on ${esc(c.name)} since ${clock(askedAt("company", c.id))}. It shows here when I'm done; you can go on with something else.</p>`
    : !card
      ? `<div class="note asknote"><p>I haven't read up on ${esc(c.name)} yet: what people say, how they interview, what they pay.</p><button class="btn go" data-do="askcompany" data-id="${c.id}">Find out more</button></div>`
      : "";
  $("#main").innerHTML = `<div class="wrap track one firm"><section class="card">${wayBack("#/jobs")}
    <header><span class="box ${colour(c.name)}" aria-hidden="true">${esc(initials(c.name))}</span><div><h1>${esc(c.name)}</h1>${c.type ? `<p class="soft">${esc(TYPE[c.type.toLowerCase()] || cap(c.type))}</p>` : ""}</div></header>
    ${does ? `<p class="does">${markedUp(does)}</p>` : ""}
    ${c.never ? `<p class="note bad"><b>I never show you ${esc(c.name)}.</b> I don't read their site, and their jobs are left out everywhere. <button class="link" data-do="companytier" data-act="neither" data-id="${c.id}">Show it again</button></p>` : ""}
    ${card?.verdict ? `<p class="lead"><b>My verdict:</b> ${markedUp(card.verdict.join(" "))}</p>` : ""}
    <div class="row">${c.never ? "" : `<button class="btn" data-do="companytier" data-act="${c.followed ? "neither" : "follow"}" data-id="${c.id}" aria-pressed="${c.followed}">${c.followed ? "Following" : "Follow"}</button>`}${c.careers ? `<a class="btn" href="${webLink(c.careers)}" target="_blank" rel="noreferrer">Their career site</a>` : ""}${c.never ? "" : `<button class="btn bare" data-do="nevercompany" data-id="${c.id}">Never show me this company</button>`}</div>
    ${c.followed ? `<p class="small soft">${followWords(c)}</p>` : ""}${more}
    ${none(card?.flags) ? "" : `<section class="flags"><h2>Watch out</h2>${linesOfCard(card.flags)}</section>`}
    <div class="pairs"><section><h2>What employees say</h2>${theySay(c)}</section>
    <section><h2>What they pay</h2>${theyPay(c)}</section>
    ${card?.interviews ? `<section><h2>How interviews go</h2>${linesOfCard(card.interviews)}<p class="small soft">Reported by others, so it can go differently for you.</p></section>` : ""}
    ${card?.news ? `<section><h2>News and layoffs</h2>${linesOfCard(card.news)}</section>` : ""}
    ${
      !card && c.intel
        ? `<section><h2>What I found so far</h2><ul class="told">${intelOf(c)
            .map((line) => `<li>${esc(line)}</li>`)
            .join("")}</ul><p class="small soft">My notes, ${dated(c.intelAt)}</p></section>`
        : ""
    }
    <section><h2>Who you know there</h2>${c.people.length ? `<ul class="rows">${c.people.map(personThere).join("")}</ul>` : `<p class="soft">Nobody yet. ${c.never ? "" : `<button class="link" data-do="findthere" data-id="${c.id}">Find someone</button>`}</p>`}</section></div>
    ${c.never ? "" : `<section><h2>Open jobs that fit you</h2>${c.jobs.length ? `<ul class="rows">${c.jobs.map(jobLine).join("")}</ul>${c.more ? `<p class="small soft">And ${c.more} more in Jobs.</p>` : ""}` : `<p class="soft">None right now.${c.followed ? "" : " Follow them, and I read their career site twice a day."}</p>`}</section>`}
    ${yourApplicationsThere(c)}
    ${card ? `<p class="small soft sourced">I read this up ${dated(card.at)}${card.sources ? `: ${card.sources.map(markedUp).join("; ")}` : ""}. ${asked ? "" : `<button class="link" data-do="askcompany" data-id="${c.id}">${aged ? "That's a while ago. Look again" : "Look again"}</button>`}</p>` : ""}</section></div>`;
}
const TYPE = {
  product: "Makes its own product",
  gcc: "The India office of a company abroad",
  services: "Works for other companies (services)",
  startup: "Startup",
  staffing: "Recruiting agency",
  consultancy: "Consultancy",
  "consultancy/staffing": "Consultancy or recruiting agency",
};
const followWords = (c) =>
  c.site?.last_ok
    ? `I read their whole career site twice a day. Last ${agoIn(Date.parse(c.site.last_ok))}: ${plural(c.site.found, "job")}, ${c.site.fits} in your line of work.`
    : "I read their whole career site twice a day, starting with my next round.";

function theySay(c) {
  const rows = c.ratings.map((r) => {
    const near = r.near.map(([what, rating, n]) => `${esc(what)}: <b>${rating}</b> from ${n}`).join(". ");
    return `<li><b class="score">${r.rating}</b><div><b>${r.url ? `<a href="${webLink(r.url)}" target="_blank" rel="noreferrer">${esc(SITE_NAMES[r.source] || cap(r.source))}</a>` : esc(SITE_NAMES[r.source] || cap(r.source))}</b><span class="small soft">${plural(r.reviews, "review")}, looked up ${dated(r.at)}</span>${near ? `<span class="small">${near}</span>` : ""}${r.reviews < 25 ? `<span class="small soft">So few that it says little.</span>` : ""}</div></li>`;
  });
  const said = c.card?.reviews || [];
  return `${rows.length ? `<ul class="scores">${rows.join("")}</ul>` : `<p class="soft">${c.ratedAt ? `No review site has them (looked ${dated(c.ratedAt)}).` : "Not looked up yet."}</p>`}
    ${c.culture !== null && c.culture !== undefined ? `<p class="small soft">My reading${c.intelAt ? `, ${dated(c.intelAt)}` : ""}: culture ${c.culture} of 5, outlook ${c.outlook ?? "?"} of 5.</p>` : ""}
    ${said.length ? `<ul class="told">${said.map((s) => `<li>${s.near ? `<i class="stage">Close to you</i> ` : ""}${markedUp(s.text)}</li>`).join("")}</ul>` : ""}`;
}
function theyPay(c) {
  const amount = (p) => (p.low === p.high ? money(p.low, p.currency) : `${money(p.low, p.currency)} to ${money(p.high, p.currency)}`),
    seen = c.pay.map(
      (p) =>
        `<li class="it"><div><b>${amount(p)}</b> <span class="small">${esc(BASIS[p.basis] || "")}</span><p class="small soft">${esc([cap(p.role.replace(/[-_]/g, " ")), p.city].filter(Boolean).join(", "))}. ${p.url ? `<a href="${webLink(p.url)}" target="_blank" rel="noreferrer">${esc(p.source || hostOf(p.url))}</a>` : esc(p.source || "Source not noted")}, ${dated(p.date)}</p></div></li>`,
    ),
    stated = c.stated.map(
      (p) =>
        `<li class="it"><div><b>${esc(p.pay)}</b><p class="small soft"><a href="#/jobs/${p.job}">${esc(p.title)}</a>${p.where ? `, ${esc(p.where)}` : ""}. In their own posting, seen ${dated(p.at)}</p></div></li>`,
    );
  if (!seen.length && !stated.length) return `<p class="soft">I haven't seen a figure from them.</p>`;
  return `<ul class="rows">${[...seen, ...stated].slice(0, 7).join("")}</ul>${c.pay.length && c.card?.pay && seen.length < 2 ? linesOfCard(c.card.pay) : ""}`;
}
function yourApplicationsThere(c) {
  const rows = applications().filter((a) => c.applications.includes(a.id) || (!a.id && a.companyId === c.id));
  return rows.length ? `<section><h2>Your applications there</h2><ul class="rows">${rows.map((a) => appRow(a, true)).join("")}</ul></section>` : "";
}

/* ---------- what the person does with it ---------- */
async function companyTier(id, act) {
  const { name } = await api("company/change", { id: +id, act });
  Net.at = ""; // who to write to is made again without them
  for (const job of EXTRA.values()) if (String(job.companyId) === String(id)) EXTRA.delete(job.id);
  await refresh();
  nav();
  await companyPage(String(id));
  return name;
}
const COMPANY_DO = {
  askcompany: (d) =>
    askBot("company", d.id).then(
      () => paintCompany(COMPANY.get(d.id)) || companyPage(d.id),
      (error) => toast(error.message),
    ),
  companytier: (d) =>
    companyTier(d.id, d.act).then(
      (name) =>
        toast(d.act === "follow" ? `I follow ${name} now: their career site, twice a day.` : `Done. ${name} is like any other company again.`),
      (error) => toast(error.message),
    ),
  nevercompany(d) {
    const c = COMPANY.get(d.id);
    sheet(`<div class="stack"><h2 id="sheet-title">Never show you ${esc(c.name)}?</h2><p>Their jobs leave your lists, now and whenever a new one turns up, and I stop reading their site. ${c.applications.length ? "What you applied to stays under Applications." : ""} You can take it back here.</p>
      <div class="row"><button class="btn go" data-do="nevercompanyyes" data-id="${c.id}">Never show it</button><button class="btn" data-do="close">Cancel</button></div></div>`);
  },
  nevercompanyyes(d) {
    const act = COMPANY.get(d.id).followed ? "follow" : "neither"; // what Undo brings back
    close();
    companyTier(d.id, "never").then(
      (name) => toast(`You won't see ${name} again.`, () => DO.companytier({ id: d.id, act }), "Undo", true),
      (error) => toast(error.message),
    );
  },
  findthere: (d) => say(`Find someone at ${COMPANY.get(d.id).name} who could tell me about working there, or refer me, and tell me who and why.`),
};
