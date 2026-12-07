"""Pure functions shared (and parity-tested) with docs/core.js.

Nothing in here touches the disk, so the same rules hold for the local server,
the CLI and the browser-only app.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from urllib.parse import unquote
import unicodedata

TYPES = ("idea", "task", "decision", "note", "journal", "session", "feedback")

FOLDERS = {
    "idea": "ideas",
    "task": "tasks",
    "decision": "decisions",
    "note": "notes",
    "journal": "journal",
    "session": "sessions",
    "feedback": "feedback",
}

STATUSES = {
    "idea": ["raw", "exploring", "ready", "parked"],
    "task": ["todo", "doing", "done"],
    "decision": ["proposed", "accepted", "superseded"],
    "note": [],
    "journal": [],
    "session": ["live", "shipped", "partial", "dropped", "done"],
    "feedback": ["new", "planned", "addressed", "wontfix"],
}

TEMPLATES = {
    "idea": "## Why\n\n\n## What if\n\n",
    "task": "",
    "decision": "## Context\n\n\n## Options\n\n\n## Decision\n\n\n## Consequences\n\n",
    "note": "",
    "journal": "## Log\n\n- \n",
    "session": "## Goal\n\n\n## Log\n\n",
    "feedback": "",
}

CAPTURE_PREFIXES = {
    "idea": "idea",
    "todo": "task",
    "task": "task",
    "decision": "decision",
    "decide": "decision",
    "note": "note",
    "journal": "journal",
    "log": "journal",
    "feedback": "feedback",
    "fb": "feedback",
}

SPECIAL_FILES = ("CONTEXT.md", "README.md", "CAIRN-LAYOUT.md", "CAIRN-PRIORITY.md", "CAIRN-LIMIT.md")
# What an AI app reads first, at the top of the brain: where things are. Not a note, and unlike the
# special files it is synced with a vault like any other file.
ENTRY_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
# A file that says so in its header is about the brain, not a note in it: a folder's CONTEXT.md (its
# contract) and a generated _index.md. They are read by assistants and left out of the lists of notes.
CATALOG_TYPES = ("contract", "index")


def is_catalog(note: dict) -> bool:
    return note["path"] in ENTRY_FILES or note["meta"].get("type") in CATALOG_TYPES

_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):(.*)$")
_TAG_RE = re.compile(r"(^|\s)#([A-Za-z0-9][A-Za-z0-9_/-]*)")
_LINK_RE = re.compile(r"\[\[([^\]\n]+)\]\]")
_TODO_RE = re.compile(
    r"(?:#|//|/\*|<!--|--|;|\*)\s*(TODO|FIXME|HACK|XXX)\b(?:\([^)]*\))?[\s:\-]*(.*)$"
)
_CAPTURE_RE = re.compile(r"^([A-Za-z]+):\s*(.*)$", re.S)
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------- frontmatter


def _parse_scalar(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        return inner.replace('\\"', '"') if value[0] == '"' else inner
    return re.sub(r"\s+#.*$", "", value).strip()


def _split_list(inner: str) -> list[str]:
    """Split `a, "b, c", d` on commas that are outside quotes."""
    parts, current, quote = [], "", ""
    for index, ch in enumerate(inner):
        if quote:
            current += ch
            if ch == quote and inner[index - 1] != "\\":
                quote = ""
        elif ch in "\"'":
            quote = ch
            current += ch
        elif ch == ",":
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return parts


def _parse_list(inner: str) -> list[str]:
    items = [_parse_scalar(part) for part in _split_list(inner)]
    return [item for item in items if item != ""]


def parse_note(text: str) -> dict:
    """Split a Markdown file into {meta, body}.

    Frontmatter is a strict YAML subset: `key: scalar`, `key: [a, b]` and block lists
    (`key:` followed by `  - item` lines). Anything else under a key is kept verbatim as
    {"raw": "..."} so other tools' fields survive a save.
    """
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {"meta": {}, "body": text}
    end = text.find("\n---", 3)
    while end != -1 and text[end + 4 : end + 5] not in ("\n", ""):
        end = text.find("\n---", end + 4)
    if end == -1:
        return {"meta": {}, "body": text}
    header = text[4:end]
    body = text[end + 4 :]
    if body.startswith("\n"):
        body = body[1:]

    meta: dict = {}
    lines = header.split("\n") if header else []
    index = 0
    while index < len(lines):
        line = lines[index]
        match = _KEY_RE.match(line)
        if not match:
            index += 1
            continue
        key, rest = match.group(1), match.group(2)
        block = []
        while index + 1 < len(lines) and (lines[index + 1].startswith((" ", "\t")) or lines[index + 1] == ""):
            index += 1
            block.append(lines[index])
        while block and block[-1].strip() == "":
            block.pop()
        stripped = rest.strip()
        if block:
            items = [b.strip() for b in block]
            if stripped == "" and all(item.startswith("- ") or item == "-" for item in items):
                meta[key] = [_parse_scalar(item[1:]) for item in items if _parse_scalar(item[1:]) != ""]
            else:
                meta[key] = {"raw": "\n".join([line] + block)}
        elif re.match(r"^\[.*\]\s*(#.*)?$", stripped):
            inner = stripped[1 : stripped.rindex("]")]
            meta[key] = _parse_list(inner)
        else:
            meta[key] = _parse_scalar(rest)
        index += 1
    return {"meta": meta, "body": body}


def _format_scalar(value: str) -> str:
    value = str(value)
    needs_quotes = (
        value != value.strip()
        or ": " in value
        or " #" in value
        or (value[:1] in "[{\"'#&*!|>%@`" and value != "")
    )
    if needs_quotes:
        return '"' + value.replace('"', '\\"') + '"'
    return value


def _format_list_item(value: str) -> str:
    value = str(value)
    if "," in value or value[:1] in "[]\"'" or value != value.strip():
        return '"' + value.replace('"', '\\"') + '"'
    return value


def serialize_note(meta: dict, body: str) -> str:
    if not meta:
        return body
    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, dict) and "raw" in value:
            lines.append(value["raw"])
        elif isinstance(value, list):
            lines.append(f"{key}: [{', '.join(_format_list_item(v) for v in value)}]")
        elif value is None:
            lines.append(f"{key}:")
        else:
            lines.append(f"{key}: {_format_scalar(value)}".rstrip())
    lines.append("---")
    return "\n".join(lines) + "\n" + body


# ---------------------------------------------------------------- names


def slugify(title: str) -> str:
    text = unicodedata.normalize("NFKD", title)
    text = "".join(ch for ch in text if not unicodedata.category(ch).startswith("M")).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    text = text[:60].strip("-")
    return text or "untitled"


def unique_slug(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    number = 2
    while f"{base}-{number}" in taken:
        number += 1
    return f"{base}-{number}"


def note_path(note_type: str, title: str, existing_paths: list[str], today: str) -> str:
    """Relative path (inside brain/) for a new note, following the naming rules."""
    folder = FOLDERS.get(note_type, "notes")
    taken = {p[len(folder) + 1 : -3] for p in existing_paths if p.startswith(folder + "/") and p.endswith(".md")}
    if note_type == "journal":
        return f"{folder}/{unique_slug(today, taken)}.md"
    slug = slugify(title)
    if note_type == "decision":
        numbers = [int(m.group(1)) for name in taken if (m := re.match(r"^(\d{4})-", name))]
        slug = f"{(max(numbers) + 1 if numbers else 1):04d}-{slug}"
    elif note_type == "session":
        slug = f"{today}-{slug}"
    return f"{folder}/{unique_slug(slug, taken)}.md"


def default_status(note_type: str) -> str:
    statuses = STATUSES.get(note_type) or []
    return statuses[0] if statuses else ""


# ---------------------------------------------------------------- capture


def parse_capture(text: str) -> dict:
    """`todo: ship v1 #release` -> {type, title, tags, status, body}."""
    text = text.replace("\r\n", "\n").strip()
    first, _, rest = text.partition("\n")
    note_type = "idea"
    match = _CAPTURE_RE.match(first)
    if match and match.group(1).lower() in CAPTURE_PREFIXES:
        note_type = CAPTURE_PREFIXES[match.group(1).lower()]
        first = match.group(2)
    tags = []
    for tag in _TAG_RE.findall(first):
        name = tag[1].lower()
        if name not in tags:
            tags.append(name)
    title = re.sub(r"\s+", " ", _TAG_RE.sub(r"\1", first)).strip()
    return {
        "type": note_type,
        "title": title,
        "tags": tags,
        "status": default_status(note_type),
        "body": rest.strip(),
    }


# ---------------------------------------------------------------- notes


def note_from_file(path: str, text: str, mtime: int = 0) -> dict:
    parsed = parse_note(text)
    meta, body = parsed["meta"], parsed["body"]
    folder = path.split("/")[0] if "/" in path else ""
    folder_type = next((t for t, f in FOLDERS.items() if f == folder), "note")
    file_name = path.rsplit("/", 1)[-1][:-3]
    if folder_type == "note" and _DAY_RE.match(file_name):
        folder_type = "journal"  # Obsidian-style daily notes (2026-11-05.md) anywhere in the brain
    if meta.get("type") in CATALOG_TYPES:
        folder_type = "note"  # sessions/CONTEXT.md is about the folder: never a session, a task or a decision
    note_type = meta.get("type") if isinstance(meta.get("type"), str) and meta.get("type") in TYPES else folder_type
    title = meta.get("title") if isinstance(meta.get("title"), str) else ""
    if not title:
        heading = re.search(r"^#\s+(.+)$", body, re.M)
        title = heading.group(1).strip() if heading else path.rsplit("/", 1)[-1][:-3]
    tags = meta.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    if not isinstance(tags, list):
        tags = []
    status = meta.get("status") if isinstance(meta.get("status"), str) else ""
    if not status:
        status = default_status(note_type)
    return {
        "path": path,
        "slug": path.rsplit("/", 1)[-1][:-3],
        "type": note_type,
        "title": title,
        "status": status,
        "tags": tags,
        "meta": meta,
        "body": body,
        "mtime": mtime,
    }


# ---------------------------------------------------------------- links (Obsidian-compatible)

_WIKI_RE = re.compile(r"(!?)\[\[([^\]\n]+)\]\]")
_MD_LINK_RE = re.compile(r"(!?)\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_FENCE_RE = re.compile(r"```.*?```", re.S)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_URL_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
_EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]{1,5}$")
_MD_SUFFIX_RE = re.compile(r"\.md$", re.I)


def _folder_of(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _join_path(folder: str, target: str) -> str:
    parts: list[str] = []
    for part in (f"{folder}/{target}" if folder else target).split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part and part != ".":
            parts.append(part)
    return "/".join(parts)


def _safe_decode(text: str) -> str:
    try:
        return unquote(text, errors="strict")
    except UnicodeDecodeError:
        return text


def link_targets(body: str) -> list[dict]:
    """Every link in a body, in order; links inside code are ignored, like Obsidian does."""
    text = _INLINE_CODE_RE.sub("", _FENCE_RE.sub("", body))
    out = []
    for embed, inner in _WIKI_RE.findall(text):
        target = inner.split("|")[0].split("#")[0].strip()
        if target:
            out.append({"target": target, "embed": embed == "!"})
    for embed, href in _MD_LINK_RE.findall(text):
        if _URL_RE.match(href) or href.startswith("#"):
            continue
        target = _safe_decode(href.split("#")[0]).strip()
        if target:
            out.append({"target": target, "embed": embed == "!"})
    return out


def extract_links(body: str) -> list[str]:
    links = []
    for link in link_targets(body):
        if link["embed"]:
            continue
        name = slugify(_MD_SUFFIX_RE.sub("", link["target"]).split("/")[-1])
        if name not in links:
            links.append(name)
    return links


def link_index(notes: list[dict]) -> dict:
    by_path: dict[str, str] = {}
    by_name: dict[str, list[str]] = {}
    by_slug: dict[str, list[str]] = {}
    by_title: dict[str, str] = {}
    for note in notes:
        by_path[note["path"].lower()] = note["path"]
        file_name = note["path"].rsplit("/", 1)[-1][:-3]
        by_name.setdefault(file_name.lower(), []).append(note["path"])
        by_slug.setdefault(slugify(file_name), []).append(note["path"])
        by_title.setdefault(slugify(note["title"]), note["path"])
    return {"by_path": by_path, "by_name": by_name, "by_slug": by_slug, "by_title": by_title}


def _closest(paths: list[str], folder: str) -> str:
    same = [p for p in paths if _folder_of(p) == folder]
    if same:
        return same[0]
    return sorted(paths, key=lambda p: (len(p.split("/")), p))[0]


def _is_slug_name(path: str) -> bool:
    file_name = path.rsplit("/", 1)[-1][:-3]
    return slugify(file_name) == file_name


def _loose_match(index: dict, name: str, folder: str) -> str | None:
    slug = slugify(name)
    if slug in index["by_slug"]:
        return _closest(index["by_slug"][slug], folder)
    return index["by_title"].get(slug)


def resolve_target(index: dict, target: str, source: str = "") -> str | None:
    """Resolve a link written in `source` to a note path, or None (attachment or missing note)."""
    name = target.strip().replace("\\", "/")
    if not name:
        return None
    explicit_note = bool(_MD_SUFFIX_RE.search(name))
    if explicit_note:
        name = name[:-3]
    folder = _folder_of(source)
    if "/" in name:
        for option in (_join_path(folder, name), _join_path("", name)):
            hit = index["by_path"].get(f"{option.lower()}.md")
            if hit:
                return hit
        return None
    named = index["by_name"].get(name.lower())
    if named:
        return _closest(named, folder)
    if not explicit_note and _EXTENSION_RE.search(name):
        return None
    loose = _loose_match(index, name, folder)
    return loose if loose and _is_slug_name(loose) else None


def is_attachment(target: str) -> bool:
    name = target.strip()
    return not _MD_SUFFIX_RE.search(name) and bool(_EXTENSION_RE.search(name))


def near_miss(index: dict, target: str, source: str = "") -> str | None:
    if resolve_target(index, target, source) or is_attachment(target):
        return None
    name = _MD_SUFFIX_RE.sub("", target.strip().replace("\\", "/")).split("/")[-1]
    return _loose_match(index, name, _folder_of(source))


def note_links(note: dict) -> list[dict]:
    """Links a note makes: wiki links in its properties plus its body (Obsidian graphs both)."""
    from_meta = []

    def walk(value):
        if isinstance(value, str):
            for embed, inner in _WIKI_RE.findall(value):
                target = inner.split("|")[0].split("#")[0].strip()
                if target:
                    from_meta.append({"target": target, "embed": embed == "!"})
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict) and isinstance(value.get("raw"), str):
            walk(value["raw"])

    for value in (note.get("meta") or {}).values():
        walk(value)
    return from_meta + link_targets(note["body"])


def build_graph(notes: list[dict]) -> dict:
    index = link_index(notes)
    nodes = [
        {
            "id": n["path"],
            "title": n["title"],
            "type": n["type"],
            "kind": n["meta"]["type"] if isinstance(n["meta"].get("type"), str) and n["meta"]["type"] else n["type"],
            "folder": _folder_of(n["path"]),
            "tags": n["tags"],
            "status": n["status"],
        }
        for n in notes
    ]
    edges: list[dict] = []
    by_pair: dict[tuple, dict] = {}
    attachments: list[dict] = []
    unresolved: list[dict] = []
    for note in notes:
        for link in note_links(note):
            target, embed = link["target"], link["embed"]
            target_path = resolve_target(index, target, note["path"])
            if not target_path:
                if is_attachment(target):
                    attachments.append({"from": note["path"], "target": target, "embed": embed})
                else:
                    unresolved.append({"from": note["path"], "target": target, "embed": embed,
                                       "suggestion": near_miss(index, target, note["path"])})
                continue
            if target_path == note["path"]:
                continue
            key = tuple(sorted((note["path"], target_path)))
            existing = by_pair.get(key)
            if existing:
                if existing["source"] != note["path"]:
                    existing["both"] = True
                continue
            edge = {"source": note["path"], "target": target_path, "both": False}
            by_pair[key] = edge
            edges.append(edge)
    return {"nodes": nodes, "edges": edges, "attachments": attachments, "unresolved": unresolved}


def backlinks(notes: list[dict], path: str) -> list[str]:
    if not any(n["path"] == path for n in notes):
        return []
    index = link_index(notes)
    return [
        n["path"]
        for n in notes
        if n["path"] != path and any(resolve_target(index, l["target"], n["path"]) == path for l in note_links(n))
    ]


# ---------------------------------------------------------------- lossless edits


def _split_lines(text: str) -> list[str]:
    return [line for line in re.split(r"(?<=\n)", text) if line != ""]


def _strip_eol(line: str) -> str:
    return re.sub(r"\r?\n$", "", line)


def _format_property(key: str, value, style_lines: list[str], eol: str) -> list[str]:
    if isinstance(value, list):
        block_item = next((_strip_eol(l) for l in style_lines[1:] if re.match(r"^\s*-\s", _strip_eol(l))), None)
        if block_item and value:
            indent = re.match(r"^(\s*)-", block_item).group(1)
            return [f"{key}:{eol}"] + [f"{indent}- {_format_list_item(item)}{eol}" for item in value]
        return [f"{key}: [{', '.join(_format_list_item(item) for item in value)}]{eol}"]
    if value is None or value == "":
        return [f"{key}:{eol}"]
    return [f"{key}: {_format_scalar(value)}{eol}"]


def update_note_text(original: str, changes: dict | None = None, body: str | None = None) -> str:
    """Apply property changes and/or a new body to a note, touching nothing else (see core.js)."""
    changes = changes or {}
    lines = _split_lines(original)
    eol = "\r\n" if "\r\n" in original else "\n"
    has_header = bool(lines) and _strip_eol(lines[0]) == "---"
    closing = -1
    if has_header:
        for index in range(1, len(lines)):
            if _strip_eol(lines[index]) == "---":
                closing = index
                break
    parsed = parse_note(original)
    current = parsed["meta"]
    wanted = [(k, v) for k, v in changes.items() if json.dumps(current.get(k)) != json.dumps(v)]
    raw_body = original if closing == -1 else "".join(lines[closing + 1:])
    body_changed = body is not None and body != parsed["body"]
    if body_changed:
        normalized = body.replace("\r\n", "\n")
        raw_body = normalized.replace("\n", "\r\n") if eol == "\r\n" else normalized
    if not wanted and not body_changed:
        return original
    if closing == -1:
        if not wanted:
            return raw_body
        header = [line for k, v in wanted for line in _format_property(k, v, [], eol)]
        return f"---{eol}{''.join(header)}---{eol}{raw_body}"
    header_lines = lines[1:closing]
    segments: list[dict] = []
    index = 0
    while index < len(header_lines):
        match = _KEY_RE.match(_strip_eol(header_lines[index]))
        if not match:
            segments.append({"key": None, "lines": [header_lines[index]]})
            index += 1
            continue
        segment = {"key": match.group(1), "lines": [header_lines[index]]}
        while index + 1 < len(header_lines) and (
            re.match(r"^[ \t]", header_lines[index + 1]) or _strip_eol(header_lines[index + 1]) == ""
        ):
            index += 1
            segment["lines"].append(header_lines[index])
        segments.append(segment)
        index += 1
    for key, value in wanted:
        segment = next((s for s in segments if s["key"] == key), None)
        if segment:
            trailing_blank = []
            while len(segment["lines"]) > 1 and _strip_eol(segment["lines"][-1]) == "":
                trailing_blank.insert(0, segment["lines"].pop())
            segment["lines"] = _format_property(key, value, segment["lines"], eol) + trailing_blank
        else:
            segments.append({"key": key, "lines": _format_property(key, value, [], eol)})
    if segments and not segments[-1]["lines"][-1].endswith("\n"):
        segments[-1]["lines"].append(eol)
    closing_line = lines[closing]
    if not closing_line.endswith("\n") and raw_body:
        closing_line += eol
    return lines[0] + "".join(line for s in segments for line in s["lines"]) + closing_line + raw_body


# ---------------------------------------------------------------- folder sync (Obsidian)


def plan_sync(vault: dict, brain: dict, manifest: dict) -> list[dict]:
    """Two-way sync plan between a vault folder and a brain folder.

    vault / brain: {relative path: {"hash": str, "mtime": int}}; manifest: {path: hash both sides had at the
    last sync}. Returns [{path, op[, keep]}] sorted by path, where op is pull (vault -> brain), push
    (brain -> vault), delete-brain, delete-vault or conflict (keep = the newer side). An edit always wins over
    a delete, so nothing written on either side is lost.
    """
    plan = []
    for path in sorted(set(vault) | set(brain)):
        v, b, m = vault.get(path), brain.get(path), manifest.get(path)
        vh = v["hash"] if v else None
        bh = b["hash"] if b else None
        if vh == bh:
            continue
        if m is None:
            op = "pull" if v and not b else "push" if b and not v else "conflict"
        else:
            vault_changed, brain_changed = vh != m, bh != m
            if vault_changed and not brain_changed:
                op = "pull" if v else "delete-brain"
            elif brain_changed and not vault_changed:
                op = "push" if b else "delete-vault"
            else:
                op = "push" if not v else "pull" if not b else "conflict"
        step = {"path": path, "op": op}
        if op == "conflict":
            step["keep"] = "brain" if b["mtime"] > v["mtime"] else "vault"
        plan.append(step)
    return plan


# ---------------------------------------------------------------- code inbox


def scan_todos(text: str, path: str) -> list[dict]:
    items = []
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        match = _TODO_RE.search(line)
        if not match:
            continue
        message = re.sub(r"\s*(\*/|-->)\s*$", "", match.group(2)).strip()
        items.append({"path": path, "line": number, "tag": match.group(1), "text": message or "(no description)"})
    return items


# ---------------------------------------------------------------- journal (daily log)

_LOG_LINE_RE = re.compile(r"^- (?:(\d{1,2}:\d{2})\s+)?(.*\S.*)$")
_LOG_LINK_RE = re.compile(r"\[\[([^\]|\n]+)(?:\|([^\]\n]+))?\]\]")


def log_entries(body: str) -> list[dict]:
    """Bullets of a journal page as [{time, text}] ("- 09:12 text" or "- text")."""
    entries = []
    for line in body.replace("\r\n", "\n").split("\n"):
        match = _LOG_LINE_RE.match(line)
        if not match:
            continue
        text = match.group(2).strip()
        if re.fullmatch(r"\[[ xX]\]\s*", text):
            continue
        entries.append({"time": match.group(1) or "", "text": text})
    return entries


def plain_log_text(text: str) -> str:
    """[[slug|Title]] -> Title, markup stripped, spaces collapsed."""
    text = _LOG_LINK_RE.sub(lambda m: m.group(2) or m.group(1).split("/")[-1], text)
    text = re.sub(r"[*_`]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def append_log(body: str, time: str, text: str) -> str:
    """Add "- HH:MM text" under the page's "## Log" heading (created if missing); same rules as the web app."""
    line = f"- {time} {text}".rstrip()
    source = re.sub(r"\n- \s*(?=\n|$)", "", body.replace("\r\n", "\n"))
    if not re.search(r"^## Log\s*$", source, re.M):
        trimmed = source.rstrip()
        return f"{trimmed + chr(10) * 2 if trimmed else ''}## Log\n\n{line}\n"
    lines = source.split("\n")
    start = next(i for i, value in enumerate(lines) if re.match(r"^## Log\s*$", value))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"^#{1,2}\s", lines[i]):
            end = i
            break
    insert_at = end
    while insert_at > start + 1 and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    lines.insert(insert_at, line)
    if insert_at == start + 1:
        lines.insert(insert_at, "")
    return "\n".join(lines).rstrip("\n") + "\n"


def recent_log(notes: list[dict], today: str, days: int = 3) -> list[dict]:
    """The latest journal days (up to today) that have entries: [{day, path, entries}] newest first."""
    pages = [
        n for n in notes
        if n["type"] == "journal" and _DAY_RE.match(n["slug"]) and n["slug"] <= today
    ]
    out = []
    for note in sorted(pages, key=lambda n: (n["slug"], n["path"]), reverse=True):
        entries = log_entries(note["body"])
        if entries and all(item["day"] != note["slug"] for item in out):
            out.append({"day": note["slug"], "path": note["path"], "entries": entries})
        if len(out) >= days:
            break
    return out


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


# ---------------------------------------------------------------- context pack


def _summary(body: str) -> str:
    for line in body.split("\n"):
        line = line.strip()
        if line and not line.startswith(("#", "---", "```")):
            line = re.sub(r"^[-*>]\s*(\[[ xX]\]\s*)?", "", line).strip()
            if line:
                return line if len(line) <= 120 else line[:117].rstrip() + "..."
    return ""


def _sort_key(note: dict):
    return (note["title"].lower(), note["path"])


# The brief is what an assistant loads first, so it has a size: about 6,000 tokens, under the 8,000 a
# single step should load. A list that fits is printed in full; a longer one shows its newest notes by
# title and says how many more there are.
CONTEXT_BUDGET = 24_000
CONTEXT_SHOWN = 30
CONTEXT_TITLE = 160


def _clip_words(text: str, limit: int) -> str:
    """Cut at the end of a word when one ends close to the limit, so a title does not stop mid-word."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 3]
    space = cut.rfind(" ")
    if space >= limit - 40:
        cut = cut[:space]
    return cut.rstrip() + "..."


def _created(note: dict) -> str:
    value = note["meta"].get("created")
    return value[:10] if isinstance(value, str) else ""


def _count_text(number: int) -> str:
    return f"{number:,}"


def _many(number: int, one: str, many: str) -> str:
    """`1 link points`, `27 links point`."""
    return f"{_count_text(number)} {one if number == 1 else many}"


def context_pack(notes: list[dict], project: str, today: str, budget: int = CONTEXT_BUDGET) -> str:
    """A compact brief of the brain for teammates and AI assistants, never longer than `budget` characters
    while there is a list left to shorten."""

    def bullet(note: dict, short: bool) -> str:
        title = _clip_words(note["title"], CONTEXT_TITLE)
        if short:
            return f"- **{title}** ({note['path']})"
        summary = _summary(note["body"])
        tags = f" `{' '.join('#' + t for t in note['tags'])}`" if note["tags"] else ""
        line = f"- **{title}**{tags} ({note['path']})"
        return line + (f": {summary}" if summary else "")

    def pick(note_type: str, statuses: tuple[str, ...]) -> list[dict]:
        return sorted((n for n in notes if n["type"] == note_type and n["status"] in statuses), key=_sort_key)

    def listed(items: list[dict], note_type: str, shown: int) -> list[str]:
        if len(items) <= shown:
            return [bullet(n, False) for n in items]
        newest = sorted(items, key=_created, reverse=True)[:shown]
        rest = _count_text(len(items) - len(newest))
        more = f"- and {rest} more, older than these: `cairn list --type {note_type}`" if newest \
            else f"- {rest} in all: `cairn list --type {note_type}`"
        return [bullet(n, True) for n in newest] + [more]

    # The last field: is this list the rules? Decisions in force bind everyone who works here, so when the
    # brief has to shrink they are the last to go: every other list is shortened first.
    sections = [
        ("Doing now", "task", pick("task", ("doing",)), False),
        ("Up next", "task", pick("task", ("todo",)), False),
        ("Decisions in force", "decision", pick("decision", ("accepted",)), True),
        ("Open questions (proposed decisions)", "decision", pick("decision", ("proposed",)), False),
        ("Ideas being explored", "idea", pick("idea", ("exploring", "ready")), False),
    ]
    counts = {t: sum(1 for n in notes if n["type"] == t) for t in TYPES}
    lately = recent_log(notes, today)

    def build(shown: int, rules: int) -> str:
        out = [
            f"# {project}: project context",
            "",
            f"_Generated by Cairn on {today} from the `brain/` folder. Regenerate instead of editing._",
            "",
            f"{counts['task']} tasks · {counts['idea']} ideas · {counts['decision']} decisions · "
            f"{counts['note']} notes · {counts['journal']} journal pages",
            "",
        ]
        for heading, note_type, items, binding in sections:
            out.append(f"## {heading}")
            out.append("")
            if items:
                out.extend(listed(items, note_type, rules if binding else shown))
            else:
                out.append("_Nothing yet._")
            out.append("")
        if lately:
            out.append("## Lately (from the journal)")
            out.append("")
            for item in lately:
                shown_entries = [_clip(plain_log_text(e["text"]), 80) for e in item["entries"][:4]]
                more = len(item["entries"]) - len(shown_entries)
                out.append(f"- **{item['day']}**: {'; '.join(shown_entries)}" + (f" (+{more} more)" if more else ""))
            out.append("")
        out.append("## How to use this file")
        out.append("")
        out.append("Read this before working on the project. Details live in the linked files; "
                   "decisions in force are binding unless a newer decision supersedes them.")
        return "\n".join(out) + "\n"

    everything = max(len(items) for _, _, items, _ in sections)
    shown = rules = everything
    text = build(shown, rules)
    if len(text) > budget:
        shown = CONTEXT_SHOWN
        text = build(shown, rules)
    while len(text) > budget and shown:
        shown //= 2
        text = build(shown, rules)
    if len(text) > budget:
        rules = CONTEXT_SHOWN
        text = build(shown, rules)
    while len(text) > budget and rules:
        rules //= 2
        text = build(shown, rules)
    return text


# ---------------------------------------------------------------- doctor (the walk test)

# Can an assistant that starts with no memory find its way from the files alone? `fail` stops it
# (no entry file, a brief too big to load, a number that names two decisions); `warn` is decay.
DOCTOR_TOKENS = 8000
DOCTOR_ITEMS = 5
DOCTOR_LISTED = 30  # what `cairn doctor` prints for a finding before it counts the rest
SHELF_NOTES = 20  # a folder with this many notes is a shelf: it says what it holds
STALE_DECISION_DAYS = 30
STALE_TASK_DAYS = 60
UNCHECKED_DAYS = 7
_NUMBERED_RE = re.compile(r"^((?:[a-z]+-)?)(\d{3,})-")
# `[[2e6]]`, `[[1e6/1e7]]`: double brackets around a number or a formula, which no note is named after.
_NOT_A_NAME_RE = re.compile(r"^[0-9eE\s.,/+*^=<>()%-]+$")
NOT_A_LINK = " (a number or a formula, not a link: put it in backticks)"


def _days_before(today: str, days: int) -> str:
    return (dt.date.fromisoformat(today) - dt.timedelta(days=days)).isoformat()


def _archived(path: str) -> bool:
    return any(part == "_archive" for part in path.split("/")[:-1])


def doctor(notes: list[dict], paths: list[str], today: str, shown: int = DOCTOR_ITEMS) -> dict:
    """The walk test of a brain. `paths` is every file Cairn reads in it, notes or not. Each finding
    lists its first `shown` places and counts the rest; 0 lists them all."""
    have = {path.lower() for path in paths}
    live = [n for n in notes if not _archived(n["path"])]
    checks = []

    def add(check_id: str, title: str, state: str, count: int, bad: str, good: str, fix: str, items: list[str]):
        checks.append({
            "id": check_id,
            "title": title,
            "state": state if count else "pass",
            "count": count,
            "detail": bad if count else good,
            "fix": fix if count else "",
            "items": (items[:shown] if shown else items) if count else [],
            "more": max(0, len(items) - shown) if count and shown else 0,
        })

    add("entry", "Entry file", "fail", 0 if "agents.md" in have else 1,
        "There is no AGENTS.md at the top of the brain, so an assistant that starts with no memory has no "
        "file that says where things are.",
        "AGENTS.md says where things are.",
        "cairn doctor --fix writes it.", [])

    tokens = -(-len(context_pack(notes, "brain", today)) // 4)
    add("brief", "Brief", "fail", 1 if tokens > DOCTOR_TOKENS else 0,
        f"The brief is about {_count_text(tokens)} tokens; one step should load no more than "
        f"{_count_text(DOCTOR_TOKENS)}.",
        f"The brief is about {_count_text(tokens)} tokens, under the {_count_text(DOCTOR_TOKENS)} that one step "
        "of work should load.",
        "Decide the open decisions and finish or delete old tasks: the brief lists them.", [])

    index = link_index(notes)
    broken: list[str] = []
    linked: dict[str, int] = {}
    for note in live:
        folder = _folder_of(note["path"])
        for link in link_targets(note["body"]):
            target = link["target"]
            if is_attachment(target):
                continue
            found = resolve_target(index, target, note["path"])
            if found:
                linked[found] = linked.get(found, 0) + 1
                continue
            name = target.lower() if target.lower().endswith(".md") else target.lower() + ".md"
            if name in have or _join_path(folder.lower(), name) in have:
                continue
            broken.append(f"{note['path']}: [[{target}]]{NOT_A_LINK if _NOT_A_NAME_RE.match(target) else ''}")

    numbered: dict[str, list[dict]] = {}
    highest: dict[str, int] = {}
    for note in live:
        match = _NUMBERED_RE.match(note["slug"]) if note["type"] == "decision" else None
        if match:
            shelf = f"{_folder_of(note['path'])}/{match.group(1)}"
            numbered.setdefault(shelf + match.group(2), []).append(note)
            highest[shelf] = max(highest.get(shelf, 0), int(match.group(2)))
    clashes = sorted(key for key, found in numbered.items() if len(found) > 1)
    renames = []
    for key in clashes:
        found = sorted(numbered[key], key=lambda n: (_created(n), n["slug"]))
        match = _NUMBERED_RE.match(found[0]["slug"])
        shelf = f"{_folder_of(found[0]['path'])}/{match.group(1)}"
        for newer in found[1:]:
            highest[shelf] += 1
            free = match.group(1) + str(highest[shelf]).rjust(len(match.group(2)), "0")
            renames.append(f"{key}: keep {found[0]['slug']}; rename {newer['slug']} to start with {free} "
                           f"({_many(linked.get(newer['path'], 0), 'link leads', 'links lead')} to it)")
    add("numbers", "Decision numbers", "fail", len(clashes),
        f"{_many(len(clashes), 'decision number is', 'decision numbers are')} used by more than one file, so a "
        "number names two decisions.",
        "Every decision number names one decision.",
        "Rename the newer file to the free number shown, and change the links that lead to it.",
        renames)

    held: dict[str, int] = {}
    for note in live:
        if "/" in note["path"]:
            top = note["path"].split("/")[0]
            held[top] = held.get(top, 0) + 1
    own = list(FOLDERS.values())
    folders = [folder for folder in own if held.get(folder) and f"{folder}/context.md" not in have]
    shelves = sorted(folder for folder, count in held.items()
                     if folder not in own and count >= SHELF_NOTES and f"{folder.lower()}/context.md" not in have)
    add("contracts", "Folder contracts", "warn", len(folders) + len(shelves),
        _many(len(folders) + len(shelves), "folder has no CONTEXT.md that says what goes in it",
              "folders have no CONTEXT.md that says what goes in them")
        + ", how a note there is made and how it is checked.",
        "Every folder of notes says what goes in it.",
        "cairn doctor --fix writes the ones marked (--fix). Write the others by hand, in the shape of "
        "tasks/CONTEXT.md: one job, inputs, process, outputs, one check.",
        [f"{folder}/ (--fix)" for folder in folders]
        + [f"{folder}/ ({_count_text(held[folder])} notes)" for folder in shelves])

    add("links", "Links", "warn", len(broken),
        f"{_many(len(broken), 'link points', 'links point')} at a note that is not there.",
        "Every link between notes leads to a note.",
        "Write the note the link names, or change the link to the note that was meant. One marked as a number "
        "is not a link: put it in backticks and it is left alone.", broken)

    decision_day = _days_before(today, STALE_DECISION_DAYS)
    task_day = _days_before(today, STALE_TASK_DAYS)
    old_decisions = [n for n in live if n["type"] == "decision" and n["status"] == "proposed"
                     and "" < _created(n) <= decision_day]
    old_tasks = [n for n in live if n["type"] == "task" and n["status"] == "todo" and "" < _created(n) <= task_day]
    oldest = sorted(old_decisions + old_tasks, key=lambda n: (_created(n), n["path"]))
    add("stale", "Old open items", "warn", len(oldest),
        " ".join(part for part in (
            f"{_many(len(old_decisions), 'decision has', 'decisions have')} waited more than "
            f"{STALE_DECISION_DAYS} days for a yes or no." if old_decisions else "",
            f"{_many(len(old_tasks), 'task has', 'tasks have')} been on todo for more than {STALE_TASK_DAYS} days."
            if old_tasks else "",
            "Every assistant reads an open item as still wanted.",
        ) if part),
        "No decision or task has been left open for long.",
        "Accept or supersede each decision; start, finish or delete each task.",
        [f"{_created(n)}: {_clip(n['title'], 90)} ({n['path']})" for n in oldest])

    bare = [n for n in live if not n["meta"] and n["type"] != "journal" and n["body"].strip()]
    by_folder: dict[str, int] = {}
    for note in bare:
        top = note["path"].split("/")[0] + "/" if "/" in note["path"] else "(top of the brain)"
        by_folder[top] = by_folder.get(top, 0) + 1
    add("headers", "Headers", "warn", len(bare),
        f"{_many(len(bare), 'note has', 'notes have')} no header (title, type, tags) and cannot be listed by "
        "kind or status.",
        "Every note has a header.",
        "Start each with a header of five lines: ---, title: The title, type: note, tags: [one, two], ---. "
        "A folder of old logs can move into a folder named _archive, which doctor skips.",
        [f"{top} {_count_text(count)}" for top, count in sorted(by_folder.items(), key=lambda kv: (-kv[1], kv[0]))])

    empty = sorted(n["path"] for n in live if not n["meta"] and not n["body"].strip())
    add("empty", "Empty notes", "warn", len(empty),
        f"{_many(len(empty), 'note is an empty file', 'notes are empty files')}.",
        "No note is an empty file.",
        "Delete them: an empty file says nothing, and git keeps what was there.", empty)

    titled: dict[str, list[str]] = {}
    for note in live:
        if note["type"] in ("idea", "task", "decision", "note") and note["meta"] \
                and not note["path"].startswith("handoffs/"):
            titled.setdefault(f"{note['type']}: {slugify(note['title'])}", []).append(note["path"])
    doubles = sorted(key for key, found in titled.items() if len(found) > 1)
    add("doubles", "One home per fact", "warn", len(doubles),
        f"{_many(len(doubles), 'title is', 'titles are')} used by more than one note of the same kind, so a "
        "fact has two homes.",
        "No two notes of a kind share a title.",
        "Keep the one more links lead to, move into it what only the other says, and delete the other.",
        [f"{key}: " + ", ".join(f"{path} ({_many(linked.get(path, 0), 'link', 'links')})" for path in sorted(titled[key]))
         for key in doubles])

    since = _days_before(today, UNCHECKED_DAYS)
    unchecked = []
    for note in live:
        ended = note["meta"].get("ended")
        if note["type"] == "session" and note["status"] == "shipped" and isinstance(ended, str) \
                and ended[:10] >= since and not any(e["kind"] == "pass" for e in session_log(note["body"])):
            unchecked.append(note)
    unchecked.sort(key=lambda n: (n["meta"]["ended"], n["path"]), reverse=True)
    add("unchecked", "Checks", "warn", len(unchecked),
        f"{_many(len(unchecked), 'session', 'sessions')} of the last {UNCHECKED_DAYS} days ended as shipped "
        "with no check in the log: nothing says what was run to know the work is right.",
        f"Every session shipped in the last {UNCHECKED_DAYS} days names its check.",
        'From now on end a session with what was run and what it said: cairn vibe end --result shipped --check '
        f'"pass: 71 tests". Nothing to do for these: they leave the list after {UNCHECKED_DAYS} days.',
        [f"{_clip(n['title'], 90)} ({n['path']})" for n in unchecked])

    states = [check["state"] for check in checks]
    return {
        "checks": checks,
        "total": len(checks),
        "passed": states.count("pass"),
        "warned": states.count("warn"),
        "failed": states.count("fail"),
    }


def doctor_text(report: dict) -> str:
    """The report as plain lines, the way `cairn doctor` prints it."""
    marks = {"pass": "ok  ", "warn": "warn", "fail": "FAIL"}
    lines = []
    for check in report["checks"]:
        lines.append(f"{marks[check['state']]}  {check['title']}: {check['detail']}")
        for item in check["items"]:
            lines.append(f"        {item}")
        if check["more"]:
            lines.append(f"        and {_count_text(check['more'])} more: cairn doctor --all")
        if check["fix"]:
            lines.append(f"      Fix: {check['fix']}")
    if report.get("runs"):
        lines.append("")
        lines.append("Where the pipelines stand:")
        lines.extend(f"  {run}" for run in report["runs"])
    lines.append("")
    lines.append(f"{report['passed']} of {report['total']} checks pass, {report['warned']} to tidy, "
                 f"{report['failed']} in the way of an assistant.")
    lines.append("cairn doctor only reads. With --fix it writes AGENTS.md and a CONTEXT.md per folder, and it "
                 "never changes a note.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- vibe sessions and feedback

# A session log line: `- 14:02 pass: pytest (12s)`. Anything else in the body is free text.
LOG_KINDS = ("start", "note", "prompt", "pass", "fail", "commit", "skill", "end")
_VIBE_LOG_LINE_RE = re.compile(r"^\s*[-*]\s+(\d{1,2}:\d{2})\s+([a-z]+):\s*(.*)$")
_STAMP_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})")
FINISHED = ("shipped", "partial", "dropped")


def session_log(body: str) -> list[dict]:
    """The timestamped steps of a session, in the order they were written."""
    entries = []
    for line in body.replace("\r\n", "\n").split("\n"):
        match = _VIBE_LOG_LINE_RE.match(line)
        if match and match.group(2) in LOG_KINDS:
            entries.append({"time": match.group(1).zfill(5), "kind": match.group(2), "text": match.group(3).strip()})
    return entries


_SKILL_RE = re.compile(r"^/([A-Za-z0-9][A-Za-z0-9_-]*)")


def skill_name(text: str) -> str:
    """`/refine app cairn · 6.5 -> 8.7` -> `/refine` (slash commands like /refine, /council, /ambitious-founder)."""
    match = _SKILL_RE.match(text.strip())
    return "/" + match.group(1).lower() if match else ""


def log_kind(text: str, kind: str = "note") -> str:
    """A plain note that starts with a slash command is a skill run."""
    return "skill" if kind == "note" and skill_name(text) else kind


def stamp_minutes(stamp) -> int | None:
    """`2026-11-07T14:02` -> minutes on a common clock (only differences are meaningful)."""
    match = _STAMP_RE.match(stamp) if isinstance(stamp, str) else None
    if not match:
        return None
    year, month, day, hour, minute = (int(g) for g in match.groups())
    try:
        days = dt.date(year, month, day).toordinal() - dt.date(1970, 1, 1).toordinal()
    except ValueError:
        return None
    return days * 1440 + hour * 60 + minute


def session_last_activity(note: dict) -> int | None:
    """When a session last did anything, in stamp_minutes units (see recap.js lastActivity).

    A watcher stamps `turn_at`; otherwise walk the log from the start: its lines only carry HH:MM, so a
    time that goes backwards is the next day."""
    stamped = stamp_minutes(note["meta"].get("turn_at"))
    if stamped is not None:
        return stamped
    start = stamp_minutes(note["meta"].get("started"))
    if start is None:
        return None
    day, previous, last = start - start % 1440, start % 1440, start
    for entry in session_log(note.get("body", "")):
        hour, _, minute = entry["time"].partition(":")
        clock = int(hour) * 60 + int(minute)
        if clock < previous:
            day += 1440
        previous = clock
        last = day + clock
    return last


def minutes_stamp(minutes: int) -> str:
    """The reverse of stamp_minutes: minutes on the common clock -> `2026-11-07T14:02`."""
    day = dt.date.fromordinal(dt.date(1970, 1, 1).toordinal() + minutes // 1440)
    return f"{day.isoformat()}T{minutes % 1440 // 60:02d}:{minutes % 60:02d}"


def session_minutes(note: dict) -> int:
    """Active minutes: `minutes` when a watcher measured it, else ended minus started."""
    measured = note["meta"].get("minutes")
    if isinstance(measured, str) and re.fullmatch(r"[0-9]+", measured.strip()):
        return int(measured)
    start = stamp_minutes(note["meta"].get("started"))
    end = stamp_minutes(note["meta"].get("ended"))
    if start is None or end is None or end < start:
        return 0
    return end - start


_SPAN_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})/(\d+)")


def session_spans(note: dict) -> list[tuple[int, int]]:
    """When the session was actually working, as (start, end) on the stamp_minutes clock.

    A watcher writes `spans: 2026-11-08T09:12/45 2026-11-08T13:00/30` (start/minutes); a hand-logged
    session is one span from started to ended. Parallel sessions overlap, so totals use the union."""
    raw = note["meta"].get("spans")
    spans = []
    if isinstance(raw, str):
        for stamp, length in _SPAN_RE.findall(raw):
            start = stamp_minutes(stamp)
            if start is not None:
                spans.append((start, start + max(1, int(length))))
    if spans:
        return spans
    start = stamp_minutes(note["meta"].get("started"))
    end = stamp_minutes(note["meta"].get("ended"))
    if start is None or end is None or end <= start:
        return []
    # A measured `minutes` without spans (older watcher notes): count that much from the start, never more.
    return [(start, min(end, start + session_minutes(note)))]


def union_minutes(spans) -> int:
    """Minutes covered by at least one span (overlaps counted once)."""
    total = 0
    reach = None
    for start, end in sorted(spans):
        if reach is None or start > reach:
            total += end - start
            reach = end
        elif end > reach:
            total += end - reach
            reach = end
    return total


def _count(value) -> int:
    return int(value) if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()) else 0


def feedback_rating(note: dict) -> int | None:
    rating = _count(note["meta"].get("rating"))
    return rating if 1 <= rating <= 5 else None


def _session_day(note: dict) -> str:
    for key in ("started", "created"):
        value = note["meta"].get(key)
        if isinstance(value, str) and _DAY_RE.match(value[:10]):
            return value[:10]
    return ""


def _percent(part: int, whole: int) -> int | None:
    return int(100 * part / whole + 0.5) if whole else None


def _session_prompts(note: dict) -> int:
    """Prompts in one session: a watcher counts them in `prompts`, a hand-logged one has prompt lines."""
    logged = sum(1 for entry in session_log(note["body"]) if entry["kind"] == "prompt")
    return max(_count(note["meta"].get("prompts")), logged)


def _model_usage(sessions: list[dict]) -> list[dict]:
    """Sessions, tokens and minutes per model, the heaviest first."""
    usage: dict[str, dict] = {}
    for note in sessions:
        name = note["meta"].get("model")
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            continue
        entry = usage.setdefault(name, {"model": name, "sessions": 0, "tokens": 0, "minutes": 0})
        entry["sessions"] += 1
        entry["tokens"] += _count(note["meta"].get("tokens"))
        entry["minutes"] += session_minutes(note)
    return sorted(usage.values(), key=lambda entry: (-entry["tokens"], -entry["sessions"], entry["model"]))


def _day_streak(active: set[str], end: dt.date) -> int:
    """Days in a row with a session, counted back from today (or from yesterday, before today's first)."""
    day = end if end.isoformat() in active else end - dt.timedelta(days=1)
    streak = 0
    while day.isoformat() in active:
        streak += 1
        day -= dt.timedelta(days=1)
    return streak


def vibe_stats(notes: list[dict], today: str, days: int = 14) -> dict:
    """Totals for the Vibe view: sessions, results, checks, code churn, tokens and feedback."""
    sessions = [n for n in notes if n["type"] == "session"]
    feedback = [n for n in notes if n["type"] == "feedback"]
    finished = [s for s in sessions if s["status"] in FINISHED]
    ended = [s for s in sessions if s["status"] in FINISHED or s["status"] == "done"]
    logs = [entry for s in sessions for entry in session_log(s["body"])]
    passed = sum(1 for e in logs if e["kind"] == "pass")
    failed = sum(1 for e in logs if e["kind"] == "fail")
    ratings = [r for r in (feedback_rating(f) for f in feedback) if r is not None]
    skills: dict[str, int] = {}
    for entry in logs:
        name = skill_name(entry["text"]) if entry["kind"] == "skill" else ""
        if name:
            skills[name] = skills.get(name, 0) + 1
    end = dt.date.fromisoformat(today)
    daily = []
    for offset in range(days - 1, -1, -1):
        day = (end - dt.timedelta(days=offset)).isoformat()
        on_day = [s for s in sessions if _session_day(s) == day]
        daily.append({
            "day": day,
            "sessions": len(on_day),
            "minutes": union_minutes(span for s in on_day for span in session_spans(s)),
            "shipped": sum(1 for s in on_day if s["status"] == "shipped"),
            "tokens": sum(_count(s["meta"].get("tokens")) for s in on_day),
        })
    active = {_session_day(s) for s in sessions} - {""}
    wall = union_minutes(span for s in ended for span in session_spans(s))
    agent = sum(session_minutes(s) for s in ended)
    return {
        "sessions": len(sessions),
        "live": sum(1 for s in sessions if s["status"] == "live"),
        "shipped": sum(1 for s in sessions if s["status"] == "shipped"),
        "partial": sum(1 for s in sessions if s["status"] == "partial"),
        "dropped": sum(1 for s in sessions if s["status"] == "dropped"),
        "done": sum(1 for s in sessions if s["status"] == "done"),
        "ship_rate": _percent(sum(1 for s in finished if s["status"] == "shipped"), len(finished)),
        # Wall-clock time with at least one session working; agent_minutes adds parallel sessions up.
        "minutes": wall,
        "agent_minutes": agent,
        "parallel": int(10 * agent / wall + 0.5) / 10 if wall else None,
        "prompts": sum(_session_prompts(s) for s in sessions),
        # What the models read and wrote; cached context is counted apart because it is re-read, not new.
        "tokens": sum(_count(s["meta"].get("tokens")) for s in sessions),
        "tokens_in": sum(_count(s["meta"].get("tokens_in")) for s in sessions),
        "tokens_out": sum(_count(s["meta"].get("tokens_out")) for s in sessions),
        "tokens_cache": sum(_count(s["meta"].get("tokens_cache")) for s in sessions),
        "models": _model_usage(sessions),
        "active_days": len(active),
        "streak": _day_streak(active, end),
        "passed": passed,
        "failed": failed,
        "pass_rate": _percent(passed, passed + failed),
        "commits": sum(_count(s["meta"].get("commits")) for s in sessions),
        "added": sum(_count(s["meta"].get("added")) for s in sessions),
        "removed": sum(_count(s["meta"].get("removed")) for s in sessions),
        "feedback": len(feedback),
        "feedback_open": sum(1 for f in feedback if f["status"] in ("new", "planned")),
        "feedback_addressed": sum(1 for f in feedback if f["status"] == "addressed"),
        "rating": int(10 * sum(ratings) / len(ratings) + 0.5) / 10 if ratings else None,
        "ratings": [ratings.count(stars) for stars in range(1, 6)],
        "skills": skills,
        "daily": daily,
    }


# ---------------------------------------------------------------- handoffs (a conversation between computers)
#
# One brain is shared by several computers (and a phone). A handoff is a message one of them leaves for the
# others: what it found, what is left hanging, what only another one can do. Every message is its own file in
# handoffs/, written once by the device that says it and never edited, so two devices never write the same
# file and git has nothing to merge. An answer ("picked up", "done", "closed", or just a note) is one more
# file that names the first message in `thread`. Where a conversation stands is worked out from its files, here.
#
# Clocks: `created` is the writer's own clock, as on every note. `sent` is the same moment in UTC, so two
# devices in different time zones agree on it, and `after` names the last message the writer had seen, so an
# answer never reads before what it answers even when a clock is wrong.

HANDOFF_TYPE = "handoff"
HANDOFF_FOLDER = "handoffs"
HANDOFF_SAYS = ("note", "picked-up", "done", "closed")
HANDOFF_EVERYONE = "all"
# Two messages stamped the same second read in the order they make sense: taken on, talked about, finished.
_HANDOFF_SAME_SECOND = {"picked-up": 0, "note": 1, "done": 2, "closed": 3}
_HANDOFF_SLUG_FROM = 24
_HANDOFF_SLUG_TITLE = 44


def device_key(name) -> str:
    """Two spellings of one computer's name are the same computer: case and spacing do not count."""
    return " ".join(str(name if name is not None else "").split()).lower()


def _handoff_names(value) -> list[str]:
    """The computers named in `to`. A list is several names; a plain value is one name, never split at a
    comma (a model name may hold one: "MacBook Pro 15,4")."""
    items = value if isinstance(value, list) else [value] if isinstance(value, str) else []
    seen, names = set(), []
    for item in items:
        name = " ".join(str(item).split())
        key = device_key(name)
        if key and key not in seen:
            seen.add(key)
            names.append(name)
    return names


def is_handoff(note: dict) -> bool:
    return note["meta"].get("type") == HANDOFF_TYPE


def _handoff_link(raw) -> str:
    """The file a `thread` or `after` property names: "[[slug]]", "slug", "handoffs/slug.md" all mean slug."""
    name = raw.strip() if isinstance(raw, str) else ""
    if name.startswith("[[") and name.endswith("]]"):
        name = name[2:-2].split("|")[0].strip()
    name = name.rsplit("/", 1)[-1]
    return _MD_SUFFIX_RE.sub("", name)


def _handoff_order(head: dict, others: list[dict]) -> list[dict]:
    """The first message, then the rest: earliest first, and never before the message it names in `after`."""
    known = {head["slug"]} | {m["slug"] for m in others}
    pending = sorted(others, key=lambda m: (m["when"], _HANDOFF_SAME_SECOND[m["says"]], m["path"]))
    placed, seen = [head], {head["slug"]}
    while pending:
        ready = next(
            (i for i, m in enumerate(pending) if m["after"] not in known or m["after"] == m["slug"] or m["after"] in seen),
            None,
        )
        if ready is None:  # messages that name each other in a ring: as the clocks have them
            placed.extend(pending)
            break
        message = pending.pop(ready)
        placed.append(message)
        seen.add(message["slug"])
    return placed


def handoff_threads(notes: list[dict]) -> list[dict]:
    """The conversations between computers, open ones first, then the one that moved last.

    Each: {id, title, path, from, to, everyone, messages: [{path, title, from, says, at, sent}],
    parts: [{device, state: waiting | picked-up | done, at}], open, last}.
    `to` names the computers it is for; none (or "all") means every computer. A named computer's part is done
    when it says `done`. The conversation is closed when every named computer has, when the computer that
    started it says `done` itself, or when anyone says `closed`.
    """
    groups: dict[str, list[dict]] = {}
    for note in notes:
        if not is_handoff(note):
            continue
        meta = note["meta"]
        at = meta.get("created") if isinstance(meta.get("created"), str) else ""
        sent = meta.get("sent") if isinstance(meta.get("sent"), str) else ""
        message = {
            "path": note["path"],
            "slug": note["slug"],
            "title": note["title"],
            "from": " ".join(str(meta.get("from") if isinstance(meta.get("from"), str) else "").split()),
            "says": meta.get("says") if meta.get("says") in HANDOFF_SAYS else "note",
            "at": at,
            "sent": sent,
            "when": sent or at,
            "after": _handoff_link(meta.get("after")),
            "to": _handoff_names(meta.get("to")),
        }
        groups.setdefault(_handoff_link(meta.get("thread")) or note["slug"], []).append(message)

    threads = []
    for thread_id, found in groups.items():
        found.sort(key=lambda m: (m["when"], m["path"]))
        head = next((m for m in found if m["slug"] == thread_id), found[0])
        messages = _handoff_order(head, [m for m in found if m is not head])
        sender = device_key(head["from"])
        named = [name for name in head["to"] if device_key(name) != sender]
        everyone = not head["to"] or any(device_key(name) == HANDOFF_EVERYONE for name in head["to"])
        if everyone:
            named = []
        closed = False
        said: dict[str, dict] = {}
        for message in messages:
            if message["says"] == "note":
                continue
            if message["says"] == "closed":
                closed = True
                continue
            key = device_key(message["from"])
            if key == sender:
                closed = closed or message["says"] == "done"
                continue
            if key in said and said[key]["state"] == "done":
                continue
            said[key] = {"device": message["from"], "state": message["says"], "at": message["at"]}
        parts = []
        for name in named:
            answer = said.pop(device_key(name), None)
            parts.append({"device": name, "state": answer["state"] if answer else "waiting", "at": answer["at"] if answer else ""})
        waiting_on_named = [part for part in parts if part["state"] != "done"]
        parts.extend(said.values())  # a computer that was not named and stepped in anyway
        threads.append({
            "id": thread_id,
            "title": head["title"],
            "path": head["path"],
            "from": head["from"],
            "to": named,
            "everyone": everyone,
            "messages": [{key: m[key] for key in ("path", "title", "from", "says", "at", "sent")} for m in messages],
            "parts": parts,
            "open": not closed and (everyone or not named or bool(waiting_on_named)),
            "last": max(m["when"] for m in messages),
        })
    threads.sort(key=lambda t: t["id"])
    threads.sort(key=lambda t: t["last"], reverse=True)
    threads.sort(key=lambda t: not t["open"])
    return threads


def handoff_waits_for(thread: dict, device: str) -> str:
    """What a conversation still wants from one computer: "waiting", "picked-up", or "" (nothing)."""
    key = device_key(device)
    if not thread["open"] or not key or key == device_key(thread["from"]):
        return ""
    for part in thread["parts"]:
        if device_key(part["device"]) == key:
            return "" if part["state"] == "done" else part["state"]
    return "waiting" if thread["everyone"] else ""


def handoff_inbox(threads: list[dict], device: str) -> dict:
    """The conversations as one computer sees them: {mine, asked, others, settled}, each a list of ids.
    mine: it is asked to do something. asked: it started them and they are still open."""
    key = device_key(device)
    inbox: dict[str, list[str]] = {"mine": [], "asked": [], "others": [], "settled": []}
    for thread in threads:
        if not thread["open"]:
            inbox["settled"].append(thread["id"])
        elif handoff_waits_for(thread, device):
            inbox["mine"].append(thread["id"])
        elif key and key == device_key(thread["from"]):
            inbox["asked"].append(thread["id"])
        else:
            inbox["others"].append(thread["id"])
    return inbox


def handoff_message(sender: str, title: str, body: str, stamp: str, existing_paths: list[str],
                    to: list[str] | None = None, thread: str = "", says: str = "note",
                    sent: str = "", after: str = "") -> dict:
    """{path, text} of a new message. `stamp` is the writer's clock, "2026-11-20T23:41:07"; `sent` the same
    moment in UTC, "2026-11-20T16:41:07Z". A first message names who it is for in `to` (none: every
    computer). An answer names the first message's file in `thread`, what it says, and in `after` the last
    message its writer had seen."""
    sender = " ".join(str(sender).split())
    title = " ".join(str(title).split())
    meta: dict = {"title": title or "Untitled", "type": HANDOFF_TYPE, "from": sender}
    if thread:
        meta["thread"] = f"[[{thread}]]"
        meta["says"] = says if says in HANDOFF_SAYS else "note"
        if after and after != thread:
            meta["after"] = f"[[{after}]]"
    else:
        names = _handoff_names(to or [])
        meta["to"] = [HANDOFF_EVERYONE] if not names or any(device_key(n) == HANDOFF_EVERYONE for n in names) else names
    meta["tags"] = [HANDOFF_TYPE]
    meta["created"] = stamp
    if sent:
        meta["sent"] = sent
    prefix = f"{stamp[:10]}-{stamp[11:16].replace(':', '')}"
    who = slugify(sender)[:_HANDOFF_SLUG_FROM].strip("-") if sender else "someone"
    what = slugify(title)[:_HANDOFF_SLUG_TITLE].strip("-")
    taken = {p[len(HANDOFF_FOLDER) + 1 : -3] for p in existing_paths if p.startswith(HANDOFF_FOLDER + "/") and p.endswith(".md")}
    slug = unique_slug(f"{prefix}-{who}-{what}", taken)
    body = str(body or "").strip()
    return {"path": f"{HANDOFF_FOLDER}/{slug}.md", "text": serialize_note(meta, body + "\n" if body else "")}
