"""Folder structure an assistant can walk: the entry file, a contract per folder, the forms and their check.

The method is ICM (Interpretable Context Methodology, Van Clief & McDermott, arXiv:2603.16021, MIT): a small
entry file that only routes, one CONTEXT.md per working folder that names its inputs, process, outputs and
check, and a walk test that an assistant with no memory must pass from the files alone. `core.doctor` holds
the part of that test the web app can run too; this file holds what needs the disk.

Everything written here is the same on every computer (no counts, no dates), so two computers that share a
brain never write two versions of it. The one file that changes with the notes, a folder's `_index.md`, is
written only when asked for.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from . import core
from .brain import Brain

GENERATED = "<!-- Written by Cairn. Remove this line and Cairn leaves the file alone. -->"
POINTERS = {"CLAUDE.md": "@AGENTS.md\n", "GEMINI.md": "@./AGENTS.md\n"}
FORMS = ("pipeline", "library", "map")
INDEX_SHOWN = 40
OTHER_FOLDERS = 30


class IcmError(ValueError):
    pass


# ------------------------------------------------------------------ contracts of a brain's own folders

# folder: (job, one job, inputs, process steps, header fields, check)
SHELVES = {
    "ideas": (
        "half-formed thoughts worth keeping",
        "one file per idea.",
        'A capture: `cairn add "idea: what if ..."`, the capture box of the app, or a new file here.',
        ["One idea per file; the title says the idea.",
         "Status moves raw, exploring, ready, parked.",
         "An idea that is ready becomes a task or a decision, and links to it."],
        "title, type: idea, status, tags, created",
        "A person reads the ideas on exploring and ready: each is still wanted, or is parked.",
    ),
    "tasks": (
        "things to do",
        "one file per thing to do.",
        'A capture: `cairn add "todo: ship v1 #release"`, the board of the app, or a new file here.',
        ["One task per file; the title says the outcome, not the activity.",
         "Status moves todo, doing, done. One task is on doing at a time for each person or assistant.",
         "A task nobody will do is deleted, not left on todo."],
        "title, type: task, status, tags, created",
        "`cairn doctor`: no task has been on todo for more than 60 days.",
    ),
    "decisions": (
        "what was decided, and why",
        "one file per decision.",
        'A capture: `cairn add "decide: use SQLite"`, or a new file here.',
        ["One decision per file, named with the next free number: 0042-use-sqlite.md.",
         "Four parts: Context, Options, Decision, Consequences.",
         "Status moves proposed, accepted, superseded. An accepted decision is a rule for everyone who works here.",
         "A decision is not rewritten. A new one supersedes it and links to it."],
        "title, type: decision, status, tags, created",
        "`cairn doctor`: no number names two decisions, and none has waited on proposed for more than 30 days.",
    ),
    "notes": (
        "reference material: research, architecture, how something works",
        "one file per subject.",
        'A capture: `cairn add "note: how the sync works"`, or a new file here.',
        ["One subject per note; the first heading names it.",
         "A fact has one home. Where it is needed again, link to it with [[the file name]].",
         "A note that is no longer true is corrected or deleted, not kept beside a newer one."],
        "title, type: note, tags, created",
        "`cairn doctor`: no two notes share a title, and every link leads to a note.",
    ),
    "journal": (
        "one page per day",
        "what happened, in the order it happened.",
        'A line: `cairn log "merged the sync fix"`, or the log box of the app.',
        ["One file per day, named for the day: 2026-11-05.md.",
         "Lines go under the Log heading as `- 14:02 text`.",
         "A page is not rewritten on a later day."],
        "none needed; the file name is the day",
        "A person reads yesterday's page: anything still open on it becomes a task.",
    ),
    "sessions": (
        "the work sessions of AI assistants",
        "one file per session: the goal, the steps, how it ended.",
        'A session: `cairn vibe start "the goal"`, the memory skill of an AI app, or the watcher.',
        ["Steps go under the Log heading as `- 14:02 note: what was done`.",
         "A check that was run is a step of its own: pass or fail, with what was run.",
         "A session ends as shipped, partial, dropped or done."],
        "title, type: session, status, started, ended, agent, machine",
        'The session names its check before it ends as shipped: `cairn vibe end --result shipped --check "pass: '
        'what was run"`. `cairn doctor` counts the ones that did not.',
    ),
    "feedback": (
        "what users said about the product",
        "one file per thing a user said.",
        'A capture: `cairn feedback "the toggle is hard to find" --rating 3`.',
        ["One remark per file, in the user's words.",
         "Status moves new, planned, addressed, wontfix.",
         "Feedback that leads to work links to the task."],
        "title, type: feedback, status, rating, created",
        "A person reads the feedback on new: each gets planned, addressed or wontfix.",
    ),
}


def contract_text(title: str, job: str, inputs: list[str], process: list[str], outputs: list[str], check: str) -> str:
    lines = ["---", "type: contract", "---", f"# {title}", "", f"One job: {job}", "", "## Inputs"]
    lines += [f"- {item}" for item in inputs]
    lines += ["", "## Process"]
    lines += [f"{number}. {step}" for number, step in enumerate(process, 1)]
    lines += ["", "## Outputs"]
    lines += [f"- {item}" for item in outputs]
    lines += ["", "## Check", check]
    return "\n".join(lines) + "\n"


def shelf_contract(folder: str) -> str:
    title, job, source, process, header, check = SHELVES[folder]
    return contract_text(f"{folder}: {title}", job, [source], process,
                         [f"A Markdown file in this folder. Header: {header}."], check)


# ------------------------------------------------------------------ the entry file


def agents_text(brain: Brain) -> str:
    """AGENTS.md: where things are, and nothing else. It routes; the notes hold the content."""
    present = sorted(p.name for p in brain.dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    rows = [f"| `{folder}/` | {SHELVES[folder][0]} | `{folder}/CONTEXT.md` |" for folder in SHELVES if folder in present]
    others = [name for name in present if name not in SHELVES]
    lines = [
        "# Where things are in this brain",
        "",
        GENERATED,
        "",
        "This folder is a Cairn brain: plain Markdown notes with a small header (title, type, status, tags),",
        "linked with [[file name]]. This file only says where things are. What the notes say is in the notes.",
        "",
        "## Start here",
        "",
        "1. Read `CONTEXT.md` at the top when it is there. It is the brief: what is being done now, what is next,",
        "   the decisions in force. `cairn context` writes it from the notes, so it changes with them, and it is",
        "   never longer than one step should load. This file does not change with the notes.",
        "2. A decision with status accepted is a rule. Follow it, or supersede it with a new decision.",
        "3. Find a note by searching, not by listing a folder: `cairn list --type task --status todo`, the Cairn",
        "   MCP server, or the memory skill of your AI app.",
        "4. Before writing in a folder, read its `CONTEXT.md`: what goes there, how it is made, how it is checked.",
        "",
        "## Where things live",
        "",
        "| Folder | What it holds | Its rules |",
        "|---|---|---|",
        *rows,
    ]
    if others:
        shown = ", ".join(f"`{name}/`" for name in others[:OTHER_FOLDERS])
        rest = len(others) - OTHER_FOLDERS
        lines += ["", f"Other folders: {shown}{f' and {rest} more' if rest > 0 else ''}.",
                  "A folder with a `CONTEXT.md` says there what it is for. For one without, nothing here can say:",
                  "search it, or read its newest note."]
    lines += [
        "",
        "## Is the brain in order?",
        "",
        "`cairn doctor` walks it as an assistant with no memory would and names what is in the way.",
    ]
    return "\n".join(lines) + "\n"


def fix(brain: Brain, pointers: bool = False) -> list[str]:
    """Write what the walk test finds missing and Cairn can write: the entry file and the folder contracts.
    A file a person wrote is never changed."""
    done = []
    brain.dir.mkdir(parents=True, exist_ok=True)
    for folder in SHELVES:
        target = brain.dir / folder / "CONTEXT.md"
        if (brain.dir / folder).is_dir() and not target.exists():
            target.write_text(shelf_contract(folder), encoding="utf-8", newline="\n")
            done.append(f"+ {folder}/CONTEXT.md")
    entry, text = brain.dir / "AGENTS.md", agents_text(brain)
    if not entry.exists():
        entry.write_text(text, encoding="utf-8", newline="\n")
        done.append("+ AGENTS.md")
    else:
        current = entry.read_text(encoding="utf-8")
        if GENERATED in current and current != text:
            entry.write_text(text, encoding="utf-8", newline="\n")
            done.append("~ AGENTS.md")
    if pointers:
        for name, body in POINTERS.items():
            if not (brain.dir / name).exists():
                (brain.dir / name).write_text(body, encoding="utf-8", newline="\n")
                done.append(f"+ {name}")
    return done


# ------------------------------------------------------------------ a shelf's index


def _note_day(note: dict) -> str:
    for key in ("created", "started"):
        value = note["meta"].get(key)
        if isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value):
            return value[:10]
    match = re.match(r"\d{4}-\d{2}-\d{2}", note["slug"])
    return match.group(0) if match else ""


def index_text(folder: str, notes: list[dict]) -> str:
    """One screen about a folder of notes: how many, of which status, by month, and the newest by name."""
    statuses: dict[str, int] = {}
    months: dict[str, int] = {}
    for note in notes:
        statuses[note["status"] or "no status"] = statuses.get(note["status"] or "no status", 0) + 1
        month = _note_day(note)[:7] or "no date"
        months[month] = months.get(month, 0) + 1
    newest = sorted(notes, key=lambda n: (_note_day(n), n["path"]), reverse=True)[:INDEX_SHOWN]
    prefix = folder.rstrip("/") + "/"
    lines = [
        "---", "type: index", "---", f"# {folder}: index", "",
        f"Written by `cairn index {folder}`. Write it again instead of editing it.", "",
        f"{len(notes):,} notes. " + ", ".join(f"{count:,} {status}" for status, count in sorted(statuses.items())) + ".",
        "", "## By month", "",
        *[f"- {month}: {count:,}" for month, count in sorted(months.items(), reverse=True)],
        "", f"## Newest {len(newest)}", "",
    ]
    for note in newest:
        link = quote(note["path"][len(prefix):])
        status = f" ({note['status']})" if note["status"] else ""
        lines.append(f"- [{core._clip(note['title'], 100).replace('[', '(').replace(']', ')')}]({link}){status}")
    return "\n".join(lines) + "\n"


def write_index(brain: Brain, folder: str) -> str:
    folder = folder.strip("/").replace("\\", "/")
    if not folder or not (brain.dir / folder).is_dir():
        raise IcmError(f"No folder {folder!r} in the brain.")
    notes = [n for n in brain.notes() if n["path"].startswith(folder + "/")]
    (brain.dir / folder / "_index.md").write_text(index_text(folder, notes), encoding="utf-8", newline="\n")
    return f"{folder}/_index.md ({len(notes):,} notes)"


# ------------------------------------------------------------------ the forms


def _stage_contract(number: int, name: str, previous: str, last: bool) -> str:
    source = (f"Working (this run): `../{previous}/output/`" if previous
              else "Working (this run): what the person gives for this run. Say where it is put.")
    return contract_text(
        f"{number:02d}_{name}: say in a few words what this step does",
        "one step. If it does two things, make it two folders.",
        [source, "Reference (every run): `../../_shared/rules.md`"],
        ["If an input is missing or empty, stop and say which.",
         "Do the step. What must hold every run is in the reference files, not repeated here."],
        ["One plain file in `output/` that a person can open, edit and save."],
        ("A person opens the file in output/ and says pass or fail. " if last else
         "A person opens the file in output/ and edits it; the next step reads whatever is there. ")
        + "A check that is a script or a model writes `output/check.md`, first line `pass` or `fail: why`. "
          "A fail stops the run here.",
    )


def _files(form: str, name: str, stages: list[str]) -> dict[str, str]:
    if form == "pipeline":
        folders = [f"{number:02d}_{core.slugify(stage)}" for number, stage in enumerate(stages, 1)]
        rows = "\n".join(f"| `stages/{folder}/` | its `CONTEXT.md` | `stages/{folder}/output/` |" for folder in folders)
        out = {
            "CONTEXT.md": (
                f"---\ntype: contract\n---\n# {name}: a pipeline\n\n"
                "One job: the same steps run again with new input, and one result leaves at the end.\n\n"
                "## Inputs\n- Reference (every run): `_shared/rules.md`\n\n"
                "## Process\n1. Work the stages in the order of their numbers. One stage at a time: read its "
                "`CONTEXT.md`, its inputs, nothing else.\n2. A stage is done when its check passes. "
                "Where the run stands is what is in the output folders: `cairn doctor` reads it.\n\n"
                f"| Stage | What it does | Its output |\n|---|---|---|\n{rows}\n\n"
                f"## Outputs\n- The file in `stages/{folders[-1]}/output/`.\n\n"
                "## Check\nThe last stage's check.\n"
            ),
            "_shared/rules.md": (
                f"# {name}: what holds every run\n\nThe voice, the rules, the format: what stays the same when "
                "the input changes. Stages name this file under Inputs as a reference; they do not repeat it.\n"
            ),
        }
        for number, folder in enumerate(folders, 1):
            previous = folders[number - 2] if number > 1 else ""
            out[f"stages/{folder}/CONTEXT.md"] = _stage_contract(number, folder[3:], previous, number == len(folders))
            out[f"stages/{folder}/output/.gitkeep"] = ""
        return out
    if form == "library":
        return {
            "CONTEXT.md": contract_text(
                f"{name}: a library of records",
                "records of one kind (a person, a client, a session) that are made, grow and are looked up.",
                ["Reference (every run): `_templates/record.md`"],
                ["A new record is a copy of the template, never a blank page: the template is the shape.",
                 "A record says its own status in its header. Status is kept nowhere else.",
                 "Write `cairn index` for the records folder when a list is needed; never keep one by hand."],
                ["A file in `records/`, named in lower case with dashes."],
                "`cairn doctor`: every record has a header and no two share a title. A person re-stamps a "
                "record that drifted from the template.",
            ),
            "_templates/record.md": (
                "---\ntitle: \ntype: note\nstatus: briefed\ntags: []\n---\n# Name of the record\n\n"
                "## What it is\n\n## Where it stands\n\n## History\n"
            ),
            "records/.gitkeep": "",
        }
    return {
        "CONTEXT.md": contract_text(
            f"{name}: a map of a body of work",
            "say what the things in a repo or a vault are, how they move, and what else moves when one is changed. "
            "The tree it describes stays the truth; the map cites it and never becomes a second spec.",
            ["Reference (every run): `_templates/object.md`", "Reference (every run): `_templates/process.md`"],
            ["Nouns first: one card in `objects/` per thing, copied from the template, citing the files it lives in.",
             "Mark each card live (in force), leftover (still there, no longer the main path) or ghost (named, "
             "not wired). Work only against live.",
             "Verbs after the nouns exist: one card in `processes/` per real movement, linking the objects it touches.",
             "`effects/` is the index a change starts from: for each kind of change, the cards to open first."],
            ["Cards in `objects/` and `processes/`, and the lists in `effects/`."],
            "Pick a change someone might make. From this file, at most two more reads must reach every card it "
            "touches. `cairn doctor` checks that the links between the cards lead somewhere.",
        ),
        "_templates/object.md": (
            "---\ntitle: \ntype: note\nstatus: live\ntags: [object]\n---\n# Name (and the name it has in the files)\n\n"
            "## What it is\n\n## Where it lives\n\n## What changes with it\n"
        ),
        "_templates/process.md": (
            "---\ntitle: \ntype: note\nstatus: live\ntags: [process]\n---\n# Verb and object\n\n"
            "## What starts it\n\n## Steps\n\n## Objects it touches\n"
        ),
        "objects/.gitkeep": "",
        "processes/.gitkeep": "",
        "effects/.gitkeep": "",
    }


def scaffold(brain: Brain, form: str, name: str, stages: list[str] | None = None) -> list[str]:
    """Make a workspace of one of the forms inside the brain. Nothing that exists is touched."""
    name = name.strip().strip("/")
    if form not in FORMS:
        raise IcmError(f"Form must be one of {', '.join(FORMS)}.")
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise IcmError("Give the workspace a name: one folder, no slashes.")
    stages = [stage.strip() for stage in (stages or []) if stage.strip()]
    if form == "pipeline" and not stages:
        raise IcmError('A pipeline needs its steps, in order: --stages "research,script,production". '
                       "Use the places where the work is stopped and checked today.")
    root = brain.dir / name
    if root.exists():
        raise IcmError(f"{name}/ is already there. Nothing was written.")
    created = []
    for relative, text in _files(form, name, stages).items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        created.append(f"{name}/{relative}")
    return created


# ------------------------------------------------------------------ the walk over the contracts

_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.M)
_TICKED_RE = re.compile(r"`([^`\n]+)`")
_STAGE_RE = re.compile(r"^(.*)/stages/(\d{2}_[^/]+)/CONTEXT\.md$")


def _is_path(token: str) -> bool:
    return not re.search(r"\s", token) and not token.startswith("-") and ("/" in token or token.endswith(".md"))


def _contract_problems(brain: Brain, path: str, body: str) -> list[str]:
    problems = []
    headings = [heading.lower() for heading in _SECTION_RE.findall(body)]
    for wanted in ("inputs", "process", "outputs", "check"):
        if headings.count(wanted) != 1:
            problems.append(f"{path}: needs one '## {wanted.capitalize()}' section, has {headings.count(wanted)}")
    section = re.search(r"^##\s+Inputs\s*$(.*?)(?=^##\s|\Z)", body, re.M | re.S | re.I)
    folder = (brain.dir / path).parent
    for line in (section.group(1).splitlines() if section else []):
        for token in _TICKED_RE.findall(line):
            if not _is_path(token):
                continue
            found = [base / token for base in (folder, brain.dir) if (base / token).exists()]
            reference = line.strip().lower().lstrip("-* ").startswith("reference")
            if not found and (reference or not any((base / token).parent.is_dir() for base in (folder, brain.dir))):
                problems.append(f"{path}: input `{token}` is not there")
    return problems


def _stage_state(folder: Path) -> str:
    output = folder / "output"
    made = sorted(p.name for p in output.iterdir() if p.is_file() and p.name not in (".gitkeep", "check.md")) \
        if output.is_dir() else []
    verdict = ""
    if (output / "check.md").is_file():
        lines = (output / "check.md").read_text(encoding="utf-8", errors="replace").strip().splitlines()
        verdict = lines[0].strip() if lines else ""
    if verdict.lower().startswith("fail"):
        return f"stopped ({core._clip(verdict, 80)})"
    if verdict.lower().startswith("pass"):
        return "passed"
    return "made, waits for its check" if made else "empty"


def walk(brain: Brain, shown: int = core.DOCTOR_ITEMS, files: list[dict] | None = None) -> dict:
    """The contracts in the brain: does each name its inputs, process, outputs and one check, and are its
    inputs there? Plus where each pipeline stands, read from its output folders."""
    problems, stopped, runs = [], [], {}
    contracts = 0
    for item in brain.files() if files is None else files:
        if not item["path"].endswith("CONTEXT.md"):
            continue
        parsed = core.parse_note(item["text"])
        if parsed["meta"].get("type") != "contract":
            continue
        contracts += 1
        problems += _contract_problems(brain, item["path"], parsed["body"])
        stage = _STAGE_RE.match(item["path"])
        if stage:
            state = _stage_state((brain.dir / item["path"]).parent)
            runs.setdefault(stage.group(1), []).append(f"{stage.group(2)} {state}")
            if state.startswith("stopped"):
                stopped.append(f"{stage.group(1)}: {stage.group(2)} {state}")
    count = len(problems) or len(stopped)
    return {
        "id": "contracts-hold",
        "title": "Contracts",
        "state": "fail" if problems else "warn" if stopped else "pass",
        "count": count,
        "detail": (f"{core._many(len(problems), 'thing in the contracts does', 'things in the contracts do')} "
                   "not hold: a step would start without knowing what to read or how it is checked." if problems
                   else f"{core._many(len(stopped), 'pipeline stage', 'pipeline stages')} stopped at a failed check."
                   if stopped
                   else f"{core._many(contracts, 'contract names its', 'contracts name their')} inputs, process, "
                        "outputs and check." if contracts else "There are no contracts yet."),
        "fix": ("Give the contract the section it lacks, or put the input where it says." if problems
                else "Read the check.md of the stage, fix its output and run its check again." if stopped else ""),
        "items": (problems or stopped)[:shown] if shown else (problems or stopped),
        "more": max(0, count - shown) if shown else 0,
        "runs": [f"{name}: " + "; ".join(states) for name, states in sorted(runs.items())],
    }


def report(brain: Brain, today: str, shown: int = core.DOCTOR_ITEMS) -> dict:
    """`core.doctor` plus the walk over the contracts on disk. `shown` = 0 lists every place of a finding."""
    files = brain.files()  # read once: a big brain is slow to walk three times
    every = (core.note_from_file(item["path"], item["text"], item["mtime"]) for item in files
             if item["path"].endswith(".md") and item["path"] not in core.SPECIAL_FILES)
    notes = [note for note in every if not core.is_catalog(note)]
    result = core.doctor(notes, [item["path"] for item in files], today, shown)
    extra = walk(brain, shown, files)
    result["checks"].append(extra)
    states = [check["state"] for check in result["checks"]]
    result.update(total=len(states), passed=states.count("pass"), warned=states.count("warn"),
                  failed=states.count("fail"), runs=extra["runs"])
    return result
