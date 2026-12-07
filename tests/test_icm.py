"""The walk test (`cairn doctor`), the brief that keeps its size, the entry file, contracts and forms."""

import contextlib
import datetime as dt
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cairn import core, icm, mcp, vibe
from cairn.brain import Brain
from cairn.cli import main

TODAY = "2026-12-07"


def note(note_type: str, title: str, status: str = "", created: str = "", body: str = "", **more) -> str:
    meta = {"title": title, "type": note_type}
    if status:
        meta["status"] = status
    if created:
        meta["created"] = created
    meta.update(more)
    return core.serialize_note(meta, body)


SESSION_LOG = "## Goal\nship it\n\n## Log\n- 09:00 start: ship it\n{step}- 10:00 end: shipped\n"

# A brain with one of everything the walk test looks for. test_parity.py runs it through the web app too.
MESSY = {
    "decisions/0001-use-sqlite.md": note("decision", "Use SQLite", "accepted", "2026-11-01"),
    "decisions/0001-use-postgres.md": note("decision", "Use Postgres", "proposed", "2026-10-01"),
    "decisions/0002-ship-weekly.md": note("decision", "Ship weekly", "proposed", "2026-12-01"),
    "tasks/old.md": note("task", "Write the importer", "todo", "2026-09-01",
                         "See [[use-sqlite]], [[missing-note]] and ![[diagram.png]].\n"),
    "tasks/fresh.md": note("task", "Ship v1", "todo", "2026-12-01"),
    "notes/a.md": note("note", "How sync works", created="2026-11-02", body="First home.\n"),
    "notes/b.md": note("note", "How Sync Works", created="2026-11-03", body="Second home.\n"),
    "notes/bare.md": "Just text, no header.\n",
    "notes/empty.md": "",
    "notes/_archive/old.md": "An old log that links to [[gone]].\n",
    "journal/2026-12-06.md": "## Log\n- 09:00 merged the fix\n",
    "sessions/2026-12-06-unchecked.md": note(
        "session", "Unchecked work", "shipped", body=SESSION_LOG.format(step=""), ended="2026-12-06T10:00"),
    "sessions/2026-12-06-checked.md": note(
        "session", "Checked work", "shipped", body=SESSION_LOG.format(step="- 09:50 pass: 12 tests\n"),
        ended="2026-12-06T10:00"),
    "sessions/2026-11-01-long-ago.md": note(
        "session", "Long ago", "shipped", body=SESSION_LOG.format(step=""), ended="2026-11-01T10:00"),
}


def big_brain() -> dict:
    """More open items than any brief should print: 300 tasks, 80 rules, 150 open questions, long titles."""
    files = {}
    for number in range(300):
        day = f"2026-{1 + number // 28:02d}-{1 + number % 28:02d}"
        files[f"tasks/task-{number:03d}.md"] = note(
            "task", f"Task {number:03d} \U0001F680 " + "with a title that goes on and on " * 6, "todo", day,
            "The first line of the body, which the short form of a bullet leaves out.\n")
    for number in range(80):
        files[f"decisions/{number + 1:04d}-rule.md"] = note(
            "decision", f"Rule {number:03d} " + "that everyone follows " * 8, "accepted", f"2026-10-{1 + number % 28:02d}")
    for number in range(150):
        files[f"decisions/{number + 101:04d}-question.md"] = note(
            "decision", f"Question {number:03d} " + "nobody answered yet " * 8, "proposed", f"2026-11-{1 + number % 28:02d}")
    return files


def notes_of(files: dict) -> list[dict]:
    return [core.note_from_file(path, text, 0) for path, text in files.items()]


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.report = core.doctor(notes_of(MESSY), list(MESSY), TODAY)
        self.checks = {check["id"]: check for check in self.report["checks"]}

    def test_names_what_is_in_an_assistants_way(self):
        states = {check_id: (check["state"], check["count"]) for check_id, check in self.checks.items()}
        self.assertEqual(states, {
            "entry": ("fail", 1),
            "brief": ("pass", 0),
            "numbers": ("fail", 1),
            "contracts": ("warn", 5),
            "links": ("warn", 1),
            "stale": ("warn", 2),
            "headers": ("warn", 1),
            "empty": ("warn", 1),
            "doubles": ("warn", 1),
            "unchecked": ("warn", 1),
        })
        self.assertEqual((self.report["total"], self.report["passed"], self.report["warned"], self.report["failed"]),
                         (10, 1, 7, 2))

    def test_each_finding_says_where_and_how_to_fix(self):
        # Which file keeps the number (the older one), what the other is renamed to, and how many links follow.
        self.assertEqual(self.checks["numbers"]["items"], [
            "decisions/0001: keep 0001-use-postgres; rename 0001-use-sqlite to start with 0003 (1 link leads to it)"])
        self.assertEqual(self.checks["links"]["items"], ["tasks/old.md: [[missing-note]]"])  # not the picture, not _archive
        self.assertEqual(self.checks["stale"]["items"], [
            "2026-09-01: Write the importer (tasks/old.md)",
            "2026-10-01: Use Postgres (decisions/0001-use-postgres.md)",
        ])
        self.assertEqual(self.checks["headers"]["items"], ["notes/ 1"])
        self.assertEqual(self.checks["empty"]["items"], ["notes/empty.md"])
        self.assertEqual(self.checks["doubles"]["items"],
                         ["note: how-sync-works: notes/a.md (0 links), notes/b.md (0 links)"])
        self.assertEqual(self.checks["unchecked"]["items"], ["Unchecked work (sessions/2026-12-06-unchecked.md)"])
        self.assertEqual(self.checks["contracts"]["items"],
                         ["tasks/ (--fix)", "decisions/ (--fix)", "notes/ (--fix)", "journal/ (--fix)", "sessions/ (--fix)"])
        for check in self.report["checks"]:
            self.assertEqual(bool(check["fix"]), check["state"] != "pass", check["id"])
            self.assertTrue(check["detail"])
        # One of a thing reads as one.
        self.assertEqual(self.checks["links"]["detail"], "1 link points at a note that is not there.")
        self.assertEqual(self.checks["numbers"]["detail"],
                         "1 decision number is used by more than one file, so a number names two decisions.")
        self.assertEqual(self.checks["stale"]["detail"],
                         "1 decision has waited more than 30 days for a yes or no. 1 task has been on todo for more "
                         "than 60 days. Every assistant reads an open item as still wanted.")

    def test_a_number_in_double_brackets_is_named_as_not_a_link(self):
        files = {"notes/lab.md": note("note", "Lab", body="Ran n in [[1e6/1e7/1e8]] and [[2e6]]; see [[the plan]] and `[[3e6]]`.\n")}
        links = next(c for c in core.doctor(notes_of(files), list(files), TODAY)["checks"] if c["id"] == "links")
        self.assertEqual(links["items"], [
            "notes/lab.md: [[1e6/1e7/1e8]] (a number or a formula, not a link: put it in backticks)",
            "notes/lab.md: [[2e6]] (a number or a formula, not a link: put it in backticks)",
            "notes/lab.md: [[the plan]]",
        ])

    def test_a_folder_of_twenty_notes_is_asked_for_its_contract(self):
        files = {"AGENTS.md": "# Where\n"}
        files.update({f"Update Log/{number:02d}.md": note("note", f"Log {number}") for number in range(20)})
        files.update({f"Lingua/{number}.md": note("note", f"Lingua {number}") for number in range(3)})
        notes = [n for n in notes_of(files) if not core.is_catalog(n)]
        contracts = next(c for c in core.doctor(notes, list(files), TODAY)["checks"] if c["id"] == "contracts")
        self.assertEqual((contracts["state"], contracts["items"]), ("warn", ["Update Log/ (20 notes)"]))
        files["Update Log/CONTEXT.md"] = icm.contract_text("Update Log: what shipped", "one note per release.", ["x"], ["y"], ["z"], "c")
        notes = [n for n in notes_of(files) if not core.is_catalog(n)]
        contracts = next(c for c in core.doctor(notes, list(files), TODAY)["checks"] if c["id"] == "contracts")
        self.assertEqual(contracts["state"], "pass")

    def test_a_long_list_shows_five_and_counts_the_rest(self):
        files = {f"tasks/t{number}.md": note("task", f"T{number}", "todo", "2026-12-01", "[[nowhere]]\n") for number in range(8)}
        links = next(c for c in core.doctor(notes_of(files), list(files), TODAY)["checks"] if c["id"] == "links")
        self.assertEqual((links["count"], len(links["items"]), links["more"]), (8, 5, 3))
        self.assertIn("and 3 more: cairn doctor --all",
                      core.doctor_text({"checks": [links], "total": 1, "passed": 0, "warned": 1, "failed": 0}))
        everything = next(c for c in core.doctor(notes_of(files), list(files), TODAY, 0)["checks"] if c["id"] == "links")
        self.assertEqual((len(everything["items"]), everything["more"]), (8, 0))

    def test_a_brief_over_the_limit_is_in_the_way(self):
        original = core.DOCTOR_TOKENS
        core.DOCTOR_TOKENS = 10
        try:
            brief = next(c for c in core.doctor(notes_of(MESSY), list(MESSY), TODAY)["checks"] if c["id"] == "brief")
        finally:
            core.DOCTOR_TOKENS = original
        self.assertEqual(brief["state"], "fail")


    def test_a_link_to_a_contract_is_not_broken(self):
        files = {
            "AGENTS.md": "# Where things are\n",
            "tasks/CONTEXT.md": icm.shelf_contract("tasks"),
            "tasks/ship.md": note("task", "Ship v1", "todo", "2026-12-01", "See [[tasks/CONTEXT]] and [[CONTEXT]].\n"),
        }
        notes = [n for n in notes_of(files) if not core.is_catalog(n)]
        report = core.doctor(notes, list(files), TODAY)
        self.assertEqual((report["passed"], report["total"]), (10, 10), core.doctor_text(report))


class BriefTests(unittest.TestCase):
    def test_a_big_brain_still_fits_one_step(self):
        notes = notes_of(big_brain())
        pack = core.context_pack(notes, "big", TODAY)
        self.assertLessEqual(len(pack), core.CONTEXT_BUDGET)
        self.assertLessEqual(len(pack) / 4, core.DOCTOR_TOKENS)
        self.assertIn("300 tasks", pack)
        # The newest are the ones shown, by title only, and the rest are counted with the way to list them.
        self.assertIn("**Task 299", pack)
        self.assertNotIn("**Task 000", pack)
        self.assertNotIn("The first line of the body", pack)
        self.assertRegex(pack, r"- and 2\d\d more, older than these: `cairn list --type task`")
        for heading in ("## Up next", "## Decisions in force", "## Open questions (proposed decisions)"):
            self.assertIn(heading, pack)

    def test_the_rules_are_the_last_to_be_shortened(self):
        files = big_brain()
        for number in range(80):  # rules short enough that all 80 fit beside shortened lists
            files[f"decisions/{number + 1:04d}-rule.md"] = note("decision", f"Rule {number:03d}", "accepted", "2026-10-01")
        pack = core.context_pack(notes_of(files), "big", TODAY)
        self.assertLessEqual(len(pack), core.CONTEXT_BUDGET)
        rules = pack.split("## Decisions in force")[1].split("## Open questions")[0]
        self.assertEqual(rules.count("- **Rule"), 80)  # every decision in force is there
        self.assertNotIn("more, older than these", rules)
        self.assertIn("more, older than these: `cairn list --type task`", pack)  # the tasks gave way instead
        # With no room for them either, the rules are counted like the rest: the size holds.
        tight = core.context_pack(notes_of(files), "big", TODAY, budget=700)
        self.assertLessEqual(len(tight), 700)
        self.assertIn("- 300 in all: `cairn list --type task`", tight)  # the tasks went first, down to a count
        self.assertIn("- and 79 more, older than these: `cairn list --type decision`", tight)

    def test_a_small_brain_is_printed_in_full(self):
        files = {
            "tasks/ship.md": note("task", "Ship v1", "todo", "2026-12-01", "Cut the release.\n", tags=["release"]),
            "decisions/0001-use-sqlite.md": note("decision", "Use SQLite", "accepted", "2026-11-01", "It is one file.\n"),
        }
        pack = core.context_pack(notes_of(files), "small", TODAY)
        self.assertIn("- **Ship v1** `#release` (tasks/ship.md): Cut the release.", pack)
        self.assertIn("- **Use SQLite** (decisions/0001-use-sqlite.md): It is one file.", pack)
        self.assertNotIn("more, older than these", pack)

    def test_with_no_room_left_a_list_becomes_its_count(self):
        pack = core.context_pack(notes_of(big_brain()), "big", TODAY, budget=700)
        self.assertIn("- 300 in all: `cairn list --type task`", pack)
        self.assertNotIn("**Task", pack)

    def test_a_very_long_title_is_cut(self):
        files = {"tasks/long.md": note("task", "x" * 500, "todo", "2026-12-01")}
        pack = core.context_pack(notes_of(files), "small", TODAY)
        self.assertIn("x" * 157 + "...", pack)
        self.assertNotIn("x" * 161, pack)
        words = {"tasks/words.md": note("task", "word " * 100, "todo", "2026-12-01")}
        self.assertIn("**" + ("word " * 31).strip() + "...**", core.context_pack(notes_of(words), "small", TODAY))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.brain = Brain(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--root", str(self.tmp), *args])
        return code, out.getvalue() + err.getvalue()

    def write(self, files: dict):
        for path, text in files.items():
            target = self.brain.dir / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")

    def test_a_new_brain_passes_its_own_walk_test(self):
        self.run_cli("init")
        self.run_cli("add", "todo: ship v1 #release")
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 0, out)
        self.assertIn("11 of 11 checks pass", out)
        entry = (self.brain.dir / "AGENTS.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(entry.splitlines()), 60)
        for folder in core.FOLDERS.values():
            self.assertIn(f"`{folder}/CONTEXT.md`", entry)
            self.assertTrue((self.brain.dir / folder / "CONTEXT.md").is_file())
        # The entry file and the contracts are about the brain: they are not notes in it.
        self.assertEqual([n["path"] for n in self.brain.notes()], ["tasks/ship-v1.md"])
        # Nor a session, a task or a decision for the parts of Cairn that read one folder by itself.
        for folder in ("sessions", "tasks", "decisions"):
            contract = core.note_from_file(f"{folder}/CONTEXT.md", (self.brain.dir / folder / "CONTEXT.md").read_text(encoding="utf-8"))
            self.assertEqual((contract["type"], contract["status"]), ("note", ""))
        _, listing = self.run_cli("list")
        self.assertNotIn("CONTEXT", listing)

    def test_the_entry_file_is_the_same_every_day_on_every_computer(self):
        self.run_cli("init")
        first = icm.agents_text(self.brain)
        self.assertNotRegex(first, r"\d{4}-\d{2}-\d{2}")
        self.assertNotIn(self.tmp.name, first)
        self.run_cli("add", "todo: one more note")
        self.assertEqual(icm.agents_text(self.brain), first)

    def test_doctor_exits_1_and_fix_writes_what_is_missing(self):
        self.write(MESSY)
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 1)
        self.assertIn("FAIL  Entry file", out)
        self.assertIn("FAIL  Decision numbers", out)
        self.assertIn("2 in the way of an assistant", out)
        _, out = self.run_cli("doctor", "--fix", "--pointers")
        self.assertIn("+ AGENTS.md", out)
        self.assertIn("+ tasks/CONTEXT.md", out)
        self.assertIn("ok    Entry file", out)
        self.assertIn("ok    Folder contracts", out)
        self.assertEqual((self.brain.dir / "CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n")
        self.assertEqual((self.brain.dir / "GEMINI.md").read_text(encoding="utf-8"), "@./AGENTS.md\n")
        self.assertFalse((self.brain.dir / "ideas").exists())  # a folder that is not there gets no contract
        _, out = self.run_cli("doctor", "--fix")
        self.assertIn("Nothing to write", out)

    def test_fix_leaves_a_file_a_person_wrote(self):
        self.write({"AGENTS.md": "mine\n", "tasks/CONTEXT.md": "also mine\n", "tasks/a.md": note("task", "A", "todo")})
        self.run_cli("doctor", "--fix")
        self.assertEqual((self.brain.dir / "AGENTS.md").read_text(encoding="utf-8"), "mine\n")
        self.assertEqual((self.brain.dir / "tasks" / "CONTEXT.md").read_text(encoding="utf-8"), "also mine\n")

    def test_fix_brings_its_own_entry_file_up_to_date(self):
        self.run_cli("init")
        (self.brain.dir / "Projects").mkdir()
        _, out = self.run_cli("doctor", "--fix")
        self.assertIn("~ AGENTS.md", out)
        self.assertIn("`Projects/`", (self.brain.dir / "AGENTS.md").read_text(encoding="utf-8"))

    def test_strict_and_json(self):
        self.run_cli("init")
        self.write({"notes/bare.md": "no header\n"})
        self.assertEqual(self.run_cli("doctor")[0], 0)
        self.assertEqual(self.run_cli("doctor", "--strict")[0], 1)
        report = json.loads(self.run_cli("doctor", "--json")[1])
        self.assertEqual((report["failed"], report["warned"]), (0, 1))
        self.write({f"tasks/n{number:02d}.md": note("task", f"N{number}", "todo", body="[[nowhere]]\n") for number in range(33)})
        _, short = self.run_cli("doctor")
        _, full = self.run_cli("doctor", "--all")
        self.assertIn("and 3 more: cairn doctor --all", short)
        self.assertNotIn("tasks/n32.md", short)
        self.assertIn("tasks/n32.md: [[nowhere]]", full)
        self.assertNotIn("more: cairn doctor --all", full)
        self.assertIn("cairn doctor only reads.", short)

    def test_a_pipeline_says_where_it_stands_from_its_files(self):
        self.run_cli("init")
        code, out = self.run_cli("scaffold", "pipeline", "Podcast", "--stages", "Research, Script,production")
        self.assertEqual(code, 0, out)
        root = self.brain.dir / "Podcast"
        for path in ("CONTEXT.md", "_shared/rules.md", "stages/01_research/CONTEXT.md", "stages/02_script/CONTEXT.md",
                     "stages/03_production/CONTEXT.md", "stages/03_production/output/.gitkeep"):
            self.assertTrue((root / path).is_file(), path)
        self.assertIn("`../01_research/output/`", (root / "stages/02_script/CONTEXT.md").read_text(encoding="utf-8"))
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 0, out)
        self.assertIn("Podcast: 01_research empty; 02_script empty; 03_production empty", out)

        (root / "stages/01_research/output/research.md").write_text("# Research\n", encoding="utf-8")
        self.assertIn("01_research made, waits for its check", self.run_cli("doctor")[1])
        (root / "stages/01_research/output/check.md").write_text("pass\n", encoding="utf-8")
        (root / "stages/02_script/output/script.md").write_text("# Script\n", encoding="utf-8")
        (root / "stages/02_script/output/check.md").write_text("fail: longer than 90 seconds\n", encoding="utf-8")
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 0)  # a stopped run is where the work stands, not a broken brain
        self.assertIn("01_research passed; 02_script stopped (fail: longer than 90 seconds)", out)
        self.assertIn("warn  Contracts: 1 pipeline stage stopped at a failed check.", out)

    def test_a_contract_whose_input_is_gone_is_in_the_way(self):
        self.run_cli("init")
        self.run_cli("scaffold", "pipeline", "Podcast", "--stages", "research,script")
        (self.brain.dir / "Podcast/_shared/rules.md").unlink()
        contract = self.brain.dir / "Podcast/stages/02_script/CONTEXT.md"
        contract.write_text(contract.read_text(encoding="utf-8").replace("## Check", "## Review"), encoding="utf-8")
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 1)
        self.assertIn("FAIL  Contracts", out)
        self.assertIn("input `../../_shared/rules.md` is not there", out)
        self.assertIn("Podcast/stages/02_script/CONTEXT.md: needs one '## Check' section, has 0", self.run_cli("doctor", "--json")[1])

    def test_scaffold_refuses_what_it_cannot_do(self):
        self.run_cli("init")
        code, out = self.run_cli("scaffold", "pipeline", "Podcast")
        self.assertEqual(code, 1)
        self.assertIn("needs its steps", out)
        self.run_cli("scaffold", "library", "Clients")
        code, out = self.run_cli("scaffold", "library", "Clients")
        self.assertEqual(code, 1)
        self.assertIn("already there", out)
        self.assertEqual(self.run_cli("scaffold", "map", "../outside")[0], 1)

    def test_library_and_map_pass_the_walk(self):
        self.run_cli("init")
        self.run_cli("scaffold", "library", "Clients")
        self.run_cli("scaffold", "map", "Repo", "map")
        self.assertTrue((self.brain.dir / "Clients/_templates/record.md").is_file())
        self.assertTrue((self.brain.dir / "Repo map/_templates/object.md").is_file())
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 0, out)
        self.assertIn("ok    Contracts: 9 contracts name their inputs, process, outputs and check.", out)

    def test_index_of_a_folder(self):
        self.write(MESSY)
        code, out = self.run_cli("index", "decisions")
        self.assertEqual(code, 0)
        self.assertIn("decisions/_index.md (3 notes)", out)
        text = (self.brain.dir / "decisions/_index.md").read_text(encoding="utf-8")
        self.assertIn("3 notes. 1 accepted, 2 proposed.", text)
        self.assertIn("- 2026-12: 1", text)
        self.assertLess(text.index("[Ship weekly](0002-ship-weekly.md) (proposed)"), text.index("[Use Postgres]"))
        self.assertNotIn("decisions/_index.md", [n["path"] for n in self.brain.notes()])
        self.assertEqual(self.run_cli("index", "nowhere")[0], 1)

    def test_a_session_names_its_check_as_it_ends(self):
        self.run_cli("init")
        self.run_cli("vibe", "start", "ship the importer")
        code, out = self.run_cli("vibe", "end", "--result", "shipped", "--check", "pass: 71 tests", "importer is in")
        self.assertEqual(code, 0, out)
        self.assertNotIn("No check", out)
        session = next(n for n in self.brain.notes() if n["type"] == "session")
        kinds = [(entry["kind"], entry["text"]) for entry in core.session_log(session["body"])]
        self.assertEqual(kinds[-2:], [("pass", "71 tests"), ("end", "shipped: importer is in")])
        self.run_cli("vibe", "start", "a second one")
        _, out = self.run_cli("vibe", "end", "--result", "shipped")
        self.assertIn("No check is in this session's log", out)
        report = icm.report(self.brain, dt.date.today().isoformat())
        unchecked = next(c for c in report["checks"] if c["id"] == "unchecked")
        self.assertEqual(unchecked["count"], 1)

    def test_check_line(self):
        self.assertEqual(vibe.check_line("pass: 71 tests"), "pass: 71 tests")
        self.assertEqual(vibe.check_line("71 tests green"), "pass: 71 tests green")
        self.assertEqual(vibe.check_line("FAIL: 2 tests"), "fail: 2 tests")
        self.assertEqual(vibe.check_line("fail"), "fail: fail")
        self.assertEqual(vibe.check_line("  "), "")

    def test_assistants_can_ask_through_mcp(self):
        self.write(MESSY)
        reply = mcp.Server(self.brain).call_tool("doctor", {})
        self.assertFalse(reply["isError"])
        self.assertIn("FAIL  Entry file", reply["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
