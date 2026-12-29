"use strict";
/* A job the person found themselves: its link goes in here (typed, pasted anywhere, or shared from another app), and the job comes
   out on its own page, read and scored like the others. What takes longer goes on there, in the list of checks. */
const Add = {
  url: "",
  error: "",
  paste: false, // the link would not open: its text can be pasted instead
  reading: false,
  since: 0,
  jobs: {}, // id -> {url, step}: jobs still being checked
  /* the checks of a job that are being done right now */
  doing: (id) => ({ rate: ["rating"], judge: ["employer", "judged"] })[Add.jobs[id]?.step] || [],
};
const linkIn = (text) => String(text).match(/https?:\/\/[^\s<>"']+/i)?.[0] || "";
/* only a link, not a sentence with one in it */
const isLink = (text) => /^https?:\/\/[^\s/]+\.[^\s]+$/i.test(String(text).trim());
const addHash = (text) => `#/add/${encodeURIComponent(linkIn(text))}`;
const goAdd = (text) => go(addHash(text));

/* what another app on the phone shared (worker.js): a link is read as a job, anything else goes into our chat, not sent yet */
async function addShared() {
  const store = await caches.open("kb-shared").catch(() => null),
    words = (await (await store?.match("/shared/words"))?.text()) || "",
    files = [];
  for (let i = 0; i < 10; i++) {
    const kept = await store?.match(`/shared/${i}`);
    if (!kept) break;
    files.push(
      new File([await kept.blob()], decodeURIComponent(kept.headers.get("X-Name") || "file"), { type: kept.headers.get("Content-Type") || "" }),
    );
  }
  await caches.delete("kb-shared").catch(() => {});
  if (!files.length && linkIn(words)) return location.replace(addHash(words));
  if (!files.length && !words) toast("Nothing came through. Copy it, and paste it here.");
  Talk.drafts[HOME] = [Talk.drafts[HOME], words].filter(Boolean).join("\n");
  location.replace("#/chat/home");
  for (const file of files) await attach(HOME, file);
}
function addPage(shared) {
  const url = linkIn(shared ? decodeURIComponent(shared) : "");
  if (url !== Add.url || (url && !Add.reading && !Add.error)) {
    Object.assign(Add, { url, error: shared && !url ? "There was no link in what you shared." : "", paste: false });
    if (url) readLink();
  }
  paintAdd();
}
function paintAdd() {
  const hint = /Android/.test(navigator.userAgent)
    ? "With me on your home screen, you can also press Share in another app and pick Kabootar."
    : SMALL()
      ? "In another app, copy the job's link, then paste it here."
      : "You can also paste a link on any page here, outside a box.";
  const body = Add.reading
    ? `<p class="reading" role="status">${esc(readingWords())}<span class="wait"></span></p>`
    : `${Add.error ? `<p class="note bad" role="alert">${esc(Add.error)}</p>` : ""}
      ${Add.paste ? `<form id="addtext" class="q"><label for="atext">Paste the words of the posting instead</label><textarea id="atext" rows="8" placeholder="The title, the company, and everything below it"></textarea><p class="small warn" id="addsay" role="status"></p><div class="row"><button class="btn go">Read this</button><a class="btn" href="${webLink(Add.url)}" target="_blank" rel="noreferrer">Open the page</a></div></form>` : ""}
      <form id="addlink" class="q"><label for="alink">${Add.paste ? "Or try a link again" : "The job's link"}</label><div class="row tight"><input type="text" inputmode="url" id="alink" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="https://" value="${esc(Add.url)}"><button class="btn ${Add.paste ? "" : "go"}">Read it</button></div></form>
      ${Add.paste ? "" : `<p class="small soft">${hint}</p>`}`;
  $("#main").innerHTML =
    `<div class="wrap first add"><section class="card"><div class="who">${pg(Add.reading ? "read" : Add.error ? "look" : "letter", "guide")}<div><h1>Add a job</h1><p>Found one yourself? I read it, check it's still open, and score it like the ones I find.</p></div></div>${body}</section></div>`;
  if (!Add.reading && !SMALL()) $(Add.paste ? "#atext" : "#alink").focus();
}
const readingWords = () =>
  Date.now() - Add.since > 20000 ? `Still reading ${hostOf(Add.url)}. Some sites take a minute` : `Reading the page at ${hostOf(Add.url)}`;
const wait_ = (ms) => new Promise((done) => setTimeout(done, ms));

async function readLink(text = "") {
  const url = Add.url,
    here = () => Add.url === url && location.hash.startsWith("#/add");
  Object.assign(Add, { reading: true, error: "", paste: false, since: Date.now() });
  let now;
  try {
    now = await api("add", { url, text });
    while (now.step === "read") {
      await wait_(1500);
      if (here() && $(".reading")) $(".reading").firstChild.textContent = readingWords();
      now = await api("add", { url, look: true }).catch((error) => (error.offline ? now : Promise.reject(error)));
    }
  } catch (error) {
    now = { error: error.message };
  }
  if (Add.url === url)
    Object.assign(Add, { reading: false, error: now.error || (now.id ? "" : "I lost track of that one. Try again."), paste: !!now.paste });
  if (now.id) {
    if (now.step !== "done") followJob(now.id, url, now.step);
    if (here()) {
      Object.assign(Add, { url: "" });
      history.replaceState(null, "", `#/jobs/${now.id}`);
      route();
      if (now.known) toast("I had this one already. Here it is.", null, "", true);
    } else toast(now.known ? "I had that job already." : "I've read the job you gave me.", () => go(`#/jobs/${now.id}`), "Open it");
  } else if (here()) paintAdd();
}
/* the slower checks, shown on the job's own page as they are done */
async function followJob(id, url, step) {
  Add.jobs[id] = { url, step };
  while (Add.jobs[id].step !== "done") {
    await wait_(2500);
    const now = await api("add", { url, look: true }).catch(() => Add.jobs[id]);
    if (now.step === Add.jobs[id].step) continue;
    Add.jobs[id].step = now.step;
    const job = await api("more", { id }).catch(() => null);
    if (!job) continue;
    delete job.also;
    REST.set(id, { at: KB.jobsAt, rest: job });
    addExtra([job]);
    jobChanged(jobById(id));
  }
  delete Add.jobs[id];
  const job = jobById(id);
  if (J.at !== String(id) || !onJobs())
    return toast(`I've checked ${job?.title || "your job"}${job ? `, fit ${job.fit} out of 100` : ""}.`, () => go(`#/jobs/${id}`), "Open it");
  paintJob();
}
document.addEventListener("submit", (e) => {
  if (e.target.id === "addlink") {
    e.preventDefault();
    const url = linkIn($("#alink").value) || (/^[\w-]+(\.[\w-]+)+\//.test($("#alink").value.trim()) ? `https://${$("#alink").value.trim()}` : "");
    if (!url) return ((Add.error = "I need the whole link, the part that starts with https://"), (Add.url = $("#alink").value.trim()), paintAdd());
    Object.assign(Add, { url: "", error: "" });
    goAdd(url);
  }
  if (e.target.id === "addtext") {
    e.preventDefault();
    const text = $("#atext").value.trim();
    if (text.length < 200) return ($("#addsay").textContent = "That's a bit short for a posting. Paste all of it.");
    readLink(text);
    paintAdd();
  }
});
/* a link pasted while no box is in use: that is a job to add */
document.addEventListener("paste", (e) => {
  if (e.target.closest?.("input, textarea, select, [contenteditable=true], .screen") || KB.me.state !== "ready" || $("#sheet").open) return;
  const text = e.clipboardData?.getData("text/plain") || "";
  if (!isLink(text)) return;
  e.preventDefault();
  goAdd(text);
});
