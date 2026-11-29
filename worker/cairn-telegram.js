// cairn-telegram: a Telegram bot that reports Cairn's status, for every computer that shares the brain.
//
// A computer cannot always reach Telegram (office networks block it) and it is off whenever it is off,
// so the bot lives here. Each computer hands over its own figures; this Worker keeps the latest of each,
// sends one short report a day to one chat, and answers in between. The report is a picture drawn here
// with a few lines under it and buttons: one for each computer, one for the day. A computer that stopped
// reporting is shown as quiet, with since when, which is the point of a status report.
//
//   PUT  /status    (key, or a computer's own key)  {machine, short, text, facts, hour, offset}
//   POST /join      (nobody's key)                  {machine, short, key: sha256 of the computer's own key}
//   POST /computers (key)                           {machine, allow}   let a waiting computer in, or take one out
//   POST /setup     (key)                           {token, code}      keep the bot token, point Telegram at /hook
//   POST /send      (key)                                              send the report now
//   POST /profile   (key)                           {photo}            write the bot's profile again
//   GET  /picture   (key)                           ?view=all|day|<computer>   the PNG a view would send
//   POST /off       (key)                                              forget the bot, the chat and every status
//   GET  /state     (key, or a computer's own key)                     what is held here (never the token)
//   POST /hook      (Telegram)                      /start <code>, /status, /today, /help and the buttons
//   cron, hourly                                                       the daily report; the profile, once
//
// What it will NOT do: answer anyone but the one paired chat, take a status from a computer nobody let
// in, relay anything else to Telegram, or show the bot token again once it is saved.
//
// Settings: a KV namespace bound as STORE, and the secret CAIRN_KEY (`npx wrangler secret put CAIRN_KEY`).

import { FACES, COVERAGE, PHOTO } from "./cairn-telegram-art.js";

const TELEGRAM = "https://api.telegram.org";
const TOKEN_RE = /^\d{5,}:[A-Za-z0-9_-]{30,}$/;
const CODE_RE = /^[A-Za-z0-9_-]{8,64}$/;
const DIGEST_RE = /^[0-9a-f]{64}$/;
const DEFAULT_HOUR = 21;
const STALE_MS = 150 * 60 * 1000; // a status in the old shape came at least hourly
const QUIET_MS = 75 * 60 * 1000; // a computer reports at least every half hour: quiet after two missed turns
const IDLE_MINUTES = 30; // nobody at the keyboard this long is worth saying
const MAX_TEXT = 3500; // Telegram allows 4096 characters a message
const MAX_FACTS = 8000; // characters of JSON one computer may leave here
const MAX_COMPUTERS = 6;
const MAX_WAITING = 4;
const ASKS_A_DAY = 3; // "may this computer report here?" is asked in the chat this often at most
const DAY_MS = 24 * 60 * 60 * 1000;
const UPDATES = ["message", "callback_query"];

// What the bot says about itself. A higher version is written to Telegram once, by the hourly run.
export const PROFILE = {
  version: 1,
  about: "Cairn's status from your computers: one short report a day, a picture, and buttons for the details.",
  description:
    "I report how Cairn is doing on each of your computers.\n\n" +
    "Once a day you get one short message with a picture: which computers are on, how loaded they are, " +
    "today's AI sessions and what needs a look. The buttons under it open one computer or the day.\n\n" +
    "Send /status whenever you want it sooner. Only the chat that was paired gets an answer.",
  commands: [
    { command: "status", description: "Every computer at a glance" },
    { command: "today", description: "Today's AI sessions, checks and tasks" },
    { command: "help", description: "What this bot does" },
  ],
};

const HELP =
  "<b>Cairn's status</b>\n" +
  "One report a day, and these any time:\n" +
  "/status every computer at a glance\n" +
  "/today today's AI sessions, checks and tasks\n" +
  "The buttons under a report open one computer or the day; Refresh draws it again.\n" +
  "A computer is shown as quiet when it has not reported for over an hour: off, asleep or Cairn closed.";

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

async function digest(text) {
  const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  return [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

// Compared as digests, so the time it takes says nothing about how much of the key matched.
async function same(left, right) {
  return Boolean(left) && Boolean(right) && (await digest(left)) === (await digest(right));
}

const hookSecret = (env) => digest(env.CAIRN_KEY + ":hook");

async function load(env, key) {
  const raw = await env.STORE.get(key);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

const save = (env, key, value) => env.STORE.put(key, JSON.stringify(value));

async function telegram(fetchImpl, token, method, body) {
  const response = await fetchImpl(`${TELEGRAM}/bot${token}/${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return response.json().catch(() => ({ ok: false }));
}

// The same call with a file in it: fields are sent as a form, objects in them as JSON text.
async function telegramForm(fetchImpl, token, method, fields, file) {
  const form = new FormData();
  for (const [name, value] of Object.entries(fields)) {
    if (value !== undefined && value !== null) form.append(name, typeof value === "string" ? value : JSON.stringify(value));
  }
  form.append(file.field, new Blob([file.bytes], { type: file.type }), file.name);
  const response = await fetchImpl(`${TELEGRAM}/bot${token}/${method}`, { method: "POST", body: form });
  return response.json().catch(() => ({ ok: false }));
}

// ---------------------------------------------------------------- small words

function clock(ms, offset) {
  const local = new Date(ms + offset * 60000);
  const pad = (value) => String(value).padStart(2, "0");
  return {
    day: local.toISOString().slice(0, 10),
    hour: local.getUTCHours(),
    time: `${pad(local.getUTCHours())}:${pad(local.getUTCMinutes())}`,
  };
}

function ago(ms) {
  const minutes = Math.max(1, Math.round(ms / 60000));
  if (minutes < 90) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
}

function span(minutes) {
  const whole = Math.max(0, Math.round(Number(minutes) || 0));
  const hours = Math.floor(whole / 60);
  return hours ? `${hours}h ${String(whole % 60).padStart(2, "0")}m` : `${whole}m`;
}

const count = (value) => (Number.isFinite(Number(value)) ? Math.max(0, Math.round(Number(value))) : 0);
const plural = (number, word) => `${number} ${word}${number === 1 ? "" : "s"}`;
const words = (value, limit = 80) => String(value === undefined || value === null ? "" : value).replace(/\s+/g, " ").trim().slice(0, limit);
const part = (value) => (value && typeof value === "object" && !Array.isArray(value) ? value : {});
const escapeHtml = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const capital = (text) => (text ? text[0].toUpperCase() + text.slice(1) : text);

export function slug(name) {
  return words(name, 60).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
}

// ---------------------------------------------------------------- what is held: the computers and their statuses

async function everything(env) {
  const [index, legacy] = await Promise.all([load(env, "computers"), load(env, "status")]);
  const computers = part(index);
  const ids = Object.keys(computers);
  const records = await Promise.all(ids.map((id) => load(env, "pc:" + id)));
  return { computers, ids, records, legacy };
}

// Everything a view is made of, worked out once: each computer with whether it is on, and the figures
// all of them share (the brain is one), taken from the computer that reported last.
export function picture(held, now) {
  const pcs = held.ids.map((id, at) => {
    const entry = held.computers[id];
    const record = held.records[at];
    const facts = part(record && record.facts);
    const age = record ? now - record.at : null;
    const offset = record ? Number(record.offset) || 0 : 0;
    const idle = count(part(facts.load).idle);
    let state = "new";
    if (record) state = age > QUIET_MS ? "quiet" : idle >= IDLE_MINUTES ? "idle" : "on";
    const then = record ? clock(record.at, offset) : null;
    const today = clock(now, offset).day;
    return {
      id,
      name: words(entry.name, 60) || id,
      short: words(entry.short, 16) || words(entry.name, 16) || id,
      master: Boolean(entry.master),
      record,
      facts,
      state,
      age,
      offset,
      when: then ? (then.day === today ? then.time : `${then.day.slice(5)} ${then.time}`) : "",
    };
  });
  const reported = pcs.filter((pc) => pc.record).sort((left, right) => right.record.at - left.record.at);
  const newest = reported[0] || null;
  const awake = pcs.filter((pc) => pc.state === "on" || pc.state === "idle");
  const several = pcs.length > 1;
  const problems = [];
  for (const pc of awake) {
    for (const problem of Array.isArray(pc.facts.problems) ? pc.facts.problems : []) {
      problems.push(words(problem, 120) + (several ? ` (${pc.short})` : ""));
    }
  }
  const lead = awake.slice().sort((left, right) => right.record.at - left.record.at)[0] || null;
  for (const alert of lead && Array.isArray(lead.facts.alerts) ? lead.facts.alerts : []) problems.push(words(alert, 120));
  let verdict = { kind: "good", short: "All good", text: "All good." };
  if (!awake.length) {
    const who = pcs.length === 1 ? `${pcs[0].short} is quiet` : pcs.length ? "Every computer is quiet" : "No computer has reported yet";
    verdict = { kind: "quiet", short: "Quiet", text: `${who}.` };
  } else if (problems.length) {
    verdict = {
      kind: "look",
      short: `${problems.length} ${problems.length === 1 ? "thing needs" : "things need"} a look`,
      text: "Needs a look: " + problems.join("; ") + ".",
    };
  }
  return {
    now,
    pcs,
    newest,
    shared: newest ? newest.facts : {},
    date: newest ? words(newest.facts.date, 20) : "",
    asOf: newest ? newest.when : "",
    problems,
    verdict,
    legacy: pcs.length ? null : held.legacy,
  };
}

function stateWords(pc, now) {
  if (pc.state === "new") return "no report yet";
  if (pc.state === "quiet") return `quiet since ${pc.when} (${ago(now - pc.record.at)})`;
  const idle = count(part(pc.facts.load).idle);
  return pc.state === "idle" ? `on, nobody at it for ${span(idle)}` : "on";
}

function loadWords(pc) {
  const load = part(pc.facts.load);
  return load.level ? `${words(load.level, 12)} load` : "";
}

function sessionWords(pc) {
  const mine = part(pc.facts.mine);
  const sessions = count(mine.sessions);
  if (!sessions) return "no sessions today";
  return plural(sessions, "session") + (count(mine.live) ? `, ${count(mine.live)} live` : "");
}

function dayWords(shared) {
  const today = part(shared.today);
  const sessions = count(today.sessions);
  if (!sessions) return "no AI sessions";
  const bits = [plural(sessions, "session")];
  if (count(today.shipped)) bits.push(`${count(today.shipped)} shipped`);
  bits.push(span(today.minutes));
  return bits.join(", ");
}

// ---------------------------------------------------------------- the few lines under a picture

export function captionAll(model) {
  const lines = [`<b>Cairn${model.date ? " · " + escapeHtml(model.date) : ""}</b>`, escapeHtml(model.verdict.text)];
  for (const pc of model.pcs) {
    const bits = [stateWords(pc, model.now)];
    if (pc.state === "on" || pc.state === "idle") bits.push(loadWords(pc), sessionWords(pc));
    lines.push(`<b>${escapeHtml(pc.short)}</b> ${escapeHtml(bits.filter(Boolean).join(", "))}`);
  }
  if (model.newest) lines.push(`<b>Today</b> ${escapeHtml(dayWords(model.shared))}`);
  return lines.join("\n").slice(0, 1000);
}

function appWords(facts) {
  const app = part(facts.app);
  const build = app.build ? ` (${words(app.build, 7)})` : "";
  const state = { running: "running", restart: "an update waits for a restart", closed: "closed" }[app.state] || words(app.state, 30);
  return state ? `${state}${build}` : "";
}

// The rows of one computer, used by its picture and its caption alike: [label, value].
function computerRows(pc) {
  const facts = pc.facts;
  const load = part(facts.load);
  const mine = part(facts.mine);
  const use = part(facts.use);
  const rows = [];
  const add = (label, value) => {
    if (words(value)) rows.push([label, words(value, 60)]);
  };
  add("Power", load.power);
  add("Up", load.uptime);
  add("Network", load.net);
  add("Cairn app", appWords(facts));
  add("Brain", part(facts.brain).text);
  add("Automatic sync", facts.sync);
  add("Session watcher", part(facts.watcher).text);
  add("Phone access", part(facts.phone).text);
  const sessions = count(mine.sessions);
  add("Sessions today", sessions ? `${sessions} here` + (count(mine.live) ? `, ${count(mine.live)} live` : "") + `, ${span(mine.minutes)}` : "none here");
  if (use.screen !== undefined && use.screen !== "") add("At the keyboard today", span(use.screen));
  return rows;
}

export function captionPc(model, pc) {
  const load = part(pc.facts.load);
  const lines = [`<b>${escapeHtml(pc.name)}</b>`, escapeHtml(capital(stateWords(pc, model.now)) + (pc.state === "on" || pc.state === "idle" ? `, as of ${pc.when}` : ""))];
  if (pc.record) {
    const figures = [];
    if (load.cpu !== undefined && load.cpu !== null && load.cpu !== "") figures.push(`processor ${count(load.cpu)}%`);
    if (load.ram !== undefined && load.ram !== null && load.ram !== "") figures.push(`memory ${count(load.ram)}%`);
    if (load.power) figures.push(words(load.power, 30));
    const level = loadWords(pc);
    if (level || figures.length) lines.push(escapeHtml(capital([level, figures.join(", ")].filter(Boolean).join(": "))));
    const cairn = [];
    if (appWords(pc.facts)) cairn.push("Cairn app " + appWords(pc.facts));
    if (part(pc.facts.brain).text) cairn.push("brain " + words(part(pc.facts.brain).text, 60));
    if (part(pc.facts.watcher).text) cairn.push("watcher " + words(part(pc.facts.watcher).text, 40));
    if (cairn.length) lines.push(escapeHtml(cairn.join(" · ")));
    lines.push(escapeHtml(capital(sessionWords(pc))));
    const own = Array.isArray(pc.facts.problems) ? pc.facts.problems : [];
    if (own.length && pc.state !== "quiet") lines.push(escapeHtml("Needs a look: " + own.map((problem) => words(problem, 120)).join("; ") + "."));
  }
  return lines.join("\n").slice(0, 1000);
}

export function captionDay(model) {
  const shared = model.shared;
  const today = part(shared.today);
  const tasks = part(shared.tasks);
  const github = part(shared.github);
  const lines = [`<b>Today${model.date ? " · " + escapeHtml(model.date) : ""}</b>`];
  const sessions = count(today.sessions);
  if (sessions) {
    const ended = ["shipped", "partial", "dropped", "done"].filter((name) => count(today[name])).map((name) => `${count(today[name])} ${name}`);
    if (count(today.live)) ended.push(`${count(today.live)} live`);
    lines.push(escapeHtml(`${plural(sessions, "AI session")}: ${ended.join(", ")}`));
    let work = `${span(today.minutes)} of session time`;
    if (count(today.passed) || count(today.failed)) work += ` · checks ${count(today.passed)} passed, ${count(today.failed)} failed`;
    lines.push(escapeHtml(work));
  } else {
    lines.push("No AI sessions today.");
  }
  const live = Array.isArray(shared.live) ? shared.live.map((title) => words(title, 70)).filter(Boolean) : [];
  if (live.length) lines.push(escapeHtml("Live: " + live.join("; ") + (count(shared.liveMore) ? ` (+${count(shared.liveMore)} more)` : "")));
  if (count(tasks.todo) || count(tasks.doing)) lines.push(escapeHtml(`Tasks: ${count(tasks.todo)} to do, ${count(tasks.doing)} in progress`));
  if (github.used !== undefined && github.used !== null) {
    lines.push(escapeHtml(`GitHub Actions: ${count(github.used).toLocaleString("en-US")} of ${count(github.limit).toLocaleString("en-US")} free minutes (${count(github.pct)}%)`));
  }
  if (model.newest && model.newest.state === "quiet") lines.push(escapeHtml(`Last heard ${model.newest.when}: nothing newer until a computer reports.`));
  return lines.join("\n").slice(0, 1000);
}

// The buttons under a view: the other views, and the same one again.
export function keyboard(model, view) {
  const first = [];
  if (view !== "all") first.push({ text: "Overview", callback_data: "v:all" });
  for (const pc of model.pcs.slice(0, 4)) {
    if (view !== pc.id) first.push({ text: pc.short, callback_data: "v:" + pc.id });
  }
  if (view !== "day") first.push({ text: "Today", callback_data: "v:day" });
  const rows = first.length > 4 ? [first.slice(0, 3), first.slice(3)] : [first];
  rows.push([{ text: "Refresh", callback_data: "v:" + view }]);
  return { inline_keyboard: rows.filter((row) => row.length) };
}

// ---------------------------------------------------------------- drawing
//
// No font engine and no image library run here, and a request has a few milliseconds. So the letters come
// drawn already (cairn-telegram-art.js) and the picture is a PNG with a palette, one byte a dot, put
// together by hand. Soft edges are kept: every pair of colours that meet gets a short run of steps
// between them in the palette, made the first time the pair is used.

const BASE = [
  [27, 26, 23], // 0 page: the icon's ground
  [39, 38, 34], // 1 panel
  [61, 59, 53], // 2 track: the empty part of a bar
  [244, 241, 234], // 3 cream: what is read first
  [168, 163, 153], // 4 muted: labels
  [217, 72, 31], // 5 accent: the icon's top stone
  [104, 190, 132], // 6 green
  [229, 168, 62], // 7 amber
  [236, 94, 84], // 8 red
  [125, 120, 111], // 9 grey: a quiet computer
  [112, 107, 98], // 10 dim: the days before today
];
const C = { page: 0, panel: 1, track: 2, cream: 3, muted: 4, accent: 5, green: 6, amber: 7, red: 8, grey: 9, dim: 10 };
const STEPS = 12; // shades between two colours
const WIDTH = 800;
const MARGIN = 36;

// The letters' dots, and for each step of coverage (32 of them) how much ink that is out of 255.
let coverage = null;
const AMOUNT = new Uint8Array(128);
for (let level = 0; level < 32; level += 1) AMOUNT[93 + level] = Math.round((level * 255) / 31);
function letters() {
  if (!coverage) coverage = new TextEncoder().encode(COVERAGE); // one character a dot: no loop to decode it
  return coverage;
}

function newCanvas(height) {
  // ramps: for each pair of base colours, where its run of shades starts in the palette (0: not made yet)
  return { width: WIDTH, height, pixels: new Uint8Array(WIDTH * height), palette: BASE.map((color) => color.slice()), ramps: new Uint8Array(BASE.length * BASE.length), inks: new Map() };
}

// The palette entry for `ink` over `under` at `amount` of 255.
function shade(canvas, under, ink, amount) {
  if (amount >= 246) return ink;
  const level = ((amount * (STEPS + 1) + 127) / 255) | 0;
  if (level <= 0) return under;
  if (under >= BASE.length) return amount > 127 ? ink : under; // already a shade: no third colour is mixed in
  const key = under * BASE.length + ink;
  let start = canvas.ramps[key];
  if (start === 0) {
    if (canvas.palette.length + STEPS > 256) return amount > 127 ? ink : under;
    start = canvas.palette.length;
    const from = canvas.palette[under];
    const to = canvas.palette[ink];
    for (let step = 1; step <= STEPS; step += 1) {
      canvas.palette.push(from.map((value, channel) => Math.round(value + ((to[channel] - value) * step) / (STEPS + 1))));
    }
    canvas.ramps[key] = start;
  }
  return start + level - 1;
}

function fill(canvas, x, y, width, height, color) {
  const left = Math.max(0, Math.round(x));
  const right = Math.min(canvas.width, Math.round(x + width));
  const bottom = Math.min(canvas.height, Math.round(y + height));
  for (let row = Math.max(0, Math.round(y)); row < bottom; row += 1) {
    canvas.pixels.fill(color, row * canvas.width + left, row * canvas.width + right);
  }
}

function dot(canvas, column, row, color, amount) {
  if (column < 0 || row < 0 || column >= canvas.width || row >= canvas.height || amount <= 0) return;
  const at = row * canvas.width + column;
  canvas.pixels[at] = shade(canvas, canvas.pixels[at], color, Math.min(255, amount));
}

// A box with round corners; the corners' edges are softened dot by dot.
function box(canvas, x, y, width, height, radius, color) {
  x = Math.round(x);
  y = Math.round(y);
  width = Math.round(width);
  height = Math.round(height);
  if (width <= 0 || height <= 0) return;
  const r = Math.max(0, Math.min(radius, width / 2, height / 2));
  const edge = Math.ceil(r);
  fill(canvas, x, y + edge, width, height - 2 * edge, color);
  fill(canvas, x + edge, y, width - 2 * edge, edge, color);
  fill(canvas, x + edge, y + height - edge, width - 2 * edge, edge, color);
  for (let row = 0; row < edge; row += 1) {
    for (let column = 0; column < edge; column += 1) {
      const distance = Math.hypot(r - column - 0.5, r - row - 0.5);
      const amount = Math.round(Math.max(0, Math.min(1, r - distance + 0.5)) * 255);
      dot(canvas, x + column, y + row, color, amount);
      dot(canvas, x + width - 1 - column, y + row, color, amount);
      dot(canvas, x + column, y + height - 1 - row, color, amount);
      dot(canvas, x + width - 1 - column, y + height - 1 - row, color, amount);
    }
  }
}

const disc = (canvas, cx, cy, radius, color) => box(canvas, cx - radius, cy - radius, radius * 2, radius * 2, radius, color);

function oval(canvas, cx, cy, rx, ry, color) {
  const smaller = Math.min(rx, ry);
  for (let row = Math.floor(cy - ry - 1); row <= Math.ceil(cy + ry + 1); row += 1) {
    for (let column = Math.floor(cx - rx - 1); column <= Math.ceil(cx + rx + 1); column += 1) {
      const reach = Math.hypot((column + 0.5 - cx) / rx, (row + 0.5 - cy) / ry);
      dot(canvas, column, row, color, Math.round(Math.max(0, Math.min(1, (1 - reach) * smaller + 0.5)) * 255));
    }
  }
}

function glyphOf(face, character) {
  return FACES[face].glyphs[character] || FACES[face].glyphs["?"] || FACES[face].glyphs["0"];
}

// Only the letters that were drawn can be written: the rest of the world's are written as "?".
function plain(text) {
  return String(text === undefined || text === null ? "" : text)
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201c\u201d]/g, '"')
    .replace(/\s+/g, " ")
    .trim();
}

export function textWidth(face, text) {
  let width = 0;
  for (const character of plain(text)) width += glyphOf(face, character)[0];
  return width;
}

// The text cut to the room it has, with an ellipsis.
export function fitted(face, text, room) {
  const whole = plain(text);
  if (textWidth(face, whole) <= room) return whole;
  const shown = [...whole];
  while (shown.length > 0 && textWidth(face, shown.join("") + "\u2026") > room) shown.pop();
  return shown.join("").trimEnd() + "\u2026";
}

// For one colour of ink on one ground: which palette entry each step of a letter's coverage is. Text is
// only ever written on a flat ground here, so the ground is looked at once, where the text starts, and
// the letters' dots are then put down through this table with no sums of their own. A cold Worker runs
// its loops slowly, and the letters are most of a picture's dots that are not plain boxes.
function inkTable(canvas, under, ink) {
  const key = under * 256 + ink;
  let table = canvas.inks.get(key);
  if (!table) {
    table = new Uint8Array(128);
    for (let level = 1; level < 32; level += 1) table[93 + level] = shade(canvas, under, ink, AMOUNT[93 + level]);
    canvas.inks.set(key, table);
  }
  return table;
}

// Writes the text with its top at y. Returns where it ended.
function write(canvas, face, text, x, y, ink) {
  const pixels = letters();
  const dots = canvas.pixels;
  const across = canvas.width;
  const first = Math.round(y) * across + Math.round(x);
  const table = inkTable(canvas, first >= 0 && first < dots.length ? dots[first] : C.page, ink);
  let pen = x;
  for (const character of plain(text)) {
    const glyph = glyphOf(face, character);
    const width = glyph[2];
    const rows = glyph[5];
    const column = Math.round(pen + glyph[1]);
    const top = Math.round(y) + glyph[4];
    pen += glyph[0];
    if (!width || column < 0 || column + width > across || top < 0 || top + rows > canvas.height) continue; // off the picture
    let source = glyph[3];
    for (let row = 0; row < rows; row += 1) {
      let target = (top + row) * across + column;
      for (const end = source + width; source < end; source += 1, target += 1) {
        const level = pixels[source];
        if (level !== 93) dots[target] = table[level];
      }
    }
  }
  return pen;
}

const writeRight = (canvas, face, text, right, y, ink) => write(canvas, face, text, right - textWidth(face, text), y, ink);
const writeMiddle = (canvas, face, text, middle, y, ink) => write(canvas, face, text, middle - textWidth(face, text) / 2, y, ink);

// A bar: its track, and the part that is used.
function bar(canvas, x, y, width, height, share, color) {
  box(canvas, x, y, width, height, height / 2, C.track);
  const used = Math.max(0, Math.min(1, Number(share) || 0));
  if (used > 0) box(canvas, x, y, Math.max(height, Math.round(width * used)), height, height / 2, color);
}

// A word on a coloured pill. Returns its width.
function pill(canvas, x, y, text, color) {
  const height = 46;
  const width = Math.ceil(textWidth("bold", text)) + 44;
  box(canvas, x, y, width, height, height / 2, color);
  write(canvas, "bold", text, x + 22, y + Math.round((height - FACES.bold.height) / 2), C.page);
  return width;
}

// The app's mark: its three stones.
function mark(canvas, x, y, size) {
  const unit = size / 19;
  const stones = [[9.4, 15.6, 9.2, 3.4, C.cream], [8.6, 9.2, 6.4, 2.8, C.cream], [9.8, 3.4, 3.8, 2.3, C.accent]];
  for (const [cx, cy, rx, ry, color] of stones) oval(canvas, x + cx * unit, y + cy * unit, rx * unit, ry * unit, color);
}

function head(canvas, title, right) {
  mark(canvas, MARGIN, 32, 46);
  write(canvas, "title", title, MARGIN + 62, 32, C.cream);
  if (right) writeRight(canvas, "text", right, WIDTH - MARGIN, 40, C.muted);
}

const LEVEL_COLOR = { light: C.green, medium: C.amber, heavy: C.red };
const STATE_COLOR = { on: C.green, idle: C.amber, quiet: C.grey, new: C.grey };

function loadColor(pc, percent) {
  if (pc.state === "quiet" || pc.state === "new") return C.grey;
  return percent >= 90 ? C.red : percent >= 75 ? C.amber : C.green;
}

// One computer in the overview: is it on, how full is it, what did it do today.
function panel(canvas, pc, x, y, width, height, now) {
  box(canvas, x, y, width, height, 18, C.panel);
  const load = part(pc.facts.load);
  const right = x + width - 20;
  disc(canvas, x + 30, y + 35, 9, STATE_COLOR[pc.state]);
  const said = { on: "on", idle: "idle", quiet: "quiet", new: "no report" }[pc.state];
  writeRight(canvas, "small", said, right, y + 22, C.muted);
  write(canvas, "bold", fitted("bold", pc.short, width - 78 - textWidth("small", said)), x + 50, y + 18, C.cream);
  const gauges = [["CPU", load.cpu], ["RAM", load.ram]];
  gauges.forEach(([label, value], at) => {
    const top = y + 68 + at * 38;
    write(canvas, "small", label, x + 20, top, C.muted);
    const known = value !== undefined && value !== null && value !== "";
    const percent = count(value);
    bar(canvas, x + 76, top + 7, width - 76 - 84, 14, known ? percent / 100 : 0, loadColor(pc, percent));
    writeRight(canvas, "small", known ? `${percent}%` : "\u2013", right, top, pc.state === "quiet" ? C.muted : C.cream);
  });
  const last = pc.state === "quiet" ? `since ${pc.when}, ${ago(now - pc.record.at)}` : pc.state === "new" ? "waiting for its first report" : sessionWords(pc);
  write(canvas, "text", fitted("text", last, width - 40), x + 20, y + 150, pc.state === "on" || pc.state === "idle" ? C.cream : C.muted);
}

// The day in four figures. Returns the height it took.
function figures(canvas, y, shared) {
  const today = part(shared.today);
  const cells = [
    [String(count(today.sessions)), "sessions", 150],
    [String(count(today.shipped)), "shipped", 150],
    [String(count(shared.liveNow === undefined ? today.live : shared.liveNow)), "live now", 150],
    [span(today.minutes), "session time", 278],
  ];
  let x = MARGIN;
  for (const [value, label, width] of cells) {
    write(canvas, "big", value, x, y, C.cream);
    write(canvas, "small", label, x + 2, y + FACES.big.height - 4, C.muted);
    x += width;
  }
  return FACES.big.height + FACES.small.height;
}

// Session time for each of the last seven days, today in the accent. Returns the height it took.
function week(canvas, y, shared) {
  const days = (Array.isArray(shared.week) ? shared.week : []).slice(-7);
  if (!days.length) return 0;
  const most = Math.max(1, ...days.map((day) => count(part(day).m)));
  write(canvas, "small", "LAST 7 DAYS", MARGIN, y, C.muted);
  writeRight(canvas, "small", `session time, most ${span(most)}`, WIDTH - MARGIN, y, C.muted);
  const room = 92;
  const top = y + 40;
  const width = 64;
  const gap = (WIDTH - 2 * MARGIN - width * days.length) / Math.max(1, days.length - 1);
  days.forEach((day, at) => {
    const minutes = count(part(day).m);
    const x = MARGIN + at * (width + gap);
    const height = minutes ? Math.max(8, Math.round((minutes / most) * room)) : 3;
    box(canvas, x, top + room - height, width, height, Math.min(8, height / 2), at === days.length - 1 ? C.accent : minutes ? C.dim : C.track);
    writeMiddle(canvas, "small", words(part(day).d, 3), x + width / 2, top + room + 8, at === days.length - 1 ? C.cream : C.muted);
  });
  return 40 + room + 8 + FACES.small.height;
}

async function drawAll(model) {
  const shown = model.pcs.slice(0, 3);
  const hasDay = Boolean(model.newest);
  const hasWeek = hasDay && Array.isArray(model.shared.week) && model.shared.week.length > 0;
  const panelsTop = 172;
  const panelHeight = 200;
  let height = panelsTop + (shown.length ? panelHeight + 34 : 0);
  const dayTop = height;
  if (hasDay) height += 34 + FACES.big.height + FACES.small.height + 30;
  const weekTop = height;
  if (hasWeek) height += 40 + 92 + 8 + FACES.small.height + 6;
  height += 26;
  const canvas = newCanvas(height);
  head(canvas, "Cairn", model.date);
  const color = { good: C.green, look: C.amber, quiet: C.grey }[model.verdict.kind];
  const width = pill(canvas, MARGIN, 104, model.verdict.short, color);
  if (model.asOf) write(canvas, "small", `as of ${model.asOf}`, MARGIN + width + 18, 114, C.muted);
  const gap = 16;
  const each = (WIDTH - 2 * MARGIN - gap * (shown.length - 1)) / Math.max(1, shown.length);
  shown.forEach((pc, at) => panel(canvas, pc, Math.round(MARGIN + at * (each + gap)), panelsTop, Math.round(each), panelHeight, model.now));
  if (hasDay) {
    write(canvas, "small", "TODAY", MARGIN, dayTop, C.muted);
    figures(canvas, dayTop + 34, model.shared);
  }
  if (hasWeek) week(canvas, weekTop, model.shared);
  return encodePng(canvas);
}

async function drawPc(model, pc) {
  const load = part(pc.facts.load);
  const rows = pc.record ? computerRows(pc) : [];
  const hours = Array.isArray(part(pc.facts.use).hours) ? part(pc.facts.use).hours.slice(0, 24) : [];
  const hasHours = hours.length === 24 && hours.some((value) => count(value) > 0);
  const rowHeight = 42;
  const gaugesTop = 212;
  const rowsTop = gaugesTop + 2 * 46 + 22;
  const hoursTop = rowsTop + rows.length * rowHeight + 24;
  const height = (hasHours ? hoursTop + 40 + 64 + 8 + FACES.small.height : rowsTop + rows.length * rowHeight) + 30;
  const canvas = newCanvas(height);
  disc(canvas, MARGIN + 14, 55, 13, STATE_COLOR[pc.state]);
  write(canvas, "title", fitted("title", pc.name, WIDTH - 2 * MARGIN - 44), MARGIN + 44, 32, C.cream);
  const said = capital(stateWords(pc, model.now)) + (pc.state === "on" || pc.state === "idle" ? ` \u00b7 as of ${pc.when}` : "");
  write(canvas, "text", fitted("text", said, WIDTH - 2 * MARGIN), MARGIN, 92, C.muted);
  const level = words(load.level, 12);
  if (level) {
    const color = pc.state === "quiet" ? C.grey : LEVEL_COLOR[level] || C.grey;
    const width = pill(canvas, MARGIN, 144, capital(level) + " load", color);
    if (load.why) write(canvas, "small", fitted("small", load.why, WIDTH - 2 * MARGIN - width - 18), MARGIN + width + 18, 154, C.muted);
  }
  [["Processor", load.cpu], ["Memory", load.ram]].forEach(([label, value], at) => {
    const top = gaugesTop + at * 46;
    const known = value !== undefined && value !== null && value !== "";
    const percent = count(value);
    write(canvas, "text", label, MARGIN, top, C.muted);
    bar(canvas, MARGIN + 150, top + 9, WIDTH - 2 * MARGIN - 150 - 96, 16, known ? percent / 100 : 0, loadColor(pc, percent));
    writeRight(canvas, "bold", known ? `${percent}%` : "\u2013", WIDTH - MARGIN, top, C.cream);
  });
  rows.forEach(([label, value], at) => {
    const top = rowsTop + at * rowHeight;
    fill(canvas, MARGIN, top - 5, WIDTH - 2 * MARGIN, 1, C.track);
    write(canvas, "text", label, MARGIN, top, C.muted);
    writeRight(canvas, "text", fitted("text", value, WIDTH - 2 * MARGIN - 250), WIDTH - MARGIN, top, C.cream);
  });
  if (hasHours) {
    const most = Math.max(1, ...hours.map(count));
    write(canvas, "small", "AT THE KEYBOARD, BY HOUR", MARGIN, hoursTop, C.muted);
    const room = 64;
    const top = hoursTop + 40;
    const step = (WIDTH - 2 * MARGIN) / 24;
    hours.forEach((value, hour) => {
      const minutes = count(value);
      const tall = minutes ? Math.max(6, Math.round((minutes / most) * room)) : 3;
      box(canvas, MARGIN + hour * step + 3, top + room - tall, step - 6, tall, 4, minutes ? C.accent : C.track);
      if (hour % 6 === 0) write(canvas, "small", String(hour), MARGIN + hour * step + 3, top + room + 8, C.muted);
    });
  }
  return encodePng(canvas);
}

async function drawDay(model) {
  const shared = model.shared;
  const today = part(shared.today);
  const tasks = part(shared.tasks);
  const github = part(shared.github);
  const live = (Array.isArray(shared.live) ? shared.live : []).map((title) => words(title, 90)).filter(Boolean).slice(0, 3);
  const ended = [["shipped", C.green], ["partial", C.amber], ["dropped", C.red], ["done", C.cream], ["live", C.accent]]
    .map(([name, color]) => [name, color, count(today[name])])
    .filter((entry) => entry[2] > 0);
  const rows = [];
  if (count(today.passed) || count(today.failed)) rows.push(["Checks", `${count(today.passed)} passed, ${count(today.failed)} failed`]);
  if (count(tasks.todo) || count(tasks.doing)) rows.push(["Tasks", `${count(tasks.todo)} to do, ${count(tasks.doing)} in progress`]);
  const hasGithub = github.used !== undefined && github.used !== null;
  const hasWeek = Array.isArray(shared.week) && shared.week.length > 0;
  const figuresTop = 110;
  let y = figuresTop + FACES.big.height + FACES.small.height + 30;
  const endedTop = y;
  if (ended.length) y += 34 + 18 + 14 + FACES.small.height + 26;
  const rowsTop = y;
  y += (rows.length + (hasGithub ? 1 : 0)) * 42 + (rows.length || hasGithub ? 22 : 0);
  const weekTop = y;
  if (hasWeek) y += 40 + 92 + 8 + FACES.small.height + 28;
  const liveTop = y;
  if (live.length) y += 34 + live.length * 38 + 6;
  const canvas = newCanvas(y + 24);
  head(canvas, "Today", model.date);
  figures(canvas, figuresTop, shared);
  if (ended.length) {
    write(canvas, "small", "HOW THE SESSIONS STAND", MARGIN, endedTop, C.muted);
    const whole = ended.reduce((sum, entry) => sum + entry[2], 0);
    const room = WIDTH - 2 * MARGIN;
    box(canvas, MARGIN, endedTop + 34, room, 18, 9, C.track);
    let x = MARGIN;
    ended.forEach(([, color, number], at) => {
      const width = at === ended.length - 1 ? MARGIN + room - x : Math.max(6, Math.round((number / whole) * room));
      if (ended.length === 1) box(canvas, x, endedTop + 34, width, 18, 9, color);
      else fill(canvas, x + (at ? 2 : 0), endedTop + 34, width - (at ? 2 : 0), 18, color);
      x += width;
    });
    if (ended.length > 1) {
      // round the two ends of the whole bar again, in the page's colour
      for (const [left, flip] of [[MARGIN, false], [MARGIN + room - 9, true]]) {
        for (let row = 0; row < 18; row += 1) {
          for (let column = 0; column < 9; column += 1) {
            const distance = Math.hypot(9 - (flip ? 8 - column : column) - 0.5, 9 - row - 0.5);
            if (distance > 9.4) canvas.pixels[(endedTop + 34 + row) * WIDTH + left + column] = C.page;
          }
        }
      }
    }
    let pen = MARGIN;
    for (const [name, color, number] of ended) {
      disc(canvas, pen + 8, endedTop + 34 + 18 + 14 + 14, 7, color);
      pen = write(canvas, "small", `${number} ${name}`, pen + 22, endedTop + 34 + 18 + 14, C.cream) + 24;
    }
  }
  rows.forEach(([label, value], at) => {
    const top = rowsTop + at * 42;
    fill(canvas, MARGIN, top - 5, WIDTH - 2 * MARGIN, 1, C.track);
    write(canvas, "text", label, MARGIN, top, C.muted);
    writeRight(canvas, "text", value, WIDTH - MARGIN, top, C.cream);
  });
  if (hasGithub) {
    const top = rowsTop + rows.length * 42;
    const percent = count(github.pct);
    const said = `${count(github.used).toLocaleString("en-US")} of ${count(github.limit).toLocaleString("en-US")} min`;
    fill(canvas, MARGIN, top - 5, WIDTH - 2 * MARGIN, 1, C.track);
    write(canvas, "text", "GitHub Actions", MARGIN, top, C.muted);
    const saidWidth = textWidth("text", said);
    bar(canvas, MARGIN + 210, top + 9, WIDTH - 2 * MARGIN - 210 - saidWidth - 20, 16, percent / 100, percent >= 90 ? C.red : percent >= 75 ? C.amber : C.green);
    writeRight(canvas, "text", said, WIDTH - MARGIN, top, C.cream);
  }
  if (hasWeek) week(canvas, weekTop, shared);
  if (live.length) {
    const more = count(shared.liveMore);
    write(canvas, "small", "LIVE NOW" + (more ? ` (${live.length} of ${live.length + more})` : ""), MARGIN, liveTop, C.muted);
    live.forEach((title, at) => {
      const top = liveTop + 34 + at * 38;
      disc(canvas, MARGIN + 8, top + 17, 6, C.accent);
      write(canvas, "text", fitted("text", title, WIDTH - 2 * MARGIN - 28), MARGIN + 28, top, C.cream);
    });
  }
  return encodePng(canvas);
}

let crcTable = null;
function crc32(bytes) {
  if (!crcTable) {
    crcTable = new Uint32Array(256);
    for (let value = 0; value < 256; value += 1) {
      let crc = value;
      for (let bit = 0; bit < 8; bit += 1) crc = crc & 1 ? 0xedb88320 ^ (crc >>> 1) : crc >>> 1;
      crcTable[value] = crc >>> 0;
    }
  }
  let crc = 0xffffffff;
  for (let index = 0; index < bytes.length; index += 1) crc = crcTable[(crc ^ bytes[index]) & 255] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const out = new Uint8Array(12 + data.length);
  const view = new DataView(out.buffer);
  view.setUint32(0, data.length);
  for (let index = 0; index < 4; index += 1) out[4 + index] = type.charCodeAt(index);
  out.set(data, 8);
  view.setUint32(8 + data.length, crc32(out.subarray(4, 8 + data.length)));
  return out;
}

async function encodePng(canvas) {
  const raw = new Uint8Array((canvas.width + 1) * canvas.height);
  for (let row = 0; row < canvas.height; row += 1) {
    raw.set(canvas.pixels.subarray(row * canvas.width, (row + 1) * canvas.width), row * (canvas.width + 1) + 1);
  }
  const packed = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
  const header = new Uint8Array(13);
  const view = new DataView(header.buffer);
  view.setUint32(0, canvas.width);
  view.setUint32(4, canvas.height);
  header.set([8, 3, 0, 0, 0], 8); // 8 bits a dot, each a place in the palette
  const colors = new Uint8Array(canvas.palette.length * 3);
  canvas.palette.forEach((color, index) => colors.set(color, index * 3));
  const parts = [Uint8Array.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", header), chunk("PLTE", colors), chunk("IDAT", packed), chunk("IEND", new Uint8Array(0))];
  const png = new Uint8Array(parts.reduce((sum, piece) => sum + piece.length, 0));
  let at = 0;
  for (const piece of parts) {
    png.set(piece, at);
    at += piece.length;
  }
  return png;
}

// ---------------------------------------------------------------- a view: its picture, its lines, its buttons

// view: "all", "day" or a computer's id. An unknown one is the overview. `draw` false leaves the picture out.
export async function compose(model, view, draw = true) {
  const pc = model.pcs.find((entry) => entry.id === view);
  const name = pc ? pc.id : view === "day" && model.newest ? "day" : "all";
  const caption = name === "all" ? captionAll(model) : name === "day" ? captionDay(model) : captionPc(model, pc);
  let png = null;
  try {
    if (draw) png = name === "all" ? await drawAll(model) : name === "day" ? await drawDay(model) : await drawPc(model, pc);
  } catch {
    png = null; // a picture that cannot be drawn must not cost the report: the lines go alone
  }
  return { view: name, caption, png, keyboard: keyboard(model, name) };
}

// The message in the old shape, for a status that came from a Cairn older than this Worker.
export function report(status, now) {
  if (!status || !status.text) return "Cairn has not reported yet. Open the Cairn desktop app on your PC.";
  const offset = Number(status.offset) || 0;
  const age = now - status.at;
  const then = clock(status.at, offset);
  const today = clock(now, offset).day;
  const when = then.day === today ? then.time : `${then.day} ${then.time}`;
  const head =
    age > STALE_MS
      ? `Cairn has been quiet since ${when} (${ago(age)}): the PC is off or asleep, or the desktop app is closed. Last status:\n\n`
      : "";
  const foot = age > STALE_MS ? "" : `\n\nAs of ${when}.`;
  return head + String(status.text).slice(0, MAX_TEXT) + foot;
}

// Sends a view as a new message, or puts it in place of the message a button was pressed under.
async function show(env, fetchImpl, now, view, bot, chatId, messageId = null, wordsOnly = false) {
  const model = picture(await everything(env), now);
  if (!model.pcs.length) {
    const answer = await telegram(fetchImpl, bot.token, "sendMessage", { chat_id: chatId, text: report(model.legacy, now), disable_web_page_preview: true });
    return answer.ok ? { sent: true } : { sent: false, why: String(answer.description || "telegram_refused") };
  }
  const made = await compose(model, view, !wordsOnly);
  let answer = { ok: false };
  if (made.png && messageId !== null) {
    answer = await telegramForm(
      fetchImpl,
      bot.token,
      "editMessageMedia",
      { chat_id: String(chatId), message_id: String(messageId), media: { type: "photo", media: "attach://picture", caption: made.caption, parse_mode: "HTML" }, reply_markup: made.keyboard },
      { field: "picture", bytes: made.png, type: "image/png", name: "cairn.png" },
    );
    // The same picture again is refused as "not modified": that is a Refresh with nothing new, not a failure.
    if (answer.ok || /not modified/i.test(String(answer.description || ""))) return { sent: true, view: made.view };
  }
  if (made.png) {
    answer = await telegramForm(
      fetchImpl,
      bot.token,
      "sendPhoto",
      { chat_id: String(chatId), caption: made.caption, parse_mode: "HTML", reply_markup: made.keyboard },
      { field: "photo", bytes: made.png, type: "image/png", name: "cairn.png" },
    );
    if (answer.ok) return { sent: true, view: made.view };
  }
  answer = await telegram(fetchImpl, bot.token, "sendMessage", { chat_id: chatId, text: made.caption, parse_mode: "HTML", reply_markup: made.keyboard, disable_web_page_preview: true });
  return answer.ok ? { sent: true, view: made.view } : { sent: false, why: String(answer.description || "telegram_refused") };
}

async function sendReport(env, fetchImpl, now, view = "all", wordsOnly = false) {
  const [bot, chat] = await Promise.all([load(env, "bot"), load(env, "chat")]);
  if (!bot || !chat) return { sent: false, why: "not_paired" };
  return show(env, fetchImpl, now, view, bot, chat.id, null, wordsOnly);
}

// A free Worker has little processor time, and a request that runs out of it is cut off with nothing
// sent. Telegram then delivers the same update again, and the hourly run comes round again. So each is
// marked before its picture is drawn: the second try finds the mark and answers in words, with the same
// buttons. A picture that turned out too dear costs a picture, never the report.
async function secondTry(env, name) {
  const key = "try:" + name;
  if (await env.STORE.get(key)) return true;
  await env.STORE.put(key, "1", { expirationTtl: 3600 });
  return false;
}

// ---------------------------------------------------------------- the bot's profile

function bytesOf(base64) {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes;
}

// Writes what the bot says about itself, its menu and its photo, and has Telegram send button presses
// here. Once for each version of PROFILE; `force` writes it again and replaces a photo that is there.
// The bot's name is left as its owner chose it.
export async function writeProfile(env, fetchImpl, now, force = false) {
  const applied = await load(env, "profile");
  if (!force && applied && applied.version === PROFILE.version) return { written: false, why: "up_to_date" };
  const bot = await load(env, "bot");
  if (!bot) return { written: false, why: "no_bot" };
  const call = (method, body) => telegram(fetchImpl, bot.token, method, body);
  const done = {};
  const hooked = await call("getWebhookInfo", {});
  if (hooked.ok && hooked.result && hooked.result.url) {
    done.buttons = (await call("setWebhook", { url: hooked.result.url, secret_token: await hookSecret(env), allowed_updates: UPDATES })).ok;
  }
  done.commands = (await call("setMyCommands", { commands: PROFILE.commands })).ok;
  done.about = (await call("setMyShortDescription", { short_description: PROFILE.about })).ok;
  done.description = (await call("setMyDescription", { description: PROFILE.description })).ok;
  done.menu = (await call("setChatMenuButton", { menu_button: { type: "commands" } })).ok;
  const me = await call("getMe", {});
  let photos = 0;
  if (me.ok && me.result && me.result.id) {
    const held = await call("getUserProfilePhotos", { user_id: me.result.id, limit: 1 });
    photos = held.ok && held.result ? Number(held.result.total_count) || 0 : 0;
  }
  if (force || photos === 0) {
    const answer = await telegramForm(fetchImpl, bot.token, "setMyProfilePhoto", { photo: { type: "static", photo: "attach://file" } }, { field: "file", bytes: bytesOf(PHOTO), type: "image/jpeg", name: "cairn.jpg" });
    done.photo = Boolean(answer.ok);
  } else {
    done.photo = "kept"; // there is one already, and nobody asked to replace it
  }
  await save(env, "profile", { version: PROFILE.version, at: now, done });
  return { written: true, done };
}

// ---------------------------------------------------------------- routes for the computers

async function setup(request, env, fetchImpl, now) {
  const input = await request.json().catch(() => ({}));
  const token = typeof input.token === "string" ? input.token.trim() : "";
  const code = typeof input.code === "string" ? input.code : "";
  if (!TOKEN_RE.test(token)) return json({ error: "bad_token" }, 400);
  if (!CODE_RE.test(code)) return json({ error: "bad_code" }, 400);
  const me = await telegram(fetchImpl, token, "getMe", {});
  if (!me.ok) return json({ error: "telegram_refused_token" }, 400);
  const hooked = await telegram(fetchImpl, token, "setWebhook", {
    url: new URL("/hook", request.url).toString(),
    secret_token: await hookSecret(env),
    allowed_updates: UPDATES,
    drop_pending_updates: true,
  });
  if (!hooked.ok) return json({ error: "telegram_refused_webhook" }, 502);
  const name = String(me.result.username || "");
  await Promise.all([save(env, "bot", { token, name }), save(env, "pair", { code }), env.STORE.delete("chat"), env.STORE.delete("profile")]);
  await writeProfile(env, fetchImpl, now);
  return json({ bot: name });
}

async function off(env, fetchImpl) {
  const bot = await load(env, "bot");
  if (bot) await telegram(fetchImpl, bot.token, "deleteWebhook", {});
  const computers = part(await load(env, "computers"));
  const names = ["bot", "pair", "chat", "status", "sent", "computers", "waiting", "asked", "profile", ...Object.keys(computers).map((id) => "pc:" + id)];
  await Promise.all(names.map((key) => env.STORE.delete(key)));
  return json({ off: true });
}

// Who is calling: the holder of the key (may do everything), a computer that was let in (may hand over
// its own status and read the state), or nobody.
async function caller(request, env) {
  const given = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "");
  if (!given) return null;
  if (await same(given, env.CAIRN_KEY)) return { master: true };
  const computers = part(await load(env, "computers"));
  const mark = await digest(given);
  for (const [id, entry] of Object.entries(computers)) {
    if (entry.key && entry.key === mark) return { master: false, id, computers };
  }
  return null;
}

async function putStatus(request, env, who, fetchImpl, now, context) {
  const input = await request.json().catch(() => ({}));
  const text = typeof input.text === "string" ? input.text.slice(0, MAX_TEXT) : "";
  if (!text.trim()) return json({ error: "empty_status" }, 400);
  const hour = Number.isInteger(input.hour) && input.hour >= 0 && input.hour <= 23 ? input.hour : DEFAULT_HOUR;
  const offset = Number.isInteger(input.offset) && Math.abs(input.offset) <= 14 * 60 ? input.offset : 0;
  const named = who.master ? slug(input.machine) : who.id;
  if (!named) {
    // A Cairn from before computers had names: its text is kept and sent as it always was.
    await save(env, "status", { text, at: now, hour, offset });
    return json({ kept: true });
  }
  const facts = part(input.facts);
  if (JSON.stringify(facts).length > MAX_FACTS) return json({ error: "too_much" }, 400);
  const computers = who.master ? part(await load(env, "computers")) : who.computers;
  const short = words(input.short, 16);
  if (!computers[named]) {
    if (Object.keys(computers).length >= MAX_COMPUTERS) return json({ error: "too_many_computers" }, 409);
    computers[named] = { name: words(input.machine, 60), short: short || words(input.machine, 16), key: "", master: true, added: now };
    await Promise.all([save(env, "computers", computers), env.STORE.delete("status")]);
  } else if (short && computers[named].short !== short) {
    computers[named].short = short;
    await save(env, "computers", computers);
  }
  await save(env, "pc:" + named, { at: now, hour, offset, text, facts });
  if (who.master) {
    const work = writeProfile(env, fetchImpl, now).catch(() => null);
    if (context && context.waitUntil) context.waitUntil(work);
    else await work;
  }
  return json({ kept: true, computers: Object.keys(computers).length });
}

const codeOf = (key) => key.slice(0, 4).toUpperCase();

// A computer without the key asks to report here. It is kept waiting until the paired chat says yes
// (a button) or a computer that holds the key lets it in. Only the digest of its own key is kept.
async function join(request, env, fetchImpl, now) {
  const input = await request.json().catch(() => ({}));
  const name = words(input.machine, 60);
  const id = slug(name);
  const key = typeof input.key === "string" ? input.key.toLowerCase() : "";
  if (!id || !DIGEST_RE.test(key)) return json({ error: "bad_request" }, 400);
  const [index, held, bot, chat] = await Promise.all([load(env, "computers"), load(env, "waiting"), load(env, "bot"), load(env, "chat")]);
  const computers = part(index);
  if (computers[id] && computers[id].key === key) return json({ joined: true });
  if (!bot || !chat) return json({ error: "no_bot" }, 409);
  const waiting = part(held);
  if (!waiting[id] || waiting[id].key !== key) {
    const kept = Object.entries(waiting).filter(([other]) => other !== id).sort((left, right) => right[1].at - left[1].at).slice(0, MAX_WAITING - 1);
    const next = Object.fromEntries(kept);
    next[id] = { name, short: words(input.short, 16) || words(name, 16), key, at: now, asked: false };
    const asked = part(await load(env, "asked"));
    const times = (Array.isArray(asked.times) ? asked.times : []).filter((time) => now - time < DAY_MS);
    if (times.length < ASKS_A_DAY) {
      const answer = await telegram(fetchImpl, bot.token, "sendMessage", {
        chat_id: chat.id,
        text: `"${name}" asks to report here too (code ${codeOf(key)}, the one "cairn telegram status" shows on that computer). Add it?`,
        reply_markup: { inline_keyboard: [[{ text: "Add it", callback_data: `j:${codeOf(key)}:${id}` }, { text: "No", callback_data: `n:${codeOf(key)}:${id}` }]] },
      });
      next[id].asked = Boolean(answer.ok);
      await save(env, "asked", { times: [...times, now] });
    }
    await save(env, "waiting", next);
  }
  return json({ waiting: true, code: codeOf(key) });
}

// Lets a waiting computer in (or sends it away). Returns its name, or "" when nothing was waiting.
async function decide(env, id, code, allow, now) {
  const [index, held] = await Promise.all([load(env, "computers"), load(env, "waiting")]);
  const computers = part(index);
  const waiting = part(held);
  const asked = waiting[id];
  if (!asked || (code && codeOf(asked.key) !== code)) return "";
  delete waiting[id];
  if (allow) {
    if (!computers[id] && Object.keys(computers).length >= MAX_COMPUTERS) return "";
    computers[id] = { name: asked.name, short: asked.short, key: asked.key, master: false, added: now };
    await Promise.all([save(env, "computers", computers), save(env, "waiting", waiting)]);
  } else {
    await save(env, "waiting", waiting);
  }
  return asked.name;
}

async function setComputers(request, env, now) {
  const input = await request.json().catch(() => ({}));
  const wanted = slug(input.machine);
  if (!wanted) return json({ error: "bad_request" }, 400);
  const [index, held] = await Promise.all([load(env, "computers"), load(env, "waiting")]);
  const computers = part(index);
  const waiting = part(held);
  const match = (table) => Object.keys(table).find((id) => id === wanted || slug(table[id].short) === wanted || id.startsWith(wanted));
  if (input.allow === false) {
    const id = match(computers);
    if (id) {
      delete computers[id];
      await Promise.all([save(env, "computers", computers), env.STORE.delete("pc:" + id)]);
      return json({ removed: id });
    }
    const asked = match(waiting);
    if (asked) {
      await decide(env, asked, "", false, now);
      return json({ removed: asked });
    }
    return json({ error: "unknown_computer" }, 404);
  }
  const id = match(waiting);
  if (!id) return json({ error: computers[match(computers)] ? "already_in" : "nothing_waiting" }, 404);
  const name = await decide(env, id, "", true, now);
  return name ? json({ added: name }) : json({ error: "too_many_computers" }, 409);
}

async function state(env, who) {
  const [bot, chat, sent, pair, held, waiting, profile] = await Promise.all([
    load(env, "bot"),
    load(env, "chat"),
    load(env, "sent"),
    load(env, "pair"),
    everything(env),
    load(env, "waiting"),
    load(env, "profile"),
  ]);
  const computers = held.ids.map((id, at) => ({
    name: held.computers[id].name,
    short: held.computers[id].short,
    key: Boolean(held.computers[id].master),
    at: held.records[at] ? held.records[at].at : null,
  }));
  const own = who.master ? null : held.records[held.ids.indexOf(who.id)];
  const times = held.records.filter(Boolean).map((record) => record.at);
  const clockOf = dailyClock(held);
  return json({
    bot: bot ? bot.name : "",
    paired: Boolean(chat),
    waiting: Boolean(pair),
    at: who.master ? (times.length ? Math.max(...times) : held.legacy ? held.legacy.at : null) : own ? own.at : null,
    hour: clockOf.hour,
    sent: sent ? sent.day : "",
    computers,
    asking: Object.values(part(waiting)).map((entry) => ({ name: entry.name, code: codeOf(entry.key) })),
    profile: profile ? profile.version : 0,
  });
}

// The hour of the daily report and the time zone it is meant in: those of the computer that holds the
// key and reported last, else of any computer, else of a status in the old shape.
function dailyClock(held) {
  const records = held.ids.map((id, at) => ({ record: held.records[at], master: Boolean(held.computers[id].master) })).filter((entry) => entry.record);
  records.sort((left, right) => Number(right.master) - Number(left.master) || right.record.at - left.record.at);
  const source = records.length ? records[0].record : held.legacy;
  return { hour: source ? source.hour : DEFAULT_HOUR, offset: source ? Number(source.offset) || 0 : 0 };
}

// ---------------------------------------------------------------- Telegram calls this

// For every message to the bot and every button pressed. Always answers 200, or Telegram keeps retrying.
async function hook(request, env, fetchImpl, now) {
  const update = await request.json().catch(() => ({}));
  const bot = await load(env, "bot");
  if (!bot) return json({ ok: true });
  const pressed = update && update.callback_query;
  if (pressed) {
    await press(env, fetchImpl, now, bot, pressed, update.update_id);
    return json({ ok: true });
  }
  const message = update && update.message;
  const from = message && message.chat ? message.chat.id : null;
  const text = message && typeof message.text === "string" ? message.text.trim() : "";
  if (from === null || !text) return json({ ok: true });
  const say = (reply, extra = {}) =>
    telegram(fetchImpl, bot.token, "sendMessage", { chat_id: from, text: reply, disable_web_page_preview: true, ...extra });
  const chat = await load(env, "chat");

  const start = /^\/start(?:@\w+)?(?:\s+(\S+))?$/.exec(text);
  if (start) {
    const pair = await load(env, "pair");
    if (pair && start[1] && (await same(start[1], pair.code))) {
      await Promise.all([save(env, "chat", { id: from }), env.STORE.delete("pair")]);
      const hour = String(dailyClock(await everything(env)).hour).padStart(2, "0");
      await say(`Paired. Cairn reports here every day at ${hour}:00. Send /status whenever you want it sooner.`);
      await show(env, fetchImpl, now, "all", bot, from);
      return json({ ok: true });
    }
    if (!chat || chat.id !== from) {
      await say("This bot reports one person's Cairn. To pair it, run `cairn telegram setup` on that PC and open the link it prints.");
      return json({ ok: true });
    }
  }
  if (!chat || chat.id !== from) return json({ ok: true }); // strangers get no answer
  const wanted = /^\/status(?:@\w+)?$/.test(text) || start ? "all" : /^\/today(?:@\w+)?$/.test(text) ? "day" : "";
  if (wanted) {
    const again = Number.isInteger(update.update_id) && (await secondTry(env, "update:" + update.update_id));
    await show(env, fetchImpl, now, wanted, bot, from, null, again);
  } else if (/^\/help(?:@\w+)?$/.test(text)) await say(HELP, { parse_mode: "HTML" });
  else await say("Send /status for every computer at a glance, /today for the day. The daily report comes on its own.");
  return json({ ok: true });
}

// A button: another view in place of the one shown, or the answer to a computer that asked to report.
async function press(env, fetchImpl, now, bot, pressed, updateId) {
  const chat = await load(env, "chat");
  const message = pressed.message;
  const from = message && message.chat ? message.chat.id : null;
  const data = typeof pressed.data === "string" ? pressed.data : "";
  const answer = (text) => telegram(fetchImpl, bot.token, "answerCallbackQuery", text ? { callback_query_id: pressed.id, text } : { callback_query_id: pressed.id });
  if (!chat || from === null || chat.id !== from) return; // strangers get no answer
  const asked = /^([jn]):([0-9A-F]{4}):([a-z0-9-]{1,40})$/.exec(data);
  if (asked) {
    const name = await decide(env, asked[3], asked[2], asked[1] === "j", now);
    const said = !name ? "That request is no longer waiting." : asked[1] === "j" ? `"${name}" reports here from now on. Its first report comes within a few minutes.` : `"${name}" was not added.`;
    await answer("");
    await telegram(fetchImpl, bot.token, "editMessageText", { chat_id: from, message_id: message.message_id, text: said });
    return;
  }
  const view = /^v:([a-z0-9-]{1,40})$/.exec(data);
  if (!view) {
    await answer("");
    return;
  }
  await answer("");
  const again = Number.isInteger(updateId) && (await secondTry(env, "update:" + updateId));
  await show(env, fetchImpl, now, view[1], bot, from, message.photo && !again ? message.message_id : null, again);
}

export async function handle(request, env, fetchImpl = fetch, now = Date.now(), context = null) {
  const url = new URL(request.url);
  const route = `${request.method} ${url.pathname}`;
  if (route === "GET /") return json({ service: "cairn-telegram", version: 2 });
  if (!env.CAIRN_KEY || !env.STORE) return json({ error: "not_configured" }, 500);
  if (route === "POST /hook") {
    const given = request.headers.get("X-Telegram-Bot-Api-Secret-Token") || "";
    if (!(await same(given, await hookSecret(env)))) return json({ error: "forbidden" }, 403);
    return hook(request, env, fetchImpl, now);
  }
  if (route === "POST /join") return join(request, env, fetchImpl, now);
  const who = await caller(request, env);
  if (!who) return json({ error: "forbidden" }, 403);
  if (route === "PUT /status") return putStatus(request, env, who, fetchImpl, now, context);
  if (route === "GET /state") return state(env, who);
  if (!who.master) return json({ error: "forbidden" }, 403);
  if (route === "POST /setup") return setup(request, env, fetchImpl, now);
  if (route === "POST /off") return off(env, fetchImpl);
  if (route === "POST /computers") return setComputers(request, env, now);
  if (route === "POST /profile") {
    const result = await writeProfile(env, fetchImpl, now, true);
    return json(result, result.written ? 200 : 409);
  }
  if (route === "GET /picture") {
    const made = await compose(picture(await everything(env), now), url.searchParams.get("view") || "all");
    if (!made.png) return json({ error: "no_picture", caption: made.caption }, 409);
    return new Response(made.png, { headers: { "Content-Type": "image/png", "Cache-Control": "no-store" } });
  }
  if (route === "POST /send") {
    const result = await sendReport(env, fetchImpl, now);
    return json(result, result.sent ? 200 : 409);
  }
  return json({ error: "not_found" }, 404);
}

// Hourly: send today's report once the chosen hour has come (in the time zone of the computer that
// chose it), and write the bot's profile when this Worker carries a newer one.
export async function daily(env, fetchImpl = fetch, now = Date.now()) {
  if (!env.STORE) return { sent: false, why: "not_configured" };
  await writeProfile(env, fetchImpl, now).catch(() => null);
  const chosen = dailyClock(await everything(env));
  const local = clock(now, chosen.offset);
  if (local.hour < chosen.hour) return { sent: false, why: "too_early" };
  const sent = await load(env, "sent");
  if (sent && sent.day === local.day) return { sent: false, why: "already_sent" };
  const [bot, chat] = await Promise.all([load(env, "bot"), load(env, "chat")]);
  if (!bot || !chat) return { sent: false, why: "not_paired" };
  const again = await secondTry(env, "daily:" + local.day);
  const result = await sendReport(env, fetchImpl, now, "all", again);
  if (result.sent) await save(env, "sent", { day: local.day });
  return result;
}

export default {
  fetch: (request, env, context) => handle(request, env, fetch, Date.now(), context),
  scheduled: (event, env, context) => context.waitUntil(daily(env)),
};
