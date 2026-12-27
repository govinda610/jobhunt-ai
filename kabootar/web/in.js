"use strict";
/* The door: sign in, or take up an invite. */
const INVITE = location.pathname.match(/^\/join\/([\w-]+)$/)?.[1];
const SAY = {
  late: "That took too long. Try once more.",
  "google-no": "Google didn't sign you in. Try again, or use another way.",
  "google-unknown": "I don't know that Google account yet. Sign in another way first, then connect Google in the app.",
};
const old = () => false,
  ready = () => 1,
  toast = () => {}; // the birds ask about requests; at the door there are none
const door = (bird, title, line, body, foot = "") =>
  ($("#main").innerHTML =
    `<div class="wrap first door"><section class="card"><p class="brand">Kabootar</p><div class="who">${pg(bird, "guide")}<div><h1>${title}</h1><p>${line}</p></div></div>${body}<p class="small bad" id="say" role="alert"></p>${foot}</section></div>`);
const say = (text) => ($("#say").textContent = text || "");
const mail = (button, fresh) =>
  `<form id="mail" novalidate><div class="q"><label for="email">Email</label><input type="email" id="email" autocomplete="username" required></div>
   <div class="q"><label for="password">Password</label><div class="unit"><input type="password" id="password" autocomplete="${fresh ? "new-password" : "current-password"}" ${fresh ? 'minlength="10"' : ""} required><button type="button" class="link" data-peek>Show</button></div>${fresh ? '<div class="from">10 characters or more. A short sentence works well.</div>' : ""}</div><button class="btn go">${button}</button></form>`;
const google = (to, text) =>
  `<a class="btn wide" href="${to}"><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="#4285F4" d="M23 12.3c0-.8-.1-1.500-.2-2.300H12v4.300h6.200a5.300 5.300 0 0 1-2.300 3.500v2.900h3.700c2.200-2 3.400-5 3.400-8.400z"/><path fill="#34A853" d="M12 23.500c3.100 0 5.700-1 7.600-2.800l-3.700-2.900c-1 .7-2.300 1.100-3.900 1.100-3 0-5.500-2-6.400-4.700H1.800v3A11.500 11.500 0 0 0 12 23.500z"/><path fill="#FBBC05" d="M5.600 14.200a6.900 6.900 0 0 1 0-4.400v-3H1.800a11.500 11.500 0 0 0 0 10.400z"/><path fill="#EA4335" d="M12 5.100c1.700 0 3.200.6 4.400 1.700l3.300-3.300A11.500 11.500 0 0 0 1.800 6.800l3.800 3C6.500 7.100 9 5.100 12 5.100z"/></svg>${text}</a>`;

async function signIn() {
  const ways = await api("ways", {});
  door(
    "chai",
    "Back already?",
    "Good. I kept your letters dry.",
    `<div class="ways">${ways.google ? google("/google/in", "Continue with Google") : ""}${ways.telegram ? '<button class="btn wide" id="telegram">Continue with Telegram</button>' : ""}</div>${ways.google || ways.telegram ? '<p class="or"><span>or</span></p>' : ""}${mail("Sign in")}`,
    `<p class="small soft">Forgot your password? Ask the person who invited you for a new sign-in link.</p><p class="small soft">New here? You need an invite from someone who has a pigeon.</p><p class="small"><a href="/about" target="_blank">What is this?</a></p>`,
  );
  say(SAY[new URLSearchParams(location.search).get("say")]);
  if ($("#telegram")) $("#telegram").onclick = withTelegram;
}
async function join() {
  let who;
  try {
    who = await api("join/look", { code: INVITE });
  } catch (error) {
    const inside = (await fetch("/api/notice")).ok; // their own old invite, opened again
    if (inside)
      return door(
        "chai",
        "You're already in",
        "This invite did its job. You don't need it any more.",
        `<a class="btn go" href="/">Go to my birds</a>`,
      );
    return door("sleep", "This invite is used up", esc(error.message), `<a class="btn go" href="/in">I have an account</a>`);
  }
  const first = esc((who.name || "").split(" ")[0]);
  door(
    who.known ? "chai" : "post",
    who.known ? `Hello, ${first}` : `${first ? `${first}, you` : "You"}'ve got a pigeon`,
    who.known
      ? "Choose how you want to sign in from now on."
      : "I find jobs, write your applications, and carry them. Nothing leaves in your name until you say yes.",
    `${who.google ? `<div class="ways">${google(`/google/join?invite=${INVITE}`, "Continue with Google")}</div><p class="or"><span>or</span></p>` : ""}${who.known ? "" : `<div class="q"><label for="name">Your name</label><input type="text" id="name" autocomplete="name" required value="${esc(who.name)}"></div>`}${mail(who.known ? "Save and go in" : "Make my place", true)}`,
    `<p class="small soft">By going in you agree to what's on <a href="/privacy" target="_blank">one short page about your data</a>.</p>`,
  );
}
async function withTelegram() {
  try {
    const { link, number } = await api("telegram/begin", {});
    door(
      "letter",
      "Look in Telegram",
      "Press Start there. I'll ask which number you see here.",
      `<p class="number num">${number}</p><a class="btn go wide" href="${esc(link)}" target="_blank" rel="noreferrer">Open Telegram</a>`,
      `<button class="btn bare" id="back">Another way</button>`,
    );
    $("#back").onclick = signIn;
    for (let i = 0; i < 200 && $(".number"); i++) {
      await new Promise((done) => setTimeout(done, 2000));
      if ((await api("telegram/wait", {})).in) return location.replace("/");
    }
  } catch (error) {
    say(error.message);
  }
}
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const button = $("#mail button.go"),
    body = { email: $("#email").value, password: $("#password").value, code: INVITE, name: $("#name")?.value };
  say("");
  if ($("#name") && !body.name.trim()) return ($("#name").focus(), say("What should I call you?"));
  if (!/^\S+@\S+\.\S+$/.test(body.email.trim())) return ($("#email").focus(), say("That doesn't look like an email address."));
  if (!body.password) return ($("#password").focus(), say("The password is missing."));
  button.disabled = true;
  try {
    await api(INVITE ? "join" : "signin", body);
    takeOff($(".guide"));
    setTimeout(() => location.replace("/"), CALM.matches ? 0 : 450);
  } catch (error) {
    button.disabled = false;
    say(error.message);
  }
});
document.addEventListener("click", (e) => {
  if (!e.target.matches("[data-peek]")) return;
  const box = $("#password");
  box.type = box.type === "password" ? "text" : "password";
  e.target.textContent = box.type === "password" ? "Show" : "Hide";
});
City.start();
City.go("today", true);
(INVITE ? join() : signIn()).catch((error) => door("sleep", "Nobody's home", esc(error.message), `<a class="btn go" href="">Try again</a>`));
