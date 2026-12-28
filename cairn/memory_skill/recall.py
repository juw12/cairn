#!/usr/bin/env python3
"""Recall from the Cairn brain. Read-only: nothing here can change a note. (`handoffs` first fetches the
other computers' notes where the brain syncs by itself; `--offline` skips that.)

    recall.py rules [--task "the request"]       standing decisions (read these first); with --task the chat
                                                 says what it is doing, for its session on Cairn's Vibe page
    recall.py search "words" [--type T] [--status STATUS] [--tag TAG] [--limit 10]
    recall.py read "path, slug or title"
    recall.py recent [--days 7]
    recall.py brief                              one page: open tasks, decisions, ideas, latest log
    recall.py doctor                             is the brain in order: what is in an assistant's way, and the fix
    recall.py handoffs [--all] [--offline]       what the user's other computers left for this one
    recall.py handoffs "a few words"             one of those conversations in full

Add --cloud to read the newest copy on GitHub instead of the folder on this computer. Without a folder on
this computer that happens by itself.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ in the AI app's skills folder
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import lessons  # noqa: E402


def handed_over(brain, session: str = "") -> str:
    """Set in Cairn (Vibe, Chats' work): the work of this computer's chats goes to another computer for now,
    or the work of this one chat (`session`, its note) does. A chat has to know that before anything else,
    so it stands above the decisions. "" when it is off."""
    try:
        from cairn import handover

        text = handover.notice(brain, session)
    except Exception:  # noqa: BLE001 - an older Cairn, or a setting that cannot be read: the rules still print
        return ""
    return text + "\n\n" if text else ""


def on_cairn(entry: dict | None) -> str:
    """What the chat is told about its own session, above the decisions. "" where chats are not checked in."""
    if not entry or entry.get("state") == "resting":
        return ""
    lines = [f"THIS CHAT IS ON CAIRN (Vibe page, every device): {entry['path']}"]
    if entry.get("unnamed"):
        lines.append('  It has no name yet. Say what it is doing:  remember.py begin "the request in one line"')
    lines.append('  At each real step:   remember.py step "what was just done" [--progress 40]')
    lines.append('  Before the last answer:  remember.py finish shipped|partial|dropped|done "what came out" [--check "pass: what was run"]')
    lines.append("  Run the skill's commands from the chat's own folder (no cd first): the folder says which chat it is.")
    return "\n".join(lines) + "\n\n"


def rules(brain, entry: dict | None = None) -> str:
    """The decisions to follow: this computer's own when it has a folder, else every accepted one."""
    first = handed_over(brain, entry["path"] if entry else "") + on_cairn(entry)
    folder = common.write_folder(brain)
    decisions = folder / "decisions" if folder else None
    if decisions is None or not decisions.is_dir():
        return first + common.call(brain, "list_notes", {"type": "decision", "status": "accepted", "limit": 50})
    lines = [f"{first}Decisions made on this computer ({decisions}):"]
    for note in sorted(decisions.glob("*.md")):
        title = note.stem
        for line in note.read_text(encoding="utf-8", errors="replace").splitlines()[:10]:
            if line.startswith("title:"):
                title = line.split(":", 1)[1].strip().strip("\"'")
                break
        lines.append(f"- {note.relative_to(brain.dir).as_posix()}\n    {title}")
    lines.append("The shared decisions of every device: recall.py search \"...\" --type decision")
    return "\n".join(lines)


NEEDS_THE_FOLDER = ("The messages between computers are worked out by Cairn from the brain's folder, which is not on "
                    "this computer. Their files can be read: recall.py search \"handoff\", recall.py read \"handoffs/...\".")


def from_this_computer(options) -> str:
    brain = common.open_brain()
    entry = common.checkin(brain, getattr(options, "task", "") or "")
    if options.command == "rules":
        past = lessons.told(brain.dir, options.task) if options.task else ""
        return rules(brain, entry) + (f"\n\n{past}" if past else "")
    if entry and entry.get("state") == "opened":
        # The chat did not start with `rules`: it still has to learn that it is on the page, and how to name it.
        print(on_cairn(entry), file=sys.stderr, end="")
    if options.command == "search":
        arguments = {"query": options.query, "limit": options.limit}
        for key in ("type", "status", "tag"):
            if value := getattr(options, key):
                arguments[key] = value
        found = common.call(brain, "search", arguments)
        past = "" if options.tag.lstrip("#") == "lesson" else lessons.told(brain.dir, options.query, 3)
        return found + (f"\n\n{past}" if past else "")
    if options.command == "read":
        return common.call(brain, "read_note", {"path": options.note})
    if options.command == "recent":
        return common.call(brain, "recent", {"days": options.days})
    if options.command == "doctor":
        return common.call(brain, "doctor", {})
    if options.command == "handoffs":
        # What another computer left a minute ago should be here before it is read, also when Cairn is closed.
        # Only where the brain is set up to sync by itself (git config cairn.sync); nothing else is touched.
        from cairn import handoff

        note = "" if options.offline else handoff.refresh(brain)
        if note:
            print(note, file=sys.stderr)
        return common.call(brain, "handoffs", {"thread": options.thread, "all": options.all})
    return common.call(brain, "context", {})


def from_github(options) -> str:
    import cloud

    brain = common.open_cloud()
    try:
        if options.command == "rules":
            return brain.rules(common.CONFIG.get("write_folder") or "")
        if options.command == "search":
            return brain.search(options.query, options.type, options.limit, status=options.status, tag=options.tag)
        if options.command == "read":
            return brain.read(options.note)
        if options.command == "recent":
            return brain.recent(options.days)
        if options.command == "handoffs":
            return NEEDS_THE_FOLDER
        if options.command == "doctor":
            return "The check of the brain reads its folder, and the folder is not on this computer."
        return brain.brief()
    except cloud.CloudError as error:
        raise SystemExit(str(error))


def main(argv: list[str] | None = None) -> int:
    common.plain_output()
    parser = argparse.ArgumentParser(prog="recall.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cloud", action="store_true", help="read the newest copy on GitHub")
    commands = parser.add_subparsers(dest="command", required=True)
    rules_parser = commands.add_parser("rules")
    rules_parser.add_argument("--task", default="", help="what the user asked, in one line")
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--type", default="")
    search.add_argument("--status", default="", help="Exact status, e.g. todo, doing, done, accepted")
    search.add_argument("--tag", default="", help="Exact tag, with or without #")
    search.add_argument("--limit", type=int, default=10)
    read = commands.add_parser("read")
    read.add_argument("note")
    recent = commands.add_parser("recent")
    recent.add_argument("--days", type=int, default=7)
    commands.add_parser("brief")
    commands.add_parser("doctor")
    handoffs = commands.add_parser("handoffs")
    handoffs.add_argument("thread", nargs="?", default="")
    handoffs.add_argument("--all", action="store_true")
    handoffs.add_argument("--offline", action="store_true")
    for command in commands.choices.values():
        command.add_argument("--cloud", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    options = parser.parse_args(argv)

    print(from_github(options) if common.where(options.cloud) == "cloud" else from_this_computer(options))
    return 0


if __name__ == "__main__":
    sys.exit(main())
