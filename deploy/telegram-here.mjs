// Loaded into a bot's Pots (NODE_OPTIONS=--import=...): calls to Telegram go to Kabootar, which holds the real token and shows
// this bot only its own person's messages. The token in the bot's secrets works nowhere else.
const TELEGRAM = "https://api.telegram.org/";
const HERE = process.env.KABOOTAR_TELEGRAM || "http://127.0.0.1:8791/";
const plain = globalThis.fetch;
globalThis.fetch = (what, options) => plain(typeof what === "string" && what.startsWith(TELEGRAM) ? HERE + what.slice(TELEGRAM.length) : what, options);
