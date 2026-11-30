// Prints a made-up evening with the bot: what the chat sends and what the bot answers, as text.
//
//   bun worker/transcript.mjs        (or: node worker/transcript.mjs, Node 20 or newer)
//
// The Worker runs here against a made-up Telegram, a made-up key-value store and two made-up computers.
// A judge reads the two transcripts of two versions side by side; nothing here is a test.

import * as worker from "./cairn-telegram.js";

const KEY = "transcript-key-0123456789";
const TOKEN = "123456789:" + "A".repeat(35);
const BASE = "https://cairn-telegram.example.workers.dev";
const CHAT = 42;
const T0 = Date.UTC(2026, 10, 30, 14, 0); // 21:00 where the computers are
const MINUTE = 60000;

const kept = new Map();
const env = {
  CAIRN_KEY: KEY,
  STORE: {
    get: async (name) => (kept.has(name) ? kept.get(name) : null),
    put: async (name, value) => void kept.set(name, value),
    delete: async (name) => void kept.delete(name),
  },
};

let quiet = true; // nothing is printed while the bot and the computers are set up
let nextMessage = 500;
const out = (line = "") => console.log(line);

function buttons(markup) {
  if (!markup || !markup.inline_keyboard) return "";
  return markup.inline_keyboard.map((row) => row.map((key) => `[${key.text}]`).join(" ")).join("  /  ");
}

async function fakeTelegram(url, init) {
  const method = url.split("/").pop();
  let body = {};
  if (init.body instanceof FormData) {
    for (const [name, value] of init.body.entries()) {
      if (typeof value === "string") {
        try {
          body[name] = JSON.parse(value);
        } catch {
          body[name] = value;
        }
      } else {
        body[name] = "(picture)";
      }
    }
  } else {
    body = JSON.parse(init.body);
  }
  if (!quiet) {
    const plain = (text) => String(text).replace(/<\/?(b|code)>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
    const media = body.media && typeof body.media === "object" ? body.media : null;
    const text = media ? media.caption : body.caption !== undefined ? body.caption : body.text;
    const how = { sendPhoto: "BOT (picture)", editMessageMedia: "BOT (changes the picture in place)", sendMessage: "BOT", editMessageText: "BOT (changes its line)" }[method];
    if (how && text !== undefined) {
      out(`${how}:`);
      for (const line of plain(text).split("\n")) out("    " + line);
      const keys = buttons(body.reply_markup);
      if (keys) out("    " + keys);
    }
  }
  nextMessage += 1;
  return new Response(JSON.stringify({ ok: true, result: { username: "cairn_live_bot", id: 77, message_id: nextMessage, url: BASE + "/hook", total_count: 1 } }));
}

async function hookSecret() {
  const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(KEY + ":hook")));
  return [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function call(method, path, body, now, headers = { Authorization: "Bearer " + KEY }) {
  const request = new Request(BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const response = await worker.handle(request, env, fakeTelegram, now);
  return response.json().catch(() => ({}));
}

let update = 1000;
async function you(text, now) {
  out();
  out(`YOU: ${text}`);
  update += 1;
  await call("POST", "/hook", { update_id: update, message: { message_id: update, chat: { id: CHAT }, text } }, now, { "X-Telegram-Bot-Api-Secret-Token": await hookSecret() });
}

async function press(label, data, now, photo = true) {
  out();
  out(`YOU press [${label}]`);
  update += 1;
  const message = { message_id: nextMessage, chat: { id: CHAT }, ...(photo ? { photo: [{ file_id: "x" }] } : {}) };
  await call("POST", "/hook", { update_id: update, callback_query: { id: "q", data, message } }, now, { "X-Telegram-Bot-Api-Secret-Token": await hookSecret() });
}

function figures(name, short, over = {}) {
  return {
    v: 2, name, short, day: "2026-11-30", date: "Mon 30 Nov",
    app: { version: "1.0.0", build: "716668a", state: short === "Mac" ? "closed" : "running" },
    brain: { ok: true, text: "in sync with GitHub" },
    watcher: short === "Mac" ? { ok: null, text: "off, the app is closed" } : { ok: true, text: "running" },
    load: short === "Mac" ? { level: "medium", cpu: 34, ram: 78, power: "plugged in 100%", uptime: "5 d since restart", net: "good", idle: 0, why: "memory 78% full" }
      : { level: "light", cpu: 22, ram: 41, power: "plugged in 100%", uptime: "38 h since restart", net: "good", idle: 12 },
    mine: short === "Mac" ? { sessions: 9, live: 2, minutes: 201 } : { sessions: 12, live: 1, minutes: 260 },
    today: { sessions: 21, shipped: 9, partial: 5, dropped: 0, done: 4, live: 3, minutes: 412, passed: 31, failed: 0 },
    liveNow: 3, live: ["Bots: numbers that stay with their entry", "Cairn status bot: ask it for info", "low-mach-nozzle preprint"], liveMore: 0,
    sessions: [
      { t: "Cairn status bot: ask it for info and tell it to do things", pc: "Mac", at: "21:13", p: 55 },
      { t: "Bots: numbers that stay with their entry", pc: "ASUS", at: "15:40", p: 80 },
      { t: "low-mach-nozzle preprint: arXiv math.NA draft", pc: "ASUS", at: "29 Nov", p: null },
    ],
    tasks: { todo: 175, doing: 2 }, doing: ["TradeBot: switch twin reports on", "Morrow: rotate the Telegram bot token"],
    handoffs: [
      { t: "Bots 0.7.0 after /hone on the ASUS: stable to-do numbers", from: "ASUS", to: "Mac", state: "waiting" },
      { t: "ReachPilot bot is built: deploy it, store its feed hash", from: "Mac", to: "ASUS", state: "picked up" },
    ],
    handoffsOpen: 2,
    week: ["Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Mon"].map((d, at) => ({ d, m: [505, 498, 274, 164, 20, 167, 412][at] })),
    github: { used: 51, limit: 2000, pct: 3, resets: "2026-12-01", level: "ok" },
    can: short === "Mac" ? ["ask", "do", "run"] : ["ask"], actions: short === "Mac" ? ["sync", "pull-repos"] : [],
    problems: [], alerts: [],
    ...over,
  };
}

const ASUS = "ASUS EXPERTBOOK P5405CSA";
const MAC = "MacBook Pro 15,4";
const status = (name, short, now, over) => call("PUT", "/status", { machine: name, short, text: "x", facts: figures(name, short, over), hour: 21, offset: 420 }, now);

// A computer fetches what waits for it and hands the answer in, as cairn/telegram.py does once a minute.
async function computer(name, now, answer, ok = true) {
  const waiting = await call("GET", "/jobs?machine=" + encodeURIComponent(name), undefined, now);
  for (const job of waiting.jobs || []) {
    out();
    out(`(${name.split(" ")[0]} fetches it a minute later, starts, and hands its answer in)`);
    await call("POST", "/jobs/taken", { id: job.id, machine: name, offset: 420 }, now);
    await call("POST", "/jobs/done", { id: job.id, machine: name, ok, text: answer }, now + 2 * MINUTE);
  }
  return (waiting.jobs || []).length;
}

const lastJob = () => {
  try {
    const held = JSON.parse(kept.get("jobs") || "[]");
    return held.length ? held[held.length - 1].id : "";
  } catch {
    return "";
  }
};

// ---------------------------------------------------------------- setting up (not printed)
await call("POST", "/setup", { token: TOKEN, code: "pair-code-1234" }, T0 - 5 * MINUTE);
await status(ASUS, "ASUS", T0 - 4 * MINUTE);
await status(MAC, "Mac", T0 - 3 * MINUTE);
await call("POST", "/hook", { message: { message_id: 1, chat: { id: CHAT }, text: "/start pair-code-1234" } }, T0 - 2 * MINUTE, { "X-Telegram-Bot-Api-Secret-Token": await hookSecret() });
quiet = false;

// ---------------------------------------------------------------- the evening
out("=== 21:00, the daily report comes by itself");
await worker.daily(env, fakeTelegram, T0);
await press("Mac", "v:macbook-pro-15-4", T0 + MINUTE);
await you("/live", T0 + 2 * MINUTE);
await you("/handoffs", T0 + 3 * MINUTE);

out();
out("=== a question in plain words");
await you("what did I ship today?", T0 + 5 * MINUTE);
await computer(MAC, T0 + 6 * MINUTE, "Nine sessions shipped today. The larger ones: Bots 0.7.0 (stable to-do numbers), the ReachPilot bot, and build 120 of Cairn.\nStill open: the trip cost card is longer than one phone screen.");

out();
out("=== an order, and a command from the Mac's own list");
await you("pull the repos and say what changed", T0 + 10 * MINUTE);
await press("Run on Mac", `g:${lastJob()}:macbook-pro-15-4`, T0 + 11 * MINUTE, false);
await computer(MAC, T0 + 12 * MINUTE, "Pulled 14 repos. 2 changed: juw12/bots (3 commits, 0.7.0) and juw12/cairn (1 commit, build 120). Nothing else was touched.");
await press("Run a command", "m:run", T0 + 20 * MINUTE);
await press("Mac: sync", "a:macbook-pro-15-4:sync", T0 + 21 * MINUTE, false);
await computer(MAC, T0 + 22 * MINUTE, "Brain synced with private main.");

out();
out("=== 21:40, the ASUS has been at 99% of its processor for an hour");
await status(ASUS, "ASUS", T0 + 40 * MINUTE, { limit: { state: "over", why: "processor 99% busy on average over the last 60 min (limit 75%)" }, problems: ["the load is over the limit: processor 99% busy on average over the last 60 min (limit 75%)"] });
await you("asus how far is the lab run?", T0 + 41 * MINUTE);
await press("Ask Mac instead", `g:${lastJob()}:macbook-pro-15-4`, T0 + 42 * MINUTE, false);
await computer(MAC, T0 + 43 * MINUTE, "The lab's last note is from 21:10: run 14 of 20, no failures. I read the notes only; the ASUS itself I cannot see.");

out();
out("=== 22:10, something goes wrong on the ASUS; later the Mac goes to sleep");
await status(ASUS, "ASUS", T0 + 70 * MINUTE, { problems: ["the session watcher stopped"] });
await press("Turn alerts off", "p:off", T0 + 71 * MINUTE, false);
await status(ASUS, "ASUS", T0 + 170 * MINUTE);
await you("mac is the tunnel still up?", T0 + 171 * MINUTE);
await you("restart the tunnel", T0 + 172 * MINUTE);
await you("/help", T0 + 173 * MINUTE);
