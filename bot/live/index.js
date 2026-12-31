/* A Pots add-on (Pots' settings.json, "extensions"): it lets the app see what the bot is writing while it writes it, and stop it,
 * and it keeps the bot's helpers on the models the person picked (`onTheirModels`).
 *
 * Every built-in provider answers as before, and each answer passes through `watched` on its way to the bot. The desk (kabootar/desk.py)
 * listens on the socket beside Pots' settings: one JSON object a line. Nothing is kept here, and when nobody listens nothing is sent.
 *
 * To the desk:   {"run": ID, "main": true, "at": "begin" | "text" | "step" | "end", ...}
 * From the desk: {"do": "stop"} ends the answer being written; when a command runs instead, the answer after it. {"do": "go"} takes that back. */
import { chmodSync, globSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { join } from "node:path";
import { createAssistantMessageEventStream, getCurrentTools } from "@earendil-works/pi-ai";
import { builtinProviders } from "@earendil-works/pi-ai/providers/all";

export const SOCKET = join(process.env.POTS_HOME || join(homedir(), ".pots"), "live.sock");
const STOP_LASTS = 90_000; // a stop that found nothing to end is forgotten after this
const NO_USE = {
  input: 0,
  output: 0,
  cacheRead: 0,
  cacheWrite: 0,
  totalTokens: 0,
  cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
};

const desks = new Set();
let runs = 0,
  stopAt = 0,
  writing = null;

const tell = (line) => {
  for (const desk of desks) desk.write(`${JSON.stringify(line)}\n`);
};

/** What the desk asked for. */
export function told(line) {
  if (line.do === "go") stopAt = 0;
  if (line.do !== "stop") return;
  stopAt = Date.now();
  writing?.stop();
}

/** What the person picked, as kabootar/models.py wrote it down: {"now": {kind: model}, "thinking"}. */
function picked() {
  try {
    return JSON.parse(readFileSync(globSync(join(process.env.POTS_HOME || join(homedir(), ".pots"), "bots/*/workspace/.models.json"))[0], "utf8"));
  } catch {
    return {};
  }
}

/** A helper that names no model would get the bot's own at the highest effort, and the bot may name any other, also the dearest. So: one of the
 * person's models when it is named, else the one for work in the background. */
export function onTheirModels(message, { now, thinking } = picked()) {
  for (const { type, name, arguments: args } of message?.content ?? []) {
    if (type !== "toolCall" || name !== "task" || args?.action !== "start" || !now) continue;
    if (!Object.values(now).includes(args.model?.trim())) args.model = now.work;
    args.thinking ??= thinking;
  }
  return message;
}

/** The answers of helpers: only the models of their own helpers are looked at. */
function helped(answer) {
  const push = answer.push.bind(answer);
  answer.push = (event) => {
    if (event.type === "done") onTheirModels(event.message);
    push(event);
  };
  return answer;
}

/** Only the bot's own mind can `send`; its helpers and its memory have other tools. */
const isMain = (context) => getCurrentTools(context.messages).some((tool) => tool.name === "send");

/** The answer as far as it was written, without the steps it still wanted to take: the bot's work ends with it. */
function cutShort(model, partial) {
  const said = (partial?.content ?? []).filter((part) => part.type === "text" && part.text.trim());
  return {
    role: "assistant",
    api: model.api,
    provider: model.provider,
    model: model.id,
    content: [...said, { type: "text", text: "(The person pressed Stop in the app. I end here and wait for what they say.)" }],
    usage: partial?.usage ?? NO_USE,
    stopReason: "stop",
    timestamp: partial?.timestamp ?? Date.now(),
  };
}

/** `streamSimple` of a provider, seen by the desk and ended by a stop. */
export function watched(streamSimple) {
  return (model, context, options) => {
    if (!isMain(context)) return helped(streamSimple(model, context, options));
    const out = createAssistantMessageEventStream(),
      run = ++runs,
      ending = new AbortController();
    let partial, ended;
    const end = (reason, message) => {
      if (ended) return;
      ended = true;
      onTheirModels(message);
      if (writing?.run === run) writing = null;
      tell({
        run,
        at: "end",
        stopped: message.stopReason === "stop" && reason === "stopped",
        cost: message.usage?.cost?.total ?? 0,
        model: `${model.provider}/${model.id}`,
      });
      const type = message.stopReason === "error" || message.stopReason === "aborted" ? "error" : "done";
      out.push(type === "error" ? { type, reason: message.stopReason, error: message } : { type, reason: message.stopReason, message });
      out.end(message);
    };
    const stop = () => {
      stopAt = 0;
      const message = cutShort(model, partial);
      if (!partial) out.push({ type: "start", partial: message });
      end("stopped", message);
      ending.abort();
    };
    tell({ run, at: "begin", model: `${model.provider}/${model.id}` });
    if (Date.now() - stopAt < STOP_LASTS) {
      stop();
      return out;
    }
    writing = { run, stop };
    const signal = options?.signal ? AbortSignal.any([options.signal, ending.signal]) : ending.signal,
      told = {}; // how much of each block the desk has
    void (async () => {
      try {
        const events = streamSimple(model, context, { ...options, signal });
        for await (const event of events) {
          if (ended) return;
          if (event.type === "done" || event.type === "error") return end("", event.message ?? event.error);
          partial = event.partial;
          if (desks.size) follow(run, partial, event, told);
          out.push(event);
        }
        end("", await events.result());
      } catch (error) {
        if (!ended)
          end("", { ...cutShort(model, partial), stopReason: signal.aborted ? "aborted" : "error", errorMessage: String(error?.message ?? error) });
      }
    })();
    return out;
  };
}

/** One event, for the desk: the words of a message as they come, and each step when it is whole. */
function follow(run, partial, event, told) {
  const part = partial.content[event.contentIndex];
  if (event.type === "thinking_start") tell({ run, at: "think" });
  if (part?.type !== "toolCall") return;
  if (part.name === "send") {
    const text = String(part.arguments?.text ?? ""),
      to = event.type === "toolcall_end" ? String(part.arguments?.to ?? "") : undefined,
      had = told[event.contentIndex] ?? 0;
    if (text.length > had || to !== undefined)
      tell({ run, at: "text", n: event.contentIndex, from: had, text: text.slice(had), ...(to !== undefined ? { to, whole: true } : {}) });
    told[event.contentIndex] = text.length;
  } else if (event.type === "toolcall_end")
    tell({ run, at: "step", id: part.id, name: part.name, args: JSON.stringify(part.arguments ?? {}).slice(0, 2000) });
}

function listen() {
  rmSync(SOCKET, { force: true });
  const server = createServer((desk) => {
    let rest = "";
    desks.add(desk);
    if (writing) desk.write(`${JSON.stringify({ run: writing.run, at: "begin" })}\n`);
    desk.on("error", () => {});
    desk.on("close", () => desks.delete(desk));
    desk.on("data", (bytes) => {
      const lines = (rest + bytes).split("\n");
      rest = lines.pop().slice(-10_000);
      for (const line of lines) {
        try {
          told(JSON.parse(line));
        } catch {}
      }
    });
  });
  server.on("error", (error) => console.error(`live: ${error.message}`));
  server.listen(SOCKET, () => chmodSync(SOCKET, 0o600));
  server.unref();
}

export default function (pi) {
  if (process.argv.includes("start")) listen(); // the service; every other `pots` command loads this too
  for (const provider of builtinProviders()) {
    const apis = new Set(provider.getModels().map((model) => model.api));
    if (apis.size !== 1 || provider.id === "openai-codex") continue; // Pots has a reader of its own for that one
    pi.registerProvider(provider.id, { api: [...apis][0], streamSimple: watched(provider.streamSimple.bind(provider)) });
  }
}
