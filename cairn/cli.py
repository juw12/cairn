"""cairn: command-line entry point."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from . import __version__, core
from .brain import Brain


def _today() -> str:
    return dt.date.today().isoformat()


def cmd_init(brain: Brain, args) -> int:
    from . import icm

    created = brain.init()
    created += [line[2:] for line in icm.fix(brain) if line.startswith("+ ")]
    print(f"Brain ready at {brain.dir}")
    for item in created:
        print(f"  + {item}")
    if not created:
        print("  (already set up, nothing changed)")
    return 0


def cmd_add(brain: Brain, args) -> int:
    text = " ".join(args.text).strip()
    if not text:
        print("Nothing to add. Example: cairn add \"todo: ship v1 #release\"", file=sys.stderr)
        return 2
    brain.init()
    captured = core.parse_capture(text)
    if captured["type"] == "journal":
        match = core._CAPTURE_RE.match(text)
        page = brain.log(match.group(2).strip() if match else text, _today(), _now_time())
        print(f"Logged to brain/{page['path']}")
        return 0
    note = brain.create(captured["type"], captured["title"] or _today(), captured["tags"], captured["body"], _today())
    print(f"Added {captured['type']}: brain/{note['path']}")
    return 0


def _now_time() -> str:
    return dt.datetime.now().strftime("%H:%M")


def _resolve_day(value: str | None) -> str:
    if not value or value == "today":
        return _today()
    if value == "yesterday":
        return (dt.date.today() - dt.timedelta(days=1)).isoformat()
    dt.date.fromisoformat(value)  # raises ValueError on a bad date
    return value


_LOG_KINDS = {"task": "Task", "idea": "Idea", "decision": "Decision", "note": "Note"}


def cmd_log(brain: Brain, args) -> int:
    try:
        day = _resolve_day(args.day)
    except ValueError:
        print(f"Not a date: {args.day} (use YYYY-MM-DD, today or yesterday)", file=sys.stderr)
        return 2
    text = " ".join(args.text).strip()
    if not text:
        return _show_log(brain, day, max(1, args.days))
    brain.init()
    match = core._CAPTURE_RE.match(text)
    prefix = match.group(1).lower() if match else ""
    kind = core.CAPTURE_PREFIXES.get(prefix)
    if kind in _LOG_KINDS:
        captured = core.parse_capture(text)
        note = brain.create(kind, captured["title"] or day, captured["tags"], captured["body"], _today())
        slug = note["path"].rsplit("/", 1)[-1][:-3]
        line = f"{_LOG_KINDS[kind]}: [[{slug}|{captured['title']}]]"
        print(f"Added {kind}: brain/{note['path']}")
    else:
        line = match.group(2).strip() if kind == "journal" else text
    page = brain.log(line, day, _now_time())
    print(f"Logged to brain/{page['path']}")
    if day == _today():
        from . import chatlog

        chatlog.mirror(brain, Path.cwd(), line)  # only in a folder a chat checked in from; else nothing
    return 0


def _show_log(brain: Brain, day: str, days: int) -> int:
    pages = {n["slug"]: n for n in brain.notes() if n["type"] == "journal"}
    start = dt.date.fromisoformat(day)
    shown = 0
    for offset in range(days):
        current = (start - dt.timedelta(days=offset)).isoformat()
        note = pages.get(current)
        entries = core.log_entries(note["body"]) if note else []
        if days > 1 and not entries:
            continue
        label = dt.date.fromisoformat(current).strftime("%A")
        print(f"{current} ({label})")
        if not entries:
            print('  Nothing logged. Add a line: cairn log "what happened"')
        for entry in entries:
            print(f"  {entry['time'] or '  ·  ':>5}  {core.plain_log_text(entry['text'])}")
        shown += 1
    if not shown:
        print("Nothing logged in that range.")
    return 0


def cmd_list(brain: Brain, args) -> int:
    notes = brain.notes()
    if args.type:
        notes = [n for n in notes if n["type"] == args.type]
    if args.status:
        notes = [n for n in notes if n["status"] == args.status]
    if not notes:
        print("No notes yet. Try: cairn add \"idea: something worth remembering\"")
        return 0
    width = max(len(n["type"]) for n in notes)
    for note in sorted(notes, key=lambda n: (core.TYPES.index(n["type"]), n["status"], n["title"].lower())):
        status = f"[{note['status']}] " if note["status"] else ""
        tags = " " + " ".join("#" + t for t in note["tags"]) if note["tags"] else ""
        print(f"{note['type']:<{width}}  {status}{note['title']}{tags}")
    return 0


def cmd_todos(brain: Brain, args) -> int:
    items = brain.scan_code()
    for item in items:
        print(f"{item['path']}:{item['line']}  {item['tag']}  {item['text']}")
    print(f"{len(items)} item(s)")
    return 0


def cmd_context(brain: Brain, args) -> int:
    pack = core.context_pack(brain.notes(), brain.project_name, _today())
    if args.stdout:
        sys.stdout.write(pack)
        return 0
    brain.dir.mkdir(parents=True, exist_ok=True)
    (brain.dir / "CONTEXT.md").write_text(pack, encoding="utf-8", newline="\n")
    print(f"Wrote {brain.dir / 'CONTEXT.md'} ({len(pack.splitlines())} lines)")
    return 0


def cmd_doctor(brain: Brain, args) -> int:
    """The walk test: can an assistant with no memory find its way from the files alone?"""
    from . import icm

    if not brain.dir.exists():
        print(f"No brain at {brain.dir}. Make one with: cairn init", file=sys.stderr)
        return 1
    if args.fix:
        written = icm.fix(brain, pointers=args.pointers)
        for line in written:
            print(f"  {line}")
        print(f"Wrote {len(written)} file(s)." if written else "Nothing to write: the entry file and the contracts are there.")
        print()
    report = icm.report(brain, _today(), shown=0 if args.all or args.json else core.DOCTOR_ITEMS)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(core.doctor_text(report))
    return 1 if report["failed"] or (args.strict and report["warned"]) else 0


def cmd_index(brain: Brain, args) -> int:
    from . import icm

    try:
        for folder in args.folders:
            print(f"Wrote brain/{icm.write_index(brain, folder)}")
    except icm.IcmError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def cmd_scaffold(brain: Brain, args) -> int:
    from . import icm

    try:
        created = icm.scaffold(brain, args.form, " ".join(args.name), [s.strip() for s in (args.stages or "").split(",")])
    except icm.IcmError as error:
        print(error, file=sys.stderr)
        return 1
    for path in created:
        if not path.endswith(".gitkeep"):
            print(f"  + {path}")
    print("Every CONTEXT.md is a starting point: write what the step reads, does and how it is checked. "
          "Then: cairn doctor")
    return 0


def _print_report(report: dict) -> None:
    labels = [
        ("pulled", "from Obsidian"),
        ("pushed", "to Obsidian"),
        ("deletedInBrain", "moved to brain/.cairn/trash (deleted in Obsidian)"),
        ("deletedInVault", "moved to the vault's .trash (deleted in Cairn)"),
    ]
    for key, label in labels:
        for path in report.get(key, []):
            print(f"  {label}: {path}")
    for conflict in report.get("conflicts", []):
        print(f"  conflict: {conflict['path']} (kept the {conflict['kept']} version; other one in {conflict['copy']})")


def cmd_obsidian(brain: Brain, args) -> int:
    from .obsidian import ObsidianSync, SyncError

    sync = ObsidianSync(brain)
    try:
        if args.unlink:
            sync.unlink()
            print("Unlinked. Notes already synced stay where they are.")
            return 0
        if args.vault:
            brain.init()
            status = sync.link(args.vault, args.folder)
            print(f"Linked {status['vault']} <-> {brain.dir / status['folder']}")
        status = sync.status()
        if not status["linked"]:
            print("No vault linked. Example: cairn obsidian ~/Documents/MyVault", file=sys.stderr)
            return 2
        while True:
            report = sync.sync(_today(), dry_run=args.dry_run)
            if args.dry_run:
                for step in report["plan"]:
                    print(f"  would {step['op']}: {step['path']}")
                print(f"{len(report['plan'])} change(s) planned, nothing written")
                return 0
            if report["changes"] or not args.watch:
                stamp = dt.datetime.now().strftime("%H:%M:%S")
                print(f"[{stamp}] synced: {report['changes']} change(s)")
                _print_report(report)
            if not args.watch:
                return 0
            time.sleep(max(args.watch, 2))
    except SyncError as error:
        print(f"Sync stopped: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0


def cmd_publish(brain: Brain, args) -> int:
    from pathlib import Path

    from . import publish

    source = Path(args.source).expanduser() if args.source else brain.dir
    if not source.is_dir():
        print(f"No folder at {source}", file=sys.stderr)
        return 2
    try:
        if args.site:
            from . import site

            folder = Path(args.site).expanduser()
            report = site.build(source, folder, args.title or "", args.url or "")
            for path in report["write"]:
                print(f"  wrote: {path}")
            for path in report["delete"]:
                print(f"  removed: {path}")
            count = report["notes"]
            print(f"Public page ready: {folder / 'index.html'} ({count} public note{'s' if count != 1 else ''}).")
            print("Open that file to see it, or put the folder on any web host to share it.")
            if not args.url:
                print("Add --url with the address it will have (e.g. https://you.github.io/page/) and a sitemap.xml is written for Google and Bing.")
            return 0
        if args.folder:
            report = publish.publish_to_folder(source, Path(args.folder).expanduser())
        else:
            if not args.to:
                print("Where to? Example: cairn publish --to YOUR-NAME/brain  (or --site FOLDER for a page you host anywhere)", file=sys.stderr)
                return 2
            http = publish.make_http(publish.find_token())
            report = publish.publish_to_github(source, args.to, http, _today(), dry_run=args.dry_run, site=not args.no_site)
    except publish.PublishError as error:
        print(f"Publish stopped: {error}", file=sys.stderr)
        return 1
    verb = "would" if args.dry_run else "did"
    for path in report["write"]:
        print(f"  {verb} write: {path}")
    for path in report["delete"]:
        print(f"  {verb} remove: {path}")
    if report.get("created"):
        print(f"  {verb} create the public repo {report['repo']}")
    if not report["write"] and not report["delete"]:
        print("Nothing to publish: the public brain is up to date.")
    elif report.get("commit"):
        print(f"Published to https://github.com/{report['repo']} ({report['commit'][:7]})")
    web = report.get("site")
    if web and web["url"]:
        state = "online" if web["live"] else "would be at" if args.dry_run else "not online yet"
        print(f"Web page, with search ({state}): {web['url']}")
    if web and web["note"]:
        print(f"  {web['note']}")
    if web and web.get("live") and not args.dry_run and not args.no_announce and (web.get("changed") or web.get("feed")):
        from . import announce

        print("  Waiting for GitHub to put the changed pages online (about a minute), then telling search engines...", flush=True)
        line = announce.summary(announce.after_publish(web))
        if line:
            print(f"  {line}")
    return 0



def _vibe_watch(brain: Brain, args) -> int:
    from . import watch

    if args.uninstall:
        print("Auto-start removed." if watch.uninstall_startup() else "Auto-start was not set up.")
        return 0
    options = {
        "opencode": not args.no_opencode,
        "vector": not args.no_vector,
        "everywhere": args.everywhere,
        "days": args.days,
        "idle_minutes": args.idle,
        "last_reply": args.last_reply,
        "laptop": not args.no_laptop,
        "github": not args.no_github,
        "github_accounts": tuple(args.github_account or ()),
        # Not tied to --no-github: every computer writes only its own note in github-usage/copy/.
        "repo_copy": not args.no_copy and not args.once,
    }
    if args.vector_process:
        options["vector_names"] = tuple(args.vector_process)
    if args.install:
        extra = [f"--every={args.every}", f"--idle={args.idle}", f"--days={args.days}"]
        extra += ["--everywhere"] if args.everywhere else []
        extra += ["--no-opencode"] if args.no_opencode else []
        extra += ["--no-vector"] if args.no_vector else []
        extra += ["--no-laptop"] if args.no_laptop else []
        extra += ["--no-github"] if args.no_github else []
        extra += ["--no-copy"] if args.no_copy else []
        extra += [f"--github-account={name}" for name in args.github_account or []]
        extra += ["--last-reply"] if args.last_reply else []
        extra += [f"--vector-process={name}" for name in args.vector_process or []]
        try:
            target = watch.install_startup(brain, extra)
        except watch.WatchError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"The watcher now starts, hidden, when you sign in: {target}")
        print("Start it now without signing out:  cairn vibe watch")
        return 0
    try:
        if args.once:
            messages = watch.pass_once(brain, **options)
            print("\n".join(messages) if messages else "No new or changed sessions.")
            return 0
        watch.watch(brain, every=args.every, **options)
    except watch.WatchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped watching.")
    return 0

def cmd_vibe(brain: Brain, args) -> int:
    from . import chatlog, vibe

    brain.init()
    if args.action in ("log", "skill", "check", "end") and not args.session and not os.environ.get("CAIRN_SESSION", "").strip():
        # Run in a chat's own folder with no session named: the chat's session, not this computer's newest.
        args.session = chatlog.live_slug(brain, Path.cwd())
    try:
        if args.action == "start":
            others = vibe.live_sessions(brain)
            # In the folder of a chat that checked itself in and has not named its work, this names that
            # session instead of opening a second one: one chat, one note.
            note = None if args.task else chatlog.adopt(brain, Path.cwd(), " ".join(args.text), args.agent or "")
            if note is not None:
                others = [other for other in others if other["path"] != note["path"]]
            else:
                note = vibe.start(brain, " ".join(args.text), task=args.task or "", agent=args.agent or "")
                chatlog.point(brain, Path.cwd(), note["path"])
            slug = note["path"].rsplit("/", 1)[-1][:-3]
            print(f"Live: brain/{note['path']}  (open Cairn > Vibe to watch it)")
            if others:
                print(f"{len(others)} other session(s) are live too. In this terminal, point every command at this one:")
                print(f"  {'$env:CAIRN_SESSION = ' + repr(slug) if os.name == 'nt' else 'export CAIRN_SESSION=' + slug}"
                      f"   (or add --session {slug})")
            _say_handed_over(brain, note["path"])
            _say_place(brain, note["path"])
            _say_limit(brain)
        elif args.action in ("log", "skill"):
            text = " ".join(args.text)
            kind = "skill" if args.action == "skill" else args.kind
            if args.progress is not None:
                if not 0 <= args.progress <= 100:
                    print("--progress takes a percentage from 0 to 100", file=sys.stderr)
                    return 2
                # The app reads "[40%] ..." as the agent's own progress and paces the time left from it.
                text = f"[{args.progress}%] {text}".strip()
            saved = vibe.log(brain, text, kind=kind, session=args.session or "")
            print("Logged.")
            _say_handed_over(brain, saved["path"])
            _say_place(brain, saved["path"])
            _say_limit(brain)
        elif args.action == "check":
            code, saved = vibe.check(brain, args.text, session_slug=args.session or "")
            print(f"{'PASS' if code == 0 else 'FAIL'} logged to the live session.")
            _say_handed_over(brain, saved["path"])
            _say_place(brain, saved["path"])
            _say_limit(brain)
            return code
        elif args.action == "end":
            note = vibe.end(brain, args.result, " ".join(args.text), session_slug=args.session or "",
                            check=args.check or "")
            print(f"Ended as {args.result}: brain/{note['path']}")
            steps = core.session_log(core.parse_note(note["text"])["body"])
            if args.result == "shipped" and not any(step["kind"] == "pass" for step in steps):
                print('No check is in this session\'s log. Next time say what was run: '
                      'cairn vibe end --result shipped --check "pass: 71 tests"')
        elif args.action == "watch":
            return _vibe_watch(brain, args)
        elif args.action == "github":
            return _vibe_github(brain, args)
        elif args.action == "hand":
            return _vibe_hand(brain, args)
        elif args.action == "rank":
            return _vibe_rank(brain, args)
        elif args.action == "limit":
            return _vibe_limit(brain, args)
        elif args.action == "device":
            from . import machine

            device = machine.device_name()
            if args.adopt:
                adopted = vibe.adopt_sessions(brain, device)
                print(f"{adopted} session(s) that named no computer now belong to {device}.")
            else:
                unnamed = sum(1 for n in vibe._notes(brain) if n["type"] == "session" and not str(n["meta"].get("machine", "")).strip())
                print(f"This computer is called {device} on its session notes. Set CAIRN_DEVICE to give it another name.")
                if unnamed:
                    print(f"{unnamed} session(s) name no computer. If they were all made here: cairn vibe device --adopt")
        else:
            print(vibe.stats_text(brain))
    except vibe.VibeError as error:
        print(error, file=sys.stderr)
        return 2
    return 0


def _vibe_github_move(brain: Brain, args, account: str) -> int:
    """`cairn vibe github move REPO --to ACCOUNT`: hand a private repo to another of your accounts, so
    its Actions minutes count there. Asks first unless --yes; GitHub then mails the new owner to confirm."""
    import datetime as dt

    from . import core, github_move, github_usage

    if len(args.text) != 2 or not args.to:
        print("Usage: cairn vibe github move REPO --to ACCOUNT [--account OWNER] [--yes]", file=sys.stderr)
        return 2
    repo, target = args.text[1], args.to.strip().lstrip("@")
    if not account:  # the owner is the main account, as this month's note names it
        path = github_usage.note_path(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m"))
        if brain.resolve(path).exists():
            account = str(core.parse_note(brain.read(path)["text"])["meta"].get("gh_account", ""))
    if not account:
        print("Say whose repo it is: --account OWNER", file=sys.stderr)
        return 2
    if not args.yes:
        if not sys.stdin.isatty():
            print("Not moving anything without a yes: add --yes.", file=sys.stderr)
            return 2
        answer = input(f"Move the private repo {account}/{repo} to {target}? GitHub mails {target} a link to confirm. [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Nothing moved.")
            return 0
    try:
        result = github_move.move(brain, repo, account, target)
    except github_move.MoveError as error:
        print(error, file=sys.stderr)
        return 1
    print(result["message"])
    return 0


def _vibe_github_copy(brain: Brain, args, account: str) -> int:
    """`cairn vibe github copy FOLDER`: keep a full copy of every repo of the accounts the GitHub CLI is
    signed in to, in FOLDER on this computer: a git mirror of each, and beside it what is not in git
    (issues, pull requests, releases and their files, the wiki, the names of the Actions secrets). The
    folder is remembered, so later runs need none; `--account NAME` copies one account only. Only what
    changed since the last run is fetched. `cairn vibe github copy everywhere` asks every other computer
    that reads this brain to keep its own copy too, and `everywhere off` stops asking."""
    from pathlib import Path

    from . import github_copy, github_usage
    from .brain import ConflictError

    chosen = github_copy.settings()
    named = " ".join(args.text[1:]).strip()
    if named.lower() in ("everywhere", "everywhere off"):
        if not chosen:
            print("Make this computer's copy first: cairn vibe github copy FOLDER", file=sys.stderr)
            return 2
        try:
            github_copy.set_everywhere(brain, named.lower() == "everywhere")
        except (ConflictError, OSError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        if named.lower() == "everywhere":
            print(f"Every other computer whose Cairn watcher reads this brain now keeps its own copy, in {github_copy.HOME_NAME} in its home folder.")
            print(github_copy.summary(Path(chosen["folder"]), github_copy.load_state(Path(chosen["folder"])), github_copy.other_copies(brain), asked=True))
        else:
            print("No other computer is asked for a copy now. The ones that already keep one go on keeping it.")
        return 0
    if not named and not chosen:
        print("Usage: cairn vibe github copy FOLDER [--account NAME]   (the folder is remembered: later runs need none)", file=sys.stderr)
        return 2
    folder = Path(named).expanduser().resolve() if named else Path(chosen["folder"])
    try:
        # one account when asked for; every signed-in one when a folder is named; else as last time
        remembered = [github_usage.account_name(account)] if account else [] if named else list(chosen.get("accounts") or [])
        names = remembered or github_copy.accounts_to_copy()
        github_copy.remember(folder, remembered)
        state = github_copy.copy(folder, names, say=print)
    except (github_copy.CopyError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    others = None
    try:
        github_copy.write_note(brain, folder, state)
        others = github_copy.other_copies(brain)
    except (ConflictError, OSError):
        pass  # the copy is made; its note is written again by the next run
    print(github_copy.summary(folder, state, others, asked=others is not None and github_copy.everywhere(brain)))
    return 1 if state["problems"] or github_copy.counts(state)["failed"] or github_copy.extras_counts(state)["failed"] else 0


def _say_handed_over(brain: Brain, session_path: str = "") -> None:
    """After a step: tell the assistant when its work goes to another computer (cairn/handover.py)."""
    from . import handover

    try:
        text = handover.notice(brain, session_path)
    except Exception:  # noqa: BLE001 - a step that is logged must never fail on this
        return
    if text:
        print("\n" + text)


def _say_limit(brain: Brain) -> None:
    """After a step: tell the assistant when this computer is over the brain's load limit, or due for a
    restart (cairn/limit.py)."""
    from . import limit

    try:
        text = limit.notice(brain)
    except Exception:  # noqa: BLE001 - a step that is logged must never fail on this
        return
    if text:
        print("\n" + text)


def _vibe_limit(brain: Brain, args) -> int:
    """`cairn vibe limit`: the load limit of this brain's computers and where each stands against it.
    `cairn vibe limit --processor 70 --minutes 45 --memory 90 --restart-hours 72` changes it, and
    `cairn vibe limit off` (or `on`) switches it."""
    from . import limit, machine

    word = " ".join(args.text).strip().lower()
    try:
        if word and word not in ("on", "off"):
            raise limit.LimitError("cairn vibe limit takes on or off, or the numbers: --processor, --minutes, --memory, --restart-hours.")
        changes = {"processor": args.processor, "minutes": args.minutes, "memory": args.memory,
                   "restart_hours": args.restart_hours, "on": {"on": True, "off": False}.get(word)}
        if any(value is not None for value in changes.values()):
            limit.set_limits(brain, **changes)
            print(f"Written to {limit.FILE}: every computer of this brain follows it from its next look.\n")
        print(limit.summary(brain, machine.device_name()))
    except limit.LimitError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _say_place(brain: Brain, session_path: str = "") -> None:
    """After a step: tell the assistant its place among the running sessions, once the user has put them
    in order (cairn/rank.py)."""
    from . import rank

    try:
        text = rank.notice(brain, session_path)
    except Exception:  # noqa: BLE001 - a step that is logged must never fail on this
        return
    if text:
        print("\n" + text)


def _vibe_rank(brain: Brain, args) -> int:
    """`cairn vibe rank`: the running sessions in the user's order, the most important first.
    `cairn vibe rank SESSION --to top|up|down|bottom|N` moves one (its name or a few words of it), and
    `cairn vibe rank --reset` forgets the order."""
    from . import rank

    wanted = " ".join(args.text).strip() or (args.session or "").strip()
    try:
        if args.reset:
            print(rank.reset(brain)["message"])
        elif wanted or args.to:
            if not wanted:
                raise rank.RankError("Which session? Give its name, or a few words of it.")
            result = rank.move(brain, wanted, args.to or "")
            print(result["message"])
            print(rank.summary(result))
        else:
            print(rank.summary(rank.status(brain)))
    except rank.RankError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _vibe_hand(brain: Brain, args) -> int:
    """`cairn vibe hand`: where the work of this computer's chats goes.
    `cairn vibe hand COMPUTER` hands the work of every chat to that computer, `cairn vibe hand here` takes
    it back. With `--session NAME` it is that one session: handed now, with a handoff written from its log."""
    from . import handoff, handover

    wanted = " ".join(args.text).strip() or (args.to or "").strip()
    session = (args.session or "").strip()
    try:
        if args.text and args.text[0].lower() == "phone":
            # `cairn vibe hand phone [COMPUTER | here] [--agent NAME]`: where a prompt from the phone is carried out.
            where = " ".join(args.text[1:]).strip()
            if where or args.agent:
                print(handover.set_phone(brain, where or None, args.agent)["message"])
            route = handover.phone(brain)
            print(f"PHONE to={route['to'] or 'here'} agent={route['agent']}")  # the phone desk reads this line
            return 0
        if session:
            if core.device_key(wanted) in handover.HERE_WORDS and wanted:
                print(handover.take_back(brain, session)["message"])
            else:
                result = handover.hand_session(brain, session, wanted, agent=args.agent or "")
                print(result["message"])
                print(f"Left for {result['to']}: brain/{result['handoff']}")
            print(handoff.deliver(brain))
            return 0
        if not wanted:
            print(handover.summary(handover.status(brain)))
            return 0
        print(handover.switch(brain, wanted)["message"])
    except handover.HandoverError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _vibe_github_push(args) -> int:
    """`cairn vibe github push-as`: which of your GitHub accounts this computer pushes as.
    `cairn vibe github push-as NAME` makes it NAME, one of the accounts the GitHub CLI is signed in to."""
    from . import github_push

    if len(args.text) > 2:
        print("Usage: cairn vibe github push-as [ACCOUNT]", file=sys.stderr)
        return 2
    if len(args.text) == 1:
        print(github_push.summary(github_push.status(fresh=True)))
        return 0
    try:
        print(github_push.switch(args.text[1].strip().lstrip("@"))["message"])
    except github_push.PushError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _vibe_github(brain: Brain, args) -> int:
    """`cairn vibe github 1801 --at 2026-11-16T14:51`: count the month's Actions minutes on from the
    figure GitHub itself shows or mails. With no number, say what the month's note holds.
    `--account NAME` is for another account you are signed in to; `move REPO --to NAME` hands a repo over;
    `push-as [NAME]` says or sets which account this computer pushes as; `copy [FOLDER]` keeps a full
    copy of every repo on this computer."""
    import datetime as dt

    from . import core, github_usage, publish

    account = (args.account or "").strip().lstrip("@")
    if args.text and args.text[0] == "move":
        return _vibe_github_move(brain, args, account)
    if args.text and args.text[0] == "push-as":
        return _vibe_github_push(args)
    if args.text and args.text[0] == "copy":
        return _vibe_github_copy(brain, args, account)
    try:
        account = github_usage.account_name(account) if account else ""
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    if not args.text:
        month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
        path = github_usage.note_path(month, account)
        if not brain.resolve(path).exists() and account:
            # Asked for by name and never read: ask GitHub now and say why when it refuses.
            try:
                print(github_usage.summary(github_usage.read_now(brain, account)))
            except publish.PublishError as error:
                print(error, file=sys.stderr)
                return 1
            return 0
        if not brain.resolve(path).exists():
            print(f"No reading for {month} yet. `cairn vibe watch` notes one every hour; `cairn vibe github <minutes>` sets GitHub's own figure.")
            return 0
        meta = core.parse_note(brain.read(path)["text"])["meta"]
        who = f" ({account})" if account else ""
        line = f"GitHub Actions {month}{who}: {meta.get('gh_used', '?')} of {meta.get('gh_limit', '?')} minutes ({meta.get('gh_pct', '?')}%), read {str(meta.get('gh_at', '')).replace('T', ' ')}."
        if meta.get("gh_anchor_used"):
            line += f" GitHub's count of {meta['gh_anchor_used']} at {str(meta.get('gh_anchor_at', '')).replace('T', ' ')}, plus {meta.get('gh_since', '0')} since."
        print(line)
        return 0
    try:
        used = int(args.text[0].replace(",", ""))
        at = dt.datetime.fromisoformat(args.at) if args.at else None
        reading = github_usage.set_anchor(brain, used, at=at, api=args.api, account=account)
    except ValueError as error:
        message = str(error)
        print(message if message.startswith(("That", "Minutes")) else "Usage: cairn vibe github 1801 [--at 2026-11-16T14:51] [--account NAME]", file=sys.stderr)
        return 2
    except publish.PublishError as error:
        print(error, file=sys.stderr)
        return 1
    print(github_usage.summary(reading))
    return 0


def cmd_feedback(brain: Brain, args) -> int:
    from . import vibe

    brain.init()
    try:
        note = vibe.add_feedback(brain, " ".join(args.text), rating=args.rating, source=args.source or "", about=args.about or "")
    except vibe.VibeError as error:
        print(error, file=sys.stderr)
        return 2
    print(f"Feedback saved: brain/{note['path']}")
    return 0


def cmd_handoff(brain: Brain, args) -> int:
    """A conversation between the computers that share this brain (cairn/handoff.py)."""
    from . import handoff

    words = list(args.text)
    extra = args.message or ""
    if args.file:
        try:
            extra = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        except OSError as error:
            print(f"Cannot read {args.file}: {error}", file=sys.stderr)
            return 2
    try:
        if args.action in ("list", "show"):
            # What another computer left a minute ago should be here before it is read.
            note = "" if args.offline else handoff.refresh(brain)
            if note:
                print(note, file=sys.stderr)
        if args.action == "list":
            print(handoff.overview(brain, args.sender or "", everything=args.all), end="")
            return 0
        if args.action == "run":
            from . import runner

            if not args.offline:
                handoff.refresh(brain)
            print("\n".join(runner.run_waiting(brain)) or "Nothing is left here for an app that Cairn can start.")
            return 0
        if args.action == "ask":
            from . import handover, runner

            if len(args.to) != 1:
                raise handoff.HandoffError('Ask one computer: --to "<computer>".')
            try:
                done, said = runner.ask(brain, " ".join(words), extra, args.to[0], args.agent or "",
                                        wait_seconds=args.wait * 60, echo=lambda line: print(line, file=sys.stderr))
            except handover.HandoverError as error:
                raise handoff.HandoffError(str(error)) from None
            print(said)
            return 0 if done else 3
        if args.action == "show":
            print(handoff.transcript(brain, handoff.find_thread(handoff.threads(brain), " ".join(words))), end="")
            return 0
        if args.action == "send":
            if not args.to:
                raise handoff.HandoffError('Who is it for? Add --to "<computer>" (several times for several), or --to all.')
            note = handoff.send(brain, " ".join(words), extra, to=args.to, sender=args.sender or "")
            for_whom = ", ".join(note["meta"]["to"])
            print(f"Left for {'every computer' if for_whom == 'all' else for_whom}: brain/{note['path']}")
            print(handoff.NEXT_SYNC if args.offline else handoff.deliver(brain))
            return 0
        says = {"reply": "note", "pickup": "picked-up", "done": "done", "close": "closed"}[args.action]
        if not words:
            raise handoff.HandoffError("Which conversation? Give its name, or a few words of it.")
        text = "\n\n".join(part for part in (" ".join(words[1:]), extra.strip()) if part)
        note = handoff.answer(brain, words[0], text, says=says, sender=args.sender or "")
        said = {"note": "Answered", "picked-up": "Picked up", "done": "Done", "closed": "Closed for every computer"}[says]
        print(f"{said}: brain/{note['path']}")
        print(handoff.NEXT_SYNC if args.offline else handoff.deliver(brain))
        return 0
    except handoff.HandoffError as error:
        print(error, file=sys.stderr)
        return 2


def cmd_serve(brain: Brain, args) -> int:
    from .server import serve

    if not brain.dir.exists():
        brain.init()
    from . import connect

    connect.auto_connect(brain)  # a new chat in the user's AI app starts with this brain as its memory
    serve(brain, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_desktop(brain: Brain, args) -> int:
    from . import desktop

    return desktop.main(["--hidden"] if args.hidden else [])


def cmd_pair(brain: Brain, args) -> int:
    """Like `opencode pair`: ask the running desktop app for a QR code and print it here."""
    import http.client

    from .desktop import PORT

    try:
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
        conn.request("POST", "/api/desktop", body=json.dumps({"action": "phone-pair"}),
                     headers={"X-Cairn": "1", "Content-Type": "application/json", "Host": f"127.0.0.1:{PORT}"})
        response = conn.getresponse()
        result = json.loads(response.read() or b"{}")
        conn.close()
    except (OSError, ValueError):
        print("Cairn isn't running. Start the desktop app (cairn desktop) and try again.", file=sys.stderr)
        return 1
    if response.status != 200:
        print(f"Couldn't make a pairing code: {result.get('error', response.status)}", file=sys.stderr)
        return 1
    try:
        import segno

        segno.make(result["url"], error="m").terminal(compact=True)
    except ImportError:
        pass  # no QR library: the link below works too
    print(f"Scan with your phone, or open: {result['url']}")
    for other in result.get("others", []):
        print(f"  other address: {other}")
    print("The code works once and expires in 5 minutes. Phone and PC need the same Wi-Fi (or Tailscale).")
    return 0


def cmd_relay(brain: Brain, args) -> int:
    """Chat from anywhere through a private GitHub repo (see cairn/relay.py)."""
    from . import relay

    try:
        if args.relay_action == "setup":
            config = relay.setup(args.repo or "", args.proxy or "", args.name or "")
            print(f"Relay ready: https://github.com/{config['repo']} (private).")
            print(f"This PC shows on your phone as \"{config['device']['name']}\".")
            print("The desktop app answers from it on its next start; or run `cairn relay run` now.")
            print(f"On your phone: open Cairn, sign in with a token that can read and write {config['repo']}, open Chat.")
            print("Another PC on the same GitHub account: run `cairn relay setup` there too; your phone lists both.")
            return 0
        if args.relay_action == "run":
            config = relay.load_config()
            relay.Relay(relay.connect(config), device=relay.device_of(config or {}), brain=brain).run()
            return 0
        config = relay.load_config()
        if not config:
            print("Relay isn't set up. Run `cairn relay setup`.")
            return 0
        device = relay.device_of(config)
        print(f"Relay: {config['repo']}")
        print(f"This PC: {device['name']} ({device['id']})")
        return 0
    except relay.RelayError as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


def cmd_widget(brain: Brain, args) -> int:
    """Cairn on the iPhone home-screen widget (see cairn/widget.py)."""
    from . import widget

    action = args.widget_action
    try:
        if action == "pair":
            if not args.code:
                print("Usage: cairn widget pair jw-...  (copy the code from https://juw12.github.io/widget/)", file=sys.stderr)
                return 2
            widget.pair(args.code)
            result = widget.publish(brain, force=True)
            print("Paired. The desktop app now sends Cairn's live sessions to the widget within seconds of a change.")
            print("Sent the first update." if result.get("sent") else f"First update not sent yet: {result.get('why')}")
            return 0
        if action == "unpair":
            print("Unpaired: nothing more is sent." if widget.unpair() else "This PC wasn't paired.")
            return 0
        if action == "send":
            result = widget.publish(brain, force=True)
            if result.get("sent"):
                print(json.dumps(result["snapshot"], ensure_ascii=False, indent=1))
                print(f"Sent ({result['count']} today).")
                return 0
            print(f"Not sent: {result.get('why')}", file=sys.stderr)
            return 1
        info = widget.status()
        if not info["code"]:
            print("Not paired. Make a code at https://juw12.github.io/widget/ and run: cairn widget pair jw-...")
            return 0
        print(f"Paired: {info['code'][:7]}…{info['code'][-4:]}")
        if info["last"]:
            print(f"Last sent: {dt.datetime.fromtimestamp(info['last']):%Y-%m-%d %H:%M:%S}")
        print(f"Sent today: {info['today']} of {info['budget']}")
        return 0
    except widget.WidgetError as error:
        print(str(error), file=sys.stderr)
        return 1


def cmd_telegram(brain: Brain, args) -> int:
    """Cairn's status in Telegram, from every computer of the brain (see cairn/telegram.py)."""
    from . import telegram

    action = args.telegram_action
    try:
        if action == "show":
            print(telegram.status_text(brain))
            return 0
        if action == "setup":
            if args.worker or args.key:
                telegram.save_worker(args.worker or telegram.load_config().get("worker", ""), args.key or "")
                print("Saved the Worker's address and key for this computer.")
            if not args.token:
                if args.worker or args.key:
                    return 0
                print("Usage: cairn telegram setup <bot token>  (make the bot with @BotFather: /newbot)", file=sys.stderr)
                return 2
            result = telegram.setup(args.token, brain, hour=args.hour)
            print(f"Connected @{result['bot']}. Open this on your phone and press Start to pair your chat:")
            print(f"  {result['link']}")
            print(f"After that it reports every day at {telegram._hour(telegram.load_config().get('hour')):02d}:00, and /status answers any time.")
            return 0
        if action == "join":
            worker = args.worker or telegram.load_config().get("worker", "")
            if not worker:
                print("Usage: cairn telegram join --worker https://cairn-telegram.<you>.workers.dev  (the address the first computer uses)", file=sys.stderr)
                return 2
            telegram.join(worker)
            result = telegram.push(brain, force=True)
            if result.get("sent"):
                print("This computer reports to the bot now.")
            else:
                print(f"Joined; not reporting yet: {result.get('why')}")
            return 0
        if action in ("add", "remove"):
            if not args.token:
                print(f"Usage: cairn telegram {action} NAME  (a computer's name, or the short one on its button)", file=sys.stderr)
                return 2
            answer = telegram.let_in(args.token, allow=action == "add")
            print(f"\"{answer['added']}\" reports to the bot from now on." if action == "add" else f"Took {answer.get('removed', args.token)} out of the report.")
            return 0
        if action == "push":
            telegram.jobs_pass(brain)  # what the chat asked of this computer, first: it should not wait for a slow reading
            result = telegram.push(brain)
            if not result.get("sent") and result.get("why") not in ("waiting", "unchanged", "not set up"):
                print(f"Not handed over: {result.get('why')}", file=sys.stderr)
                return 1
            return 0
        if action == "work":
            print(telegram.work(brain, args.token or ""))
            return 0
        if action == "allow":
            kinds = [word for word in [args.token, *args.rest] if word]
            if not kinds:
                takes = telegram.allowed()
                print("The chat may ask of this computer: " + (", ".join(takes) if takes else "nothing") + ".")
                print("Change it: cairn telegram allow ask do   (ask: questions, answered without changing anything; do: orders, after a press on Run)   or: cairn telegram allow none")
                return 0
            takes = telegram.allow(kinds)
            print("The chat may now " + (" and ".join({"ask": "ask this computer questions", "do": "have it do things"}[kind] for kind in takes) if takes else "ask nothing of this computer") + ".")
            if takes:
                print("Whoever holds the paired Telegram chat can make this computer act. Take it back with: cairn telegram allow none")
            return 0
        if action == "action":
            verb = args.token or "list"
            if verb == "add" and args.rest:
                listed = telegram.set_action(args.rest[0], args.rest[1:])
            elif verb == "remove" and args.rest:
                listed = telegram.set_action(args.rest[0], None)
            elif verb == "list":
                listed = telegram.actions()
            else:
                print("Usage: cairn telegram action add NAME -- COMMAND ...  |  cairn telegram action remove NAME  |  cairn telegram action", file=sys.stderr)
                return 2
            for name, words in sorted(listed.items()):
                print(f"  {name}: {' '.join(words)}")
            if not listed:
                print("No command is listed: /run in the chat offers nothing from this computer.")
            return 0
        if action == "profile":
            done = telegram.profile()
            said = {True: "written", False: "refused by Telegram", "kept": "kept as it was"}
            for name in ("about", "description", "commands", "menu", "photo", "buttons"):
                if name in done:
                    print(f"  {name}: {said.get(done[name], done[name])}")
            return 0
        if action == "off":
            print("Forgot the bot: nothing more is sent." if telegram.off() else "No bot was connected.")
            return 0
        if action == "say":
            if telegram.is_question(" ".join([args.token or "", *args.rest])):
                print("These words end in a question. A question is asked, so that one press on a button answers it:\n"
                      '  cairn telegram ask "..." --choice "Do it | what happens then" --choice "Leave it | what happens then"\n'
                      "Without --choice the buttons are Yes and No. Nothing was sent.", file=sys.stderr)
                return 2
            telegram.say(" ".join([args.token or "", *args.rest]), quiet=args.quiet)
            print("Said in your Telegram chat.")
            return 0
        if action == "photo":
            picture = Path(args.token or "")
            if not args.token or not picture.is_file():
                print('No such picture. cairn telegram photo FILE "words under it" --link "Name | https://..."', file=sys.stderr)
                return 2
            telegram.photo(picture.read_bytes(), " ".join(args.rest), args.link or [])
            print("Sent to your Telegram chat.")
            return 0
        if action == "file":
            sent = Path(args.token or "")
            if not args.token or not sent.is_file():
                print('No such file. cairn telegram file FILE "words under it"', file=sys.stderr)
                return 2
            telegram.file(sent.read_bytes(), sent.name, " ".join(args.rest))
            print("Sent to your Telegram chat.")
            return 0
        if action == "photos":
            if args.save:
                for path in telegram.save_photos(Path(args.save).expanduser(), id=args.id):
                    print(path)
                return 0
            found = telegram.photos()
            for entry in found:
                when = dt.datetime.fromtimestamp(entry["at"] / 1000).strftime("%Y-%m-%d %H:%M")
                print(" · ".join(part for part in (str(entry["id"]), when, entry.get("caption") or "") if part))
            if not found:
                print("No picture was sent to the bot in the last 14 days.", file=sys.stderr)
            return 0
        if action == "video":
            film = Path(args.token or "")
            if not args.token or not film.is_file():
                print('No such video. cairn telegram video FILE.mp4 "words under it" --size 1080x1920 --seconds 62', file=sys.stderr)
                return 2
            telegram.video(film.read_bytes(), " ".join(args.rest), size=args.size, seconds=args.seconds)
            print("Sent to your Telegram chat.")
            return 0
        if action == "ask":
            asked = telegram.ask(" ".join([args.token or "", *args.rest]), args.choice or [], id=args.id, idk=not args.no_idk)
            print(asked["id"])
            if not args.wait:
                print(("Asked in your Telegram chat" if asked["asked"] else "This question was open already") + f": {' | '.join(asked['choices'])}", file=sys.stderr)
                return 0
            word = telegram.wait_for(asked["id"], args.wait)
            if not word:
                print(f"No button was pressed within {args.wait} seconds. Later: cairn telegram answer {asked['id']}", file=sys.stderr)
                return telegram.NO_ANSWER_YET
            print(word)
            if word not in asked["choices"]:
                print(telegram.TYPED_NOTE, file=sys.stderr)
            return 0
        if action == "answer":
            if not args.token:
                print("Usage: cairn telegram answer ID  (the id `cairn telegram ask` printed)", file=sys.stderr)
                return 2
            word = telegram.wait_for(args.token, args.wait or 0)
            if not word:
                print("No button was pressed yet.", file=sys.stderr)
                return telegram.NO_ANSWER_YET
            print(word)
            if telegram.typed(args.token):
                print(telegram.TYPED_NOTE, file=sys.stderr)
            return 0
        if action == "answers":
            found = telegram.answers()
            for entry in found:
                first = str(entry.get("text") or "").splitlines()[0][:70] if entry.get("text") else ""
                print(f"  {entry.get('id')}: {entry.get('answer') or '(no answer yet)'}{' (typed)' if entry.get('typed') else ''}  |  {first}")
            if not found:
                print("No question is open.")
            return 0
        if action == "told":
            if not args.token:
                print("Usage: cairn telegram told ID \"what came of it\"  (without words: the question is taken back)", file=sys.stderr)
                return 2
            word = telegram.told(args.token, " ".join(args.rest))
            print(f"Closed. The answer was: {word}" if word else "Taken back: it had no answer.")
            return 0
        if action == "send":
            result = telegram.send_now(brain)
            if result.get("sent"):
                print(result["text"])
                print("\nSent to your Telegram chat.")
                return 0
            print(f"Not sent: {result.get('why')}", file=sys.stderr)
            return 1
        info = telegram.status()
        if not info["worker"]:
            print("Not set up. Deploy worker/cairn-telegram.js (see worker/README.md), then:")
            print("  cairn telegram setup --worker https://cairn-telegram.<you>.workers.dev --key <CAIRN_KEY>")
            print("  cairn telegram setup <bot token from @BotFather>")
            print("On a second computer of the same brain: cairn telegram join --worker <the same address>")
            return 0
        print(f"Worker: {info['worker']}")
        if info["own"] and not info.get("let_in"):
            code = f" (code {info['code']})" if info["code"] else ""
            print(f"This computer joined with a key of its own and waits to be let in{code}.")
            print("Press Add it in the bot's chat, or run `cairn telegram add NAME` on the computer that set the bot up.")
            return 0
        if not info["bot"]:
            print("No bot yet. Make one with @BotFather (/newbot), then: cairn telegram setup <bot token>")
            return 0
        print(f"Bot: @{info['bot']}" + ("" if info.get("paired") else "  (no chat paired yet: run setup again and open its link)"))
        print(f"Daily report: {info['hour']:02d}:00" + (f", last sent {info['sent']}" if info.get("sent") else ", none sent yet"))
        for computer in info.get("computers", []):
            heard = f"last heard {dt.datetime.fromtimestamp(computer['at'] / 1000):%Y-%m-%d %H:%M}" if computer.get("at") else "no report yet"
            print(f"  {computer.get('short', '')}: {computer.get('name', '')}, {heard}" + (" (holds the key)" if computer.get("key") else ""))
        for asking in info.get("asking", []):
            print(f"  waiting to be let in: {asking.get('name', '')} (code {asking.get('code', '')})")
        if not info.get("computers") and info.get("at"):
            print(f"Worker last heard from this computer: {dt.datetime.fromtimestamp(info['at'] / 1000):%Y-%m-%d %H:%M}")
        return 0
    except telegram.TelegramError as error:
        print(str(error), file=sys.stderr)
        return 1


def cmd_dashboards(brain: Brain, args) -> int:
    """Local dashboards on your phone from any network (see cairn/dashboards.py)."""
    from . import dashboards, relay

    action = args.dashboards_action
    try:
        if action == "add":
            if not args.page_id or not args.file:
                print("Usage: cairn dashboards add <id> <file> [--title T] [--build \"command\"] [--actions \"command\"]",
                      file=sys.stderr)
                return 2
            page = dashboards.add_page(args.page_id, args.file, args.title or "", args.build or "", args.cwd or "",
                                       args.actions or "")
            print(f"Added {page['title']} ({page['id']}): {page['file']}")
            if page.get("actions"):
                print("Its buttons work from the phone once the worker runs: `cairn dashboards schedule` (or `cairn dashboards actions`).")
            return 0
        if action == "remove":
            print("Removed." if dashboards.remove_page(args.page_id or "") else "No dashboard with that id.")
            return 0
        if action == "publish":
            result, entries = dashboards.publish(force=args.force)
            for entry in entries:
                note = f"  ({entry['error']})" if entry.get("error") else ""
                print(f"{entry['title']}: {entry.get('updated', 'no page')}{note}")
            print("Published to your phone." if result == "published" else "Nothing new to publish.")
            return 0
        if action == "schedule":
            name = dashboards.schedule(args.minutes)
            print(f"Task \"{name}\" publishes every {args.minutes} minutes.")
            if any(page.get("actions") for page in dashboards.load_pages()):
                print(f"Task \"{dashboards.schedule_actions()}\" runs the buttons pressed on the phone.")
            return 0
        if action == "actions":
            try:
                dashboards.run_actions()
            except KeyboardInterrupt:
                pass
            return 0
        if action == "link":
            url, repo = dashboards.phone_link()
            try:
                import segno

                segno.make(url, error="m").terminal(compact=True)
            except ImportError:
                pass
            print(f"Scan with your phone (reads {repo}; works from any network).")
            print("This code carries this PC's GitHub sign-in: show it only to your own devices.")
            return 0
        pages = dashboards.load_pages()
        if not pages:
            print("No dashboards yet. Add one with `cairn dashboards add <id> <file>`.")
        for page in pages:
            build = f"  build: {' '.join(page['build'])}" if page.get("build") else ""
            actions = f"  actions: {' '.join(page['actions'])}" if page.get("actions") else ""
            print(f"{page['id']}: {page['title']} <- {page['file']}{build}{actions}")
        return 0
    except (relay.RelayError, ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cairn",
        description="A second brain that lives inside your repo.",
    )
    parser.add_argument("--version", action="version", version=f"cairn {__version__}")
    parser.add_argument("--root", default=".", help="project folder (default: current folder)")
    parser.add_argument("--brain", default=None, help="brain folder, relative to --root (default: brain/)")
    sub = parser.add_subparsers(dest="command")

    serve_parser = sub.add_parser("serve", help="open the app (default)")
    serve_parser.add_argument("--port", type=int, default=4777)
    serve_parser.add_argument("--no-browser", action="store_true")
    desktop_parser = sub.add_parser("desktop", help="open Cairn as a desktop app (own window, lives in the tray)")
    desktop_parser.add_argument("--hidden", action="store_true", help="start in the tray")
    sub.add_parser("pair", help="pair a phone: show a QR code to watch Cairn from your phone (desktop app must run)")
    relay_parser = sub.add_parser(
        "relay",
        help="chat from your phone anywhere, through a private GitHub repo",
        description="setup: create (or join) the private relay repo and name this PC | run: answer chats in this terminal | status",
    )
    relay_parser.add_argument("relay_action", nargs="?", choices=["setup", "run", "status"], default="status")
    relay_parser.add_argument("--repo", help="owner/name of the relay repo (default: <you>/cairn-relay)")
    relay_parser.add_argument("--proxy", help="HTTP proxy for GitHub, e.g. http://proxy:80")
    relay_parser.add_argument("--name", help='how this PC shows on your phone, e.g. "Work laptop" (default: computer name)')
    dash_parser = sub.add_parser(
        "dashboards",
        help="see local dashboards (HTML pages on this PC) live on your phone, from any network",
        description="list | add <id> <file> | remove <id> | publish | schedule | link (QR for the phone) | "
                    "actions (run what buttons on the phone ask for)",
    )
    dash_parser.add_argument("dashboards_action", nargs="?", default="list",
                             choices=["list", "add", "remove", "publish", "schedule", "link", "actions"])
    dash_parser.add_argument("page_id", nargs="?")
    dash_parser.add_argument("file", nargs="?")
    dash_parser.add_argument("--title", help="name on the phone tab (default: from the id)")
    dash_parser.add_argument("--build", help='command that rebuilds the page first, e.g. "python make_page.py"')
    dash_parser.add_argument("--cwd", help="folder the build command runs in")
    dash_parser.add_argument("--actions", help='command that runs a button pressed on the phone; it gets the button\'s '
                                               'name as its one argument and must refuse names it does not know')
    dash_parser.add_argument("--force", action="store_true", help="publish even if nothing changed")
    dash_parser.add_argument("--minutes", type=int, default=5, help="schedule: how often to publish (default 5)")
    widget_parser = sub.add_parser(
        "widget",
        help="show live vibe sessions on the iPhone home-screen widget (with PocketDex, Haru, Cozy Island)",
        description="pair <code> | send | status | unpair. Make the code at https://juw12.github.io/widget/",
    )
    widget_parser.add_argument("widget_action", nargs="?", default="status", choices=["pair", "send", "status", "unpair"])
    widget_parser.add_argument("code", nargs="?")
    telegram_parser = sub.add_parser(
        "telegram",
        help="a Telegram bot that reports Cairn's status from every computer, once a day and on /status",
        description="setup <bot token> | join --worker URL | add NAME | remove NAME | show | push | send | profile | allow ask do | "
                    "action add NAME -- COMMAND | say \"...\" | photo FILE \"...\" --link \"Name | https://...\" | photos --save DIR | file FILE \"...\" | ask \"...\" --choice A --choice B | answer ID | answers | told ID \"...\" | status | off. "
                    "The bot runs on worker/cairn-telegram.js.",
    )
    telegram_parser.add_argument("telegram_action", nargs="?", default="status",
                                 choices=["setup", "join", "add", "remove", "show", "push", "send", "profile", "allow", "action", "work",
                                          "say", "photo", "photos", "file", "video", "ask", "answer", "answers", "told", "status", "off"])
    telegram_parser.add_argument("token", nargs="?", help="setup: the bot token @BotFather gave you; add, remove: the computer's name; "
                                                           "allow: ask, do or none; action: add, remove or nothing to list")
    telegram_parser.add_argument("rest", nargs="*", help="allow: more of ask, do; action add NAME -- COMMAND ...")
    telegram_parser.add_argument("--worker", default="", help="setup, join: the Worker's address, https://cairn-telegram.<you>.workers.dev")
    telegram_parser.add_argument("--size", default="", help="video: its width and height, 1080x1920")
    telegram_parser.add_argument("--seconds", type=int, default=0, help="video: how long it is")
    telegram_parser.add_argument("--key", default="", help="setup: the CAIRN_KEY secret the Worker was deployed with")
    telegram_parser.add_argument("--hour", type=int, default=None, help="setup: hour of the daily report, 0-23 (default 21)")
    telegram_parser.add_argument("--choice", action="append", help="ask: the word on a button (up to 28 characters), once for each button. "
                                      "\"Word | what pressing it does\" also says that under the question. None given: Yes and No")
    telegram_parser.add_argument("--id", default="", help="ask: a name for the question (a-z, 0-9, -); without it one is made of the words")
    telegram_parser.add_argument("--wait", type=int, default=0, help="ask, answer: wait this many seconds for a press on a button")
    telegram_parser.add_argument("--no-idk", action="store_true", help="ask: leave out the button \"idk, you decide\"")
    telegram_parser.add_argument("--quiet", action="store_true", help="say: the phone does not ring")
    telegram_parser.add_argument("--link", action="append", help="photo: a button that opens a page, \"Name | https://...\", once for each")
    telegram_parser.add_argument("--save", default="", metavar="DIR", help="photos: the folder to put them in (--id: only that one)")
    sub.add_parser("init", help="create the brain/ folder layout")
    add_parser = sub.add_parser("add", help='capture: cairn add "todo: ship v1 #release"')
    add_parser.add_argument("text", nargs="+")
    log_parser = sub.add_parser(
        "log",
        help='daily log: cairn log "fixed the GPX bug" (no text: show today)',
        description="Add a timestamped line to today's journal page, or show it. Prefixes work like the app: "
        "todo:, idea:, decision: and note: create that note and log a link to it.",
    )
    log_parser.add_argument("text", nargs="*")
    log_parser.add_argument("--day", help="YYYY-MM-DD, today or yesterday (default: today)")
    log_parser.add_argument("--days", type=int, default=1, help="show the last N days")
    list_parser = sub.add_parser("list", help="list notes")
    list_parser.add_argument("--type", choices=core.TYPES)
    list_parser.add_argument("--status")
    sub.add_parser("todos", help="list TODO/FIXME comments in the code")
    context_parser = sub.add_parser("context", help="write brain/CONTEXT.md for teammates and AI assistants")
    context_parser.add_argument("--stdout", action="store_true", help="print instead of writing the file")
    doctor_parser = sub.add_parser(
        "doctor",
        help="walk the brain as an assistant with no memory would: entry file, brief size, links, numbers, "
             "old open items, contracts. Exit 1 when something is in its way",
    )
    doctor_parser.add_argument("--fix", action="store_true", help="first write what Cairn can write: AGENTS.md and a CONTEXT.md in each folder of notes (a file that exists is left alone)")
    doctor_parser.add_argument("--pointers", action="store_true", help="with --fix: also CLAUDE.md and GEMINI.md, one line each that points at AGENTS.md")
    doctor_parser.add_argument("--all", action="store_true", help="list every place of a finding, not the first five")
    doctor_parser.add_argument("--strict", action="store_true", help="exit 1 on anything to tidy as well")
    doctor_parser.add_argument("--json", action="store_true", help="print the report as JSON, with every place of a finding")
    index_parser = sub.add_parser("index", help="write FOLDER/_index.md: how many notes, by status and month, and the newest by name")
    index_parser.add_argument("folders", nargs="+", metavar="FOLDER")
    scaffold_parser = sub.add_parser(
        "scaffold",
        help='make a workspace an assistant can walk: cairn scaffold pipeline "Podcast" --stages "research,script,production"',
    )
    scaffold_parser.add_argument("form", choices=["pipeline", "library", "map"], help="pipeline: the same steps each run; library: records of one kind; map: what a repo or vault holds and what a change moves")
    scaffold_parser.add_argument("name", nargs="+")
    scaffold_parser.add_argument("--stages", help="pipeline: the steps in order, separated by commas")
    obsidian_parser = sub.add_parser(
        "obsidian",
        help="import an Obsidian vault and keep it in sync both ways",
        description="Mirror an Obsidian vault into brain/<folder>/ and keep both in sync. The first run imports "
        "everything; later runs copy whatever changed on either side. Deletes go to a trash folder, never away.",
    )
    obsidian_parser.add_argument("vault", nargs="?", help="vault folder (only needed the first time)")
    obsidian_parser.add_argument("--folder", default="obsidian", help="folder inside the brain (default: obsidian; '' = whole brain)")
    obsidian_parser.add_argument("--watch", type=float, default=0, metavar="SECONDS", help="keep syncing every N seconds")
    obsidian_parser.add_argument("--dry-run", action="store_true", help="show what would change")
    obsidian_parser.add_argument("--unlink", action="store_true", help="stop syncing (keeps the notes)")
    publish_parser = sub.add_parser(
        "publish",
        help="copy notes marked publish: true to your public brain repo",
        description="Copy every note whose frontmatter says publish: true to brain/ in a public GitHub repo, in one "
        "commit, and tag it cairn-brain. Nothing else leaves your brain. Links to private notes become plain text. "
        "The same commit puts those notes in docs/ as a web page with a search box and a sitemap, served by "
        "GitHub Pages at https://OWNER.github.io/REPO/ (--no-site leaves that out).",
    )
    publish_parser.add_argument("--to", metavar="OWNER/REPO", help="public repo (created if missing), e.g. you/brain")
    publish_parser.add_argument("--source", help="folder to publish from (default: the brain; can be an Obsidian vault)")
    publish_parser.add_argument("--folder", help="write into this local clone instead of using the GitHub API")
    publish_parser.add_argument("--site", metavar="FOLDER", help="build a public web page (plain HTML, no GitHub needed) into this folder")
    publish_parser.add_argument("--title", help="--site: the name shown at the top of the page, e.g. your name")
    publish_parser.add_argument("--url", metavar="ADDRESS", help="--site: the web address the folder will have; adds a sitemap.xml and each page's own address for search engines")
    publish_parser.add_argument("--no-site", action="store_true", help="--to: publish the notes only, without the web page in docs/")
    publish_parser.add_argument("--no-announce", action="store_true", help="--to: do not tell search engines (IndexNow, Google's feed hub) which pages changed")
    publish_parser.add_argument("--dry-run", action="store_true", help="show what would change")
    vibe_parser = sub.add_parser(
        "vibe",
        help="track a coding session live: start, log, check, end, status (and github: the month's Actions minutes, and which account this computer pushes as; hand: let another computer do the work of this computer's chats; rank: put the running sessions in your order of importance)",
        description="Live progress for AI-assisted coding, kept in brain/sessions/. Tell your assistant to run "
        "`cairn vibe log` after each step and `cairn vibe check -- <tests>` to record results; the app shows it as it happens.",
    )
    vibe_parser.add_argument("action", choices=["start", "log", "skill", "check", "end", "status", "watch", "github", "device", "hand", "rank", "limit"])
    vibe_parser.add_argument("text", nargs="*", help="goal / log text / end summary; for check, the command after --")
    vibe_parser.add_argument("--kind", default="note", choices=core.LOG_KINDS, help="log: note, prompt, pass, fail, commit, skill (a text starting with /refine, /council... is a skill)")
    vibe_parser.add_argument("--progress", type=int, metavar="PCT", help="log: how far along the work is (0-100); the Vibe page shows it as the live bar and paces the time left from it")
    vibe_parser.add_argument("--task", help="start: link a task, e.g. ship-v1")
    vibe_parser.add_argument("--agent", help="start: who is coding, e.g. claude, copilot, cursor; hand: the AI app that does it there (vector, opencode)")
    vibe_parser.add_argument("--session", help="which live session to write to (default: $CAIRN_SESSION, else the newest one of this computer)")
    vibe_parser.add_argument("--result", default="shipped", choices=["shipped", "partial", "dropped"], help="end: the outcome")
    vibe_parser.add_argument("--check", metavar="TEXT", help='end: what was run to know the work is right and what it said, e.g. "pass: 71 tests" or "fail: 2 tests"; logged before the end')
    vibe_parser.add_argument("--once", action="store_true", help="watch: one pass, then exit")
    vibe_parser.add_argument("--every", type=int, default=60, help="watch: seconds between passes (default 60)")
    vibe_parser.add_argument("--idle", type=int, default=30, help="watch: minutes without activity before a session ends (default 30)")
    vibe_parser.add_argument("--days", type=int, default=14, help="watch: how far back to pick up OpenCode sessions (default 14; 0 for everything). The first pass on a computer always takes everything OpenCode still has")
    vibe_parser.add_argument("--adopt", action="store_true", help="device: put this computer's name on every session that names none (run once, on the computer they were made on)")
    vibe_parser.add_argument("--everywhere", action="store_true", help="watch: OpenCode sessions from every folder, not just this repo")
    vibe_parser.add_argument("--last-reply", action="store_true", help="watch: also copy the closing reply of a finished OpenCode turn into its note (one short line), so you can read how it ended from your phone; off by default because notes sync")
    vibe_parser.add_argument("--no-opencode", action="store_true", help="watch: skip OpenCode")
    vibe_parser.add_argument("--no-vector", action="store_true", help="watch: skip Vector detection")
    vibe_parser.add_argument("--no-laptop", action="store_true", help="watch: do not note this computer's load and its day's use (screen time, CPU, memory) in machines/")
    vibe_parser.add_argument("--no-github", action="store_true", help="watch: do not note the month's GitHub Actions minutes in github-usage/")
    vibe_parser.add_argument("--no-copy", action="store_true", help="watch: do not keep this computer's copy of your repos up to date (see github copy)")
    vibe_parser.add_argument("--github-account", action="append", metavar="NAME", help="watch: also note the Actions minutes of this other account the GitHub CLI is signed in to, in github-usage/NAME/ (repeat for more)")
    vibe_parser.add_argument("--account", metavar="NAME", help="github: the figure of another account you are signed in to; with move, the account that owns the repo")
    vibe_parser.add_argument("--to", metavar="NAME", help="github move REPO: the account of yours that takes the private repo, so its minutes count there; rank SESSION: where it goes (top, up, down, bottom, or a number)")
    vibe_parser.add_argument("--reset", action="store_true", help="rank: forget the order, so the running sessions are listed as they started")
    vibe_parser.add_argument("--processor", type=int, metavar="PCT", help="limit: the processor's average use in percent a computer may reach over --minutes (default 75)")
    vibe_parser.add_argument("--minutes", type=int, metavar="N", help="limit: the stretch that average is taken over (default 60)")
    vibe_parser.add_argument("--memory", type=int, metavar="PCT", help="limit: memory in use in percent that may not stay for 15 minutes (default 90)")
    vibe_parser.add_argument("--restart-hours", type=int, metavar="N", help="limit: a computer that is over the limit and has been up this many hours is due for a restart (default 72; 0: never said)")
    vibe_parser.add_argument("--yes", action="store_true", help="github move: do not ask first")
    vibe_parser.add_argument("--at", metavar="WHEN", help="github: when GitHub showed that figure, e.g. 2026-11-16T14:51 (default: now)")
    vibe_parser.add_argument("--api", type=int, metavar="MINUTES", help="github: what the billing rows summed to at that moment, for a figure that is not fresh")
    vibe_parser.add_argument("--vector-process", action="append", help="watch: process name(s) that mean Vector is open (default Vector.exe)")
    vibe_parser.add_argument("--install", action="store_true", help="watch: start the watcher when you sign in to Windows")
    vibe_parser.add_argument("--uninstall", action="store_true", help="watch: stop starting it at sign-in")
    mcp_parser = sub.add_parser(
        "mcp",
        help="let AI assistants (Claude, Cursor, Copilot, OpenCode) read and write the brain over MCP",
        description="Model Context Protocol server on stdio. Point your assistant at it with the snippet from --print-config.",
    )
    mcp_parser.add_argument("--read-only", action="store_true", help="leave out the tools that write")
    mcp_parser.add_argument("--print-config", action="store_true", help="print the config to paste into MCP clients, then exit")
    cloud_parser = sub.add_parser(
        "cloud",
        help="a second copy of the brain (and your repos) in a cloud drive, locked on this computer first",
        description="status (default) | setup [--repos] | sync [--repos | --brain-only] | auto on|off | repos on|off | "
        "window | key [--show] | off. Off until `cairn cloud setup` has run on this computer: it needs git, 7-Zip, "
        "Google Chrome and one sign-in to the drive (TeraBox) by you. Every archive is locked with a key that stays here.",
    )
    cloud_parser.add_argument("action", nargs="?", default="status",
                              choices=["status", "setup", "sync", "auto", "repos", "window", "key", "off"])
    cloud_parser.add_argument("word", nargs="?", default="", help="auto, repos: on or off")
    cloud_parser.add_argument("--repos", action="store_true", help="setup, sync: every GitHub repo of yours too")
    cloud_parser.add_argument("--brain-only", action="store_true", help="sync: the brain only, this once")
    cloud_parser.add_argument("--owner", default="", help="setup: whose repos (default: the account the GitHub CLI is signed in to)")
    cloud_parser.add_argument("--show", action="store_true", help="key: print it")
    connect_parser = sub.add_parser(
        "connect",
        help="make this brain the memory of the AI apps on this computer (Vector by itself; others by name)",
        description="Puts the cairn-memory skill where the app reads skills, so a new chat searches the brain "
        "before answering and saves what must be remembered. Cairn does this for Vector each time it opens. "
        "Apps: vector, claude, opencode, codex (none named: every one that is installed).",
    )
    connect_parser.add_argument("apps", nargs="*", metavar="app", help="vector, claude, opencode, codex")
    connect_parser.add_argument("--status", action="store_true", help="show what is connected; change nothing")
    connect_parser.add_argument("--remove", action="store_true", help="take the skill out again (only where Cairn put it)")
    connect_parser.add_argument("--write-folder", metavar="FOLDER", default=None,
                                help="this computer saves memory only in this folder of the brain, e.g. devices/laptop ('' to undo)")
    connect_parser.add_argument("--cloud", metavar="OWNER/REPO", default="",
                                help="the brain is on GitHub and this computer has no folder of it: read and save there")
    connect_parser.add_argument("--on", action="store_true", help="connect Vector by itself when Cairn opens (the default)")
    connect_parser.add_argument("--off", action="store_true", help="stop connecting by itself")
    precedent_parser = sub.add_parser(
        "precedent",
        help="give a goal once; get what you also asked for after similar goals (your own history)",
        description="brief GOAL | learn | log GOAL DELIVERED [CORRECTION] | queue TEXT [--auto] | next | init | install",
    )
    precedent_parser.add_argument("action", choices=["brief", "learn", "log", "queue", "next", "init", "install"])
    precedent_parser.add_argument("text", nargs="*", help="the goal / the queue item / for log: goal, delivered, correction")
    precedent_parser.add_argument("--auto", action="store_true", help="queue: safe to run unattended")
    precedent_parser.add_argument("--needs-me", action="store_true", help="queue: waiting on you (credential, payment, sending)")
    precedent_parser.add_argument("--k", type=int, default=5, help="brief: how many precedents")
    precedent_parser.add_argument("--import-skill", default="", help="init: a standalone precedent skill folder to move in")
    precedent_parser.add_argument("--queue-file", default="", help="init: an old Queue.md whose open items become #queue tasks")
    precedent_parser.add_argument("--agent-app", default="", help="init: the old Precedent Agent app folder (job history)")
    task_parser = sub.add_parser(
        "task",
        help="open tasks: list them, close one with what proves it, or write where it stands",
        description='list | done NAME "what proves it" | note NAME "where it stands" | open NAME "why it is not done after all"',
    )
    task_parser.add_argument("action", nargs="?", default="list", choices=["list", "done", "note", "open"])
    task_parser.add_argument("name", nargs="?", default="", help="the task's file name; its beginning is enough when only one begins so")
    task_parser.add_argument("words", nargs="*")
    autopilot_parser = sub.add_parser(
        "autopilot",
        help="run your coding agent round after round on a goal, then on #queue #auto tasks",
        description="status | on | off | add GOAL | run | set KEY=VALUE ...",
    )
    autopilot_parser.add_argument("action", nargs="?", default="status", choices=["status", "on", "off", "add", "run", "set"])
    autopilot_parser.add_argument("text", nargs="*")
    autopilot_parser.add_argument("--workdir", default="", help="add: where the agent works (default: a new folder per goal)")
    pro_parser = sub.add_parser(
        "pro",
        help="Cairn Pro: the key (your GitHub name as a sponsor) that lets the autopilot take more than the one free goal",
        description="status | activate KEY | remove",
    )
    pro_parser.add_argument("action", nargs="?", default="status", choices=["status", "activate", "remove"])
    pro_parser.add_argument("key", nargs="?", default="")
    handoff_parser = sub.add_parser(
        "handoff",
        help="leave a message for your other computers, and see what they left for this one",
        description=(
            "A conversation between the computers that share this brain. "
            "list (default) | send TITLE --to COMPUTER | show THREAD | reply THREAD TEXT | pickup THREAD [TEXT] | "
            "done THREAD [TEXT] | close THREAD [TEXT]. THREAD is a conversation's name or a few words of it. "
            "done finishes this computer's part; close ends the conversation for every computer. A message leaves at once "
            "where the brain is set up for it (git config cairn.sync auto, or a sync command of your own), else with the next sync."
        ),
    )
    handoff_parser.add_argument("action", nargs="?", default="list", choices=["list", "send", "show", "reply", "pickup", "done", "close", "ask", "run"])
    handoff_parser.add_argument("--agent", default="", metavar="NAME",
                                help="ask TITLE --to COMPUTER: the AI app that does it there, started by Cairn (opencode). "
                                     "ask waits for the answer and prints it; run starts what was left here that way")
    handoff_parser.add_argument("--wait", type=float, default=50, metavar="MINUTES", help="ask: how long to wait for the answer (default 50)")
    handoff_parser.add_argument("text", nargs="*", help="send: the title. Others: the conversation, then what to say")
    handoff_parser.add_argument("--to", action="append", default=[], metavar="COMPUTER",
                                help='send: who it is for, a name or a few words of it; repeat for several; "all" for every computer')
    handoff_parser.add_argument("-m", "--message", default="", help="the longer text under the title")
    handoff_parser.add_argument("--file", default="", metavar="PATH", help='read the longer text from a file ("-": standard input)')
    handoff_parser.add_argument("--from", dest="sender", default="", metavar="COMPUTER",
                                help="which computer is speaking (default: this one, or $CAIRN_DEVICE)")
    handoff_parser.add_argument("--all", action="store_true", help="list: also what is between other computers, and what is settled")
    handoff_parser.add_argument("--offline", action="store_true", help="do not sync before reading or after writing")
    feedback_parser = sub.add_parser("feedback", help='record feedback: cairn feedback "toggle is hard to find" --rating 3')
    feedback_parser.add_argument("text", nargs="+")
    feedback_parser.add_argument("--rating", type=int, choices=range(1, 6), metavar="1-5")
    feedback_parser.add_argument("--from", dest="source", help="who said it")
    feedback_parser.add_argument("--about", help="session or note it is about (default: the latest session)")
    return parser


def cmd_connect(brain: Brain, args) -> int:
    from . import connect

    try:
        if args.on or args.off:
            connect.set_auto(args.on)
            print("Cairn connects Vector by itself when it opens." if args.on
                  else "Cairn no longer connects an AI app by itself. `cairn connect` still does it when asked.")
            if not args.apps and args.write_folder is None and not args.remove:
                return 0
        if args.cloud:
            brain = connect.RemoteBrain(args.cloud)
        if args.write_folder is not None:
            folder = connect.set_write_folder(brain, args.write_folder)
            print(f"On this computer, memory is written only in {folder}/ of this brain." if folder
                  else "On this computer, memory goes in the brain's usual folders.")
        if args.status:
            rows = connect.status(brain)
        elif args.remove:
            rows = connect.disconnect(args.apps)
        else:
            if not args.cloud and not brain.dir.is_dir():
                print(f"No brain at {brain.dir}. Run `cairn init` first, or name one on GitHub: "
                      "cairn connect --cloud owner/repo", file=sys.stderr)
                return 1
            rows = connect.connect(brain, args.apps)
    except (connect.ConnectError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    for row in rows:
        print(connect.describe(row))
    return 0


def cmd_cloud(brain: Brain, args) -> int:
    from . import cloud_backup

    action, word = args.action, (args.word or "").lower()
    try:
        if action == "setup":
            return 0 if cloud_backup.setup(repos=args.repos, owner=args.owner) else 2
        if action == "sync":
            repos = True if args.repos else False if args.brain_only else None
            print(cloud_backup.sync(brain, repos)["message"])
            return 0
        if action == "window":
            cloud_backup.send("window", log=lambda line: None)
            print("The TeraBox window is open. Sign in there and close it when you are in.")
            return 0
        if action == "key":
            found = cloud_backup.read_key()
            print(found if found and args.show else f"The key is in {cloud_backup.key_place()}." if found
                  else "No key yet. `cairn cloud setup` makes one.")
            return 0
        if action in ("auto", "repos"):
            if word not in ("on", "off"):
                print(f"cairn cloud {action} on|off", file=sys.stderr)
                return 1
            if action == "repos" and word == "on" and not cloud_backup.settings().get("owner"):
                print("Whose repos? Run: cairn cloud setup --repos", file=sys.stderr)
                return 1
            cloud_backup.change(**{action: word == "on"})
        elif action == "off":
            cloud_backup.change(set_up=False)
        print(cloud_backup.summary(cloud_backup.status()))
        return 0
    except cloud_backup.CloudError as error:
        print(str(error), file=sys.stderr)
        return 1


def cmd_mcp(brain: Brain, args) -> int:
    from . import mcp

    if args.print_config:
        print(mcp.client_config(brain, args.read_only))
        return 0
    return mcp.serve(brain, args.read_only)


def cmd_precedent(brain: Brain, args) -> int:
    from . import precedent

    text = " ".join(args.text).strip()
    if args.action == "brief":
        if precedent.library_age_days() is None:
            print("(No precedent library yet: `cairn precedent learn` builds it from your history.)\n")
        print(precedent.brief(brain, text, args.k))
        return 0
    if args.action == "learn":
        report = precedent.learn(brain)
        print(f"Learned {report['precedents']} past goals from {report['prompts']} prompts, "
              f"{report['updates']} shipped notes, {report['lessons']} lessons -> {report['folder']}")
        return 0
    if args.action == "log":
        if not args.text:
            print('Usage: cairn precedent log "goal" "what you delivered" ["correction"]', file=sys.stderr)
            return 2
        parts = list(args.text) + ["", ""]
        precedent.log_lesson(parts[0], parts[1], parts[2])
        print("Logged.")
        return 0
    if args.action == "queue":
        if not text:
            for item in precedent.queue_items(brain):
                flags = (" #auto" if item["auto"] else "") + (" #needs-me" if item["needs_me"] else "")
                print(f"[{item['status']}] {item['title']}{flags}  (brain/{item['path']})")
            return 0
        note = precedent.queue_add(brain, text, auto=args.auto, needs_me=args.needs_me)
        print(f"Queued: brain/{note['path']}")
        return 0
    if args.action == "next":
        item = precedent.queue_next(brain, auto_only=args.auto)
        if not item:
            print("The queue is empty.")
            return 0
        print(f"{item['text']}\n(brain/{item['path']})")
        return 0
    if args.action == "init":
        report = {}
        # Import first, so a profile moved in from the old skill wins over the blank template.
        if args.import_skill or args.queue_file:
            report = precedent.import_legacy(
                brain, Path(args.import_skill) if args.import_skill else None,
                Path(args.queue_file) if args.queue_file else None)
        path, created = precedent.ensure_profile(brain)
        if args.agent_app:
            from . import autopilot

            report["jobs"] = autopilot.import_legacy_jobs(Path(args.agent_app))
        print(f"Profile: brain/{path}" + (" (moved in)" if report.get("profile") else " (created; fill it in)" if created else ""))
        if report:
            print("Moved in: " + ", ".join(f"{key} {value}" for key, value in report.items()))
        return 0
    if args.action == "install":
        written = precedent.install_commands(brain)
        print("\n".join(f"Wrote {path}" for path in written) or "No agent command folders found (Claude Code, OpenCode, Codex).")
        return 0
    return 2


def cmd_pro(brain: Brain, args) -> int:
    from . import pro

    try:
        if args.action == "activate":
            pro.activate(args.key)
        elif args.action == "remove":
            pro.remove()
            print("Key removed from this computer. The sponsorship itself is managed on GitHub.")
    except pro.ProError as error:
        print(error, file=sys.stderr)
        return 1
    state = pro.status()
    if state["active"]:
        print(f"Cairn Pro is on (key {state['key']}, checked {state['checked']}). The autopilot takes any number of goals.")
    elif state["trial_left"]:
        print(f"Cairn Pro is off. Your first autopilot goal is free; after that: {state['price']}.\n{state['checkout']}\n{state['checkout_year']}")
    else:
        print(
            f"Cairn Pro is off and the free goal is used. {state['price']}:\n{state['checkout']}\n{state['checkout_year']}\n"
            "Then: cairn pro activate <your GitHub name>"
        )
    if state["waiting"]:
        print(f"The name {state['key']} is kept here and is not on the list yet. A new sponsorship shows up within a day.")
    return 0


def cmd_task(brain: Brain, args) -> int:
    from . import tasks

    if args.action == "list":
        for note in tasks.open_tasks(brain.notes(), dt.date.today().isoformat()):
            print(f"{note['touched'] or 'no date':<10}  {note['status']:<5}  {note['slug']}  {note['title'][:90]}")
        return 0
    status = {"done": "done", "open": "todo", "note": ""}[args.action]
    try:
        saved = tasks.write(brain, args.name, " ".join(args.words), status)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    said = {"done": "Closed", "open": "Open again", "note": "Noted in"}[args.action]
    print(f"{said}: {saved['path']}")
    return 0


def cmd_autopilot(brain: Brain, args) -> int:
    from . import autopilot

    text = " ".join(args.text).strip()
    if args.action == "on":
        autopilot.update_settings({"enabled": True})
        print("Autopilot on. It runs inside `cairn serve` / the desktop app, or here with `cairn autopilot run`.")
        return 0
    if args.action == "off":
        autopilot.update_settings({"enabled": False})
        print("Autopilot off. A round already running finishes first.")
        return 0
    if args.action == "add":
        if not text:
            print('Usage: cairn autopilot add "goal"', file=sys.stderr)
            return 2
        try:
            job = autopilot.new_goal(text, args.workdir)
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
        print(f"Queued job {job['id']}: {job['goal']}\nWorking folder: {job['workdir']}")
        return 0
    if args.action == "set":
        changes = dict(pair.split("=", 1) for pair in args.text if "=" in pair)
        for key, value in list(changes.items()):
            if value.lower() in ("true", "false", "on", "off"):
                changes[key] = value.lower() in ("true", "on")
        print(json.dumps(autopilot.update_settings(changes), indent=2))
        return 0
    if args.action == "run":
        autopilot.update_settings({"enabled": True})
        worker = autopilot.Autopilot(brain)
        worker.start()
        print("Autopilot running (Ctrl+C to stop).")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            worker.shutdown()
        return 0
    state = autopilot.state()
    config = state["settings"]
    print(f"Autopilot: {'on' if config['enabled'] else 'off'}, engine {config['engine']}"
          + ("" if state["engine_found"] else " (not found on PATH)"))
    for job in state["jobs"][:10]:
        print(f"  [{job['status']}] {job['goal'][:90]}  ({job['rounds']} rounds)")
    queued = precedent_queue_count(brain)
    print(f"Queue: {queued} #auto task(s) waiting." if queued else "Queue: no #auto tasks waiting.")
    return 0


def precedent_queue_count(brain: Brain) -> int:
    from . import precedent

    return sum(1 for item in precedent.queue_items(brain) if item["auto"] and not item["needs_me"])


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    brain = Brain(args.root, args.brain)
    commands = {
        "init": cmd_init,
        "add": cmd_add,
        "log": cmd_log,
        "list": cmd_list,
        "todos": cmd_todos,
        "context": cmd_context,
        "doctor": cmd_doctor,
        "index": cmd_index,
        "scaffold": cmd_scaffold,
        "obsidian": cmd_obsidian,
        "publish": cmd_publish,
        "vibe": cmd_vibe,
        "feedback": cmd_feedback,
        "handoff": cmd_handoff,
        "mcp": cmd_mcp,
        "connect": cmd_connect,
        "cloud": cmd_cloud,
        "precedent": cmd_precedent,
        "task": cmd_task,
        "autopilot": cmd_autopilot,
        "pro": cmd_pro,
        "serve": cmd_serve,
        "desktop": cmd_desktop,
        "pair": cmd_pair,
        "relay": cmd_relay,
        "dashboards": cmd_dashboards,
        "widget": cmd_widget,
        "telegram": cmd_telegram,
        None: cmd_serve,
    }
    if args.command is None:
        args.port = 4777
        args.no_browser = False
    return commands[args.command](brain, args)
