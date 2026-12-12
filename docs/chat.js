// Chat: type, send, see the answer. Talks to the OpenCode models on the PC (your company build
// included) through the local server, so it works from a paired phone too. The Glow tab opens your
// own Glow app (Chat, Council, Arena) inside Cairn. The page is three blocks (vibelayout.js): the
// conversation first, then a Dashboard and a Recap of the chats.

import { escapeHtml as esc, renderMarkdown } from "./md.js";
import { $, icon, plural, toast } from "./ui.js";
import { state } from "./state.js";
import { session } from "./auth.js";
import { relayRepo, relayStore, setRelayDevice, setRelayRepo, TOKEN_URL } from "./relay.js";
import { boardHtml, dashboardHtml, openPanel, recapHtml } from "./vibelayout.js";

export const GLOW_URL = "https://juw12.github.io/projects/glow/app.html";
const MODEL_KEY = "cairn.chatModel";
const STALE_PC_S = 20 * 60;

let pollTimer = null;

// Direct: this page is served by (or paired with) the PC. Otherwise, signed in: chat through the
// private GitHub relay repo, which works from anywhere (see relay.js).
const direct = () => typeof state.store?.chat === "function";
const api = () => (direct() ? state.store : relayStore);
const canChat = () => direct() || Boolean(session());
// For other views: is there a PC to talk to (served by it, paired with it, or through the relay)?
export const chatReady = () => canChat();
const pollMs = () => (direct() ? 1000 : 4000);
const chatState = () =>
  state.chat || (state.chat = { list: null, models: [], available: true, current: "", thread: null, about: null, showList: false, pcSeen: 0, relayError: "", device: "", devices: [] });

function savedModel(models) {
  const saved = localStorage.getItem(MODEL_KEY) || "";
  if (models.includes(saved)) return saved;
  return models.find((m) => /chat/i.test(m)) || models[0] || "";
}

function timeAgo(seconds) {
  if (!seconds) return "";
  const diff = Date.now() / 1000 - seconds;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  const date = new Date(seconds * 1000);
  return date.toLocaleDateString("en-US", date.getFullYear() === new Date().getFullYear() ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
}

// ============================================================ rendering

function messageHtml(message) {
  if (message.role === "user") {
    return `<div class="chat-msg user"><div class="bubble">${esc(message.text)}</div></div>`;
  }
  const body = message.text
    ? renderMarkdown(message.text, () => null)
    : `<p class="muted">${message.waiting ? "Sent. Waiting for your PC to pick it up…" : "Thinking…"}</p>`;
  const model = message.model ? `<span class="chat-model-tag">${esc(message.model.split("/").pop())}</span>` : "";
  return `<div class="chat-msg assistant${message.pending ? " pending" : ""}"><div class="bubble prose">${body}</div>${model}</div>`;
}

function logHtml(thread) {
  if (!thread || !thread.messages.length) {
    return `<div class="chat-empty">
      <h2>Ask anything</h2>
      <p class="muted">Your message goes to OpenCode on your PC and the answer appears here, on whichever device you are using.</p>
    </div>`;
  }
  return thread.messages.map(messageHtml).join("");
}

function listHtml(c) {
  const items = (c.list || []).map((item) => `
    <button type="button" class="chat-item${item.id === c.current ? " active" : ""}" data-chat-open="${esc(item.id)}">
      <span class="chat-item-title">${esc(item.title || "New chat")}</span>
      <span class="chat-item-meta">${item.status === "running" ? "answering…" : timeAgo(item.updated)}</span>
    </button>`);
  return items.join("") || `<p class="muted chat-none">No chats yet.</p>`;
}

// Relay mode only: where the messages go, whether the PC is listening, and how to fix access.
function noticeHtml(c) {
  if (direct()) {
    return c.available ? "" : `<div class="chat-notice">OpenCode isn't installed on this PC, so there's no model to talk to yet.</div>`;
  }
  if (c.relayError) {
    return `<div class="chat-notice chat-relay-setup">
      <p>${esc(c.relayError)}</p>
      <ol>
        <li>On your PC: <code>cairn relay setup</code> (creates the private repo <strong>${esc(relayRepo() || "you/cairn-relay")}</strong>), then restart Cairn.</li>
        <li>More PCs: run <code>cairn relay setup</code> on each one. This phone lists them all and you pick which one answers.</li>
        <li><a href="${TOKEN_URL}" target="_blank" rel="noopener">Make a fine-grained token</a>: only that repo, <em>Contents: Read and write</em>.</li>
        <li>Sign out here and sign in again with that token.</li>
      </ol>
      <form class="chat-relay-form" data-chat-form="relay"><label>Relay repo <input name="repo" value="${esc(relayRepo())}" placeholder="owner/cairn-relay" autocomplete="off"></label>
        <button type="submit" class="btn sm">Use this repo</button></form>
    </div>`;
  }
  if (!c.pcSeen) return "";
  const age = Date.now() / 1000 - c.pcSeen;
  const pc = c.devices.find((d) => d.id === c.device);
  const pcName = pc ? esc(pc.name) : "PC";
  const where = `Through GitHub (${esc(relayRepo())}) · ${pcName} checked in ${timeAgo(c.pcSeen)}`;
  const picker = c.devices.length > 1
    ? `<label class="chat-device">Talk to <select data-chat-device aria-label="Which PC">${c.devices.map((d) => {
      const on = Date.now() / 1000 - d.pcSeen <= STALE_PC_S;
      return `<option value="${esc(d.id)}"${d.id === c.device ? " selected" : ""}>${esc(d.name)} · ${on ? "online" : "off"}</option>`;
    }).join("")}</select></label>`
    : "";
  return picker + (age > STALE_PC_S
    ? `<div class="chat-notice">${where}. It looks off or asleep, so answers wait until Cairn runs again.</div>`
    : `<div class="chat-relay-status muted">${where}</div>`);
}

// A chat started from a session on the Vibe page. Only the note's path is sent: the PC reads the
// folder and the OpenCode session id from the note itself.
function aboutHtml(c) {
  if (!c.about || c.thread) return "";
  const where = c.about.folder ? ` in <strong>${esc(c.about.folder)}</strong>` : "";
  const lead = c.about.mode === "continue"
    ? `Your next message continues <strong>${esc(c.about.title)}</strong>${where}.`
    : `New chat${where}, next to <strong>${esc(c.about.title)}</strong>.`;
  return `<div class="chat-about" data-mode="${esc(c.about.mode)}">
    <p>${lead} <span class="muted">It runs in that project folder on your PC, so the model can read and change its files.</span></p>
    <button type="button" class="btn sm ghost" data-chat="plain">Plain chat instead</button>
  </div>`;
}

export function startChatAbout(path, mode) {
  const note = state.notes.find((n) => n.path === path);
  if (!note) return false;
  const c = chatState();
  const folder = String(note.meta.folder || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "";
  c.current = "";
  c.thread = null;
  c.showList = false;
  c.about = { path, mode, title: note.title, folder };
  return true;
}

// Where the answers come from, in a word: this PC, or the PC behind the relay and whether it is awake.
function pcStatus(c) {
  if (direct()) return c.available ? "Ready" : "No OpenCode";
  if (c.relayError) return "Not set up";
  if (!c.pcSeen) return "–";
  return Date.now() / 1000 - c.pcSeen > STALE_PC_S ? "Asleep" : "Online";
}

function chatNumbers(c) {
  const list = c.list || [];
  return { total: list.length, running: list.filter((item) => item.status === "running").length, loaded: c.list !== null };
}

function chatDashboard(c) {
  const { total, running, loaded } = chatNumbers(c);
  const model = savedModel(c.models);
  const dayAgo = Date.now() / 1000 - 86400;
  return dashboardHtml([
    { value: loaded ? total : "–", label: total === 1 ? "chat" : "chats" },
    { value: loaded ? running : "–", label: "answering now" },
    { value: loaded ? (c.list || []).filter((item) => item.updated > dayAgo).length : "–", label: "active in the last day" },
    { value: c.models.length || "–", label: c.models.length === 1 ? "model" : "models", sub: model ? `using ${model.split("/").pop()}` : "" },
    { value: pcStatus(c), label: direct() ? "this PC" : "your PC, through GitHub" },
  ]);
}

const dashboardSummary = (c) => {
  const { total, running, loaded } = chatNumbers(c);
  return loaded ? `${plural(total, "chat")} · ${running} answering · PC ${pcStatus(c).toLowerCase()}` : "loading…";
};

function chatRecap(c) {
  const rows = [...(c.list || [])]
    .sort((a, b) => (b.updated || 0) - (a.updated || 0))
    .slice(0, 6)
    .map((item) => ({
      when: item.status === "running" ? "answering…" : timeAgo(item.updated),
      html: `<button type="button" class="link-button" data-chat-open="${esc(item.id)}">${esc(item.title || "New chat")}</button>`,
    }));
  return recapHtml(rows, c.list === null ? "Loading your chats…" : "No chats yet. Ask something above.");
}

const recapSummary = (c) => {
  const latest = [...(c.list || [])].sort((a, b) => (b.updated || 0) - (a.updated || 0))[0];
  return latest ? `last: ${latest.title || "New chat"}, ${timeAgo(latest.updated)}` : "no chats yet";
};

export function chatView() {
  const c = chatState();
  if (!canChat()) {
    return `<div class="chat-unavailable"><h1>Chat</h1><p class="muted">Chat runs the AI models on your PC. Open Cairn on the PC, pair this phone on the same Wi-Fi, or sign in with GitHub to chat from anywhere through your private relay repo.</p>
      <p><button type="button" class="btn primary" data-action="sign-in">${icon("github", "sm")} Sign in</button>
      <a class="btn" data-go="glow" href="#/glow">${icon("sparkle", "sm")} Open Glow instead</a></p></div>`;
  }
  if (c.list === null) refreshList();
  const models = c.models;
  const model = savedModel(models);
  const running = c.thread?.status === "running";
  const options = models.map((m) => `<option value="${esc(m)}"${m === model ? " selected" : ""}>${esc(m)}</option>`).join("");
  const talk = `
    <div class="chat-page${c.showList ? " show-list" : ""}">
      <aside class="chat-list" aria-label="Chats">
        <button type="button" class="btn primary chat-new" data-chat="new">${icon("plus", "sm")} New chat</button>
        <div class="chat-items">${listHtml(c)}</div>
      </aside>
      <section class="chat-main">
        <header class="chat-head">
          <button type="button" class="btn sm ghost chat-list-toggle" data-chat="toggle-list" aria-label="Show chats">${icon("chat", "sm")}</button>
          <h1 class="chat-title">${esc(c.thread?.title || "New chat")}</h1>
          <select id="chat-model" class="chat-model" aria-label="Model" ${models.length ? "" : "disabled"}>${options || "<option>No models</option>"}</select>
          ${c.thread ? `<button type="button" class="btn sm ghost" data-chat="delete" aria-label="Delete chat" title="Delete chat">${icon("trash", "sm")}</button>` : ""}
        </header>
        <div id="chat-notices">${aboutHtml(c)}${noticeHtml(c)}</div>
        <div class="chat-log" id="chat-log">${logHtml(c.thread)}</div>
        ${state.info.aiFolder ? `<label class="remember-choice"><input type="checkbox" id="remember-chat" ${c.remember ? "checked" : ""}>
          Use AI memory · recall recent facts and save decisions to this brain</label>` : ""}
        <form class="chat-form" id="chat-form">
          <textarea id="chat-input" rows="1" placeholder="Message ${esc(model.split("/").pop() || "OpenCode")}…" ${c.available ? "" : "disabled"}></textarea>
          ${running
            ? `<button type="button" class="btn" data-chat="stop">Stop</button>`
            : `<button type="submit" class="btn primary" ${c.available ? "" : "disabled"}>Send</button>`}
        </form>
      </section>
    </div>`;
  return boardHtml("chat", {
    talk: { html: talk, summary: c.thread?.title || "New chat" },
    dashboard: { html: `<div id="chat-dash">${chatDashboard(c)}</div>`, summary: dashboardSummary(c) },
    recap: { html: `<div id="chat-recap">${chatRecap(c)}</div>`, summary: recapSummary(c) },
  });
}

export function glowView() {
  return `
    <div class="glow-page">
      <div class="glow-bar">
        <span><strong>Glow</strong> <span class="muted">Chat · Council · Arena</span></span>
        <a class="btn sm" href="${GLOW_URL}" target="_blank" rel="noopener">${icon("external", "sm")} Open in a new tab</a>
      </div>
      <div class="glow-body">
        <iframe class="glow-frame" src="${GLOW_URL}" title="Glow" allow="clipboard-write; microphone"></iframe>
        <p class="glow-wait muted">Loading Glow… It needs the internet. If this stays empty, use “Open in a new tab”.</p>
      </div>
    </div>`;
}

// Until Glow has loaded, the frame is see-through and the line behind it says what is going on.
export function wireGlow() {
  const frame = $(".glow-frame");
  frame?.addEventListener("load", () => frame.classList.add("loaded"), { once: true });
}

// Re-render just the moving parts, so the message box keeps what you are typing.
function paint() {
  const c = chatState();
  // The Dashboard and Recap blocks follow the list; a folded block only shows its one-line summary.
  const dash = $("#chat-dash");
  if (dash) dash.innerHTML = chatDashboard(c);
  const recap = $("#chat-recap");
  if (recap) recap.innerHTML = chatRecap(c);
  const summary = (panel, text) => {
    const line = $(`.vibe-panel[data-page="chat"][data-panel="${panel}"] .vp-sum`);
    if (line) line.textContent = text;
  };
  summary("dashboard", dashboardSummary(c));
  summary("recap", recapSummary(c));
  const log = $("#chat-log");
  if (!log) return;
  const nearBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  log.innerHTML = logHtml(c.thread);
  if (nearBottom) log.scrollTop = log.scrollHeight;
  const items = $(".chat-items");
  if (items) items.innerHTML = listHtml(c);
  const title = $(".chat-title");
  if (title) title.textContent = c.thread?.title || "New chat";
  const notices = $("#chat-notices");
  if (notices && !notices.contains(document.activeElement)) notices.innerHTML = aboutHtml(c) + noticeHtml(c);
  const form = $("#chat-form");
  const running = c.thread?.status === "running";
  const button = form?.querySelector("button");
  if (button && (button.dataset.chat === "stop") !== running) {
    button.outerHTML = running
      ? `<button type="button" class="btn" data-chat="stop">Stop</button>`
      : `<button type="submit" class="btn primary">Send</button>`;
  }
}

// ============================================================ data

async function refreshList() {
  const c = chatState();
  try {
    const data = await api().chat();
    c.list = data.chats;
    c.models = data.models;
    c.available = data.available;
    c.pcSeen = data.pcSeen || 0;
    c.device = data.device || "";
    c.devices = data.devices || [];
    c.relayError = "";
    if (state.view === "chat") {
      const select = $("#chat-model");
      if (select && select.options.length !== data.models.length) {
        const model = savedModel(data.models);
        select.innerHTML = data.models.map((m) => `<option value="${esc(m)}"${m === model ? " selected" : ""}>${esc(m)}</option>`).join("");
        select.disabled = !data.models.length;
      }
      paint();
    }
    if (data.available && !data.models.length && !c.modelsRetried) {
      c.modelsRetried = true; // the PC is still asking OpenCode for its models; look once more
      setTimeout(refreshList, 15000);
    }
  } catch (error) {
    c.list = c.list || [];
    if (direct()) toast(error.message);
    else c.relayError = error.message;
    if (state.view === "chat") paint();
  }
}

async function openChat(id) {
  const c = chatState();
  c.current = id;
  c.about = null;
  c.showList = false;
  $(".chat-page")?.classList.remove("show-list");
  try {
    c.thread = await api().chatThread(id);
  } catch (error) {
    toast(error.message);
    c.thread = null;
  }
  paint();
  const log = $("#chat-log");
  if (log) log.scrollTop = log.scrollHeight;
  schedulePoll();
}

function newChat() {
  const c = chatState();
  c.current = "";
  c.thread = null;
  c.about = null;
  c.showList = false;
  $(".chat-page")?.classList.remove("show-list");
  $("#chat-input")?.focus(); // first: paint() leaves the notices alone while focus is inside them
  paint();
}

async function sendMessage() {
  const c = chatState();
  const input = $("#chat-input");
  const text = input.value.trim();
  if (!text) return;
  const model = $("#chat-model")?.value || "";
  input.value = "";
  autoGrow(input);
  try {
    const about = !c.current && c.about ? { about: c.about.path, mode: c.about.mode } : {};
    const memory = $("#remember-chat")?.checked ? { memory: true } : {};
    c.thread = await api().chatAction("send", { id: c.current, text, model, ...about, ...memory });
    c.about = null;
    c.current = c.thread.id;
    paint();
    const log = $("#chat-log");
    if (log) log.scrollTop = log.scrollHeight;
    refreshList();
    schedulePoll();
  } catch (error) {
    input.value = text;
    toast(error.message);
  }
}

function schedulePoll() {
  clearTimeout(pollTimer);
  const c = chatState();
  if (c.thread?.status !== "running") return;
  pollTimer = setTimeout(async () => {
    if (state.view !== "chat" || !c.current) return;
    try {
      const thread = await api().chatThread(c.current);
      if (thread.id !== c.current) return;
      const finished = c.thread?.status === "running" && thread.status !== "running";
      c.thread = thread;
      paint();
      if (finished) refreshList();
    } catch {
      /* the PC may be asleep for a moment; try again */
    }
    schedulePoll();
  }, pollMs());
}

function autoGrow(input) {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 200)}px`;
}

// ============================================================ events

export function wireChat() {
  const root = $('.vibe-board[data-page="chat"]');
  if (!root) return;
  const page = $(".chat-page");
  const c = chatState();
  root.addEventListener("click", async (event) => {
    const open = event.target.closest("[data-chat-open]");
    if (open) {
      if (page) return openChat(open.dataset.chatOpen);
      // Picked in the Recap while the conversation is folded: unfold it, and it loads this chat.
      c.current = open.dataset.chatOpen;
      c.thread = null;
      c.about = null;
      return openPanel("talk", "chat");
    }
    const action = event.target.closest("[data-chat]")?.dataset.chat;
    if (action === "new" || action === "plain") return newChat();
    if (action === "toggle-list") {
      c.showList = !c.showList;
      page?.classList.toggle("show-list", c.showList);
      return;
    }
    if (action === "stop" && c.current) {
      await api().chatAction("stop", { id: c.current }).catch((error) => toast(error.message));
      return;
    }
    if (action === "delete" && c.current) {
      if (!confirm("Delete this chat?")) return;
      await api().chatAction("delete", { id: c.current }).catch((error) => toast(error.message));
      newChat();
      refreshList();
    }
  });
  if (!page) return;
  page.addEventListener("change", (event) => {
    const picker = event.target.closest("[data-chat-device]");
    if (!picker) return;
    setRelayDevice(picker.value);
    c.device = picker.value;
    c.list = null;
    newChat();
    refreshList();
  });
  page.addEventListener("submit", (event) => {
    const form = event.target.closest("[data-chat-form='relay']");
    if (!form) return;
    event.preventDefault();
    try {
      setRelayRepo(form.elements.repo.value);
      c.relayError = "";
      c.list = null;
      refreshList();
    } catch (error) {
      toast(error.message);
    }
  });
  $("#remember-chat")?.addEventListener("change", (event) => {
    chatState().remember = event.target.checked;
  });
  $("#chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage();
  });
  const input = $("#chat-input");
  input.addEventListener("input", () => autoGrow(input));
  input.addEventListener("keydown", (event) => {
    // Enter sends on a computer; on a phone the keyboard's return adds a line and the button sends.
    if (event.key === "Enter" && !event.shiftKey && !matchMedia("(pointer: coarse)").matches) {
      event.preventDefault();
      sendMessage();
    }
  });
  $("#chat-model")?.addEventListener("change", (event) => {
    localStorage.setItem(MODEL_KEY, event.target.value);
    input.placeholder = `Message ${event.target.value.split("/").pop()}…`;
  });
  const log = $("#chat-log");
  if (log) log.scrollTop = log.scrollHeight;
  if (c.current && !c.thread) openChat(c.current);
  else schedulePoll();
}
