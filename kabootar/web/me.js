"use strict";
/* You: what the bot goes by, what it may do alone, and what it is connected to. */
const SITES = { linkedin: "LinkedIn", naukri: "Naukri", indeed: "Indeed", glassdoor: "Glassdoor" };
const SITE_USE = {
  linkedin: "Find people, read their posts, send what you approve",
  naukri: "See your matches and apply",
  indeed: "Apply there with your profile. I find its jobs without it",
  glassdoor: "Read whole reviews. I see the ratings without it",
};
const ALONE = [
  ["apply", "Send applications", "Only to jobs that passed every check, at most a few a day."],
  ["message", "Answer people I've already written to", "The first words to anyone always come to you."],
  ["email_send", "Send follow-up emails", "Only in a conversation you already approved."],
  ["profile_refresh", "Refresh my Naukri profile daily", "It changes no words. Recruiters see fresh profiles first."],
];
const FIELDS = [
  [
    "What I look for",
    [
      ["want", "What you want, in your own words", "long", "I want to move from support into data analysis, and I can't do night shifts"],
      ["roles", "Jobs", "list", "Data Analyst, Business Analyst"],
      ["places", "Places, best first", "list", "Pune, Bengaluru"],
      ["remote", "Remote is fine too", "switch"],
      ["pay", "Lowest pay for a job where you'd go to an office, a year", "money"],
      ["pay_remote", "Lowest pay for a fully remote job (empty: the same)", "money"],
      ["skills", "What you're good at", "list", "SQL, Excel, forecasting"],
      ["avoid", "Rank these last", "list", "Night shifts"],
    ],
  ],
  [
    "What you live on",
    [
      ["living_city", "Where you live", "pick"],
      ["living_people", "How many live on it, you included", "number"],
      ["living_rent", "Rent a month, in rupees", "number"],
      ["living_spend", "Everything else you spend in a month", "number"],
    ],
    "A job in another city should leave you the same savings and the same life. I work out from this what it has to pay.",
  ],
  [
    "Answers I may use on forms",
    [
      ["notice", "Notice period", "text", "60 days"],
      ["current_pay", "Current pay, as you'd say it", "text", ""],
      ["expected_pay", "Expected pay, as you'd say it", "text", ""],
      ["authorised", "Are you allowed to work in India?", "text", "Yes, I'm an Indian citizen"],
      ["relocation", "Would you move?", "text", "Yes, within India"],
    ],
  ],
  ["How I write as you", [["voice", "Your voice", "long", "Plain and direct. One specific detail. No flattery."]]],
];
const lakhs = (value, currency) =>
  currency && currency !== "INR" ? `${currency} ${Number(value).toLocaleString("en-US")}` : `${+(value / 1e5).toFixed(1)} lakh`;

function field([key, label, kind, hint]) {
  const value = D.settings[key],
    id = `p-${key}`;
  if (kind === "switch")
    return `<label class="switch"><input type="checkbox" data-set="${key}" ${value ? "checked" : ""}><span><b>${label}</b></span></label>`;
  if (kind === "long")
    return `<div class="q"><label for="${id}">${label}</label><textarea id="${id}" data-set="${key}" placeholder="For example: ${esc(hint)}">${esc(value)}</textarea></div>`;
  if (kind === "money") {
    const rupees = (D.settings.currency || "INR") === "INR";
    return `<div class="q"><label for="${id}">${label}</label><div class="unit"><input type="text" inputmode="decimal" id="${id}" data-set="${key}" data-money="${rupees ? 1e5 : 1}" value="${value ? +(value / (rupees ? 1e5 : 1)).toFixed(1) : ""}"><span>${rupees ? "lakh" : esc(D.settings.currency)}</span></div></div>`;
  }
  const from = D.settings.elsewhere;
  if (kind === "pick")
    return `<div class="q"><label for="${id}">${label}</label><select id="${id}" data-set="${key}">${from.cities.map((city) => `<option ${city === from.city ? "selected" : ""}>${city}</option>`).join("")}</select></div>`;
  if (kind === "number")
    return `<div class="q"><label for="${id}">${label}</label><input type="text" inputmode="numeric" id="${id}" data-set="${key}" data-money="1" value="${value || ""}" placeholder="${{ living_people: "1", living_rent: `I assume ${from.rent.toLocaleString("en-IN")}`, living_spend: `I assume ${from.spend.toLocaleString("en-IN")}` }[key]}"></div>`;
  const shown = Array.isArray(value) ? value.join(", ") : (value ?? "");
  return `<div class="q"><label for="${id}">${label}</label><textarea class="one" rows="1" id="${id}" data-set="${key}" ${kind === "list" ? 'data-list="1"' : ""} placeholder="${hint ? `For example: ${esc(hint)}` : "I'll ask each time until you fill this in"}">${esc(shown)}</textarea></div>`;
}

/* what a job elsewhere has to pay: abroad first, the nearest to home's lowest pay on top */
function payElsewhere() {
  const { rows, source, checked } = D.settings.elsewhere,
    line = (r) =>
      `<tr><th scope="row">${esc(r.city)}</th><td>${money(r.pay, r.currency)}</td><td class="soft">${r.currency === "INR" ? "" : money(r.at_home)}</td></tr>`,
    part = (title, some) =>
      `<tbody><tr><th colspan="3" class="soft small">${title}</th></tr>${some
        .sort((a, b) => a.at_home - b.at_home)
        .map(line)
        .join("")}</tbody>`;
  if (!rows.length) return '<p class="soft">Fill in your lowest pay above, and I\'ll show what a job in other cities has to pay.</p>';
  return `<table class="worths"><caption>What a job there has to pay, a year before tax</caption>${part(
    "Abroad",
    rows.filter((r) => r.currency !== "INR"),
  )}${part(
    "In India",
    rows.filter((r) => r.currency === "INR"),
  )}</table>
    <p class="small soft">Your savings stay the same in rupees. What you spend follows the city's prices and rents (<a href="${webLink(source)}" target="_blank" rel="noreferrer">Numbeo</a>, ${day(checked)}), and I add that country's tax for a single person. An estimate: check it before you say yes to an offer.</p>`;
}
/* the row for a job's place: its city, or the cheapest city I know in its country */
const worthIn = (place) =>
  D.settings.elsewhere.rows
    .filter((r) => r.city.toLowerCase() === place.toLowerCase() || r.country === place)
    .sort((a, b) => a.at_home - b.at_home)[0];

function meView(said) {
  const me = KB.me,
    notes = {
      "google-yes": "Google is connected.",
      "google-part": `Google is connected, but some boxes were left empty, so I can't ${andList(KB.state.google?.missing || ["do everything"])}.`,
      "google-no": "Google didn't give me permission. Nothing changed.",
    };
  $("#main").innerHTML =
    `<div class="wrap all"><section class="card"><h1>What I go by</h1><p class="soft">Change anything here and I'll use it from the next job on. Saved as you type.</p>
    ${notes[said] ? `<p class="note">${esc(notes[said])}</p>` : ""}
    ${FIELDS.map(([title, fields, why]) => `<h2>${title}</h2>${why ? `<p class="soft">${why}</p>` : ""}${fields.map(field).join("")}${why ? `<div id="elsewhere">${payElsewhere()}</div>` : ""}`).join("")}
    <h2 id="connections">What I'm connected to</h2><ul class="rows" id="links">${connections()}</ul>
    <label class="switch"><input type="checkbox" data-premium ${me.policy.premium ? "checked" : ""}><span><b>I have LinkedIn Premium</b><br><span class="small soft">Without it, LinkedIn allows ${plural(me.notes.month, "connection note")} a month, and I count them.</span></span></label>
    <h2>What I may do without asking</h2><p class="soft">Everything is off until you turn it on. Money, posts and first messages always ask.</p>
    ${ALONE.map(([kind, label, why]) => `<label class="switch"><input type="checkbox" data-mode="${kind}" ${me.policy.modes[kind] === "auto" ? "checked" : ""}><span><b>${label}</b><br><span class="small soft">${why}</span></span></label>`).join("")}
    ${signingIn(me)}${me.owner ? peopleView() : ""}
    <div class="row leave"><button class="btn" data-do="places">My city and the time of day</button><button class="btn" data-do="signout">Sign out</button></div></section></div>`;
  if (!KB.status) checkStatus();
  if (said) $("#connections").scrollIntoView({ block: "center" });
}

/* ---------- connections ---------- */
function connections() {
  const status = KB.status,
    row = (name, use, state, button) => `<li class="it"><div><b>${name}</b> ${state}<p class="small soft">${use}</p></div>${button}</li>`,
    on = '<span class="good small">Connected</span>',
    wait = '<span class="soft small">Checking</span>';
  const google = !KB.ways.google
    ? row("Google", "Gmail, Calendar and Drive", '<span class="soft small">Not set up on this server yet</span>', "")
    : row(
        "Google",
        "Read recruiter emails, see interviews, find old resumes",
        !status ? wait : status.google ? on : '<span class="warn small">Not connected</span>',
        `<a class="btn" href="/google/connect?back=me">${status?.google ? "Connect again" : "Connect"}</a>`,
      );
  const sites = Object.entries(SITES).map(([site, name]) =>
    row(
      name,
      SITE_USE[site],
      !status ? wait : status.sites[site] ? on : "",
      status?.google && !status.sites[site]
        ? `<button class="btn go" data-do="signmein" data-site="${site}">Sign me in</button>`
        : `<a class="btn" href="#/site/${site}">${status?.sites[site] ? "Open" : "Sign in"}</a>`,
    ),
  );
  const telegram = KB.ways.telegram
    ? row(
        "Telegram",
        "I ask there too, and you can answer with a tap",
        KB.me.telegram ? on : "",
        `<button class="btn" data-do="telegram">${KB.me.telegram ? "Change" : "Connect"}</button>`,
      )
    : "";
  return (
    google +
    sites.join("") +
    telegram +
    (status?.way_out
      ? row(
          "A phone's internet",
          "Indeed and a few others turn servers away. I reach them through a phone or computer of yours",
          status.way_out.name
            ? `<span class="good small">Works${KB.me.owner ? `, through ${esc(status.way_out.name)}` : ""}</span>`
            : '<span class="soft small">None online now</span>',
          `<button class="btn" data-do="wayout">${status.way_out.name ? "Add another" : "Set it up"}</button>`,
        )
      : "") +
    row(
      "Notifications on this device",
      Push.why(),
      Push.on ? '<span class="good small">On</span>' : "",
      Push.possible() ? `<button class="btn" data-do="push">${Push.on ? "Turn off" : "Turn on"}</button>` : "",
    )
  );
}
/* lending the server a device's internet: Tailscale on the device, once, and a yes in the network owner's list */
function wayOut() {
  const { join } = KB.status.way_out,
    link = (href, words) => `<a class="link" href="${esc(href)}" target="_blank" rel="noreferrer">${words}</a>`,
    apple = /iPhone|iPad/.test(navigator.userAgent),
    store = apple ? "https://apps.apple.com/app/tailscale/id1470499037" : "https://play.google.com/store/apps/details?id=com.tailscale.ipn";
  const steps = [
    ...(join && KB.me.owner ? [`${link(join, "Let the server into your Tailscale network")} and press <b>Connect</b>. Only once.`] : []),
    KB.me.owner
      ? `Install ${link(store, "Tailscale")} on the phone and sign in. For someone else's phone, ${link("https://login.tailscale.com/admin/users", "invite them")} first. It's free for six people.`
      : `Ask whoever invited you here for an invitation to their Tailscale network, then install ${link(store, "Tailscale")} and sign in.`,
    "In the Tailscale app: <b>Exit node</b>, then <b>Run exit node</b>.",
    ...(/Android/.test(navigator.userAgent) || !apple
      ? [
          "On Android, only if I keep losing the phone while its screen is off: phone Settings, Apps, Tailscale, Battery, <b>Unrestricted</b>. It uses more battery.",
        ]
      : []),
    KB.me.owner
      ? `${link("https://login.tailscale.com/admin/machines", "Open the list of devices")}. Next to the phone: the three dots, <b>Edit exit node</b>, tick it, <b>Save</b>.`
      : "Tell them it's done: they tick your phone once in their list.",
  ];
  sheet(
    `<div class="stack"><h2 id="sheet-title">Lend me a phone's internet</h2><p>I use it only for the job sites that turn servers away, a few pages at a time. I can't see anything on the phone. It uses a little battery and data; switch it off there any time.</p><ol class="howto">${steps.map((step) => `<li>${step}</li>`).join("")}</ol><p class="small soft">I look for it every minute and use whichever device is online.</p><div class="row"><button class="btn go" data-do="wayout-look">Look now</button><button class="btn" data-do="close">Close</button></div></div>`,
  );
}
async function lookForWayOut() {
  await checkStatus(true);
  const name = KB.status?.way_out?.name;
  toast(name ? "Found it. It works." : "I can't see one yet. It can take a minute after the last step.");
  if (name) close();
}
/* signed in for a request that waited for it: back to that request */
function backToRequest() {
  const after = JSON.parse(sessionStorage.getItem("kb.after") || "null"),
    here = location.hash.match(/^#\/approve\/([\w-]+)$/)?.[1],
    x = here && itemById(here);
  if (after && KB.status.sites[after.site]) {
    sessionStorage.removeItem("kb.after");
    toast(`${SITES[after.site]} is connected.`, null, "", true);
    if (here !== after.id) return go(`#/approve/${after.id}`);
  }
  if (x && !!$(".signline") !== signedOut(x) && !typing()) redraw();
}
/* while the bot signs them in, in its chat: looked at now and then */
let afterLooked = 0;
function watchSignIn() {
  if (!sessionStorage.getItem("kb.after") || !location.hash.startsWith("#/chat") || Date.now() - afterLooked < 12000) return;
  afterLooked = Date.now();
  checkStatus(true);
}
async function checkStatus(fresh) {
  try {
    KB.status = await api(`status${fresh ? "?fresh=1" : ""}`);
  } catch {
    return;
  }
  backToRequest();
  if ($("#links")) $("#links").innerHTML = connections();
}
async function connectTelegram() {
  try {
    const { link } = await api("telegram/link", {});
    sheet(
      `<div class="stack"><h2 id="sheet-title">Connect Telegram</h2><p>Telegram opens with my chat. Press <b>Start</b> there, then come back.</p><div class="row"><a class="btn go" href="${esc(link)}" target="_blank" rel="noreferrer" data-do="telegram-wait">Open Telegram</a><button class="btn" data-do="close">Not now</button></div><p class="small soft" id="tg" role="status"></p></div>`,
    );
  } catch (error) {
    toast(error.message);
  }
}
async function waitForTelegram() {
  if ($("#tg")) $("#tg").textContent = "Waiting for you to press Start";
  for (let i = 0; i < 100 && $("#sheet").open; i++) {
    await new Promise((done) => setTimeout(done, 3000));
    if (document.hidden) continue;
    await refresh();
    if (KB.me.telegram) {
      close();
      toast("Telegram is connected.");
      return route();
    }
  }
}

/* ---------- notifications ---------- */
const Push = {
  on: false,
  possible: () => !!("serviceWorker" in navigator && "PushManager" in window && window.Notification && Notification.permission !== "denied"),
  why() {
    if (this.possible()) return "I ring when something needs you";
    const apple = /iPhone|iPad/.test(navigator.userAgent) || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1); // an iPad says it is a Mac
    if (apple && !navigator.standalone) return "On an iPhone or iPad, first add me to your Home Screen: tap Share, then Add to Home Screen";
    return window.Notification?.permission === "denied"
      ? "Your browser blocks them. You can allow them from the lock icon next to the address"
      : "This browser can't ring";
  },
  async look() {
    if (!("serviceWorker" in navigator)) return;
    const worker = await navigator.serviceWorker.register("/worker.js");
    if (window.Notification?.permission === "granted") this.on = !!(await worker.pushManager.getSubscription());
  },
  async turn() {
    const worker = await navigator.serviceWorker.ready,
      now = await worker.pushManager.getSubscription();
    if (now) {
      await api("push/off", { endpoint: now.endpoint });
      await now.unsubscribe();
    } else {
      if ((await Notification.requestPermission()) !== "granted") throw new Error("Your browser said no to notifications.");
      const made = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: KB.push });
      await api("push", { endpoint: made.endpoint });
    }
    this.on = !now;
  },
};
Push.look().catch(() => {});

/* ---------- signing in, and the others on this server ---------- */
function signingIn(me) {
  const names = { password: "Email and password", google: "Google", telegram: "Telegram" },
    mail = me.logins.find((login) => login.kind === "password")?.label || KB.state.google?.email || "";
  return `<h2>How you sign in</h2><ul class="rows">${me.logins.map((login) => `<li class="it"><div><b>${names[login.kind]}</b> <span class="soft">${esc(login.label || "")}</span></div></li>`).join("")}</ul>
    <form id="password" class="q"><label for="pw-mail">${me.logins.some((login) => login.kind === "password") ? "Change your email or password" : "Add an email and password"}</label><input type="email" id="pw-mail" autocomplete="username" value="${esc(mail)}" placeholder="Email">${me.logins.some((login) => login.kind === "password") ? `<input type="password" id="pw-old" autocomplete="current-password" placeholder="Current password" aria-label="Current password">` : ""}<input type="password" id="pw-new" autocomplete="new-password" placeholder="New password, 10 characters or more" aria-label="New password"><p class="small bad" id="pwsay" role="alert"></p><div class="row"><button class="btn">Save</button><button type="button" class="btn bare" data-do="signout-others">Sign out everywhere else</button></div></form>`;
}
const STATES = { new: "their place is being made", setup: "answering the first questions", ready: "all set" };
const peopleView =
  () => `<h2>Who else lives here</h2><p class="soft">Everyone has their own bird, files and approvals. You can't see theirs, and they can't see yours.</p><ul class="rows">
  ${(KB.people || []).map((p) => `<li class="it"><div><b>${esc(p.name)}</b> <span class="soft">${STATES[p.state]}</span></div><button class="btn" data-do="relink" data-id="${p.id}">New sign-in link</button></li>`).join("")}</ul>
  <form id="invite" class="q"><label for="who">Invite someone</label><div class="row tight"><input type="text" id="who" placeholder="Their first name" autocomplete="off"><button class="btn">Make a link</button></div></form>`;
async function invite(body, name) {
  try {
    const { link } = await api("invite", body);
    sheet(
      `<div class="stack"><h2 id="sheet-title">A link for ${esc(name)}</h2><p>Send it to them. It works once, for 7 days, and lets them ${body.person ? "sign in" : "set up their own place"}.</p><input type="text" readonly id="link" value="${esc(link)}" aria-label="Link"><div class="row"><button class="btn go" data-do="copy">Copy</button>${navigator.share ? '<button class="btn" data-do="share">Send</button>' : ""}<button class="btn bare" data-do="close">Done</button></div></div>`,
    );
  } catch (error) {
    toast(error.message);
  }
}

/* ---------- a window on their own browser, to sign in to a site ---------- */
const Site = { name: "", timer: 0, info: null, big: 0, text: "", wheel: 0 };
function siteView(name) {
  if (!SITES[name]) return go("#/me");
  const back = KB.me.state === "setup" ? "#/setup" : "#/me";
  Object.assign(Site, { name, info: null, big: SMALL() ? 1 : 0 });
  $("#main").innerHTML =
    `<div class="wrap site"><section class="card"><div class="between"><h1>Sign in to ${SITES[name]}</h1><a class="btn" href="${back}">Cancel</a></div>
      ${KB.status?.google ? `<p class="note">I can do this for you: I read the code they email. <button class="btn" data-do="signmein" data-site="${name}">Sign me in</button></p>` : ""}<p class="note">Pick email and a code, or your password. "Continue with Google" and passkeys belong to your own phone and don't work in here.</p><p class="soft">Below is a browser that belongs only to you. Tap a box in the picture, type here below, then tap the next box, as you always do. Enter works too. Your password goes to ${SITES[name]}, and I don't keep it. To end it, sign out here the same way.</p>
      <form id="typing" class="row tight"><input type="text" id="keys" class="masked" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="Tap a box in the picture, then type here" aria-label="Text to type"><button class="btn">Type</button></form>
      <div class="row small keys"><button class="btn" data-site="show">Show typing</button><button class="btn" data-key="Tab">Next box</button><button class="btn" data-key="Enter">Enter</button><button class="btn" data-key="Backspace">Delete</button><button class="btn" data-site="scroll">Scroll</button><button class="btn" data-site="big">${BIGGER[Site.big]}</button></div>
      <div class="row done"><button class="btn go" data-do="sitedone">I'm signed in</button><span class="soft small" id="sitesay" role="status">Press this when the picture shows your account.</span></div>
      <div class="screen ${Site.big ? "big" : ""}" style="--zoom: ${ZOOM[Site.big]}"><p class="empty">Opening ${SITES[name]}. The first time takes a few seconds.</p></div></section></div>`;
  api("site", { act: "open", site: name }).then(
    () => (Site.timer = setTimeout(watchSite, 2500)),
    (error) => ($(".screen").innerHTML = `<p class="empty">${esc(error.message)}</p>`),
  );
}
const ZOOM = [1, 1.95, 2.9], // a form in the middle of a page fills a phone at the second
  BIGGER = ["Bigger", "Bigger", "Smaller"];
function enlarge(screen) {
  screen.classList.toggle("big", !!Site.big);
  screen.style.setProperty("--zoom", ZOOM[Site.big]);
  const img = $("img", screen);
  if (img && Site.big) screen.scrollLeft = (img.clientWidth - screen.clientWidth) / 2;
}
async function watchSite() {
  clearTimeout(Site.timer);
  const screen = $(".screen");
  if (!screen) return;
  try {
    const shot = await api("site", { act: "look" });
    if (!shot.picture) throw new Error(shot.error || "no picture");
    let img = $("img", screen);
    if (!img) {
      screen.innerHTML = `<img alt="What your browser shows. Tap to click.">`;
      img = $("img", screen);
      img.onload = () => {
        if (!Site.centred) enlarge(screen);
        Site.centred = true;
      };
      Site.centred = false;
    }
    img.src = `data:image/jpeg;base64,${shot.picture}`;
    Site.info = shot;
    paintBrowser(shot);
  } catch {
    /* the page is changing: the next picture will do */
  }
  Site.timer = setTimeout(watchSite, document.hidden ? 5000 : 900);
}
/* what was typed and not sent yet belongs to the box that was tapped before */
async function flushKeys() {
  const box = $("#keys"),
    text = box?.value;
  if (!text) return;
  box.value = "";
  await siteAct({ act: "text", text });
}
async function siteAct(body) {
  try {
    await api("site", body);
    watchSite();
  } catch (error) {
    $("#sitesay").textContent = error.message;
  }
}
async function siteDone(button) {
  button.disabled = true;
  $("#sitesay").textContent = "Checking";
  try {
    const { in: signedIn } = await api("site", { act: "check", site: Site.name });
    if (!signedIn) throw new Error(`${SITES[Site.name]} doesn't look signed in yet. Finish in the picture, then try again.`);
    KB.status = null;
    const after = JSON.parse(sessionStorage.getItem("kb.after") || "null");
    if (KB.state.setup) (KB.state.setup.sites ??= {})[Site.name] = true;
    toast(`${SITES[Site.name]} is connected.`, null, "", true);
    if (after?.site === Site.name) return checkStatus(); // back to what waited for it
    go(KB.me.state === "setup" ? "#/setup" : "#/me");
  } catch (error) {
    button.disabled = false;
    $("#sitesay").textContent = error.message;
  }
}
