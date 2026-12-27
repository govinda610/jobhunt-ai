// Loaded into a bot's Pots (NODE_OPTIONS=--import=...): calls to Telegram go to Kabootar, which holds the real token and shows
// this bot only its own person's messages. The token in the bot's secrets works nowhere else.
const TELEGRAM = "https://api.telegram.org/";
const HERE = process.env.KABOOTAR_TELEGRAM || "http://127.0.0.1:8791/";
let plain = globalThis.fetch; // pi puts its own fetch in place after the start: then that one makes the calls
const fetchHere = (what, options) => plain(typeof what === "string" && what.startsWith(TELEGRAM) ? HERE + what.slice(TELEGRAM.length) : what, options);
Object.defineProperty(globalThis, "fetch", { configurable: true, enumerable: true, get: () => fetchHere, set: (other) => (plain = other === fetchHere ? plain : other) });
