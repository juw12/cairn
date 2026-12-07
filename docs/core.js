// Pure functions shared (and parity-tested) with cairn/core.py.
// Nothing here touches storage or the DOM.

export const TYPES = ["idea", "task", "decision", "note", "journal", "session", "feedback"];

export const FOLDERS = {
  idea: "ideas",
  task: "tasks",
  decision: "decisions",
  note: "notes",
  journal: "journal",
  session: "sessions",
  feedback: "feedback",
};

export const STATUSES = {
  idea: ["raw", "exploring", "ready", "parked"],
  task: ["todo", "doing", "done"],
  decision: ["proposed", "accepted", "superseded"],
  note: [],
  journal: [],
  session: ["live", "shipped", "partial", "dropped", "done"],
  feedback: ["new", "planned", "addressed", "wontfix"],
};

export const TEMPLATES = {
  idea: "## Why\n\n\n## What if\n\n",
  task: "",
  decision: "## Context\n\n\n## Options\n\n\n## Decision\n\n\n## Consequences\n\n",
  note: "",
  journal: "## Log\n\n- \n",
  session: "## Goal\n\n\n## Log\n\n",
  feedback: "",
};

const CAPTURE_PREFIXES = {
  idea: "idea",
  todo: "task",
  task: "task",
  decision: "decision",
  decide: "decision",
  note: "note",
  journal: "journal",
  log: "journal",
  feedback: "feedback",
  fb: "feedback",
};

export const SPECIAL_FILES = ["CONTEXT.md", "README.md", "CAIRN-LAYOUT.md", "CAIRN-PRIORITY.md", "CAIRN-LIMIT.md"];
// What an AI app reads first, at the top of the brain: where things are. Not a note, and unlike the
// special files it is synced with a vault like any other file.
export const ENTRY_FILES = ["AGENTS.md", "CLAUDE.md", "GEMINI.md"];
// A file that says so in its header is about the brain, not a note in it: a folder's CONTEXT.md (its
// contract) and a generated _index.md. They are read by assistants and left out of the lists of notes.
export const CATALOG_TYPES = ["contract", "index"];
export const isCatalog = (note) => ENTRY_FILES.includes(note.path) || CATALOG_TYPES.includes(note.meta.type);
// Files a brain holds: Markdown notes and Obsidian canvases (JSON Canvas, jsoncanvas.org).
export const isNotePath = (path) => /\.md$/i.test(path);
export const isCanvasPath = (path) => /\.canvas$/i.test(path);
export const isBrainFile = (path) => isNotePath(path) || isCanvasPath(path);

const KEY_RE = /^([A-Za-z0-9_-]+):(.*)$/;
const TAG_RE = /(^|\s)#([A-Za-z0-9][A-Za-z0-9_/-]*)/g;
const LINK_RE = /\[\[([^\]\n]+)\]\]/g;
const TODO_RE = /(?:#|\/\/|\/\*|<!--|--|;|\*)\s*(TODO|FIXME|HACK|XXX)\b(?:\([^)]*\))?[\s:\-]*(.*)$/;
const CAPTURE_RE = /^([A-Za-z]+):\s*([\s\S]*)$/;
const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;

// ------------------------------------------------------------ frontmatter

function parseScalar(raw) {
  const value = raw.trim();
  if (value.length >= 2 && value[0] === value[value.length - 1] && (value[0] === '"' || value[0] === "'")) {
    const inner = value.slice(1, -1);
    return value[0] === '"' ? inner.replaceAll('\\"', '"') : inner;
  }
  return value.replace(/\s+#.*$/, "").trim();
}

function splitList(inner) {
  const parts = [];
  let current = "";
  let quote = "";
  for (let index = 0; index < inner.length; index++) {
    const ch = inner[index];
    if (quote) {
      current += ch;
      if (ch === quote && inner[index - 1] !== "\\") quote = "";
    } else if (ch === '"' || ch === "'") {
      quote = ch;
      current += ch;
    } else if (ch === ",") {
      parts.push(current);
      current = "";
    } else {
      current += ch;
    }
  }
  parts.push(current);
  return parts;
}

function parseList(inner) {
  return splitList(inner).map(parseScalar).filter((item) => item !== "");
}

export function parseNote(text) {
  text = text.replaceAll("\r\n", "\n");
  if (!text.startsWith("---\n")) return { meta: {}, body: text };
  let end = text.indexOf("\n---", 3);
  while (end !== -1 && !["\n", ""].includes(text.slice(end + 4, end + 5))) {
    end = text.indexOf("\n---", end + 4);
  }
  if (end === -1) return { meta: {}, body: text };
  const header = text.slice(4, end);
  let body = text.slice(end + 4);
  if (body.startsWith("\n")) body = body.slice(1);

  const meta = {};
  const lines = header ? header.split("\n") : [];
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    const match = KEY_RE.exec(line);
    if (!match) {
      index += 1;
      continue;
    }
    const key = match[1];
    const rest = match[2];
    const block = [];
    while (index + 1 < lines.length && (/^[ \t]/.test(lines[index + 1]) || lines[index + 1] === "")) {
      index += 1;
      block.push(lines[index]);
    }
    while (block.length && block[block.length - 1].trim() === "") block.pop();
    const stripped = rest.trim();
    if (block.length) {
      const items = block.map((b) => b.trim());
      if (stripped === "" && items.every((item) => item.startsWith("- ") || item === "-")) {
        meta[key] = items.map((item) => parseScalar(item.slice(1))).filter((item) => item !== "");
      } else {
        meta[key] = { raw: [line, ...block].join("\n") };
      }
    } else if (/^\[.*\]\s*(#.*)?$/.test(stripped)) {
      meta[key] = parseList(stripped.slice(1, stripped.lastIndexOf("]")));
    } else {
      meta[key] = parseScalar(rest);
    }
    index += 1;
  }
  return { meta, body };
}

function formatScalar(value) {
  value = String(value);
  const needsQuotes =
    value !== value.trim() ||
    value.includes(": ") ||
    value.includes(" #") ||
    (value !== "" && "[{\"'#&*!|>%@`".includes(value[0]));
  return needsQuotes ? `"${value.replaceAll('"', '\\"')}"` : value;
}

function formatListItem(value) {
  value = String(value);
  if (value.includes(",") || (value !== "" && "[]\"'".includes(value[0])) || value !== value.trim()) {
    return `"${value.replaceAll('"', '\\"')}"`;
  }
  return value;
}

export function serializeNote(meta, body) {
  const keys = Object.keys(meta || {});
  if (!keys.length) return body;
  const lines = ["---"];
  for (const key of keys) {
    const value = meta[key];
    if (value && typeof value === "object" && !Array.isArray(value) && "raw" in value) {
      lines.push(value.raw);
    } else if (Array.isArray(value)) {
      lines.push(`${key}: [${value.map(formatListItem).join(", ")}]`);
    } else if (value === null || value === undefined) {
      lines.push(`${key}:`);
    } else {
      lines.push(`${key}: ${formatScalar(value)}`.trimEnd());
    }
  }
  lines.push("---");
  return lines.join("\n") + "\n" + body;
}

// ------------------------------------------------------------ names

export function slugify(title) {
  let text = String(title).normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  text = text.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  text = text.slice(0, 60).replace(/^-+|-+$/g, "");
  return text || "untitled";
}

export function uniqueSlug(base, taken) {
  if (!taken.has(base)) return base;
  let number = 2;
  while (taken.has(`${base}-${number}`)) number += 1;
  return `${base}-${number}`;
}

export function notePath(type, title, existingPaths, today) {
  const folder = FOLDERS[type] || "notes";
  const taken = new Set(
    existingPaths
      .filter((p) => p.startsWith(folder + "/") && p.endsWith(".md"))
      .map((p) => p.slice(folder.length + 1, -3)),
  );
  if (type === "journal") return `${folder}/${uniqueSlug(today, taken)}.md`;
  let slug = slugify(title);
  if (type === "decision") {
    const numbers = [...taken].map((name) => /^(\d{4})-/.exec(name)).filter(Boolean).map((m) => Number(m[1]));
    const next = numbers.length ? Math.max(...numbers) + 1 : 1;
    slug = `${String(next).padStart(4, "0")}-${slug}`;
  } else if (type === "session") {
    slug = `${today}-${slug}`;
  }
  return `${folder}/${uniqueSlug(slug, taken)}.md`;
}

export function defaultStatus(type) {
  const statuses = STATUSES[type] || [];
  return statuses.length ? statuses[0] : "";
}

// ------------------------------------------------------------ capture

export function parseCapture(text) {
  text = text.replaceAll("\r\n", "\n").trim();
  const newline = text.indexOf("\n");
  let first = newline === -1 ? text : text.slice(0, newline);
  const rest = newline === -1 ? "" : text.slice(newline + 1);
  let type = "idea";
  const match = CAPTURE_RE.exec(first);
  if (match && CAPTURE_PREFIXES[match[1].toLowerCase()]) {
    type = CAPTURE_PREFIXES[match[1].toLowerCase()];
    first = match[2];
  }
  const tags = [];
  for (const found of first.matchAll(TAG_RE)) {
    const name = found[2].toLowerCase();
    if (!tags.includes(name)) tags.push(name);
  }
  const title = first.replace(TAG_RE, "$1").replace(/\s+/g, " ").trim();
  return { type, title, tags, status: defaultStatus(type), body: rest.trim() };
}

// ------------------------------------------------------------ notes

export function noteFromFile(path, text, mtime = 0) {
  const { meta, body } = parseNote(text);
  const folder = path.includes("/") ? path.split("/")[0] : "";
  let folderType = Object.keys(FOLDERS).find((t) => FOLDERS[t] === folder) || "note";
  const fileName = path.split("/").pop().slice(0, -3);
  // Obsidian-style daily notes (2026-11-05.md) anywhere in the brain
  if (folderType === "note" && DAY_RE.test(fileName)) folderType = "journal";
  // sessions/CONTEXT.md is about the folder: never a session, a task or a decision
  if (CATALOG_TYPES.includes(meta.type)) folderType = "note";
  const type = typeof meta.type === "string" && TYPES.includes(meta.type) ? meta.type : folderType;
  let title = typeof meta.title === "string" ? meta.title : "";
  if (!title) {
    const heading = /^#\s+(.+)$/m.exec(body);
    title = heading ? heading[1].trim() : fileName;
  }
  let tags = meta.tags;
  if (typeof tags === "string") tags = tags.split(",").map((t) => t.trim()).filter(Boolean);
  if (!Array.isArray(tags)) tags = [];
  let status = typeof meta.status === "string" ? meta.status : "";
  if (!status) status = defaultStatus(type);
  return { path, slug: fileName, type, title, status, tags, meta, body, mtime };
}

// ------------------------------------------------------------ links (Obsidian-compatible)

const WIKI_RE = /(!?)\[\[([^\]\n]+)\]\]/g;
const MD_LINK_RE = /(!?)\[[^\]\n]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g;
const FENCE_RE = /```[\s\S]*?```/g;
const INLINE_CODE_RE = /`[^`\n]*`/g;
const URL_RE = /^[a-z][a-z0-9+.-]*:/i;
const EXTENSION_RE = /\.[A-Za-z0-9]{1,5}$/;

function folderOf(path) {
  const index = path.lastIndexOf("/");
  return index === -1 ? "" : path.slice(0, index);
}

function joinPath(folder, target) {
  const parts = [];
  for (const part of (folder ? `${folder}/${target}` : target).split("/")) {
    if (part === "..") parts.pop();
    else if (part && part !== ".") parts.push(part);
  }
  return parts.join("/");
}

function safeDecode(text) {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

// Every link in a body, in order: [[wiki]], [[folder/note|alias]], [[note#heading]], ![[embed]], [text](path.md).
// Links inside code are ignored, like Obsidian does.
export function linkTargets(body) {
  const text = body.replace(FENCE_RE, "").replace(INLINE_CODE_RE, "");
  const out = [];
  for (const match of text.matchAll(WIKI_RE)) {
    const target = match[2].split("|")[0].split("#")[0].trim();
    if (target) out.push({ target, embed: match[1] === "!" });
  }
  for (const match of text.matchAll(MD_LINK_RE)) {
    const href = match[2];
    if (URL_RE.test(href) || href.startsWith("#")) continue;
    const target = safeDecode(href.split("#")[0]).trim();
    if (target) out.push({ target, embed: match[1] === "!" });
  }
  return out;
}

export function extractLinks(body) {
  const links = [];
  for (const { target, embed } of linkTargets(body)) {
    if (embed) continue;
    const name = slugify(target.replace(/\.md$/i, "").split("/").pop());
    if (!links.includes(name)) links.push(name);
  }
  return links;
}

function addTo(map, key, value) {
  if (!map.has(key)) map.set(key, []);
  map.get(key).push(value);
}

export function linkIndex(notes) {
  const byPath = new Map();
  const byName = new Map();
  const bySlug = new Map();
  const byTitle = new Map();
  for (const note of notes) {
    byPath.set(note.path.toLowerCase(), note.path);
    const fileName = note.path.split("/").pop().slice(0, -3);
    addTo(byName, fileName.toLowerCase(), note.path);
    addTo(bySlug, slugify(fileName), note.path);
    const titleSlug = slugify(note.title);
    if (!byTitle.has(titleSlug)) byTitle.set(titleSlug, note.path);
  }
  return { byPath, byName, bySlug, byTitle };
}

// Same folder wins, then the shallowest path, then alphabetical: how Obsidian picks between duplicate names.
function closest(paths, folder) {
  const same = paths.filter((p) => folderOf(p) === folder);
  if (same.length) return same[0];
  return [...paths].sort((a, b) => a.split("/").length - b.split("/").length || (a < b ? -1 : a > b ? 1 : 0))[0];
}

// Resolve a link target written in `from` to a note path, or null (attachment or missing note).
export function resolveTarget(index, target, from = "") {
  let name = target.trim().replaceAll("\\", "/");
  if (!name) return null;
  const explicitNote = /\.md$/i.test(name);
  if (explicitNote) name = name.slice(0, -3);
  const folder = folderOf(from);
  if (name.includes("/")) {
    for (const option of [joinPath(folder, name), joinPath("", name)]) {
      const hit = index.byPath.get(`${option.toLowerCase()}.md`);
      if (hit) return hit;
    }
    return null;
  }
  const named = index.byName.get(name.toLowerCase());
  if (named) return closest(named, folder);
  if (!explicitNote && EXTENSION_RE.test(name)) return null;
  // Loose matching ([[Offline Sync]] -> offline-sync.md) is Cairn's convention, so it only applies to
  // Cairn-style kebab-case file names. Obsidian-style names must match exactly, as they do in Obsidian.
  const loose = looseMatch(index, name, folder);
  return loose && isSlugName(loose) ? loose : null;
}

function isSlugName(path) {
  const fileName = path.split("/").pop().slice(0, -3);
  return slugify(fileName) === fileName;
}

function looseMatch(index, name, folder) {
  const slug = slugify(name);
  const slugged = index.bySlug.get(slug);
  if (slugged) return closest(slugged, folder);
  return index.byTitle.get(slug) || null;
}

// A link Obsidian cannot resolve but that almost certainly means an existing note (dash, case or spacing
// differences). The Map offers to rewrite these; they are never counted as real links.
export function nearMiss(index, target, from = "") {
  if (resolveTarget(index, target, from) || isAttachment(target)) return null;
  const name = target.trim().replaceAll("\\", "/").replace(/\.md$/i, "").split("/").pop();
  return looseMatch(index, name, folderOf(from));
}

// Links a note makes: its body plus wiki links written in its properties (Obsidian graphs both).
export function noteLinks(note) {
  const fromMeta = [];
  const walk = (value) => {
    if (typeof value === "string") {
      for (const match of value.matchAll(WIKI_RE)) {
        const target = match[2].split("|")[0].split("#")[0].trim();
        if (target) fromMeta.push({ target, embed: match[1] === "!" });
      }
    } else if (Array.isArray(value)) value.forEach(walk);
    else if (value && typeof value === "object" && typeof value.raw === "string") walk(value.raw);
  };
  Object.values(note.meta || {}).forEach(walk);
  return [...fromMeta, ...linkTargets(note.body)];
}

export function isAttachment(target) {
  const name = target.trim();
  return !/\.md$/i.test(name) && EXTENSION_RE.test(name);
}

// Nodes carry what the Map filters and colours by; edges are undirected pairs that remember direction.
export function buildGraph(notes) {
  const index = linkIndex(notes);
  const nodes = notes.map((n) => ({
    id: n.path,
    title: n.title,
    type: n.type,
    kind: typeof n.meta.type === "string" && n.meta.type ? n.meta.type : n.type,
    folder: folderOf(n.path),
    tags: n.tags,
    status: n.status,
  }));
  const edges = [];
  const byPair = new Map();
  const attachments = [];
  const unresolved = [];
  for (const note of notes) {
    for (const { target, embed } of noteLinks(note)) {
      const targetPath = resolveTarget(index, target, note.path);
      if (!targetPath) {
        if (isAttachment(target)) attachments.push({ from: note.path, target, embed });
        else unresolved.push({ from: note.path, target, embed, suggestion: nearMiss(index, target, note.path) });
        continue;
      }
      if (targetPath === note.path) continue;
      const key = [note.path, targetPath].sort().join("\u0000");
      const existing = byPair.get(key);
      if (existing) {
        if (existing.source !== note.path) existing.both = true;
        continue;
      }
      const edge = { source: note.path, target: targetPath, both: false };
      byPair.set(key, edge);
      edges.push(edge);
    }
  }
  return { nodes, edges, attachments, unresolved };
}

export function resolveLink(notes, target, from = "") {
  const path = resolveTarget(linkIndex(notes), target, from);
  return path ? notes.find((n) => n.path === path) || null : null;
}

// ------------------------------------------------------------ canvases as references
// A .canvas file points at notes two ways: file cards ({"type":"file","file":"notes/x.md"}) and [[links]]
// written inside text cards. Obsidian counts both, so the Map and a note's backlinks do too.
export function canvasTargets(text) {
  let data;
  try {
    data = JSON.parse(String(text ?? "") || "{}");
  } catch {
    return [];
  }
  const out = [];
  for (const node of Array.isArray(data?.nodes) ? data.nodes : []) {
    if (!node || typeof node !== "object") continue;
    if (node.type === "file" && typeof node.file === "string" && node.file.trim()) out.push({ target: node.file.trim(), kind: "file" });
    else if ((node.type === "text" || !node.type) && typeof node.text === "string") {
      for (const { target } of linkTargets(node.text)) out.push({ target, kind: "link" });
    }
  }
  return out;
}

// File cards hold a vault-relative path; Cairn may keep the vault inside a brain folder, so the canvas's
// own top folder is tried as a prefix too.
function resolveCanvasTarget(index, { target, kind }, canvasPath) {
  if (kind === "file") {
    const clean = target.replace(/^\/+/, "").replaceAll("\\", "/");
    if (!isNotePath(clean)) return null;
    const top = canvasPath.includes("/") ? canvasPath.split("/")[0] : "";
    for (const option of [clean, top ? `${top}/${clean}` : ""]) {
      const hit = option && index.byPath.get(option.toLowerCase());
      if (hit) return hit;
    }
  }
  return resolveTarget(index, target, canvasPath);
}

// [{ canvas, note }] for every note a canvas in `files` refers to (each pair once).
export function canvasLinks(files, notes) {
  const index = linkIndex(notes);
  const pairs = [];
  for (const file of files) {
    if (!isCanvasPath(file.path)) continue;
    const seen = new Set();
    for (const ref of canvasTargets(file.text)) {
      const note = resolveCanvasTarget(index, ref, file.path);
      if (note && !seen.has(note)) {
        seen.add(note);
        pairs.push({ canvas: file.path, note });
      }
    }
  }
  return pairs;
}

export function canvasBacklinks(files, notes, path) {
  return canvasLinks(files, notes).filter((pair) => pair.note === path).map((pair) => pair.canvas);
}

export function backlinks(notes, path) {
  if (!notes.some((n) => n.path === path)) return [];
  const index = linkIndex(notes);
  return notes
    .filter((n) => n.path !== path && noteLinks(n).some(({ target }) => resolveTarget(index, target, n.path) === path))
    .map((n) => n.path);
}

// ------------------------------------------------------------ folder sync (Obsidian)

// Two-way sync plan between a vault folder and a brain folder. Same rules as plan_sync in core.py:
// vault / brain: { path: { hash, mtime } }; manifest: { path: hash both sides had at the last sync }.
// Returns [{ path, op[, keep] }]; an edit always wins over a delete, so nothing written is lost.
export function planSync(vault, brain, manifest) {
  const plan = [];
  const paths = [...new Set([...Object.keys(vault), ...Object.keys(brain)])].sort();
  for (const path of paths) {
    const v = vault[path] || null;
    const b = brain[path] || null;
    const m = Object.prototype.hasOwnProperty.call(manifest, path) ? manifest[path] : null;
    const vh = v ? v.hash : null;
    const bh = b ? b.hash : null;
    if (vh === bh) continue;
    let op;
    if (m === null) {
      op = v && !b ? "pull" : b && !v ? "push" : "conflict";
    } else {
      const vaultChanged = vh !== m;
      const brainChanged = bh !== m;
      if (vaultChanged && !brainChanged) op = v ? "pull" : "delete-brain";
      else if (brainChanged && !vaultChanged) op = b ? "push" : "delete-vault";
      else op = !v ? "push" : !b ? "pull" : "conflict";
    }
    const step = { path, op };
    if (op === "conflict") step.keep = b.mtime > v.mtime ? "brain" : "vault";
    plan.push(step);
  }
  return plan;
}

// ------------------------------------------------------------ lossless edits

function splitLines(text) {
  return text.split(/(?<=\n)/).filter((line) => line !== "");
}

function stripEol(line) {
  return line.replace(/\r?\n$/, "");
}

function formatProperty(key, value, styleLines, eol) {
  if (Array.isArray(value)) {
    const blockItem = styleLines.slice(1).map(stripEol).find((line) => /^\s*-\s/.test(line));
    if (blockItem && value.length) {
      const indent = /^(\s*)-/.exec(blockItem)[1];
      return [`${key}:${eol}`, ...value.map((item) => `${indent}- ${formatListItem(item)}${eol}`)];
    }
    return [`${key}: [${value.map(formatListItem).join(", ")}]${eol}`];
  }
  if (value === null || value === undefined || value === "") return [`${key}:${eol}`];
  return [`${key}: ${formatScalar(value)}${eol}`];
}

// Apply property changes and/or a new body to a note's original text, touching nothing else:
// unchanged properties keep their exact bytes, a changed one keeps its list style, the body keeps its
// line endings when it is not edited, and an edited body is written with the file's own line ending.
// Pass REMOVE as a property's value to delete that property (JS only; the editor's Properties panel).
export const REMOVE = Symbol("remove");

export function updateNoteText(original, changes = {}, body = undefined) {
  const lines = splitLines(original);
  const eol = original.includes("\r\n") ? "\r\n" : "\n";
  const hasHeader = lines.length > 0 && stripEol(lines[0]) === "---";
  let closing = -1;
  if (hasHeader) {
    for (let index = 1; index < lines.length; index++) {
      if (stripEol(lines[index]) === "---") {
        closing = index;
        break;
      }
    }
  }
  const current = parseNote(original).meta;
  const wanted = Object.entries(changes).filter(([key, value]) =>
    value === REMOVE ? key in current : value !== undefined && JSON.stringify(current[key] ?? null) !== JSON.stringify(value));
  let rawBody = closing === -1 ? original : lines.slice(closing + 1).join("");
  if (body !== undefined && body !== parseNote(original).body) {
    rawBody = eol === "\r\n" ? body.replaceAll("\r\n", "\n").replaceAll("\n", "\r\n") : body.replaceAll("\r\n", "\n");
  }
  if (!wanted.length && (body === undefined || body === parseNote(original).body)) return original;

  if (closing === -1) {
    if (!wanted.length) return rawBody;
    const header = wanted.filter(([, value]) => value !== REMOVE).flatMap(([key, value]) => formatProperty(key, value, [], eol));
    if (!header.length) return rawBody;
    return `---${eol}${header.join("")}---${eol}${rawBody}`;
  }

  // Group header lines into property segments exactly the way parseNote reads them.
  const headerLines = lines.slice(1, closing);
  const segments = [];
  for (let index = 0; index < headerLines.length; index++) {
    const match = KEY_RE.exec(stripEol(headerLines[index]));
    if (!match) {
      segments.push({ key: null, lines: [headerLines[index]] });
      continue;
    }
    const segment = { key: match[1], lines: [headerLines[index]] };
    while (index + 1 < headerLines.length && (/^[ \t]/.test(headerLines[index + 1]) || stripEol(headerLines[index + 1]) === "")) {
      index += 1;
      segment.lines.push(headerLines[index]);
    }
    segments.push(segment);
  }
  for (const [key, value] of wanted) {
    const segment = segments.find((s) => s.key === key);
    if (value === REMOVE) {
      if (segment) segments.splice(segments.indexOf(segment), 1);
      continue;
    }
    if (segment) {
      const trailingBlank = [];
      while (segment.lines.length > 1 && stripEol(segment.lines[segment.lines.length - 1]) === "") trailingBlank.unshift(segment.lines.pop());
      segment.lines = [...formatProperty(key, value, segment.lines, eol), ...trailingBlank];
    } else {
      segments.push({ key, lines: formatProperty(key, value, [], eol) });
    }
  }
  const lastHeaderLine = segments.length ? segments[segments.length - 1].lines.at(-1) : null;
  if (lastHeaderLine && !lastHeaderLine.endsWith("\n")) segments[segments.length - 1].lines.push(eol);
  let closingLine = lines[closing];
  if (!closingLine.endsWith("\n") && rawBody) closingLine += eol;
  return lines[0] + segments.flatMap((s) => s.lines).join("") + closingLine + rawBody;
}

// ------------------------------------------------------------ code inbox

export function scanTodos(text, path) {
  const items = [];
  text.replaceAll("\r\n", "\n").split("\n").forEach((line, index) => {
    const match = TODO_RE.exec(line);
    if (!match) return;
    const message = match[2].replace(/\s*(\*\/|-->)\s*$/, "").trim();
    items.push({ path, line: index + 1, tag: match[1], text: message || "(no description)" });
  });
  return items;
}

// ------------------------------------------------------------ journal (daily log), mirrored in cairn/core.py

const LOG_LINE_RE = /^- (?:(\d{1,2}:\d{2})\s+)?(.*\S.*)$/;
const LOG_LINK_RE = /\[\[([^\]|\n]+)(?:\|([^\]\n]+))?\]\]/g;
const DAY_SLUG_RE = /^\d{4}-\d{2}-\d{2}$/;

export function logEntries(body) {
  const entries = [];
  for (const line of String(body || "").replaceAll("\r\n", "\n").split("\n")) {
    const match = LOG_LINE_RE.exec(line);
    if (!match) continue;
    const text = match[2].trim();
    if (/^\[[ xX]\]\s*$/.test(text)) continue;
    entries.push({ time: match[1] || "", text });
  }
  return entries;
}

export function plainLogText(text) {
  return String(text)
    .replace(LOG_LINK_RE, (_, target, alias) => alias || target.split("/").pop())
    .replace(/[*_`]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function recentLog(notes, today, days = 3) {
  const pages = notes
    .filter((n) => n.type === "journal" && DAY_SLUG_RE.test(n.slug) && n.slug <= today)
    .sort((a, b) => (a.slug !== b.slug ? (a.slug < b.slug ? 1 : -1) : a.path < b.path ? 1 : a.path > b.path ? -1 : 0));
  const out = [];
  for (const note of pages) {
    const entries = logEntries(note.body);
    if (entries.length && !out.some((item) => item.day === note.slug)) out.push({ day: note.slug, path: note.path, entries });
    if (out.length >= days) break;
  }
  return out;
}

function clip(text, limit) {
  const chars = [...text];
  return chars.length <= limit ? text : chars.slice(0, limit - 3).join("").trimEnd() + "...";
}

// ------------------------------------------------------------ context pack

export function summary(body) {
  for (let line of body.split("\n")) {
    line = line.trim();
    if (line && !line.startsWith("#") && !line.startsWith("---") && !line.startsWith("```")) {
      line = line.replace(/^[-*>]\s*(\[[ xX]\]\s*)?/, "").trim();
      if (line) return line.length <= 120 ? line : line.slice(0, 117).trimEnd() + "...";
    }
  }
  return "";
}

function compareNotes(a, b) {
  const left = a.title.toLowerCase();
  const right = b.title.toLowerCase();
  if (left !== right) return left < right ? -1 : 1;
  return a.path < b.path ? -1 : a.path > b.path ? 1 : 0;
}

// The brief is what an assistant loads first, so it has a size: about 6,000 tokens, under the 8,000 a
// single step should load. A list that fits is printed in full; a longer one shows its newest notes by
// title and says how many more there are.
export const CONTEXT_BUDGET = 24000;
export const CONTEXT_SHOWN = 30;
export const CONTEXT_TITLE = 160;

// Cut at the end of a word when one ends close to the limit, so a title does not stop mid-word.
function clipWords(text, limit) {
  const chars = [...text];
  if (chars.length <= limit) return text;
  let cut = chars.slice(0, limit - 3).join("");
  const space = [...cut].lastIndexOf(" ");
  if (space >= limit - 40) cut = [...cut].slice(0, space).join("");
  return cut.trimEnd() + "...";
}

const createdDay = (note) => (typeof note.meta.created === "string" ? note.meta.created.slice(0, 10) : "");
const countText = (number) => number.toLocaleString("en-US");
// `1 link points`, `27 links point`.
const many = (number, one, plural) => `${countText(number)} ${number === 1 ? one : plural}`;
// Characters as Python counts them (an emoji is one, not two).
const charCount = (text) => Array.from(text).length;

export function contextPack(notes, project, today, budget = CONTEXT_BUDGET) {
  const bullet = (note, short) => {
    const title = clipWords(note.title, CONTEXT_TITLE);
    if (short) return `- **${title}** (${note.path})`;
    const text = summary(note.body);
    const tags = note.tags.length ? ` \`${note.tags.map((t) => "#" + t).join(" ")}\`` : "";
    const line = `- **${title}**${tags} (${note.path})`;
    return line + (text ? `: ${text}` : "");
  };
  const pick = (type, statuses) =>
    notes.filter((n) => n.type === type && statuses.includes(n.status)).sort(compareNotes);
  const listed = (items, type, shown) => {
    if (items.length <= shown) return items.map((n) => bullet(n, false));
    const newest = [...items]
      .sort((a, b) => (createdDay(a) > createdDay(b) ? -1 : createdDay(a) < createdDay(b) ? 1 : 0))
      .slice(0, shown);
    const rest = countText(items.length - newest.length);
    const more = newest.length
      ? `- and ${rest} more, older than these: \`cairn list --type ${type}\``
      : `- ${rest} in all: \`cairn list --type ${type}\``;
    return [...newest.map((n) => bullet(n, true)), more];
  };
  // The last field: is this list the rules? Decisions in force bind everyone who works here, so when the
  // brief has to shrink they are the last to go: every other list is shortened first.
  const sections = [
    ["Doing now", "task", pick("task", ["doing"]), false],
    ["Up next", "task", pick("task", ["todo"]), false],
    ["Decisions in force", "decision", pick("decision", ["accepted"]), true],
    ["Open questions (proposed decisions)", "decision", pick("decision", ["proposed"]), false],
    ["Ideas being explored", "idea", pick("idea", ["exploring", "ready"]), false],
  ];
  const count = (type) => notes.filter((n) => n.type === type).length;
  const lately = recentLog(notes, today);
  const build = (shown, rules) => {
    const out = [
      `# ${project}: project context`,
      "",
      `_Generated by Cairn on ${today} from the \`brain/\` folder. Regenerate instead of editing._`,
      "",
      `${count("task")} tasks · ${count("idea")} ideas · ${count("decision")} decisions · ` +
        `${count("note")} notes · ${count("journal")} journal pages`,
      "",
    ];
    for (const [heading, type, items, binding] of sections) {
      out.push(`## ${heading}`, "");
      if (items.length) out.push(...listed(items, type, binding ? rules : shown));
      else out.push("_Nothing yet._");
      out.push("");
    }
    if (lately.length) {
      out.push("## Lately (from the journal)", "");
      for (const item of lately) {
        const shownEntries = item.entries.slice(0, 4).map((e) => clip(plainLogText(e.text), 80));
        const more = item.entries.length - shownEntries.length;
        out.push(`- **${item.day}**: ${shownEntries.join("; ")}` + (more ? ` (+${more} more)` : ""));
      }
      out.push("");
    }
    out.push("## How to use this file", "");
    out.push(
      "Read this before working on the project. Details live in the linked files; " +
        "decisions in force are binding unless a newer decision supersedes them.",
    );
    return out.join("\n") + "\n";
  };
  let shown = Math.max(...sections.map(([, , items]) => items.length));
  let rules = shown;
  let text = build(shown, rules);
  if (charCount(text) > budget) {
    shown = CONTEXT_SHOWN;
    text = build(shown, rules);
  }
  while (charCount(text) > budget && shown) {
    shown = Math.floor(shown / 2);
    text = build(shown, rules);
  }
  if (charCount(text) > budget) {
    rules = CONTEXT_SHOWN;
    text = build(shown, rules);
  }
  while (charCount(text) > budget && rules) {
    rules = Math.floor(rules / 2);
    text = build(shown, rules);
  }
  return text;
}

// ------------------------------------------------------------ doctor (the walk test)

// Can an assistant that starts with no memory find its way from the files alone? `fail` stops it
// (no entry file, a brief too big to load, a number that names two decisions); `warn` is decay.
export const DOCTOR_TOKENS = 8000;
export const DOCTOR_ITEMS = 5;
export const SHELF_NOTES = 20; // a folder with this many notes is a shelf: it says what it holds
export const STALE_DECISION_DAYS = 30;
export const STALE_TASK_DAYS = 60;
export const UNCHECKED_DAYS = 7;
const NUMBERED_RE = /^((?:[a-z]+-)?)(\d{3,})-/;
// `[[2e6]]`, `[[1e6/1e7]]`: double brackets around a number or a formula, which no note is named after.
const NOT_A_NAME_RE = /^[0-9eE\s.,/+*^=<>()%-]+$/;
const NOT_A_LINK = " (a number or a formula, not a link: put it in backticks)";

function daysBefore(today, days) {
  const [year, month, day] = today.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day - days)).toISOString().slice(0, 10);
}

const archived = (path) => path.split("/").slice(0, -1).includes("_archive");

/** The walk test of a brain. `paths` is every file Cairn reads in it, notes or not. Each finding lists
 *  its first `shown` places and counts the rest; 0 lists them all. */
export function doctor(notes, paths, today, shown = DOCTOR_ITEMS) {
  const have = new Set(paths.map((path) => path.toLowerCase()));
  const live = notes.filter((n) => !archived(n.path));
  const checks = [];
  const add = (id, title, state, count, bad, good, fix, items) =>
    checks.push({
      id,
      title,
      state: count ? state : "pass",
      count,
      detail: count ? bad : good,
      fix: count ? fix : "",
      items: count ? (shown ? items.slice(0, shown) : items) : [],
      more: count && shown ? Math.max(0, items.length - shown) : 0,
    });

  add("entry", "Entry file", "fail", have.has("agents.md") ? 0 : 1,
    "There is no AGENTS.md at the top of the brain, so an assistant that starts with no memory has no " +
      "file that says where things are.",
    "AGENTS.md says where things are.",
    "cairn doctor --fix writes it.", []);

  const tokens = Math.ceil(charCount(contextPack(notes, "brain", today)) / 4);
  add("brief", "Brief", "fail", tokens > DOCTOR_TOKENS ? 1 : 0,
    `The brief is about ${countText(tokens)} tokens; one step should load no more than ${countText(DOCTOR_TOKENS)}.`,
    `The brief is about ${countText(tokens)} tokens, under the ${countText(DOCTOR_TOKENS)} that one step of work should load.`,
    "Decide the open decisions and finish or delete old tasks: the brief lists them.", []);

  const index = linkIndex(notes);
  const broken = [];
  const linked = new Map();
  for (const note of live) {
    const folder = folderOf(note.path);
    for (const link of linkTargets(note.body)) {
      const target = link.target;
      if (isAttachment(target)) continue;
      const found = resolveTarget(index, target, note.path);
      if (found) {
        linked.set(found, (linked.get(found) || 0) + 1);
        continue;
      }
      const name = target.toLowerCase().endsWith(".md") ? target.toLowerCase() : target.toLowerCase() + ".md";
      if (have.has(name) || have.has(joinPath(folder.toLowerCase(), name))) continue;
      broken.push(`${note.path}: [[${target}]]${NOT_A_NAME_RE.test(target) ? NOT_A_LINK : ""}`);
    }
  }

  const numbered = new Map();
  const highest = new Map();
  for (const note of live) {
    const match = note.type === "decision" ? NUMBERED_RE.exec(note.slug) : null;
    if (!match) continue;
    const shelf = `${folderOf(note.path)}/${match[1]}`;
    numbered.set(shelf + match[2], [...(numbered.get(shelf + match[2]) || []), note]);
    highest.set(shelf, Math.max(highest.get(shelf) || 0, Number(match[2])));
  }
  const clashes = [...numbered.keys()].filter((key) => numbered.get(key).length > 1).sort(byText);
  const renames = [];
  for (const key of clashes) {
    const found = [...numbered.get(key)].sort((a, b) => byText(createdDay(a), createdDay(b)) || byText(a.slug, b.slug));
    const match = NUMBERED_RE.exec(found[0].slug);
    const shelf = `${folderOf(found[0].path)}/${match[1]}`;
    for (const newer of found.slice(1)) {
      highest.set(shelf, highest.get(shelf) + 1);
      const free = match[1] + String(highest.get(shelf)).padStart(match[2].length, "0");
      renames.push(
        `${key}: keep ${found[0].slug}; rename ${newer.slug} to start with ${free} ` +
          `(${many(linked.get(newer.path) || 0, "link leads", "links lead")} to it)`,
      );
    }
  }
  add("numbers", "Decision numbers", "fail", clashes.length,
    `${many(clashes.length, "decision number is", "decision numbers are")} used by more than one file, so a number names two decisions.`,
    "Every decision number names one decision.",
    "Rename the newer file to the free number shown, and change the links that lead to it.",
    renames);

  const held = new Map();
  for (const note of live) {
    if (!note.path.includes("/")) continue;
    const top = note.path.split("/")[0];
    held.set(top, (held.get(top) || 0) + 1);
  }
  const own = Object.values(FOLDERS);
  const folders = own.filter((folder) => held.get(folder) && !have.has(`${folder}/context.md`));
  const shelves = [...held.keys()]
    .filter((folder) => !own.includes(folder) && held.get(folder) >= SHELF_NOTES && !have.has(`${folder.toLowerCase()}/context.md`))
    .sort(byText);
  add("contracts", "Folder contracts", "warn", folders.length + shelves.length,
    many(folders.length + shelves.length, "folder has no CONTEXT.md that says what goes in it",
      "folders have no CONTEXT.md that says what goes in them") +
      ", how a note there is made and how it is checked.",
    "Every folder of notes says what goes in it.",
    "cairn doctor --fix writes the ones marked (--fix). Write the others by hand, in the shape of " +
      "tasks/CONTEXT.md: one job, inputs, process, outputs, one check.",
    [
      ...folders.map((folder) => `${folder}/ (--fix)`),
      ...shelves.map((folder) => `${folder}/ (${countText(held.get(folder))} notes)`),
    ]);

  add("links", "Links", "warn", broken.length,
    `${many(broken.length, "link points", "links point")} at a note that is not there.`,
    "Every link between notes leads to a note.",
    "Write the note the link names, or change the link to the note that was meant. One marked as a number " +
      "is not a link: put it in backticks and it is left alone.", broken);

  const decisionDay = daysBefore(today, STALE_DECISION_DAYS);
  const taskDay = daysBefore(today, STALE_TASK_DAYS);
  const waited = (n, day) => createdDay(n) !== "" && createdDay(n) <= day;
  const oldDecisions = live.filter((n) => n.type === "decision" && n.status === "proposed" && waited(n, decisionDay));
  const oldTasks = live.filter((n) => n.type === "task" && n.status === "todo" && waited(n, taskDay));
  const oldest = [...oldDecisions, ...oldTasks].sort(
    (a, b) => byText(createdDay(a), createdDay(b)) || byText(a.path, b.path),
  );
  add("stale", "Old open items", "warn", oldest.length,
    [
      oldDecisions.length
        ? `${many(oldDecisions.length, "decision has", "decisions have")} waited more than ${STALE_DECISION_DAYS} days for a yes or no.`
        : "",
      oldTasks.length
        ? `${many(oldTasks.length, "task has", "tasks have")} been on todo for more than ${STALE_TASK_DAYS} days.`
        : "",
      "Every assistant reads an open item as still wanted.",
    ].filter(Boolean).join(" "),
    "No decision or task has been left open for long.",
    "Accept or supersede each decision; start, finish or delete each task.",
    oldest.map((n) => `${createdDay(n)}: ${clip(n.title, 90)} (${n.path})`));

  const noHeader = (n) => Object.keys(n.meta).length === 0;
  const bare = live.filter((n) => noHeader(n) && n.type !== "journal" && n.body.trim());
  const byFolder = new Map();
  for (const note of bare) {
    const top = note.path.includes("/") ? note.path.split("/")[0] + "/" : "(top of the brain)";
    byFolder.set(top, (byFolder.get(top) || 0) + 1);
  }
  add("headers", "Headers", "warn", bare.length,
    `${many(bare.length, "note has", "notes have")} no header (title, type, tags) and cannot be listed by kind or status.`,
    "Every note has a header.",
    "Start each with a header of five lines: ---, title: The title, type: note, tags: [one, two], ---. " +
      "A folder of old logs can move into a folder named _archive, which doctor skips.",
    [...byFolder.entries()]
      .sort((a, b) => b[1] - a[1] || byText(a[0], b[0]))
      .map(([top, count]) => `${top} ${countText(count)}`));

  const empty = live.filter((n) => noHeader(n) && !n.body.trim()).map((n) => n.path).sort(byText);
  add("empty", "Empty notes", "warn", empty.length,
    `${many(empty.length, "note is an empty file", "notes are empty files")}.`,
    "No note is an empty file.",
    "Delete them: an empty file says nothing, and git keeps what was there.", empty);

  const titled = new Map();
  for (const note of live) {
    if (!["idea", "task", "decision", "note"].includes(note.type) || noHeader(note) || note.path.startsWith("handoffs/")) continue;
    const key = `${note.type}: ${slugify(note.title)}`;
    titled.set(key, [...(titled.get(key) || []), note.path]);
  }
  const doubles = [...titled.keys()].filter((key) => titled.get(key).length > 1).sort(byText);
  add("doubles", "One home per fact", "warn", doubles.length,
    `${many(doubles.length, "title is", "titles are")} used by more than one note of the same kind, so a fact has two homes.`,
    "No two notes of a kind share a title.",
    "Keep the one more links lead to, move into it what only the other says, and delete the other.",
    doubles.map(
      (key) =>
        `${key}: ` +
        [...titled.get(key)].sort(byText).map((path) => `${path} (${many(linked.get(path) || 0, "link", "links")})`).join(", "),
    ));

  const since = daysBefore(today, UNCHECKED_DAYS);
  const unchecked = live
    .filter(
      (n) =>
        n.type === "session" &&
        n.status === "shipped" &&
        typeof n.meta.ended === "string" &&
        n.meta.ended.slice(0, 10) >= since &&
        !sessionLog(n.body).some((entry) => entry.kind === "pass"),
    )
    .sort((a, b) => byText(b.meta.ended, a.meta.ended) || byText(b.path, a.path));
  add("unchecked", "Checks", "warn", unchecked.length,
    `${many(unchecked.length, "session", "sessions")} of the last ${UNCHECKED_DAYS} days ended as shipped ` +
      "with no check in the log: nothing says what was run to know the work is right.",
    `Every session shipped in the last ${UNCHECKED_DAYS} days names its check.`,
    "From now on end a session with what was run and what it said: cairn vibe end --result shipped --check " +
      `"pass: 71 tests". Nothing to do for these: they leave the list after ${UNCHECKED_DAYS} days.`,
    unchecked.map((n) => `${clip(n.title, 90)} (${n.path})`));

  const states = checks.map((check) => check.state);
  const tally = (state) => states.filter((s) => s === state).length;
  return { checks, total: checks.length, passed: tally("pass"), warned: tally("warn"), failed: tally("fail") };
}

// ------------------------------------------------------------ vibe sessions and feedback

// A session log line: `- 14:02 pass: pytest (12s)`. Anything else in the body is free text.
export const LOG_KINDS = ["start", "note", "prompt", "pass", "fail", "commit", "skill", "end"];
const VIBE_LOG_LINE_RE = /^\s*[-*]\s+(\d{1,2}:\d{2})\s+([a-z]+):\s*(.*)$/;
const STAMP_RE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/;
export const FINISHED = ["shipped", "partial", "dropped"];

export function sessionLog(body) {
  const entries = [];
  for (const line of body.replaceAll("\r\n", "\n").split("\n")) {
    const match = VIBE_LOG_LINE_RE.exec(line);
    if (match && LOG_KINDS.includes(match[2])) {
      entries.push({ time: match[1].padStart(5, "0"), kind: match[2], text: match[3].trim() });
    }
  }
  return entries;
}

const SKILL_RE = /^\/([A-Za-z0-9][A-Za-z0-9_-]*)/;

// `/refine app cairn · 6.5 -> 8.7` -> `/refine` (slash commands like /refine, /council, /ambitious-founder).
export function skillName(text) {
  const match = SKILL_RE.exec(String(text).trim());
  return match ? `/${match[1].toLowerCase()}` : "";
}

// A plain note that starts with a slash command is a skill run.
export function logKind(text, kind = "note") {
  return kind === "note" && skillName(text) ? "skill" : kind;
}

// `2026-11-07T14:02` -> minutes on a common clock (only differences are meaningful).
export function stampMinutes(stamp) {
  const match = typeof stamp === "string" ? STAMP_RE.exec(stamp) : null;
  if (!match) return null;
  const [year, month, day, hour, minute] = match.slice(1).map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return Math.round(date.getTime() / 60000) + hour * 60 + minute;
}

// Active minutes: `minutes` when a watcher measured it, else ended minus started.
export function sessionMinutes(note) {
  const measured = note.meta.minutes;
  if (typeof measured === "string" && /^[0-9]+$/.test(measured.trim())) return Number(measured);
  const start = stampMinutes(note.meta.started);
  const end = stampMinutes(note.meta.ended);
  if (start === null || end === null || end < start) return 0;
  return end - start;
}

function count(value) {
  return typeof value === "string" && /^[0-9]+$/.test(value.trim()) ? Number(value.trim()) : 0;
}

// When the session was actually working, as [start, end] on the stampMinutes clock. A watcher writes
// `spans: 2026-11-08T09:12/45 2026-11-08T13:00/30` (start/minutes); a hand-logged session is one span
// from started to ended. Parallel sessions overlap, so totals use the union.
export function sessionSpans(note) {
  const raw = note.meta.spans;
  const spans = [];
  if (typeof raw === "string") {
    for (const match of raw.matchAll(/(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})\/(\d+)/g)) {
      const start = stampMinutes(match[1]);
      if (start !== null) spans.push([start, start + Math.max(1, Number(match[2]))]);
    }
  }
  if (spans.length) return spans;
  const start = stampMinutes(note.meta.started);
  const end = stampMinutes(note.meta.ended);
  if (start === null || end === null || end <= start) return [];
  // A measured `minutes` without spans (older watcher notes): count that much from the start, never more.
  return [[start, Math.min(end, start + sessionMinutes(note))]];
}

// Minutes covered by at least one span (overlaps counted once).
export function unionMinutes(spans) {
  let total = 0;
  let reach = null;
  for (const [start, end] of [...spans].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    if (reach === null || start > reach) {
      total += end - start;
      reach = end;
    } else if (end > reach) {
      total += end - reach;
      reach = end;
    }
  }
  return total;
}

export function feedbackRating(note) {
  const rating = count(note.meta.rating);
  return rating >= 1 && rating <= 5 ? rating : null;
}

function sessionDay(note) {
  for (const key of ["started", "created"]) {
    const value = note.meta[key];
    if (typeof value === "string" && DAY_RE.test(value.slice(0, 10))) return value.slice(0, 10);
  }
  return "";
}

function percent(part, whole) {
  return whole ? Math.floor((100 * part) / whole + 0.5) : null;
}

// Prompts in one session: a watcher counts them in `prompts`, a hand-logged one has prompt lines.
function sessionPrompts(note) {
  const logged = sessionLog(note.body).filter((entry) => entry.kind === "prompt").length;
  return Math.max(count(note.meta.prompts), logged);
}

// Sessions, tokens and minutes per model, the heaviest first.
function modelUsage(sessions) {
  const usage = new Map();
  for (const note of sessions) {
    const name = typeof note.meta.model === "string" ? note.meta.model.trim() : "";
    if (!name) continue;
    if (!usage.has(name)) usage.set(name, { model: name, sessions: 0, tokens: 0, minutes: 0 });
    const entry = usage.get(name);
    entry.sessions += 1;
    entry.tokens += count(note.meta.tokens);
    entry.minutes += sessionMinutes(note);
  }
  return [...usage.values()].sort(
    (a, b) => b.tokens - a.tokens || b.sessions - a.sessions || (a.model < b.model ? -1 : a.model > b.model ? 1 : 0),
  );
}

// Days in a row with a session, counted back from today (or from yesterday, before today's first).
function dayStreak(active, end) {
  const iso = (time) => new Date(time).toISOString().slice(0, 10);
  let day = active.has(iso(end)) ? end : end - 86400000;
  let streak = 0;
  while (active.has(iso(day))) {
    streak += 1;
    day -= 86400000;
  }
  return streak;
}

// Totals for the Vibe view: sessions, results, checks, code churn, tokens and feedback.
export function vibeStats(notes, today, days = 14) {
  const sessions = notes.filter((n) => n.type === "session");
  const feedback = notes.filter((n) => n.type === "feedback");
  const finished = sessions.filter((s) => FINISHED.includes(s.status));
  const ended = sessions.filter((s) => FINISHED.includes(s.status) || s.status === "done");
  const logs = sessions.flatMap((s) => sessionLog(s.body));
  const passed = logs.filter((e) => e.kind === "pass").length;
  const failed = logs.filter((e) => e.kind === "fail").length;
  const ratings = feedback.map(feedbackRating).filter((r) => r !== null);
  const sum = (list, fn) => list.reduce((total, item) => total + fn(item), 0);
  const skills = {};
  for (const entry of logs) {
    const name = entry.kind === "skill" ? skillName(entry.text) : "";
    if (name) skills[name] = (skills[name] || 0) + 1;
  }
  const [year, month, day] = today.split("-").map(Number);
  const end = Date.UTC(year, month - 1, day);
  const daily = [];
  for (let offset = days - 1; offset >= 0; offset--) {
    const date = new Date(end - offset * 86400000).toISOString().slice(0, 10);
    const onDay = sessions.filter((s) => sessionDay(s) === date);
    daily.push({
      day: date,
      sessions: onDay.length,
      minutes: unionMinutes(onDay.flatMap(sessionSpans)),
      shipped: onDay.filter((s) => s.status === "shipped").length,
      tokens: sum(onDay, (s) => count(s.meta.tokens)),
    });
  }
  const active = new Set(sessions.map(sessionDay).filter(Boolean));
  const wall = unionMinutes(ended.flatMap(sessionSpans));
  const agent = sum(ended, sessionMinutes);
  return {
    sessions: sessions.length,
    live: sessions.filter((s) => s.status === "live").length,
    shipped: sessions.filter((s) => s.status === "shipped").length,
    partial: sessions.filter((s) => s.status === "partial").length,
    dropped: sessions.filter((s) => s.status === "dropped").length,
    done: sessions.filter((s) => s.status === "done").length,
    ship_rate: percent(finished.filter((s) => s.status === "shipped").length, finished.length),
    // Wall-clock time with at least one session working; agent_minutes adds parallel sessions up.
    minutes: wall,
    agent_minutes: agent,
    parallel: wall ? Math.floor((10 * agent) / wall + 0.5) / 10 : null,
    prompts: sum(sessions, sessionPrompts),
    // What the models read and wrote; cached context is counted apart because it is re-read, not new.
    tokens: sum(sessions, (s) => count(s.meta.tokens)),
    tokens_in: sum(sessions, (s) => count(s.meta.tokens_in)),
    tokens_out: sum(sessions, (s) => count(s.meta.tokens_out)),
    tokens_cache: sum(sessions, (s) => count(s.meta.tokens_cache)),
    models: modelUsage(sessions),
    active_days: active.size,
    streak: dayStreak(active, end),
    passed,
    failed,
    pass_rate: percent(passed, passed + failed),
    commits: sum(sessions, (s) => count(s.meta.commits)),
    added: sum(sessions, (s) => count(s.meta.added)),
    removed: sum(sessions, (s) => count(s.meta.removed)),
    feedback: feedback.length,
    feedback_open: feedback.filter((f) => ["new", "planned"].includes(f.status)).length,
    feedback_addressed: feedback.filter((f) => f.status === "addressed").length,
    rating: ratings.length ? Math.floor((10 * ratings.reduce((a, b) => a + b, 0)) / ratings.length + 0.5) / 10 : null,
    ratings: [1, 2, 3, 4, 5].map((stars) => ratings.filter((r) => r === stars).length),
    skills,
    daily,
  };
}

// ------------------------------------------------------------ handoffs (a conversation between computers)
//
// One brain is shared by several computers (and a phone). A handoff is a message one of them leaves for the
// others: what it found, what is left hanging, what only another one can do. Every message is its own file in
// handoffs/, written once by the device that says it and never edited, so two devices never write the same
// file and git has nothing to merge. An answer ("picked up", "done", "closed", or just a note) is one more
// file that names the first message in `thread`. Where a conversation stands is worked out from its files,
// here (and in core.py).
//
// Clocks: `created` is the writer's own clock, as on every note. `sent` is the same moment in UTC, so two
// devices in different time zones agree on it, and `after` names the last message the writer had seen, so an
// answer never reads before what it answers even when a clock is wrong.

export const HANDOFF_TYPE = "handoff";
export const HANDOFF_FOLDER = "handoffs";
export const HANDOFF_SAYS = ["note", "picked-up", "done", "closed"];
export const HANDOFF_EVERYONE = "all";
// Two messages stamped the same second read in the order they make sense: taken on, talked about, finished.
const HANDOFF_SAME_SECOND = { "picked-up": 0, note: 1, done: 2, closed: 3 };
const HANDOFF_SLUG_FROM = 24;
const HANDOFF_SLUG_TITLE = 44;

const oneSpaced = (text) => String(text ?? "").trim().split(/\s+/).join(" ");
const trimDashes = (text) => text.replace(/^-+|-+$/g, "");
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/** Two spellings of one computer's name are the same computer: case and spacing do not count. */
export function deviceKey(name) {
  return oneSpaced(name).toLowerCase();
}

// The computers named in `to`. A list is several names; a plain value is one name, never split at a comma
// (a model name may hold one: "MacBook Pro 15,4").
function handoffNames(value) {
  const items = Array.isArray(value) ? value : typeof value === "string" ? [value] : [];
  const seen = new Set();
  const names = [];
  for (const item of items) {
    const name = oneSpaced(item);
    const key = deviceKey(name);
    if (key && !seen.has(key)) {
      seen.add(key);
      names.push(name);
    }
  }
  return names;
}

export const isHandoff = (note) => note.meta.type === HANDOFF_TYPE;

// The file a `thread` or `after` property names: "[[slug]]", "slug", "handoffs/slug.md" all mean slug.
function handoffLink(raw) {
  let name = typeof raw === "string" ? raw.trim() : "";
  if (name.startsWith("[[") && name.endsWith("]]")) name = name.slice(2, -2).split("|")[0].trim();
  return name.split("/").pop().replace(/\.md$/i, "");
}

// The first message, then the rest: earliest first, and never before the message it names in `after`.
function handoffOrder(head, others) {
  const known = new Set([head.slug, ...others.map((message) => message.slug)]);
  const pending = [...others].sort((a, b) => byText(a.when, b.when) || HANDOFF_SAME_SECOND[a.says] - HANDOFF_SAME_SECOND[b.says] || byText(a.path, b.path));
  const placed = [head];
  const seen = new Set([head.slug]);
  while (pending.length) {
    const ready = pending.findIndex((message) => !known.has(message.after) || message.after === message.slug || seen.has(message.after));
    if (ready < 0) {
      placed.push(...pending); // messages that name each other in a ring: as the clocks have them
      break;
    }
    const [message] = pending.splice(ready, 1);
    placed.push(message);
    seen.add(message.slug);
  }
  return placed;
}

/**
 * The conversations between computers, open ones first, then the one that moved last.
 * Each: { id, title, path, from, to, everyone, messages: [{ path, title, from, says, at, sent }],
 * parts: [{ device, state: waiting | picked-up | done, at }], open, last }.
 * `to` names the computers it is for; none (or "all") means every computer. A named computer's part is done
 * when it says `done`. The conversation is closed when every named computer has, when the computer that
 * started it says `done` itself, or when anyone says `closed`.
 */
export function handoffThreads(notes) {
  const groups = new Map();
  for (const note of notes) {
    if (!isHandoff(note)) continue;
    const meta = note.meta;
    const at = typeof meta.created === "string" ? meta.created : "";
    const sent = typeof meta.sent === "string" ? meta.sent : "";
    const message = {
      path: note.path,
      slug: note.slug,
      title: note.title,
      from: oneSpaced(typeof meta.from === "string" ? meta.from : ""),
      says: HANDOFF_SAYS.includes(meta.says) ? meta.says : "note",
      at,
      sent,
      when: sent || at,
      after: handoffLink(meta.after),
      to: handoffNames(meta.to),
    };
    const id = handoffLink(meta.thread) || note.slug;
    if (!groups.has(id)) groups.set(id, []);
    groups.get(id).push(message);
  }

  const threads = [];
  for (const [id, found] of groups) {
    found.sort((a, b) => byText(a.when, b.when) || byText(a.path, b.path));
    const head = found.find((message) => message.slug === id) || found[0];
    const messages = handoffOrder(head, found.filter((message) => message !== head));
    const sender = deviceKey(head.from);
    const everyone = !head.to.length || head.to.some((name) => deviceKey(name) === HANDOFF_EVERYONE);
    const named = everyone ? [] : head.to.filter((name) => deviceKey(name) !== sender);
    let closed = false;
    const said = new Map();
    for (const message of messages) {
      if (message.says === "note") continue;
      if (message.says === "closed") {
        closed = true;
        continue;
      }
      const key = deviceKey(message.from);
      if (key === sender) {
        closed = closed || message.says === "done";
        continue;
      }
      if (said.get(key)?.state === "done") continue;
      said.set(key, { device: message.from, state: message.says, at: message.at });
    }
    const parts = [];
    for (const name of named) {
      const answer = said.get(deviceKey(name));
      said.delete(deviceKey(name));
      parts.push({ device: name, state: answer ? answer.state : "waiting", at: answer ? answer.at : "" });
    }
    const waitingOnNamed = parts.some((part) => part.state !== "done");
    parts.push(...said.values()); // a computer that was not named and stepped in anyway
    threads.push({
      id,
      title: head.title,
      path: head.path,
      from: head.from,
      to: named,
      everyone,
      messages: messages.map(({ path, title, from, says, at, sent }) => ({ path, title, from, says, at, sent })),
      parts,
      open: !closed && (everyone || !named.length || waitingOnNamed),
      last: messages.reduce((latest, message) => (message.when > latest ? message.when : latest), ""),
    });
  }
  return threads.sort((a, b) => Number(!a.open) - Number(!b.open) || byText(b.last, a.last) || byText(a.id, b.id));
}

/** What a conversation still wants from one computer: "waiting", "picked-up", or "" (nothing). */
export function handoffWaitsFor(thread, device) {
  const key = deviceKey(device);
  if (!thread.open || !key || key === deviceKey(thread.from)) return "";
  const part = thread.parts.find((entry) => deviceKey(entry.device) === key);
  if (part) return part.state === "done" ? "" : part.state;
  return thread.everyone ? "waiting" : "";
}

/**
 * The conversations as one computer sees them: { mine, asked, others, settled }, each a list of ids.
 * mine: it is asked to do something. asked: it started them and they are still open.
 */
export function handoffInbox(threads, device) {
  const key = deviceKey(device);
  const inbox = { mine: [], asked: [], others: [], settled: [] };
  for (const thread of threads) {
    if (!thread.open) inbox.settled.push(thread.id);
    else if (handoffWaitsFor(thread, device)) inbox.mine.push(thread.id);
    else if (key && key === deviceKey(thread.from)) inbox.asked.push(thread.id);
    else inbox.others.push(thread.id);
  }
  return inbox;
}

/**
 * { path, text } of a new message. `stamp` is the writer's clock, "2026-11-20T23:41:07"; `sent` the same
 * moment in UTC, "2026-11-20T16:41:07Z". A first message names who it is for in `to` (none: every computer).
 * An answer names the first message's file in `thread`, what it says, and in `after` the last message its
 * writer had seen.
 */
export function handoffMessage(sender, title, body, stamp, existingPaths, { to = [], thread = "", says = "note", sent = "", after = "" } = {}) {
  sender = oneSpaced(sender);
  title = oneSpaced(title);
  const meta = { title: title || "Untitled", type: HANDOFF_TYPE, from: sender };
  if (thread) {
    meta.thread = `[[${thread}]]`;
    meta.says = HANDOFF_SAYS.includes(says) ? says : "note";
    if (after && after !== thread) meta.after = `[[${after}]]`;
  } else {
    const names = handoffNames(to || []);
    meta.to = !names.length || names.some((name) => deviceKey(name) === HANDOFF_EVERYONE) ? [HANDOFF_EVERYONE] : names;
  }
  meta.tags = [HANDOFF_TYPE];
  meta.created = stamp;
  if (sent) meta.sent = sent;
  const prefix = `${stamp.slice(0, 10)}-${stamp.slice(11, 16).replace(":", "")}`;
  const who = sender ? trimDashes(slugify(sender).slice(0, HANDOFF_SLUG_FROM)) : "someone";
  const what = trimDashes(slugify(title).slice(0, HANDOFF_SLUG_TITLE));
  const folder = `${HANDOFF_FOLDER}/`;
  const taken = new Set(existingPaths.filter((p) => p.startsWith(folder) && p.endsWith(".md")).map((p) => p.slice(folder.length, -3)));
  const slug = uniqueSlug(`${prefix}-${who}-${what}`, taken);
  const text = String(body || "").trim();
  return { path: `${folder}${slug}.md`, text: serializeNote(meta, text ? `${text}\n` : "") };
}
