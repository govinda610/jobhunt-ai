"use strict";
/* Which model does what, and what it costs: chosen in the box under the chat (for talking) and in Me (for everything). */
const Models = {
  got: null, // {use, now, usd, providers} (kabootar/models.py)
  async ask(changes) {
    this.got = await api("models", changes ? { changes } : {});
    localStorage.setItem("kb.model", JSON.stringify(modelName(this.got.now.chat)));
    $$(".mode").forEach((el) => (el.firstElementChild.textContent = modeWords()));
    if ($("#models")) $("#models").innerHTML = modelsView();
    return this.got;
  },
};
const BRANDS = {
  anthropic: "Claude",
  zai: "Z.ai",
  "qwen-token-plan-individual": "Qwen",
  minimax: "MiniMax",
  "kimi-coding": "Kimi",
  antigravity: "Gemini",
  google: "Gemini",
  openai: "OpenAI",
  "openai-codex": "ChatGPT",
  openrouter: "OpenRouter",
};
const brand = (provider) => BRANDS[provider] || cap(provider.replaceAll("-", " "));
/* "anthropic/claude-opus-5-6" is Opus 5.6 */
function modelName(id) {
  const words = id
    .split("/")
    .slice(1)
    .join("/")
    .replace(/^claude-/, "")
    .replace(/(\d)-(?=\d+\b)/g, "$1.")
    .split("-");
  return words.map((word) => (word === "glm" ? "GLM" : cap(word))).join(" ");
}
const EFFORT = {
  low: ["Quick", "Answers sooner. Fine for almost everything"],
  medium: ["Balanced", "Thinks a little first"],
  high: ["Careful", "Slower, for hard questions and anything others will read"],
};
const modeWords = () => {
  const name = Models.got ? modelName(Models.got.now.chat) : local("model") || "Model";
  return SMALL() || !Models.got ? name : `${name}, ${EFFORT[Models.got.use.thinking][0].toLowerCase()}`;
};
const JOBS_OF = [
  ["chat", "Talking with you", "And everything I do while we talk"],
  ["write", "Resumes, letters, first messages", "What other people read"],
  ["quick", "Quick rewrites", "Shorter, Warmer, Change this"],
  ["work", "Work while you're away", "Preparing applications, finding people"],
  ["sort", "Sorting the jobs I find", "Hundreds of short looks a day: a dear model here empties the month's money in days"],
  ["spare", "When one doesn't answer, or the money is used up", "Best one you pay for by the month"],
];
const paidBy = (provider) => (provider.plan ? "in your monthly plan" : "costs for each use");
/* pick one, for one kind of work: first who makes it, then which */
function modelSheet(kind) {
  const { use, providers } = Models.got,
    [, name, why] = JOBS_OF.find(([id]) => id === kind),
    part = (provider) => {
      const [first, rest] = [provider.models.slice(0, 5), provider.models.slice(5)],
        pick = (model) => {
          const id = `${provider.id}/${model.id}`;
          return `<button class="pick" data-model="${esc(id)}" data-kind="${kind}" aria-pressed="${use[kind] === id}">${esc(modelName(id))}</button>`;
        };
      return `<h3>${esc(brand(provider.id))} <span class="small soft">${paidBy(provider)}</span></h3><div class="picks">${first.map(pick).join("")}</div>${rest.length ? `<details class="paste"><summary>${rest.length} older ones</summary><div class="picks">${rest.map(pick).join("")}</div></details>` : ""}`;
    };
  sheet(
    `<div class="stack"><h2 id="sheet-title">${esc(name)}</h2><p class="soft">${esc(why)}.</p>${providers.map(part).join("")}<div class="row"><button class="btn" data-do="close">Close</button></div></div>`,
  );
}
/* the section in Me */
function modelsView() {
  if (!Models.got) return `<p class="soft">Looking<span class="wait"></span></p>`;
  const { use, now, usd } = Models.got,
    share = use.cap_usd ? Math.min(100, (100 * usd) / use.cap_usd) : 0,
    row = ([kind, name, why]) =>
      `<li class="it"><div><b>${name}</b><p class="small soft">${why}</p>${now[kind] && now[kind] !== use[kind] ? `<p class="small warn">For now I use ${esc(modelName(now[kind]))}: the other one is out of money or doesn't answer.</p>` : ""}</div><button class="btn" data-models="${kind}">${esc(modelName(use[kind]))}</button></li>`;
  return `<p><b>$${usd.toFixed(2)}</b> used this month of <span class="unit capbox">$<input type="text" inputmode="numeric" id="capusd" value="${use.cap_usd}" aria-label="The most a month, in dollars"></span></p><div class="spent" aria-hidden="true"><i style="width:${share}%"></i></div>
    <p class="small soft">Only models that cost for each use count. At 70% the work I do alone moves to the spare one, at the limit everything does. You can change either at any time.</p>
    <ul class="rows">${JOBS_OF.map(row).join("")}</ul>
    <fieldset class="effort"><legend>How long I think before I answer</legend><div class="picks">${Object.entries(EFFORT)
      .map(([id, [name, why]]) => `<button class="pick" data-effort="${id}" aria-pressed="${use.thinking === id}" title="${why}">${name}</button>`)
      .join("")}</div></fieldset>`;
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-models], [data-model], [data-effort]");
  if (!b) return;
  const { models, model, kind, effort } = b.dataset;
  if (models) return modelSheet(models);
  if (model) close();
  Models.ask(model ? { [kind]: model } : { thinking: effort }).then(
    () => model && toast(`${modelName(model)} it is, from my next answer on.`),
    (error) => toast(error.message),
  );
});
document.addEventListener("change", (e) => {
  if (e.target.id !== "capusd") return;
  const cap_usd = parseInt(e.target.value.replace(/\D/g, ""), 10);
  if (cap_usd >= 0)
    Models.ask({ cap_usd }).then(
      () => toast(`At most $${cap_usd} a month.`),
      (error) => toast(error.message),
    );
});
