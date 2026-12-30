"""cairn telegram: each computer's figures, handing them to the Worker, and the Worker's bot itself."""

from __future__ import annotations

import base64
import datetime as dt
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cairn import cli, handoff, machine, relay, runner, telegram, watch
from cairn.brain import Brain

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webserver import launch_browser, start_static_server  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

REQUIRE = os.environ.get("CAIRN_REQUIRE_BROWSER") == "1"
WORKER = Path(__file__).resolve().parents[1] / "worker" / "cairn-telegram.js"
ART = WORKER.with_name("cairn-telegram-art.js")
KEY = "k" * 24
TOKEN = "123456789:" + "A" * 35
APP = {"version": "1.0.0", "build": "5ba5fd8aaaa", "running": True, "update": "", "autoSync": True,
       "vibeWatch": True, "phoneAccess": True, "phones": 2, "phoneError": ""}


def session(title, status, started, lines):
    meta = [f"title: {title}", "type: session", f"status: {status}", f"started: {started}"]
    return "---\n" + "\n".join(meta) + "\n---\n## Goal\n\n" + title + "\n\n## Log\n\n" + "\n".join(lines) + "\n"


class FakeWorker:
    """Stands in for the Worker: records each call and answers from a table."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.answers.get(path, (200, {"kept": True, "sent": True, "bot": "cairn_status_bot"}))


LOAD = {"level": "light", "cpu": 21, "ram": 48, "power": "plugged in 100%", "uptime": "5 h since restart", "why": "", "net": "good", "idle": 1}


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.root = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CAIRN_HOME": self.home.name, "CAIRN_DEVICE": "Laptop"})
        self.env.start()
        self.brain = Brain(self.root.name, None)
        for folder in ("sessions", "tasks", "github-usage", "machines"):
            (self.brain.dir / folder).mkdir(parents=True)
        self.write("sessions/2026-11-13-a.md", session(
            "Add dark mode to the settings page", "live", "2026-11-13T09:00",
            ["- 09:00 start: Add dark mode", "- 09:20 pass: pytest (12s) · 40 passed"],
        ))
        self.write("sessions/2026-11-13-b.md", session(
            "Fix the GPX import", "shipped", "2026-11-13T07:00",
            ["- 07:00 start: Fix", "- 07:40 fail: secret log text", "- 08:10 end: shipped"],
        ))
        self.write("sessions/2026-11-12-c.md", session("Yesterday's work", "shipped", "2026-11-12T07:00", ["- 07:00 start: x"]))
        self.write("tasks/ship.md", "---\ntitle: Ship it\ntype: task\nstatus: todo\n---\nprivate task body\n")
        self.write("tasks/doing.md", "---\ntitle: Doing\ntype: task\nstatus: doing\n---\n")
        self.write("tasks/done.md", "---\ntitle: Done\ntype: task\nstatus: done\n---\n")
        self.now = dt.datetime(2026, 11, 13, 10, 0)

    def tearDown(self):
        self.env.stop()
        self.home.cleanup()
        self.root.cleanup()

    def write(self, relative, text):
        (self.brain.dir / relative).write_text(text, encoding="utf-8")

    def facts(self, load=LOAD, state=None, now=None, **app):
        return telegram.facts(self.brain, {**APP, **app}, now or self.now, load=load, state=state)

    def text(self, **app):
        return telegram.text_of(self.facts(**app))

    def test_the_day_and_this_computer_are_both_there(self):
        found = self.facts()
        self.assertEqual((found["v"], found["name"], found["short"], found["date"]), (2, "Laptop", "Laptop", "Fri 13 Nov"))
        self.assertEqual({key: found["today"][key] for key in ("sessions", "shipped", "live", "passed", "failed")},
                         {"sessions": 2, "shipped": 1, "live": 1, "passed": 1, "failed": 1})
        self.assertEqual(found["mine"]["sessions"], 2)
        self.assertEqual((found["liveNow"], found["live"]), (1, ["Add dark mode to the settings page"]))
        self.assertEqual(found["tasks"], {"todo": 1, "doing": 1})
        self.assertEqual(found["app"], {"version": "1.0.0", "build": "5ba5fd8", "state": "running"})
        self.assertEqual(found["phone"], {"on": True, "text": "on, 2 phones paired"})
        self.assertEqual(found["load"]["cpu"], 21)
        self.assertEqual([entry["d"] for entry in found["week"]], ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"])
        text = telegram.text_of(found)
        self.assertEqual(text.splitlines()[0], "Cairn · Laptop · Fri 13 Nov")
        self.assertIn("Today: 2 AI sessions (1 shipped, 1 still live)", text)
        self.assertIn("checks: 1 passed, 1 failed", text)
        self.assertIn("Live now: Add dark mode to the settings page", text)
        self.assertIn("This computer: light load (processor 21%, memory 48%), 2 sessions here today", text)
        self.assertIn("app 1.0.0 (5ba5fd8) running", text)
        self.assertIn("phone access on, 2 phones paired", text)
        self.assertIn("Tasks: 1 to do, 1 in progress", text)
        self.assertNotIn("Yesterday's work", text)

    def test_a_report_is_a_few_lines(self):
        self.assertLessEqual(len(self.text().splitlines()), 7)

    def test_only_titles_and_counts_leave_the_computer(self):
        handed = json.dumps(self.facts()) + self.text()
        for private in ("secret log text", "pytest", "private task body", self.root.name):
            self.assertNotIn(private, handed)
        # The title of a task to do leaves since build 129, like that of one in progress: the report names what is open.
        self.assertIn("Ship it", handed)
        self.assertNotIn("Done", json.dumps(self.facts()["todo"] + self.facts()["doing"]))  # a closed task is not named

    def test_the_minute_and_the_processor_do_not_make_a_new_status(self):
        first = self.facts()
        later = self.facts(load={**LOAD, "cpu": 64, "ram": 55, "idle": 9}, now=self.now + dt.timedelta(minutes=7))
        self.assertEqual(telegram.signature(first), telegram.signature(later))
        self.assertNotEqual(telegram.signature(first), telegram.signature(self.facts(load={**LOAD, "level": "heavy"})))
        self.assertNotRegex(self.text(), r"\b\d{1,2}:\d{2}\b")  # no clock times: the Worker adds how old it is

    def test_problems_lead_the_text(self):
        self.assertEqual(self.facts()["alerts"], ["1 check failed in today's sessions"])
        self.assertTrue(self.text().splitlines()[1].startswith("Needs a look: 1 check failed"))
        self.write("sessions/2026-11-13-b.md", session("Fix the GPX import", "shipped", "2026-11-13T07:00", ["- 07:00 start: Fix"]))
        self.assertEqual(self.text().splitlines()[1], "All good.")
        self.assertEqual(self.facts(update="restart")["problems"], ["an update is waiting for Cairn to restart"])
        self.assertEqual(self.facts(update="restart")["app"]["state"], "restart")

    def test_a_closed_app_is_said_and_is_not_a_problem(self):
        # A computer can report from a scheduled `cairn telegram push` with the app closed.
        found = self.facts(running=False)
        self.assertEqual(found["app"]["state"], "closed")
        self.assertEqual(found["watcher"], {"ok": None, "text": "off, the app is closed"})
        self.assertNotIn("phone", found)
        self.assertEqual(found["problems"], [])

    def test_a_stopped_watcher_is_a_problem_but_one_switched_off_is_not(self):
        claim = watch._claim_path(self.brain)
        claim.write_text(json.dumps({"owner": "app:1", "at": self.now.timestamp() - 30}), encoding="utf-8")
        self.assertEqual(self.facts()["watcher"], {"ok": True, "text": "running"})
        claim.write_text(json.dumps({"owner": "app:1", "at": self.now.timestamp() - 3600}), encoding="utf-8")
        stopped = self.facts()
        self.assertEqual(stopped["problems"], ["the session watcher stopped"])
        self.assertIn("stopped, last pass 13 Nov", stopped["watcher"]["text"])
        off = self.facts(vibeWatch=False)
        self.assertEqual(off["watcher"]["text"], "switched off in Settings")
        self.assertEqual(off["problems"], [])

    def test_a_commit_that_waits_for_its_push_is_a_problem_only_after_half_an_hour(self):
        ahead = {"available": True, "branch": "main", "changes": [], "remote": True, "ahead": 1, "behind": 0}
        state = {}
        with mock.patch.object(Brain, "git_status", return_value=ahead):
            first = self.facts(state=state)
            self.assertEqual((first["brain"]["text"], first["brain"]["ok"], first["problems"]), ("1 commit not pushed", True, []))
            late = self.facts(state=state, now=self.now + dt.timedelta(minutes=31))
            self.assertEqual(late["problems"], ["the brain has work that is not on GitHub yet"])
        synced = {**ahead, "ahead": 0}
        with mock.patch.object(Brain, "git_status", return_value=synced):
            self.assertEqual(self.facts(state=state)["brain"], {"ok": True, "text": "in sync with GitHub"})
        self.assertNotIn("ahead_since", state)

    def test_a_brain_that_stopped_syncing_is_said(self):
        # A rebase that a cut-off sync left open: HEAD is on no branch, so ahead and behind both read 0.
        stuck = {"available": True, "branch": "1a2b3c4", "changes": [], "remote": True, "ahead": 0, "behind": 0, "open": "rebase"}
        with mock.patch.object(Brain, "git_status", return_value=stuck):
            found = self.facts()
        self.assertEqual(found["brain"], {"ok": False, "text": "in the middle of a rebase that a cut-off sync left open"})
        self.assertIn("a sync that was cut off left the brain in the middle of a rebase", found["problems"])
        # Three failed passes in a row, as the app's own notice counts them; fewer are not said.
        self.assertNotIn("sync", self.facts(syncFailures=2))
        failing = self.facts(syncFailures=3)
        self.assertEqual(failing["sync"], "failed 3 passes in a row")
        self.assertIn("the brain has not synced for 3 passes in a row", failing["problems"])
        self.assertIn("the brain has not synced for 3 passes in a row", telegram.text_of(failing))
        self.assertEqual(self.facts(syncFailures=5, autoSync=False)["sync"], "switched off in Settings")

    def test_github_minutes_come_from_the_watcher_note(self):
        self.write("github-usage/2026-11.md", "---\ntitle: GitHub Actions 2026-11\ntype: note\ngh_used: \"1830\"\n"
                   "gh_limit: \"2000\"\ngh_pct: \"92\"\ngh_level: critical\ngh_resets: 2026-12-01\n---\n")
        found = self.facts()
        self.assertEqual(found["github"], {"used": 1830, "limit": 2000, "pct": 92, "resets": "2026-12-01", "level": "critical"})
        self.assertIn("GitHub Actions minutes are nearly used up", found["alerts"])
        self.assertIn("GitHub Actions: 1,830 of 2,000 free minutes (92%), starts again 2026-12-01", telegram.text_of(found))

    def test_the_load_is_the_watchers_note_while_fresh_and_read_here_when_not(self):
        self.write("machines/laptop.md", "---\ntitle: Laptop\ntype: note\nmachine_at: 2026-11-13T09:52\nload: medium\nload_cpu: 63\n"
                   "load_ram: 70\nload_power: on battery 40%\nmachine_uptime: up 5 h since restart\nload_why: CPU 63% busy\nnet: good\n---\n")
        reading = {"level": "heavy", "cpu_pct": 97, "ram_pct": 91, "power": "plugged in", "uptime": "up 1 h since restart",
                   "reasons": ["memory 91% full"], "net": {"level": "slow"}}
        with mock.patch.object(machine, "snapshot", return_value=reading) as read, \
                mock.patch.object(telegram.activity, "idle_seconds", return_value=1800.0):
            fresh = telegram.facts(self.brain, APP, self.now)["load"]
            self.assertEqual(fresh, {"level": "medium", "cpu": 63, "ram": 70, "power": "on battery 40%", "uptime": "5 h since restart",
                                     "why": "CPU 63% busy", "net": "good", "idle": 30})
            read.assert_not_called()
            old = telegram.facts(self.brain, APP, self.now + dt.timedelta(hours=2))["load"]
            self.assertEqual((old["level"], old["cpu"], old["ram"], old["uptime"], old["why"], old["net"]),
                             ("heavy", 97, 91, "1 h since restart", "memory 91% full", "slow"))
            read.assert_called_once()

    def test_time_at_the_keyboard_comes_from_the_activity_note(self):
        hours = " ".join(["0"] * 8 + ["30", "45"] + ["0"] * 14)
        self.write("machines/laptop-activity.md", "---\ntitle: Laptop activity\ntype: note\n---\n\n"
                   f"- 2026-11-13 | screen 75 | awake 120 | hours {hours}\n- 2026-11-12 | screen 300 | awake 400\n")
        use = self.facts()["use"]
        self.assertEqual((use["screen"], use["hours"][8:10], len(use["hours"])), (75, [30, 45], 24))

    def test_another_computers_sessions_are_in_the_day_but_not_this_computers(self):
        text = session("Work on the other laptop", "live", "2026-11-13T08:00", ["- 08:00 start: x"]).replace("type: session", "type: session\nmachine: Desktop")
        self.write("sessions/2026-11-13-d.md", text)
        found = self.facts()
        self.assertEqual((found["today"]["sessions"], found["mine"]["sessions"], found["liveNow"], found["mine"]["live"]), (3, 2, 2, 1))

    def test_what_is_live_in_progress_and_waiting_between_computers_is_named(self):
        self.write("sessions/2026-11-13-a.md", session(
            "Add dark mode to the settings page", "live", "2026-11-13T09:00",
            ["- 09:00 start: Add dark mode", "- 09:10 note: [20%] the switch", "- 09:20 note: [45%] the colours"]))
        self.write("sessions/2026-11-12-e.md", session("Long work", "live", "2026-11-12T22:00", ["- 22:00 start: x"]).replace(
            "type: session", "type: session\nmachine: MacBook Pro 15,4"))
        (self.brain.dir / "handoffs").mkdir()
        handoff.send(self.brain, "Deploy the Worker again", "private words of the handoff", to=["MacBook Pro 15,4"], now=self.now)
        found = self.facts()
        self.assertEqual(found["sessions"], [
            {"t": "Add dark mode to the settings page", "pc": "Laptop", "at": "09:00", "p": 45},
            {"t": "Long work", "pc": "Mac", "at": "12 Nov", "p": None},
        ])
        self.assertEqual(found["doing"], ["Doing"])
        self.assertEqual(found["todo"], ["Ship it"])  # by name, for the one report a day; the body of a task never leaves
        self.assertNotIn("private task body", json.dumps(found))
        # What a title puts in brackets (part numbers, order numbers) stays on the computer as well.
        self.assertEqual(telegram._task_name("Follow up the approval (13B2-66Q0901, 13B2-66B0902) with the supplier", 70),
                         "Follow up the approval with the supplier")
        self.assertEqual(telegram._task_name("Recap [week 50 (draft)] for Monday", 70), "Recap for Monday")
        self.assertEqual(telegram._task_name("(private)", 70), "(private)", "a title that is only brackets is kept")
        self.assertEqual(telegram._task_name("Half open (bracket", 70), "Half open (bracket")
        self.assertEqual((found["handoffs"], found["handoffsOpen"]),
                         ([{"t": "Deploy the Worker again", "from": "Laptop", "to": "Mac", "state": "waiting"}], 1))
        self.assertNotIn("private words of the handoff", json.dumps(found))
        self.assertNotIn("can", found)  # this computer takes nothing from the chat until its owner says so

    def test_a_quiet_day_says_so(self):
        found = telegram.facts(self.brain, APP, dt.datetime(2026, 11, 20, 9, 0), load=LOAD)
        self.assertEqual(found["today"]["sessions"], 0)
        self.assertIn("Today: no AI sessions.", telegram.text_of(found))
        self.assertIn("Live now: Add dark mode", telegram.text_of(found))  # still live from an earlier day

    def test_a_button_calls_a_computer_by_a_short_name(self):
        names = {"ASUS EXPERTBOOK P5405CSA": "ASUS", "MacBook Pro 15,4": "Mac", "iMac 21": "Mac", "Work laptop": "Work", "": "PC"}
        self.assertEqual({name: telegram.short_name(name) for name in names}, names)


class HandOverTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.root = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CAIRN_HOME": self.home.name, "CAIRN_DEVICE": "Laptop"})
        self.env.start()
        self.brain = Brain(self.root.name, None)
        self.brain.dir.mkdir(parents=True, exist_ok=True)
        self.app = mock.patch.object(telegram, "app_facts", return_value=dict(APP))
        self.app.start()
        self.load = mock.patch.object(telegram, "read_load", return_value=dict(LOAD))
        self.load.start()

    def tearDown(self):
        self.load.stop()
        self.app.stop()
        self.env.stop()
        self.home.cleanup()
        self.root.cleanup()

    def connect(self):
        telegram.save_worker("https://cairn-telegram.example.workers.dev/", KEY)
        config = json.loads(telegram.config_path().read_text(encoding="utf-8"))
        config["bot"] = "cairn_status_bot"
        telegram.config_path().write_text(json.dumps(config), encoding="utf-8")

    def test_nothing_is_sent_before_setup(self):
        worker = FakeWorker()
        self.assertEqual(telegram.push(self.brain, call=worker)["why"], "not set up")
        telegram.save_worker("https://cairn-telegram.example.workers.dev/", KEY)  # a Worker, but no bot yet
        self.assertEqual(telegram.push(self.brain, call=worker)["why"], "not set up")
        self.assertEqual(worker.calls, [])
        telegram.config_path().unlink()
        self.assertEqual(telegram.status(call=worker), {"worker": "", "bot": "", "hour": 21, "own": False, "code": ""})

    def test_save_worker_checks_the_address_and_hides_the_key(self):
        with self.assertRaises(telegram.TelegramError):
            telegram.save_worker("http://plain.example", KEY)
        with self.assertRaises(telegram.TelegramError):
            telegram.save_worker("https://cairn-telegram.example.workers.dev", "short")
        self.connect()
        saved = telegram.config_path().read_text(encoding="utf-8")
        self.assertEqual(telegram.load_config()["worker"], "https://cairn-telegram.example.workers.dev")
        if os.name == "nt":
            self.assertNotIn(KEY, saved)  # encrypted for this Windows user
        else:
            self.assertEqual(telegram.config_path().stat().st_mode & 0o777, 0o600)  # its owner's alone

    def test_setup_sends_the_token_to_the_worker_and_never_keeps_it(self):
        telegram.save_worker("https://cairn-telegram.example.workers.dev/", KEY)
        worker = FakeWorker()
        with self.assertRaises(telegram.TelegramError):
            telegram.setup("not-a-token", self.brain, call=worker)
        self.assertEqual(worker.calls, [])
        result = telegram.setup(TOKEN, self.brain, hour=7, call=worker)
        method, path, body = worker.calls[0]
        self.assertEqual((method, path, body["token"]), ("POST", "/setup", TOKEN))
        self.assertEqual(result["link"], f"https://t.me/cairn_status_bot?start={body['code']}")
        self.assertGreaterEqual(len(body["code"]), 12)
        self.assertEqual(worker.calls[1][:2], ("PUT", "/status"))  # the first status is ready before the chat is paired
        self.assertEqual(worker.calls[1][2]["hour"], 7)
        for path in (telegram.config_path(), telegram.state_path()):
            self.assertNotIn(TOKEN, path.read_text(encoding="utf-8"))

    def test_setup_explains_a_refused_token(self):
        telegram.save_worker("https://cairn-telegram.example.workers.dev/", KEY)
        worker = FakeWorker({"/setup": (400, {"error": "telegram_refused_token"})})
        with self.assertRaisesRegex(telegram.TelegramError, "Telegram doesn't know that token"):
            telegram.setup(TOKEN, self.brain, call=worker)

    def test_push_only_when_changed_and_at_least_every_half_hour(self):
        self.connect()
        worker = FakeWorker()
        start = time.mktime((2026, 11, 13, 10, 0, 0, 0, 0, -1))
        self.assertTrue(telegram.push(self.brain, now=start, call=worker)["sent"])
        self.assertEqual(telegram.push(self.brain, now=start + 60, call=worker)["why"], "waiting")
        self.assertEqual(telegram.push(self.brain, now=start + 20 * 60, call=worker)["why"], "unchanged")
        (self.brain.dir / "sessions").mkdir()
        (self.brain.dir / "sessions" / "2026-11-13-a.md").write_text(
            session("New work", "live", "2026-11-13T10:05", ["- 10:05 start: x"]), encoding="utf-8")
        self.assertTrue(telegram.push(self.brain, now=start + 21 * 60, call=worker)["sent"])  # it changed
        self.assertEqual(telegram.push(self.brain, now=start + 25 * 60, call=worker)["why"], "waiting")
        self.assertEqual(telegram.push(self.brain, now=start + 45 * 60, call=worker)["why"], "unchanged")
        self.assertTrue(telegram.push(self.brain, now=start + 52 * 60, call=worker)["sent"])  # the half-hourly sign of life
        self.assertEqual(len(worker.calls), 3)
        body = worker.calls[-1][2]
        self.assertEqual((body["machine"], body["short"], body["facts"]["v"]), ("Laptop", "Laptop", 2))
        self.assertEqual(body["facts"]["live"], ["New work"])
        self.assertIn("Live now: New work", body["text"])
        self.assertEqual(body["hour"], 21)
        self.assertIsInstance(body["offset"], int)
        self.assertLess(len(json.dumps(body["facts"])), 8000)  # what the Worker takes from one computer

    def test_a_worker_that_is_down_is_tried_again(self):
        self.connect()

        def down(method, path, body=None):
            raise telegram.TelegramError("Couldn't reach the Worker at x: timed out")

        start = time.mktime((2026, 11, 13, 10, 0, 0, 0, 0, -1))
        self.assertIn("Couldn't reach", telegram.push(self.brain, now=start, call=down)["why"])
        self.assertTrue(telegram.push(self.brain, now=start + 1, call=FakeWorker())["sent"])  # nothing was recorded as sent

    def test_a_second_computer_joins_with_a_key_of_its_own_and_waits_to_be_let_in(self):
        joined = telegram.join("https://cairn-telegram.example.workers.dev/")
        self.assertTrue(joined["new"])
        config = telegram.load_config()
        own_key = relay.open_token(config["key"])
        self.assertTrue(config["own"])
        self.assertGreaterEqual(len(own_key), 40)
        self.assertFalse(telegram.join("https://cairn-telegram.example.workers.dev")["new"])  # again: the same key
        self.assertEqual(relay.open_token(telegram.load_config()["key"]), own_key)

        start = time.mktime((2026, 11, 13, 10, 0, 0, 0, 0, -1))
        closed = FakeWorker({"/status": (403, {"error": "forbidden"}), "/state": (403, {"error": "forbidden"}),
                             "/join": (200, {"waiting": True, "code": "4F2A"})})
        asked = telegram.push(self.brain, now=start, call=closed)
        self.assertEqual((asked["sent"], asked["waiting"], asked["code"]), (False, True, "4F2A"))
        self.assertIn('cairn telegram add "Laptop"', asked["why"])
        method, path, body = closed.calls[-1]
        self.assertEqual((method, path), ("POST", "/join"))
        self.assertEqual(body, {"machine": "Laptop", "short": "Laptop", "key": hashlib.sha256(own_key.encode()).hexdigest()})
        self.assertNotIn(own_key, json.dumps(closed.calls))  # the key itself never leaves
        self.assertEqual(telegram.push(self.brain, now=start + 5 * 60, call=closed)["why"], "waiting")  # it does not nag
        self.assertEqual(len(closed.calls), 2)
        waiting = telegram.status(call=closed)
        self.assertEqual((waiting["own"], waiting["code"], waiting["let_in"]), (True, "4F2A", False))

        open_now = FakeWorker()
        self.assertTrue(telegram.push(self.brain, now=start + 11 * 60, call=open_now)["sent"])
        self.assertEqual(open_now.calls[0][:2], ("PUT", "/status"))

    def test_a_worker_from_before_several_computers_is_explained(self):
        telegram.join("https://cairn-telegram.example.workers.dev")
        old = FakeWorker({"/status": (403, {"error": "forbidden"}), "/join": (403, {"error": "forbidden"})})
        self.assertIn("deploy worker/cairn-telegram.js again", telegram.push(self.brain, force=True, call=old)["why"])

    def test_the_first_computer_lets_another_in_or_takes_it_out(self):
        self.connect()
        worker = FakeWorker({"/computers": (200, {"added": "MacBook Pro 15,4"})})
        self.assertEqual(telegram.let_in("mac", call=worker), {"added": "MacBook Pro 15,4"})
        self.assertEqual(worker.calls[-1], ("POST", "/computers", {"machine": "mac", "allow": True}))
        telegram.let_in("mac", allow=False, call=worker)
        self.assertEqual(worker.calls[-1][2], {"machine": "mac", "allow": False})
        nobody = FakeWorker({"/computers": (404, {"error": "nothing_waiting"})})
        with self.assertRaisesRegex(telegram.TelegramError, "is waiting"):
            telegram.let_in("mac", call=nobody)
        telegram.join("https://other-worker.example.workers.dev")  # a joined computer holds no key for this
        with self.assertRaisesRegex(telegram.TelegramError, "button in the bot's chat"):
            telegram.let_in("mac", call=worker)

    def test_the_profile_is_written_again_on_request(self):
        self.connect()
        worker = FakeWorker({"/profile": (200, {"written": True, "done": {"about": True, "photo": "kept"}})})
        self.assertEqual(telegram.profile(call=worker), {"about": True, "photo": "kept"})
        with self.assertRaisesRegex(telegram.TelegramError, "deploy worker/cairn-telegram.js again"):
            telegram.profile(call=FakeWorker({"/profile": (404, {"error": "not_found"})}))

    def test_send_now_says_when_no_chat_is_paired(self):
        self.connect()
        worker = FakeWorker({"/send": (409, {"sent": False, "why": "not_paired"})})
        result = telegram.send_now(self.brain, call=worker)
        self.assertFalse(result["sent"])
        self.assertIn("open the link", result["why"])
        self.assertEqual([call[1] for call in worker.calls], ["/status", "/send"])

    def test_off_forgets_the_bot_but_keeps_the_worker(self):
        telegram.save_worker("https://cairn-telegram.example.workers.dev/", KEY)
        worker = FakeWorker()
        telegram.setup(TOKEN, self.brain, call=worker)
        self.assertTrue(telegram.off(call=worker))
        self.assertEqual(worker.calls[-1][:2], ("POST", "/off"))
        self.assertEqual(telegram.load_config().get("bot"), None)
        self.assertTrue(telegram.load_config()["worker"])
        self.assertFalse(telegram.off(call=worker))

    def test_off_on_a_joined_computer_stops_that_computer_only(self):
        telegram.join("https://cairn-telegram.example.workers.dev")
        worker = FakeWorker()
        self.assertTrue(telegram.off(call=worker))
        self.assertEqual(worker.calls, [])  # the bot and the other computers go on
        self.assertEqual(telegram.load_config(), {})
        self.assertEqual(telegram.push(self.brain, call=worker)["why"], "not set up")


class JobsTest(unittest.TestCase):
    """What the chat asks of this computer: only what was switched on here, and each thing once."""

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.root = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CAIRN_HOME": self.home.name, "CAIRN_DEVICE": "Laptop"})
        self.env.start()
        self.brain = Brain(self.root.name, None)
        self.brain.dir.mkdir(parents=True, exist_ok=True)
        self.busy = mock.patch.object(runner, "busy", return_value=False)
        self.busy.start()
        self.program = mock.patch.object(runner, "program", return_value="/usr/bin/opencode")
        self.program.start()
        self.busy_file = mock.patch.object(runner, "_busy_file", return_value=Path(self.home.name) / "runner.busy")
        self.busy_file.start()
        telegram.join("https://cairn-telegram.example.workers.dev")
        self.now = time.time()

    def tearDown(self):
        for patch in (self.busy_file, self.program, self.busy, self.env):
            patch.stop()
        self.home.cleanup()
        self.root.cleanup()

    def job(self, kind="ask", text="what is open", job_id="0a1b2c3d", age_minutes=0):
        return {"id": job_id, "kind": kind, "text": text, "at": (self.now - age_minutes * 60) * 1000}

    def test_nothing_is_allowed_until_the_owner_says_so_on_the_computer(self):
        worker = FakeWorker({"/jobs?machine=Laptop": (200, {"jobs": [self.job()]})})
        started = []
        self.assertEqual(telegram.allowed(), [])
        self.assertEqual(telegram.jobs_pass(self.brain, call=worker, start=lambda brain, job: started.append(job) or True), [])
        self.assertEqual(worker.calls, [])  # not even asked for
        self.assertEqual(telegram.carry_out(self.brain, self.job())[0], False)
        self.assertIn("cairn telegram allow ask", telegram.carry_out(self.brain, self.job())[1])
        with self.assertRaises(telegram.TelegramError):
            telegram.allow(["everything"])
        self.assertEqual(telegram.allow(["ask", "do"]), ["ask", "do"])
        self.assertEqual(telegram.allowed(), ["ask", "do"])
        self.assertEqual(telegram.allow(["none"]), [])
        self.assertEqual(telegram.allowed(), [])

    def test_a_listed_command_is_what_run_may_start(self):
        with self.assertRaises(telegram.TelegramError):
            telegram.set_action("Format Disk!", ["rm"])
        with self.assertRaises(telegram.TelegramError):
            telegram.set_action("sync", [])
        telegram.set_action("sync", ["git", "-C", "/notes", "pull"])
        self.assertEqual((telegram.actions(), telegram.allowed()), ({"sync": ["git", "-C", "/notes", "pull"]}, ["run"]))
        with mock.patch.object(telegram, "read_load", return_value=dict(LOAD)):
            found = telegram.facts(self.brain, APP)
        self.assertEqual((found["can"], found["actions"]), (["run"], ["sync"]))
        self.assertNotIn("/notes", json.dumps(found))  # the command itself stays on the computer: the chat sees its name
        ran = []

        def shell(command, **options):
            ran.append((command, options["timeout"]))
            return mock.Mock(returncode=0, stdout="Already up to date.\n", stderr="")

        self.assertEqual(telegram.carry_out(self.brain, self.job("run", "sync"), shell=shell), (True, "Already up to date."))
        self.assertEqual(ran, [(["git", "-C", "/notes", "pull"], 600)])
        self.assertEqual(telegram.carry_out(self.brain, self.job("run", "rm -rf"), shell=shell)[0], False)  # only a name on the list
        failed = lambda command, **options: mock.Mock(returncode=3, stdout="", stderr="no network")  # noqa: E731
        self.assertEqual(telegram.carry_out(self.brain, self.job("run", "sync"), shell=failed), (False, "ended with code 3\nno network"))
        telegram.set_action("sync", None)
        self.assertEqual(telegram.allowed(), [])

    def test_a_computer_over_its_load_limit_starts_no_new_work(self):
        telegram.allow(["ask", "do"])
        over = {"state": "over", "known": True, "why": ["processor 99% busy on average over the last 60 min (limit 75%)"]}
        ran = []
        with mock.patch.object(telegram.limit, "status", return_value=over), mock.patch.object(telegram, "read_load", return_value=dict(LOAD)):
            went_well, said = telegram.carry_out(self.brain, self.job("do", "pull the repos"), run=lambda *args: ran.append(1) or ("x", ""))
            found = telegram.facts(self.brain, APP)
        self.assertEqual((went_well, ran), (False, []))
        self.assertEqual(said, "this computer is over its load limit (processor 99% busy on average over the last 60 min (limit 75%)), so it starts no new work until it has rested.")
        self.assertEqual(found["limit"], {"state": "over", "why": "processor 99% busy on average over the last 60 min (limit 75%)"})
        self.assertIn("the load is over the limit: processor 99% busy on average over the last 60 min (limit 75%)", found["problems"])

    def test_each_job_is_started_once(self):
        telegram.allow(["ask"])
        telegram.set_action("sync", ["true"])
        waiting = [self.job(), self.job("run", "sync", "11111111"), {"id": "../../x", "kind": "ask", "text": "odd"}]
        worker = FakeWorker({"/jobs?machine=Laptop": (200, {"jobs": waiting})})
        started = []
        start = lambda brain, job: started.append(job["id"]) or True  # noqa: E731
        self.assertEqual(telegram.jobs_pass(self.brain, call=worker, start=start), ["0a1b2c3d", "11111111"])
        self.assertEqual(telegram.jobs_pass(self.brain, call=worker, start=start), [])  # the Worker's list was read a moment late
        self.assertEqual(started, ["0a1b2c3d", "11111111"])
        self.assertEqual(sorted(json.loads(telegram.jobs_path().read_text())), ["0a1b2c3d", "11111111"])

    def test_a_question_waits_while_the_ai_app_is_at_other_work_and_a_command_does_not(self):
        telegram.allow(["ask"])
        telegram.set_action("sync", ["true"])
        worker = FakeWorker({"/jobs?machine=Laptop": (200, {"jobs": [self.job(), self.job("run", "sync", "11111111")]})})
        started = []
        start = lambda brain, job: started.append(job["id"]) or True  # noqa: E731
        with mock.patch.object(runner, "busy", return_value=True):
            telegram.jobs_pass(self.brain, call=worker, start=start)
        self.assertEqual(started, ["11111111"])
        telegram.jobs_pass(self.brain, call=worker, start=start)
        self.assertEqual(started, ["11111111", "0a1b2c3d"])

    def test_a_question_is_answered_without_changing_anything_and_an_order_is_carried_out(self):
        telegram.allow(["ask", "do"])
        runs = []

        def run(agent, where, title, text, folder, minutes, readonly):
            runs.append((agent, where, title, text, folder, minutes, readonly))
            return "Two things are open.", ""

        self.assertEqual(telegram.carry_out(self.brain, self.job(), run=run), (True, "Two things are open."))
        agent, where, title, text, folder, minutes, readonly = runs[0]
        self.assertEqual((agent, where, title, folder, minutes), ("opencode", "/usr/bin/opencode", "Telegram: what is open", self.brain.dir.parent, 15))
        self.assertTrue(readonly)  # not only told: the app's read-only mode, which cannot write a file
        self.assertEqual(runner.command("opencode", "/usr/bin/opencode", "t", "words", readonly)[-3:], ["--agent", "plan", "words"])
        self.assertIn("change nothing", text)
        self.assertIn(str(self.brain.dir), text)
        self.assertTrue(text.endswith("What he wrote:\nwhat is open"))
        telegram.carry_out(self.brain, self.job("do", "pull the repos"), run=run)
        self.assertEqual((runs[1][5], runs[1][6]), (runner.RUN_MINUTES, False))
        self.assertNotIn("plan", runner.command("opencode", "/usr/bin/opencode", "t", "words"))
        self.assertNotIn("change nothing", runs[1][3])
        self.assertIn("do not send mail or messages to other people", runs[1][3])
        self.assertFalse((Path(self.home.name) / "runner.busy").exists())  # the mark that holds other work back is taken off again

    def test_what_went_wrong_is_said_and_a_long_answer_is_cut(self):
        telegram.allow(["ask"])
        self.assertEqual(telegram.carry_out(self.brain, self.job(age_minutes=31), run=None),
                         (False, "this was asked more than 30 minutes ago, so it was not started."))
        stopped = lambda *args: ("half an answer", "it was stopped after 15 minutes, the limit for one piece of work")  # noqa: E731
        went_well, said = telegram.carry_out(self.brain, self.job(), run=stopped)
        self.assertEqual((went_well, said.splitlines()[0]), (False, "the AI app did not finish: it was stopped after 15 minutes, the limit for one piece of work"))
        self.assertIn("half an answer", said)
        went_well, said = telegram.carry_out(self.brain, self.job(), run=lambda *args: ("x" * 9000, ""))
        self.assertEqual((went_well, len(said) < 6600, said.endswith("(2500 more characters were cut)")), (True, True, True))
        with mock.patch.object(runner, "program", return_value=""):
            self.assertIn("is not installed", telegram.carry_out(self.brain, self.job())[1])

    def test_the_answer_is_handed_in_and_a_cancelled_job_is_not_started(self):
        telegram.allow(["ask"])
        telegram.spool_dir().mkdir(parents=True)
        spool = telegram.spool_dir() / "0a1b2c3d.json"
        spool.write_text(json.dumps(self.job()), encoding="utf-8")
        worker = FakeWorker()
        line = telegram.work(self.brain, "0a1b2c3d", call=worker, run=lambda *args: ("Two things are open.", ""))
        self.assertEqual(line, "done: Two things are open.")
        self.assertEqual([call[1] for call in worker.calls], ["/jobs/taken", "/jobs/done"])
        self.assertEqual(worker.calls[1][2], {"id": "0a1b2c3d", "machine": "Laptop", "ok": True, "text": "Two things are open."})
        self.assertFalse(spool.exists())
        spool.write_text(json.dumps(self.job()), encoding="utf-8")
        gone = FakeWorker({"/jobs/taken": (404, {"error": "no_such_job"})})
        ran = []
        self.assertIn("cancelled", telegram.work(self.brain, "0a1b2c3d", call=gone, run=lambda *args: ran.append(1) or ("x", "")))
        self.assertEqual((ran, [call[1] for call in gone.calls], spool.exists()), ([], ["/jobs/taken"], False))
        self.assertEqual(telegram.work(self.brain, "ffffffff", call=worker), "no such job waits here")


class TalkTest(unittest.TestCase):
    """What a program on this computer says and asks in the chat."""

    def test_photo_checks_the_file_and_the_links_first(self):
        worker = FakeWorker({"/photo": (200, {"ok": True})})
        jpeg = b"\xff\xd8\xff" + b"0" * 20
        self.assertEqual(telegram.photo(jpeg, " Lunch ", ["Map | https://maps.example/a"], call=worker), "Lunch")
        method, path, body = worker.calls[0]
        self.assertEqual((method, path, body["caption"], body["links"]), ("POST", "/photo", "Lunch", [{"text": "Map", "url": "https://maps.example/a"}]))
        self.assertTrue(body["photo"].startswith("/9j/"))
        for picture, words, links in ((b"GIF89a", "x", []), (jpeg, " ", []), (jpeg, "x", ["Map"]), (jpeg, "x", ["Map | http://maps.example"]),
                                      (jpeg + b"0" * telegram.PHOTO_BYTES, "x", []), (jpeg, "x", ["Map | https://maps.example"] * 9)):
            with self.assertRaises(telegram.TelegramError):
                telegram.photo(picture, words, links, call=worker)
        self.assertEqual(len(worker.calls), 1)

    def test_the_pictures_sent_to_the_bot_are_listed_and_saved_once(self):
        worker = FakeWorker({"/photos": (200, {"photos": [{"id": 8, "at": 2, "caption": "her face"}, {"id": 7, "at": 1, "caption": ""}]})})
        asked = []

        def fetch(method, path, body, timeout):
            asked.append(path)
            return 200, b"\xff\xd8\xff" + path.encode()

        with tempfile.TemporaryDirectory() as folder:
            into = Path(folder) / "new"
            one = telegram.save_photos(into, id="8", call=worker, fetch=fetch)
            self.assertEqual([path.name for path in one], ["telegram-8.jpg"])
            both = telegram.save_photos(into, call=worker, fetch=fetch)
            self.assertEqual([path.name for path in both], ["telegram-8.jpg", "telegram-7.jpg"])
            self.assertEqual(asked, ["/photos/file?id=8", "/photos/file?id=7"])
            with self.assertRaisesRegex(telegram.TelegramError, "No picture 9"):
                telegram.save_photos(into, id="9", call=worker, fetch=fetch)
            with self.assertRaisesRegex(telegram.TelegramError, "telegram_refused"):
                telegram.save_photos(into / "b", call=worker, fetch=lambda *asked: (502, b'{"error": "telegram_refused"}'))

    def test_file_keeps_its_name_and_is_checked_first(self):
        worker = FakeWorker({"/file": (200, {"ok": True})})
        self.assertEqual(telegram.file(b"PK\x03\x04book", "Tracker 1.xlsx", " Recap ", call=worker), "Recap")
        self.assertEqual(worker.calls, [("POST", "/file", {"file": "UEsDBGJvb2s=", "name": "Tracker 1.xlsx", "caption": "Recap"})])
        for content, name, words in ((b"", "a.pdf", "x"), (b"a", "a.pdf", " "), (b"a", "../a.pdf", "x"), (b"a", "a\n.pdf", "x"),
                                     (b"0" * (telegram.FILE_BYTES + 1), "a.pdf", "x")):
            with self.assertRaises(telegram.TelegramError):
                telegram.file(content, name, words, call=worker)
        self.assertEqual(len(worker.calls), 1)

    def test_video_goes_as_the_file_itself(self):
        calls = []

        def worker(method, path, body):
            calls.append((method, path, body))
            return 200, {"ok": True}

        film = b"\0\0\0\x20ftypisom" + b"0" * 20
        self.assertEqual(telegram.video(film, " My 2026 ", size="1080x1920", seconds=62, call=worker), "My 2026")
        self.assertEqual(calls, [("POST", "/video?caption=My+2026&width=1080&height=1920&duration=62", film)])
        for bad, words, size in ((b"\xff\xd8\xff" + b"0" * 20, "x", ""), (film, " ", ""), (film, "x", "big"), (film + b"0" * telegram.VIDEO_BYTES, "x", "")):
            with self.assertRaises(telegram.TelegramError):
                telegram.video(bad, words, size=size, call=worker)
        self.assertEqual(len(calls), 1)

    def test_what_is_said_goes_to_the_worker_without_anything_that_looks_like_a_key(self):
        worker = FakeWorker({"/say": (200, {"ok": True})})
        sent = telegram.say("  Parked: rotate the token " + TOKEN + "  ", call=worker)
        self.assertEqual(sent, "Parked: rotate the token (hidden)")
        self.assertEqual(worker.calls, [("POST", "/say", {"text": "Parked: rotate the token (hidden)", "quiet": False})])
        self.assertEqual(telegram.hidden("ghp_" + "a" * 36 + " and " + "f" * 40), "(hidden) and (hidden)")
        self.assertEqual(len(telegram.say("x" * 5000, call=worker)), 3500)
        with self.assertRaises(telegram.TelegramError):
            telegram.say("   ", call=worker)
        old = FakeWorker({"/say": (404, {"error": "not_found"})})
        with self.assertRaisesRegex(telegram.TelegramError, "deploy worker/cairn-telegram.js again"):
            telegram.say("hello", call=old)

    def test_every_question_gets_the_button_that_leaves_the_decision_to_the_one_who_asked(self):
        worker = FakeWorker({"/ask": (200, {"ok": True, "asked": True})})
        asked = telegram.ask("Send the reminder to the supplier?", ["Send", "Skip"], id="send-reminder", call=worker)
        self.assertEqual(asked, {"id": "send-reminder", "asked": True, "choices": ["Send", "Skip", "idk, you decide"]})
        self.assertEqual(worker.calls[0], ("POST", "/ask", {"id": "send-reminder", "text": "Send the reminder to the supplier?", "choices": ["Send", "Skip", "idk, you decide"]}))
        bare = telegram.ask("Go on?", ["Yes", "No"], idk=False, call=worker)
        self.assertEqual(bare["choices"], ["Yes", "No"])
        self.assertRegex(bare["id"], r"^q-[0-9a-f]{12}$")
        self.assertEqual(telegram.ask("Go on?", ["Yes", "No"], idk=False, call=worker)["id"], bare["id"])  # the same words are the same question

    def test_a_question_without_choices_is_yes_or_no_and_a_choice_can_say_what_pressing_it_does(self):
        worker = FakeWorker({"/ask": (200, {"ok": True, "asked": True})})
        self.assertEqual(telegram.ask("Go on?", [], call=worker)["choices"], ["Yes", "No", "idk, you decide"])
        self.assertEqual(telegram.ask("Go on?", [], idk=False, call=worker)["choices"], ["Yes", "No"])
        self.assertNotIn("notes", worker.calls[0][2])  # nothing more goes to the Worker than before
        asked = telegram.ask("Send the reminder now?", ["Send it now | the mail goes out today", "Not yet  |  the draft stays, " + TOKEN], id="reminder", call=worker)
        self.assertEqual(asked, {"id": "reminder", "asked": True, "choices": ["Send it now", "Not yet", "idk, you decide"]})
        self.assertEqual(worker.calls[-1][2], {"id": "reminder", "text": "Send the reminder now?", "choices": ["Send it now", "Not yet", "idk, you decide"],
                                               "notes": ["the mail goes out today", "the draft stays, (hidden)", ""]})
        telegram.ask("Go on?", ["Yes | " + "x" * 200, "No"], call=worker)
        self.assertEqual([len(note) for note in worker.calls[-1][2]["notes"]], [120, 0, 0])
        one = telegram.ask("Go on?", ["Yes | it runs tonight", "No"], call=worker)["id"]
        self.assertNotEqual(one, telegram.ask("Go on?", ["Yes | it runs now", "No"], call=worker)["id"])  # other words under it: another question
        with self.assertRaises(telegram.TelegramError):
            telegram.ask("Go on?", ["x" * 29 + " | too long a word for a button"], call=worker)

    def test_an_answer_he_typed_is_read_as_any_other_and_named_as_typed(self):
        open_asks = {"asks": [{"id": "a", "text": "A?", "choices": ["Yes", "idk, you decide"], "at": 1, "answer": "On Monday, after the audit", "answered": 3, "typed": True},
                              {"id": "b", "text": "B?", "choices": ["Yes", "idk, you decide"], "at": 2, "answer": "Yes", "answered": 3}]}
        worker = FakeWorker({"/asks": (200, open_asks)})
        self.assertEqual(telegram.answer_of("a", call=worker), "On Monday, after the audit")
        self.assertEqual([telegram.typed(name, call=worker) for name in ("a", "b", "nobody")], [True, False, False])
        out, errors = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(telegram, "_call", worker), contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors):
            codes = [cli.main(["--root", tmp, "telegram", "answer", name]) for name in ("a", "b")]
            typed_note, _ = errors.getvalue(), cli.main(["--root", tmp, "telegram", "answers"])
        self.assertEqual((codes, out.getvalue().splitlines()[:2]), ([0, 0], ["On Monday, after the audit", "Yes"]))
        self.assertEqual(typed_note.strip(), telegram.TYPED_NOTE)  # said once, for the one that was typed
        self.assertIn("a: On Monday, after the audit (typed)", out.getvalue())

    def test_words_that_end_in_a_question_are_not_said_but_asked(self):
        for words in ("Shall I send it?", "Send it? ", 'He wrote "now?"', "**Send it?**", "\u9001\u4fe1\u3057\u307e\u3059\u304b\uff1f"):
            self.assertTrue(telegram.is_question(words), words)
        for words in ("Sent.", "Why? Because the build failed.", "See https://example.com/?page=2 for more.", ""):
            self.assertFalse(telegram.is_question(words), words)
        said, errors = [], io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(telegram, "say", lambda *args, **more: said.append(args)), contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
            refused = cli.main(["--root", tmp, "telegram", "say", "Shall", "I", "send", "it?"])
            fine = cli.main(["--root", tmp, "telegram", "say", "Sent it.", "--quiet"])
        self.assertEqual((refused, fine, len(said)), (2, 0, 1))
        self.assertIn("cairn telegram ask", errors.getvalue())

    def test_a_question_the_worker_would_refuse_is_refused_here(self):
        worker = FakeWorker()
        for text, choices, name in (("", ["Yes"], ""), ("Go on?", ["x" * 29], ""), ("Go on?", ["Yes", "yes"], ""),
                                    ("Go on?", list("abcdef"), ""), ("Go on?", ["Yes"], "Not An Id")):
            with self.assertRaises(telegram.TelegramError):
                telegram.ask(text, choices, id=name, call=worker)
        self.assertEqual(worker.calls, [])
        full = FakeWorker({"/ask": (429, {"error": "too_many_open"})})
        with self.assertRaisesRegex(telegram.TelegramError, "Twelve questions are open"):
            telegram.ask("Go on?", ["Yes"], call=full)

    def test_the_answer_is_read_waited_for_and_closed_with_one_line(self):
        open_asks = {"asks": [{"id": "a", "text": "A?", "choices": ["Yes", "idk, you decide"], "at": 1, "answer": None, "answered": None},
                              {"id": "b", "text": "B?", "choices": ["Yes", "idk, you decide"], "at": 2, "answer": "idk, you decide", "answered": 3}]}
        worker = FakeWorker({"/asks": (200, open_asks), "/asks/done": (200, {"ok": True, "answer": "idk, you decide"})})
        self.assertIsNone(telegram.answer_of("a", call=worker))
        self.assertEqual(telegram.answer_of("b", call=worker), "idk, you decide")
        with self.assertRaisesRegex(telegram.TelegramError, "No open question"):
            telegram.answer_of("c", call=worker)
        naps, now = [], [0.0]

        def nap(seconds):
            naps.append(seconds)
            now[0] += seconds
            if len(naps) == 2:
                open_asks["asks"][0]["answer"] = "Yes"

        self.assertEqual(telegram.wait_for("a", 60, call=worker, sleep=nap, clock=lambda: now[0]), "Yes")
        self.assertEqual(naps, [15, 15])
        open_asks["asks"][0]["answer"] = None
        self.assertIsNone(telegram.wait_for("a", 20, call=worker, sleep=nap, clock=lambda: now[0]))
        self.assertEqual(telegram.told("b", "I parked it:  nothing was\nsent.", call=worker), "idk, you decide")
        self.assertEqual(worker.calls[-1], ("POST", "/asks/done", {"id": "b", "text": "I parked it: nothing was sent."}))


HARNESS = """
async ([source, steps, key]) => {
  const address = URL.createObjectURL(new Blob([source], { type: "text/javascript" }));
  const mod = await import(address);
  const kept = new Map();
  const env = {
    CAIRN_KEY: key,
    STORE: {
      get: async (name) => (kept.has(name) ? kept.get(name) : null),
      put: async (name, value) => void kept.set(name, value),
      delete: async (name) => void kept.delete(name),
      list: async ({ prefix }) => ({ keys: [...kept.keys()].filter((name) => name.startsWith(prefix)).map((name) => ({ name })) }),
    },
  };
  const results = [];
  for (const step of steps) {
    const sent = [];
    if (step.env) Object.assign(env, step.env);  // settings of the Worker, as `wrangler secret put` would set them
    const fakeFetch = async (url, init) => {
      const method = url.split("/").pop();
      if (url.includes("/file/bot")) {
        sent.push({ url, method });
        return new Response(new Uint8Array([255, 216, 255, 7]));
      }
      let body = {};
      if (init.body instanceof FormData) {
        for (const [name, value] of init.body.entries()) {
          if (typeof value === "string") {
            try { body[name] = JSON.parse(value); } catch { body[name] = value; }
          } else {
            const bytes = new Uint8Array(await value.arrayBuffer());
            body[name] = { file: value.name, type: value.type, size: bytes.length, head: Array.from(bytes.slice(0, 4)) };
          }
        }
      } else {
        body = JSON.parse(init.body);
      }
      sent.push({ url, method, body });
      const refused = [].concat(step.refuse || []).includes(method);
      if (method === 'sendMediaGroup' && !refused) {
        return Response.json({ok: true, result: body.media.map((_, i) => ({message_id: 501 + i}))});
      }
      const result = { username: "cairn_status_bot", id: 77, message_id: 500, file_path: "photos/file_1.jpg", url: "https://cairn-telegram.example.workers.dev/hook", total_count: step.photos || 0 };
      return new Response(JSON.stringify(refused ? { ok: false, description: step.description || "" } : { ok: true, result }));
    };
    if (step.fix) {
      // ids are random: the test names the last job, so its later steps can speak of it
      const held = JSON.parse(kept.get("jobs"));
      held[held.length - 1].id = step.fix;
      kept.set("jobs", JSON.stringify(held));
      results.push({});
      continue;
    }
    if (step.forget) {
      kept.delete(step.forget);
      results.push({});
      continue;
    }
    if (step.daily) {
      results.push({ result: await mod.daily(env, fakeFetch, step.now), sent });
      continue;
    }
    const request = new Request("https://cairn-telegram.example.workers.dev" + step.path, {
      method: step.method,
      headers: step.headers || {},
      body: step.raw !== undefined ? new TextEncoder().encode(step.raw) : step.body === undefined ? undefined : JSON.stringify(step.body),
    });
    const response = await mod.handle(request, step.unset ? {} : env, fakeFetch, step.now);
    if ((response.headers.get("Content-Type") || "").startsWith("image/png")) {
      const bytes = new Uint8Array(await response.arrayBuffer());
      const view = new DataView(bytes.buffer);
      const shown = await createImageBitmap(new Blob([bytes], { type: "image/png" }));  // a browser can open it
      results.push({ status: response.status, png: { size: bytes.length, head: Array.from(bytes.slice(0, 4)), width: view.getUint32(16), height: view.getUint32(20), opened: [shown.width, shown.height] }, sent });
      continue;
    }
    if ((response.headers.get("Content-Type") || "").startsWith("image/")) {
      results.push({ status: response.status, type: response.headers.get("Content-Type"), bytes: Array.from(new Uint8Array(await response.arrayBuffer())), sent });
      continue;
    }
    results.push({ status: response.status, body: await response.json(), sent });
  }
  return { results, kept: Object.fromEntries(kept) };
}
"""

AUTH = {"Authorization": "Bearer " + KEY}
HOOK = {"X-Telegram-Bot-Api-Secret-Token": hashlib.sha256((KEY + ":hook").encode()).hexdigest()}
CODE = "pair-code-1234"
T0 = 1_794_571_200_000  # 2026-11-13T12:00Z
HOUR = 3_600_000
MINUTE = 60_000
WIB = 7 * 60  # the computers' clocks are UTC+7

MAC_KEY = "the-macbook-makes-a-key-of-its-own-0123456789"
MAC_AUTH = {"Authorization": "Bearer " + MAC_KEY}
MAC_MARK = hashlib.sha256(MAC_KEY.encode()).hexdigest()
MAC_CODE = MAC_MARK[:4].upper()
ASUS_ID = "asus-expertbook-p5405csa"
MAC_ID = "macbook-pro-15-4"


def message(chat, text, now=T0):
    return {"method": "POST", "path": "/hook", "headers": HOOK, "body": {"message": {"chat": {"id": chat}, "text": text}}, "now": now}


def button(chat, data, now=T0, photo=True, message_id=9):
    under = {"message_id": message_id, "chat": {"id": chat}}
    if photo:
        under["photo"] = [{"file_id": "x"}]
    return {"method": "POST", "path": "/hook", "headers": HOOK, "body": {"callback_query": {"id": "q1", "data": data, "message": under}}, "now": now}


def figures(name, short, **over):
    """What one computer hands over, as cairn/telegram.py makes it."""
    found = {
        "v": 2, "name": name, "short": short, "day": "2026-11-13", "date": "Fri 13 Nov",
        "app": {"version": "1.0.0", "build": "5ba5fd8", "state": "running"},
        "brain": {"ok": True, "text": "in sync with GitHub"},
        "watcher": {"ok": True, "text": "running"},
        "phone": {"on": True, "text": "on, 2 phones paired"},
        "load": {"level": "light", "cpu": 45, "ram": 40, "power": "plugged in 100%", "uptime": "38 h since restart", "net": "good", "idle": 2, "why": ""},
        "mine": {"sessions": 3, "live": 1, "minutes": 140},
        "today": {"sessions": 5, "shipped": 2, "partial": 1, "dropped": 0, "done": 1, "live": 1, "minutes": 167, "passed": 12, "failed": 0},
        "liveNow": 2, "live": ["Add dark mode <to> the settings page", "Fix the GPX import"], "liveMore": 0,
        "tasks": {"todo": 17, "doing": 1},
        "week": [{"d": day, "m": 60 * at} for at, day in enumerate(["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"])],
        "github": {"used": 42, "limit": 2000, "pct": 2, "resets": "2026-12-01", "level": "ok"},
        "use": {"screen": 164, "hours": [0] * 8 + [29, 32, 10, 16, 35] + [0] * 11},
        "sessions": [{"t": "Add dark mode <to> the settings page", "pc": "ASUS", "at": "09:00", "p": 40},
                     {"t": "Fix the GPX import", "pc": "Mac", "at": "12 Nov", "p": None}],
        "doing": ["Ship the importer"],
        "handoffs": [{"t": "Deploy the Worker again", "from": "Mac", "to": "ASUS", "state": "picked up"},
                     {"t": "Check the phone page", "from": "ASUS", "to": "Mac", "state": "waiting"}],
        "handoffsOpen": 3,
        "problems": [], "alerts": [],
    }
    found.update(over)
    return {key: value for key, value in found.items() if value is not None}  # None: this computer does not have it


def hand_over(name, short, headers=AUTH, now=T0, **over):
    return {"method": "PUT", "path": "/status", "headers": headers, "now": now,
            "body": {"machine": name, "short": short, "text": f"Cairn · {name}", "facts": figures(name, short, **over), "hour": 21, "offset": WIB}}


SETUP = {"method": "POST", "path": "/setup", "headers": AUTH, "body": {"token": TOKEN, "code": CODE}, "now": T0}
STATUS = {"method": "PUT", "path": "/status", "headers": AUTH, "body": {"text": "All good.", "hour": 21, "offset": WIB}, "now": T0}  # a Cairn from before
PAIR = message(42, "/start " + CODE)
ASUS = hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS")
MAC = hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, mine={"sessions": 2, "live": 1, "minutes": 61},
                app={"version": "1.0.0", "build": "5ba5fd8", "state": "closed"}, watcher={"ok": None, "text": "off, the app is closed"},
                phone=None, use=None)
JOIN = {"method": "POST", "path": "/join", "body": {"machine": "MacBook Pro 15,4", "short": "Mac", "key": MAC_MARK}, "now": T0}
LET_IN = button(42, f"j:{MAC_CODE}:{MAC_ID}", photo=False)
TWO = [SETUP, ASUS, PAIR, JOIN, LET_IN, MAC]  # a bot, a paired chat and two computers that report
# The same two, where the owner switched on what the chat may ask: the Mac everything, the ASUS questions only.
ABLE = [SETUP, hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", can=["ask"]), PAIR, JOIN, LET_IN,
        hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + MINUTE, can=["ask", "do", "run"], actions=["sync", "pull-repos"])]
LATER = T0 + 2 * MINUTE


def said(chat, text, message_id, now=LATER):
    return {"method": "POST", "path": "/hook", "headers": HOOK, "now": now,
            "body": {"message": {"message_id": message_id, "chat": {"id": chat}, "text": text}}}


def jobs(headers=MAC_AUTH, machine="", now=LATER):
    return {"method": "GET", "path": "/jobs" + (f"?machine={machine}" if machine else ""), "headers": headers, "now": now}


def moved(step, job, headers=MAC_AUTH, now=LATER, **body):
    return {"method": "POST", "path": "/jobs/" + step, "headers": headers, "now": now, "body": {"id": job, **body}}
PROFILE_CALLS = ["getWebhookInfo", "setWebhook", "setMyCommands", "setMyShortDescription", "setMyDescription",
                 "setChatMenuButton", "getMe", "getUserProfilePhotos", "setMyProfilePhoto"]


def labels(markup):
    return [[key["text"] for key in row] for row in markup["inline_keyboard"]]


@unittest.skipIf(sync_playwright is None and not REQUIRE, "playwright not installed")
class WorkerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, base = start_static_server()  # crypto.subtle needs a secure context: 127.0.0.1 is one
        cls.pw = sync_playwright().start()
        cls.browser = launch_browser(cls.pw)
        cls.page = cls.browser.new_page()
        cls.page.goto(base + "manifest.webmanifest")
        # The Worker is two files (its code, and the letters and photo it draws with); a browser test
        # has no bundler, so the second is put in front of the first as one module.
        art = ART.read_text(encoding="utf-8").replace("export const ", "const ")
        code = WORKER.read_text(encoding="utf-8")
        line = 'import { FACES, COVERAGE, PHOTO } from "./cairn-telegram-art.js";'
        assert line in code
        cls.source = art + code.replace(line, "")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def run_steps(self, steps):
        return self.page.evaluate(HARNESS, [self.source, steps, KEY])

    def test_everything_but_the_hook_and_asking_in_needs_a_key(self):
        out = self.run_steps([
            {"method": "GET", "path": "/"},
            {"method": "GET", "path": "/state"},
            {"method": "PUT", "path": "/status", "headers": {"Authorization": "Bearer wrong"}, "body": {"text": "x"}},
            {"method": "POST", "path": "/setup", "body": {"token": TOKEN, "code": CODE}},
            {"method": "POST", "path": "/hook", "body": {"message": {"chat": {"id": 1}, "text": "/status"}}},
            {"method": "GET", "path": "/picture"},
            {"method": "POST", "path": "/computers", "body": {"machine": "x"}},
            {"method": "POST", "path": "/profile"},
            {"method": "GET", "path": "/state", "headers": AUTH, "unset": True},
            {"method": "GET", "path": "/nothing", "headers": AUTH},
        ])["results"]
        self.assertEqual([r["status"] for r in out], [200, 403, 403, 403, 403, 403, 403, 403, 500, 404])
        self.assertEqual(sum(len(r["sent"]) for r in out), 0)

    def test_setup_points_telegram_at_the_hook_writes_the_profile_and_keeps_the_token_to_itself(self):
        out = self.run_steps([SETUP, {"method": "GET", "path": "/state", "headers": AUTH}])
        setup, state = out["results"]
        self.assertEqual(setup["body"], {"bot": "cairn_status_bot"})
        self.assertEqual([call["method"] for call in setup["sent"]], ["getMe", "setWebhook", *PROFILE_CALLS])
        hook = setup["sent"][1]["body"]
        self.assertEqual(hook["url"], "https://cairn-telegram.example.workers.dev/hook")
        self.assertEqual(hook["secret_token"], HOOK["X-Telegram-Bot-Api-Secret-Token"])
        self.assertEqual(hook["allowed_updates"], ["message", "callback_query"])  # button presses come as callback queries
        self.assertEqual(state["body"], {"bot": "cairn_status_bot", "paired": False, "waiting": True, "at": None, "hour": 21,
                                         "sent": "", "computers": [], "asking": [], "profile": 2})
        self.assertNotIn(TOKEN, json.dumps(state["body"]))

    def test_the_profile_says_what_the_bot_does_and_gives_it_the_apps_icon(self):
        setup = self.run_steps([SETUP])["results"][0]
        by_method = {call["method"]: call["body"] for call in setup["sent"][2:]}
        commands = by_method["setMyCommands"]["commands"]
        self.assertEqual([entry["command"] for entry in commands], ["status", "today", "live", "bots", "tasks", "handoffs", "ask", "do", "run", "alerts", "help"])
        self.assertTrue(all(3 <= len(entry["description"]) <= 256 for entry in commands))
        self.assertLessEqual(len(by_method["setMyShortDescription"]["short_description"]), 120)  # Telegram's limits
        self.assertLessEqual(len(by_method["setMyDescription"]["description"]), 512)
        self.assertIn("/status", by_method["setMyDescription"]["description"])
        self.assertEqual(by_method["setChatMenuButton"]["menu_button"], {"type": "commands"})
        photo = by_method["setMyProfilePhoto"]
        self.assertEqual(photo["photo"], {"type": "static", "photo": "attach://file"})
        self.assertEqual((photo["file"]["type"], photo["file"]["head"][:3]), ("image/jpeg", [0xFF, 0xD8, 0xFF]))
        self.assertGreater(photo["file"]["size"], 5000)
        self.assertNotIn("setMyName", by_method)  # the name stays as its owner chose it

    def test_a_photo_that_is_there_is_kept_unless_the_profile_is_asked_for_again(self):
        out = self.run_steps([{**SETUP, "photos": 1}, {"method": "POST", "path": "/profile", "headers": AUTH, "photos": 1, "now": T0}])
        setup, again = out["results"]
        self.assertNotIn("setMyProfilePhoto", [call["method"] for call in setup["sent"]])
        self.assertEqual(json.loads(out["kept"]["profile"])["done"]["photo"], True)
        self.assertEqual([call["method"] for call in again["sent"]], PROFILE_CALLS)
        self.assertEqual(again["body"]["done"], {"buttons": True, "commands": True, "about": True, "description": True, "menu": True, "photo": True})

    def test_a_worker_put_over_an_older_one_writes_the_profile_by_itself_once(self):
        # The older Worker left a bot and a chat but no profile: the hourly run (or the first status) writes it.
        out = self.run_steps([SETUP, STATUS, PAIR, {"forget": "profile"},
                              {"daily": True, "now": T0 + HOUR}, {"daily": True, "now": T0 + HOUR + MINUTE}, STATUS])
        first, second, status = out["results"][4:]
        self.assertEqual([call["method"] for call in first["sent"]], PROFILE_CALLS)
        self.assertEqual(first["sent"][1]["body"]["url"], "https://cairn-telegram.example.workers.dev/hook")  # the address it had
        self.assertEqual(first["sent"][1]["body"]["allowed_updates"], ["message", "callback_query"])
        self.assertNotIn("drop_pending_updates", first["sent"][1]["body"])
        self.assertEqual((second["sent"], status["sent"]), ([], []))

    def test_setup_refuses_bad_input_and_tokens_telegram_does_not_know(self):
        out = self.run_steps([
            {**SETUP, "body": {"token": "nope", "code": CODE}},
            {**SETUP, "body": {"token": TOKEN, "code": "short"}},
            {**SETUP, "refuse": "getMe"},
        ])
        self.assertEqual([r["status"] for r in out["results"]], [400, 400, 400])
        self.assertEqual(out["results"][2]["body"], {"error": "telegram_refused_token"})
        self.assertEqual(out["kept"], {})

    def test_only_the_right_code_pairs_a_chat(self):
        out = self.run_steps([SETUP, STATUS, message(666, "/start wrong-code-000"), message(666, "/status"), PAIR, message(666, "/start " + CODE)])
        _, _, wrong, stranger, paired, replay = out["results"]
        self.assertEqual(len(wrong["sent"]), 1)
        self.assertIn("run <code>cairn telegram setup</code>", wrong["sent"][0]["body"]["text"])  # what is typed is set as code
        self.assertEqual(stranger["sent"], [])  # strangers learn nothing
        self.assertEqual([call["body"]["chat_id"] for call in paired["sent"]], [42, 42])
        self.assertIn("Paired. Cairn reports here every day at 21:00", paired["sent"][0]["body"]["text"])
        self.assertIn("All good.", paired["sent"][1]["body"]["text"])
        self.assertEqual(json.loads(out["kept"]["chat"]), {"id": 42})
        self.assertNotIn("pair", out["kept"])  # the code works once
        self.assertNotIn("All good.", json.dumps(replay["sent"]))

    def test_a_cairn_from_before_is_still_reported_as_it_was(self):
        out = self.run_steps([SETUP, STATUS, PAIR, message(42, "/status"), message(42, "hello"),
                              {"daily": True, "now": T0 + 2 * HOUR}, {"daily": True, "now": T0 + 26 * HOUR}])
        asked, other, due, next_day = out["results"][3:]
        self.assertEqual(asked["sent"][0]["body"]["text"], "All good.\n\nAs of 19:00.")
        self.assertIn("Every computer is quiet", other["sent"][0]["body"]["text"])  # plain words are a question, and nobody can take it
        self.assertEqual(due["sent"][0]["body"]["text"], "All good.\n\nAs of 19:00.")
        self.assertTrue(next_day["sent"][0]["body"]["text"].startswith("<b>Cairn has been quiet since 2026-11-13 19:00 (26 h ago)"))

    def test_a_named_status_takes_the_place_of_the_old_one(self):
        out = self.run_steps([SETUP, STATUS, ASUS, {"method": "GET", "path": "/state", "headers": AUTH}])
        self.assertNotIn("status", out["kept"])
        self.assertEqual(out["results"][3]["body"]["computers"], [{"name": "ASUS EXPERTBOOK P5405CSA", "short": "ASUS", "key": True, "at": T0}])
        self.assertEqual(json.loads(out["kept"]["pc:" + ASUS_ID])["facts"]["today"]["sessions"], 5)

    def test_a_second_computer_is_let_in_from_the_chat_and_only_then_reports(self):
        out = self.run_steps([SETUP, ASUS, PAIR, MAC, JOIN, MAC, JOIN, LET_IN, MAC, JOIN,
                              {"method": "GET", "path": "/state", "headers": MAC_AUTH}])
        early, asked, still, again, pressed, reports, joined, state = out["results"][3:]
        self.assertEqual((early["status"], still["status"]), (403, 403))  # nobody let it in yet
        self.assertEqual(asked["body"], {"waiting": True, "code": MAC_CODE})
        ask = asked["sent"][0]["body"]
        self.assertEqual(ask["chat_id"], 42)
        self.assertIn(f'"MacBook Pro 15,4" asks to report here too (code {MAC_CODE}', ask["text"])
        self.assertEqual(labels(ask["reply_markup"]), [["Add it", "No"]])
        self.assertEqual(ask["reply_markup"]["inline_keyboard"][0][0]["callback_data"], f"j:{MAC_CODE}:{MAC_ID}")
        self.assertEqual((again["body"], again["sent"]), ({"waiting": True, "code": MAC_CODE}, []))  # asked once, not at every try
        self.assertEqual([call["method"] for call in pressed["sent"]], ["answerCallbackQuery", "editMessageText"])
        self.assertIn('"MacBook Pro 15,4" reports here from now on', pressed["sent"][1]["body"]["text"])
        self.assertEqual((reports["status"], reports["body"]), (200, {"kept": True, "computers": 2}))
        self.assertEqual(joined["body"], {"joined": True})
        self.assertEqual([entry["short"] for entry in state["body"]["computers"]], ["ASUS", "Mac"])
        self.assertEqual(state["body"]["computers"][1]["key"], False)
        kept = json.loads(out["kept"]["computers"])[MAC_ID]
        self.assertEqual(kept["key"], MAC_MARK)  # the digest of its key, never the key
        self.assertNotIn(MAC_KEY, json.dumps(out["kept"]))
        self.assertEqual(json.loads(out["kept"]["waiting"]), {})

    def test_no_in_the_chat_or_a_wrong_code_lets_nobody_in(self):
        out = self.run_steps([SETUP, ASUS, PAIR, JOIN, button(42, f"j:0000:{MAC_ID}", photo=False), button(666, f"j:{MAC_CODE}:{MAC_ID}", photo=False),
                              button(42, f"n:{MAC_CODE}:{MAC_ID}", photo=False), MAC])
        wrong, stranger, refused, after = out["results"][4:]
        self.assertIn("no longer waiting", wrong["sent"][1]["body"]["text"])
        self.assertEqual(stranger["sent"], [])
        self.assertIn("was not added", refused["sent"][1]["body"]["text"])
        self.assertEqual(after["status"], 403)
        self.assertEqual(list(json.loads(out["kept"]["computers"])), [ASUS_ID])

    def test_the_computer_with_the_key_can_let_one_in_and_take_one_out(self):
        computers = lambda body: {"method": "POST", "path": "/computers", "headers": AUTH, "body": body, "now": T0}  # noqa: E731
        out = self.run_steps([SETUP, ASUS, PAIR, computers({"machine": "mac"}), JOIN, computers({"machine": "mac"}), MAC,
                              computers({"machine": "Mac", "allow": False}), MAC])
        nothing, _, added, reports, removed, after = out["results"][3:]
        self.assertEqual((nothing["status"], nothing["body"]), (404, {"error": "nothing_waiting"}))
        self.assertEqual(added["body"], {"added": "MacBook Pro 15,4"})
        self.assertEqual(reports["status"], 200)
        self.assertEqual(removed["body"], {"removed": MAC_ID})
        self.assertEqual(after["status"], 403)
        self.assertNotIn("pc:" + MAC_ID, out["kept"])

    def test_a_computer_that_was_let_in_can_only_hand_over_its_own_status(self):
        posing = {**MAC, "body": {**MAC["body"], "machine": "ASUS EXPERTBOOK P5405CSA"}}
        out = self.run_steps([*TWO, posing, {"method": "POST", "path": "/send", "headers": MAC_AUTH}, {"method": "POST", "path": "/off", "headers": MAC_AUTH},
                              {"method": "POST", "path": "/computers", "headers": MAC_AUTH, "body": {"machine": "asus", "allow": False}},
                              {"method": "POST", "path": "/setup", "headers": MAC_AUTH, "body": {"token": TOKEN, "code": CODE}},
                              {"method": "GET", "path": "/picture", "headers": MAC_AUTH}])
        posed, *refused = out["results"][len(TWO):]
        self.assertEqual(posed["status"], 200)
        self.assertEqual(json.loads(out["kept"]["pc:" + ASUS_ID])["facts"]["name"], "ASUS EXPERTBOOK P5405CSA")  # untouched
        self.assertEqual(json.loads(out["kept"]["pc:" + MAC_ID])["facts"]["mine"]["sessions"], 2)
        self.assertEqual([r["status"] for r in refused], [403, 403, 403, 403, 403])
        self.assertEqual(sum(len(r["sent"]) for r in refused), 0)

    def test_asking_in_cannot_be_used_to_fill_the_chat(self):
        ask = lambda at: {**JOIN, "body": {"machine": f"Stranger {at}", "key": hashlib.sha256(str(at).encode()).hexdigest()}, "now": T0 + at * MINUTE}  # noqa: E731
        out = self.run_steps([SETUP, ASUS, {**JOIN}, PAIR, *[ask(at) for at in range(8)], {**JOIN, "body": {"machine": "x", "key": "not-a-digest"}},
                              {"method": "GET", "path": "/state", "headers": AUTH}])
        unpaired, *asked = out["results"][2:]
        self.assertEqual((unpaired["status"], unpaired["body"], unpaired["sent"]), (409, {"error": "no_bot"}, []))
        self.assertEqual(sum(len(r["sent"]) for r in asked[1:9]), 3)  # three questions a day at most
        self.assertEqual(asked[9]["status"], 400)
        self.assertEqual(len(out["results"][-1]["body"]["asking"]), 4)  # and four kept waiting
        self.assertEqual(list(json.loads(out["kept"]["computers"])), [ASUS_ID])

    def test_the_report_is_a_picture_a_few_lines_and_buttons(self):
        out = self.run_steps([*TWO, message(42, "/status", now=T0 + 5 * MINUTE)])
        sent = out["results"][-1]["sent"]
        self.assertEqual([call["method"] for call in sent], ["sendPhoto"])
        body = sent[0]["body"]
        self.assertEqual((body["chat_id"], body["parse_mode"]), (42, "HTML"))
        self.assertEqual((body["photo"]["type"], body["photo"]["head"]), ("image/png", [137, 80, 78, 71]))
        lines = body["caption"].splitlines()
        self.assertEqual(lines, [
            "<b>Cairn · Fri 13 Nov</b>",
            "All good.",
            "",
            "<b>ASUS</b> on, light load, 3 sessions, 1 live",
            "<b>Mac</b> on, light load, 2 sessions, 1 live",
            "<b>Today</b> 5 sessions, 2 shipped, 2h 47m",
        ])
        self.assertEqual(labels(body["reply_markup"]), [["ASUS", "Mac", "Today"], ["Live", "Tasks", "Handoffs"], ["Refresh"]])
        self.assertEqual(body["reply_markup"]["inline_keyboard"][0][1]["callback_data"], "v:" + MAC_ID)

    def test_a_button_puts_another_view_in_the_place_of_the_one_shown(self):
        out = self.run_steps([*TWO, button(42, "v:" + MAC_ID), button(42, "v:day"), button(42, "v:all"), button(666, "v:all"),
                              button(42, "v:" + MAC_ID, photo=False), {**button(42, "v:all"), "refuse": "editMessageMedia", "description": "Bad Request: message is not modified"},
                              button(42, "nonsense")])
        computer, day, overview, stranger, no_photo, same, nonsense = out["results"][len(TWO):]
        self.assertEqual([call["method"] for call in computer["sent"]], ["answerCallbackQuery", "editMessageMedia"])
        edit = computer["sent"][1]["body"]
        self.assertEqual((edit["chat_id"], edit["message_id"], edit["media"]["type"], edit["media"]["media"]), (42, 9, "photo", "attach://picture"))
        self.assertEqual(edit["picture"]["head"], [137, 80, 78, 71])
        caption = edit["media"]["caption"].splitlines()
        self.assertEqual(caption[:3], ["<b>MacBook Pro 15,4</b>", "On, as of 19:00", "Light load: processor 45%, memory 40%, plugged in 100%"])
        self.assertIn("Cairn app closed (5ba5fd8) · brain in sync with GitHub · watcher off, the app is closed", caption)
        self.assertEqual(labels(edit["reply_markup"]), [["Overview", "ASUS", "Today"], ["Live", "Tasks", "Handoffs"], ["Refresh"]])
        today = day["sent"][1]["body"]["media"]["caption"]
        self.assertIn("5 AI sessions: 2 shipped, 1 partial, 1 done, 1 live", today)
        self.assertIn("<b>Live</b>\n· Add dark mode &lt;to&gt; the settings page\n· Fix the GPX import\n\n", today)  # a title cannot break the markup
        self.assertIn("Tasks: 17 to do, 1 in progress", today)
        self.assertIn("GitHub Actions: 42 of 2,000 free minutes (2%)", today)
        self.assertEqual(labels(day["sent"][1]["body"]["reply_markup"]), [["Overview", "ASUS", "Mac"], ["Live", "Tasks", "Handoffs"], ["Refresh"]])
        self.assertTrue(overview["sent"][1]["body"]["media"]["caption"].startswith("<b>Cairn · Fri 13 Nov</b>"))
        self.assertEqual(stranger["sent"], [])
        self.assertEqual([call["method"] for call in no_photo["sent"]], ["answerCallbackQuery", "sendPhoto"])  # nothing to put it in place of
        self.assertEqual([call["method"] for call in same["sent"]], ["answerCallbackQuery", "editMessageMedia"])  # a Refresh with nothing new
        self.assertEqual([call["method"] for call in nonsense["sent"]], ["answerCallbackQuery"])

    def test_a_computer_that_stopped_reporting_is_shown_as_quiet_and_its_problems_are_dropped(self):
        late = T0 + 2 * HOUR
        troubled = hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, problems=["the session watcher stopped"])
        out = self.run_steps([*TWO[:-1], troubled, message(42, "/status", now=T0 + MINUTE),
                              hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", now=late, alerts=["1 check failed in today's sessions"]),
                              message(42, "/status", now=late + MINUTE), button(42, "v:" + MAC_ID, now=late + MINUTE),
                              message(42, "/status", now=late + 2 * HOUR)])
        both, _, one, computer, none = out["results"][len(TWO):]
        self.assertEqual(both["sent"][0]["body"]["caption"].splitlines()[1], "Needs a look: the session watcher stopped (Mac).")
        caption = one["sent"][0]["body"]["caption"].splitlines()
        self.assertEqual(caption[1], "Needs a look: 1 check failed in today's sessions.")
        self.assertEqual(caption[2:5], ["", "<b>ASUS</b> on, light load, 3 sessions, 1 live", "<b>Mac</b> quiet since 19:00 (2 h ago)"])
        self.assertEqual(computer["sent"][1]["body"]["media"]["caption"].splitlines()[1], "Quiet since 19:00 (2 h ago)")
        self.assertEqual(none["sent"][0]["body"]["caption"].splitlines()[1], "Every computer is quiet.")

    def test_nobody_at_the_keyboard_is_said(self):
        idle = hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", load={"level": "light", "cpu": 3, "ram": 40, "idle": 200})
        out = self.run_steps([SETUP, idle, PAIR])
        self.assertIn("<b>ASUS</b> on, nobody at it for 3h 20m, light load", out["results"][2]["sent"][1]["body"]["caption"])

    def test_every_view_is_a_picture_a_browser_can_open(self):
        picture = lambda view: {"method": "GET", "path": "/picture?view=" + view, "headers": AUTH, "now": T0 + MINUTE}  # noqa: E731
        out = self.run_steps([*TWO, picture("all"), picture("day"), picture(ASUS_ID), picture(MAC_ID), picture("nobody")])
        overview, day, asus, mac, unknown = [r["png"] for r in out["results"][len(TWO):]]
        for png in (overview, day, asus, mac):
            self.assertEqual((png["head"], png["width"]), ([137, 80, 78, 71], 800))
            self.assertEqual(png["opened"], [800, png["height"]])
            self.assertTrue(500 < png["height"] < 1000 and 5000 < png["size"] < 60000, png)
        self.assertGreater(asus["height"], mac["height"])  # the Mac has no hours at the keyboard to draw
        self.assertEqual(unknown, overview)  # a view nobody knows is the overview

    def test_figures_that_are_missing_or_odd_still_make_a_report(self):
        bare = {"method": "PUT", "path": "/status", "headers": AUTH, "now": T0,
                "body": {"machine": "Odd PC", "text": "x", "facts": {"load": "?", "today": None, "week": [1, "a"], "live": "no", "problems": "x"}}}
        out = self.run_steps([SETUP, bare, PAIR, button(42, "v:odd-pc"), button(42, "v:day")])
        paired, computer, day = out["results"][2:]
        self.assertEqual([call["method"] for call in paired["sent"]], ["sendMessage", "sendPhoto"])
        self.assertEqual(computer["sent"][1]["method"], "editMessageMedia")
        self.assertIn("No AI sessions today.", day["sent"][1]["body"]["media"]["caption"])
        too_much = {**bare, "body": {**bare["body"], "facts": {"live": ["x" * 9000]}}}
        self.assertEqual(self.run_steps([SETUP, too_much])["results"][1]["status"], 400)

    def test_daily_report_goes_once_at_the_chosen_local_hour(self):
        # 12:00Z is 19:00 on the computers, so 21:00 there is two hours later.
        out = self.run_steps([
            *TWO,
            {"daily": True, "now": T0 + HOUR},
            {"daily": True, "now": T0 + 2 * HOUR},
            {"daily": True, "now": T0 + 3 * HOUR},
            {"daily": True, "now": T0 + 25 * HOUR},
            {"daily": True, "now": T0 + 26 * HOUR},
        ])
        early, due, again, next_early, next_due = out["results"][len(TWO):]
        self.assertEqual(early["result"], {"sent": False, "why": "too_early"})
        self.assertEqual(due["result"], {"sent": True, "view": "all"})
        self.assertEqual([call["method"] for call in due["sent"]], ["sendPhoto"])
        self.assertEqual(again["result"], {"sent": False, "why": "already_sent"})
        self.assertEqual(next_early["result"]["why"], "too_early")
        self.assertEqual(next_due["result"]["sent"], True)
        caption = next_due["sent"][0]["body"]["caption"].splitlines()
        self.assertEqual(caption[1], "Every computer is quiet.")
        self.assertEqual(caption[2:4], ["", "<b>ASUS</b> quiet since 11-13 19:00 (26 h ago)"])

    def test_the_daily_report_is_also_mailed_once_a_day_when_a_relay_is_set(self):
        relay = {"MAIL_URL": "https://mail.example/relay/exec", "MAIL_SECRET": "the-relay-asks-for-this"}
        out = self.run_steps([
            *TWO,
            {"daily": True, "now": T0 + 2 * HOUR, "env": relay},
            {"daily": True, "now": T0 + 3 * HOUR},
            {"method": "POST", "path": "/send", "headers": AUTH, "now": T0 + 4 * HOUR},
            {"daily": True, "now": T0 + 26 * HOUR},
        ])
        due, again, by_hand, next_day = out["results"][len(TWO):]
        self.assertEqual(due["result"], {"sent": True, "view": "all"})
        self.assertEqual([call["method"] for call in due["sent"]], ["sendPhoto", "exec"])
        chat, mail = due["sent"]
        self.assertEqual(mail["url"], relay["MAIL_URL"])
        self.assertEqual(mail["body"]["secret"], relay["MAIL_SECRET"])
        self.assertEqual(mail["body"]["subject"], "Cairn daily report, 2026-11-13")
        self.assertEqual(mail["body"]["html"], chat["body"]["caption"].replace("\n", "<br>\n"))  # the lines the chat got
        self.assertEqual(sorted(mail["body"]), ["html", "secret", "subject"])  # no address: the relay writes to its owner only
        self.assertEqual(again["sent"], [])  # the same day: no second report, no second mail
        self.assertEqual([call["method"] for call in by_hand["sent"]], ["sendPhoto"])  # a report asked for by hand is not mailed
        self.assertEqual([call["method"] for call in next_day["sent"]], ["sendPhoto", "exec"])
        self.assertEqual(next_day["sent"][1]["body"]["subject"], "Cairn daily report, 2026-11-14")
        self.assertEqual(json.loads(out["kept"]["mailed"]), {"day": "2026-11-14"})

    def test_a_mail_that_fails_costs_the_mail_and_is_never_sent_twice(self):
        relay = {"MAIL_URL": "https://mail.example/relay/exec", "MAIL_SECRET": "the-relay-asks-for-this"}
        out = self.run_steps([
            *TWO,
            {"daily": True, "now": T0 + 2 * HOUR, "env": relay, "refuse": "exec"},
            {"forget": "sent"},  # as if the run was cut off before it marked the report as sent
            {"daily": True, "now": T0 + 3 * HOUR},
        ])
        refused, _, second = out["results"][len(TWO):]
        self.assertEqual(refused["result"], {"sent": True, "view": "all"})  # the report itself went
        self.assertEqual([call["method"] for call in refused["sent"]], ["sendPhoto", "exec"])
        self.assertEqual(second["result"]["sent"], True)
        self.assertNotIn("exec", [call["method"] for call in second["sent"]])  # the day was marked before the mail left
        self.assertEqual(json.loads(out["kept"]["sent"]), {"day": "2026-11-13"})

    def test_a_picture_telegram_refuses_does_not_cost_the_report(self):
        out = self.run_steps([
            *TWO,
            {"daily": True, "now": T0 + 2 * HOUR, "refuse": "sendPhoto"},
            {"daily": True, "now": T0 + 26 * HOUR, "refuse": ["sendPhoto", "sendMessage"]},
            {"daily": True, "now": T0 + 27 * HOUR},
        ])
        words_only, failed, retried = out["results"][len(TWO):]
        self.assertEqual([call["method"] for call in words_only["sent"]], ["sendPhoto", "sendMessage"])
        self.assertEqual(words_only["result"]["sent"], True)
        fallback = words_only["sent"][1]["body"]
        self.assertTrue(fallback["text"].startswith("<b>Cairn · Fri 13 Nov</b>"))
        self.assertEqual(labels(fallback["reply_markup"]), [["ASUS", "Mac", "Today"], ["Live", "Tasks", "Handoffs"], ["Refresh"]])
        self.assertFalse(failed["result"]["sent"])
        self.assertEqual(retried["result"]["sent"], True)  # tried again the next hour
        self.assertEqual([call["method"] for call in retried["sent"]], ["sendMessage"])  # and in words: see the next test

    def test_a_second_try_answers_in_words_so_a_picture_that_is_too_dear_never_costs_the_answer(self):
        # A request that runs out of processor time is cut off with nothing sent; Telegram then sends the
        # same update again, and the hourly run comes round again.
        asked = {**message(42, "/status"), "body": {"update_id": 501, "message": {"chat": {"id": 42}, "text": "/status"}}}
        pressed = button(42, "v:day")
        pressed = {**pressed, "body": {"update_id": 502, **pressed["body"]}}
        out = self.run_steps([*TWO, asked, asked, pressed, pressed, {**asked, "body": {**asked["body"], "update_id": 503}}])
        first, again, press, press_again, another = out["results"][len(TWO):]
        self.assertEqual([call["method"] for call in first["sent"]], ["sendPhoto"])
        self.assertEqual([call["method"] for call in again["sent"]], ["sendMessage"])
        self.assertTrue(again["sent"][0]["body"]["text"].startswith("<b>Cairn · Fri 13 Nov</b>"))
        self.assertEqual(labels(again["sent"][0]["body"]["reply_markup"]), [["ASUS", "Mac", "Today"], ["Live", "Tasks", "Handoffs"], ["Refresh"]])
        self.assertEqual([call["method"] for call in press["sent"]], ["answerCallbackQuery", "editMessageMedia"])
        self.assertEqual([call["method"] for call in press_again["sent"]], ["answerCallbackQuery", "sendMessage"])
        self.assertEqual([call["method"] for call in another["sent"]], ["sendPhoto"])

    def test_bot_guide_is_paired_and_read_only(self):
        out = self.run_steps([*TWO, message(42, "/bots meal"), message(42, "/bots"), message(666, "/bots")])
        meal, guide, stranger = out["results"][len(TWO):]
        self.assertIn("Food Diary", meal["sent"][0]["body"]["text"])
        self.assertNotIn("Overtime", meal["sent"][0]["body"]["text"])
        self.assertIn("ReachPilot", guide["sent"][0]["body"]["text"])
        self.assertLess(len(guide["sent"][0]["body"]["text"]), 4096)
        self.assertFalse(stranger["sent"])

    def test_bot_guide_names_the_bots_there_are(self):
        # 20 Dec 2026: goals, income and the net worth answer in the Invest bot; the deleted bots are not named.
        out = self.run_steps([*TWO, message(42, "/bots"), message(42, "/bots goals"), message(42, "/bots net worth"), message(42, "/bots keluarga")])
        guide, goals, worth, family = out["results"][len(TWO):]
        text = guide["sent"][0]["body"]["text"]
        for gone in ("GlowBot", "Nadaku", "Trade Twin", "Project Status", "Sell", "Family expenses", "Income —", "Goals —"):
            self.assertNotIn(gone, text)
        self.assertIn("Invest —", goals["sent"][0]["body"]["text"])
        self.assertIn("Invest —", worth["sent"][0]["body"]["text"])
        self.assertIn("Kas Keluarga —", family["sent"][0]["body"]["text"])

    def test_the_other_commands(self):
        out = self.run_steps([*TWO, message(42, "/today"), message(42, "/help"), message(42, "/nonsense"), message(666, "/help")])
        today, help_, other, stranger = out["results"][len(TWO):]
        self.assertTrue(today["sent"][0]["body"]["caption"].startswith("<b>Today · Fri 13 Nov</b>"))
        self.assertIn("/status · every computer at a glance\n/today · the day\n", help_["sent"][0]["body"]["text"])  # a command a line
        self.assertEqual(labels(help_["sent"][0]["body"]["reply_markup"]), [["Status", "Live", "Tasks", "Handoffs"], ["Run a command", "Turn alerts off"]])
        self.assertIn("cairn telegram allow ask do", help_["sent"][0]["body"]["text"])
        self.assertNotIn("Get 2 ideas", help_["sent"][0]["body"]["text"])
        self.assertNotIn("Draft or check", help_["sent"][0]["body"]["text"])
        self.assertLess(len(help_["sent"][0]["body"]["text"]), 1200)
        self.assertIn("/help lists what I take", other["sent"][0]["body"]["text"])
        # every command of the menu is one the bot takes, and the help names each: the two cannot drift apart
        menu = [entry["command"] for entry in next(call["body"] for call in out["results"][0]["sent"] if call["method"] == "setMyCommands")["commands"]]
        answers = self.run_steps([*TWO, *[message(42, "/" + name) for name in menu]])["results"][len(TWO):]
        for name, result in zip(menu, answers):
            said_back = json.dumps(result["sent"])
            self.assertTrue(result["sent"] and "I do not know that one" not in said_back, name)
            if name != "help":
                self.assertIn("/" + name, help_["sent"][0]["body"]["text"], name)
        self.assertEqual(stranger["sent"], [])

    def test_the_lists_live_tasks_and_handoffs(self):
        picture = lambda view: {"method": "GET", "path": "/picture?view=" + view, "headers": AUTH, "now": T0 + MINUTE}  # noqa: E731
        out = self.run_steps([*TWO, message(42, "/live"), message(42, "/tasks"), message(42, "/handoffs"), button(42, "v:hand"),
                              picture("live"), picture("tasks"), picture("hand")])
        live, tasks, handoffs, pressed, *pictures = out["results"][len(TWO):]
        self.assertEqual(live["sent"][0]["method"], "sendPhoto")
        self.assertEqual(live["sent"][0]["body"]["caption"].splitlines(), [
            "<b>Live now</b> · 2 sessions",
            "<b>1.</b> ASUS, since 09:00, 40%: Add dark mode &lt;to&gt; the settings page",
            "<b>2.</b> Mac, since 12 Nov: Fix the GPX import",
        ])
        self.assertEqual(labels(live["sent"][0]["body"]["reply_markup"]), [["Overview", "ASUS", "Mac", "Today"], ["Tasks", "Handoffs"], ["Refresh"]])
        self.assertEqual(tasks["sent"][0]["body"]["caption"].splitlines(), ["<b>Tasks</b> · 17 to do, 1 in progress", "<b>1.</b> in progress: Ship the importer"])
        self.assertEqual(handoffs["sent"][0]["body"]["caption"].splitlines(), [
            "<b>Between computers</b> · 3 open",
            "<b>1.</b> Mac to ASUS, picked up: Deploy the Worker again",
            "<b>2.</b> ASUS to Mac, waiting: Check the phone page",
            "+1 more",
        ])
        self.assertEqual(pressed["sent"][1]["method"], "editMessageMedia")  # a list takes the place of the view shown, like the others
        for result in pictures:
            self.assertEqual((result["png"]["head"], result["png"]["opened"][0]), ([137, 80, 78, 71], 800))

    def test_the_daily_report_names_what_is_still_open_and_nothing_else_reminds_of_it(self):
        open_tasks = ["Follow up <Toyoplas> approval", "Monday recap", "Check the contract"]
        asus = hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", tasks={"todo": 3, "doing": 1}, todo=open_tasks)
        mac = hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + MINUTE, tasks={"todo": 3, "doing": 1})  # an older Cairn: it names none
        press = button(42, "w:send-reminder:0", now=T0 + 6 * HOUR, photo=False, message_id=500)
        out = self.run_steps([
            SETUP, asus, PAIR, JOIN, LET_IN, mac, self.ask(now=T0 + 2 * MINUTE),
            {"daily": True, "now": T0 + 2 * HOUR}, {"daily": True, "now": T0 + 3 * HOUR}, {"daily": True, "now": T0 + 4 * HOUR},
            press, message(42, "/status", now=T0 + 7 * HOUR),
        ])
        due, hour_later, that_night, pressed, asked_for = out["results"][7:]
        self.assertEqual([call["method"] for call in due["sent"]], ["sendPhoto"])  # one message: the names ride on the report
        caption = due["sent"][0]["body"]["caption"].splitlines()
        self.assertEqual(caption[caption.index("<b>Open</b> · 4 tasks"):], [
            "<b>Open</b> · 4 tasks",
            "· Ship the importer",  # in progress comes first
            "· Follow up &lt;Toyoplas&gt; approval → ReachPilot",
            "· Monday recap",
            "· Check the contract",
            "",
            "<b>Waiting for your tap</b> · 1 question",
            "· Send the reminder to the supplier?",
        ])
        # Still open an hour later and that night: said once a day, so nothing more is sent.
        self.assertEqual([(result["result"]["why"], result["sent"]) for result in (hour_later, that_night)], [("already_sent", [])] * 2)
        self.assertEqual([call["method"] for call in pressed["sent"]], ["answerCallbackQuery", "editMessageText"])
        later = asked_for["sent"][0]["body"]["caption"]
        self.assertIn("<b>Open</b> · 4 tasks", later)
        self.assertNotIn("Waiting for your tap", later)  # answered: it waits for the computer now, not for you

    def test_open_tasks_that_do_not_fit_under_the_picture_are_counted(self):
        many = [f"Task {at}: " + "a long title of a task that goes on " * 3 for at in range(8)]
        asus = hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", tasks={"todo": 30, "doing": 0}, doing=None, todo=many)
        questions = [self.ask(id=f"q{at}", text=f"Question {at}: " + "is this one fine with you " * 3, headers=AUTH, now=T0 + MINUTE) for at in range(3)]
        out = self.run_steps([SETUP, asus, PAIR, *questions, message(42, "/status", now=T0 + 5 * MINUTE), message(42, "/tasks", now=T0 + 5 * MINUTE)])
        status, tasks = out["results"][-2:]
        caption = status["sent"][0]["body"]["caption"]
        self.assertLessEqual(len(caption), 1024)  # Telegram's limit under a picture
        lines = caption.splitlines()
        self.assertEqual(lines[lines.index("<b>Open</b> · 30 tasks") + 1], "· " + many[0].strip()[:70])
        shown = sum(1 for line in lines if line.startswith("· Task "))
        self.assertGreaterEqual(shown, 5)
        self.assertIn(f"+{30 - shown} more: /tasks", lines)
        self.assertIn("<b>Waiting for your tap</b> · 3 questions", lines)
        listed = tasks["sent"][0]["body"]["caption"].splitlines()
        self.assertEqual(listed[0], "<b>Tasks</b> · 30 to do, 0 in progress")
        self.assertEqual(listed[1], "<b>1.</b> to do: " + " ".join(many[0].split())[:90])
        self.assertEqual(listed[-1], "+24 more")  # six are named in the lines, eight in the picture

    def test_a_question_goes_to_a_computer_and_its_answer_comes_back_to_the_chat(self):
        out = self.run_steps([*ABLE, said(42, "what did I ship today?", 70), jobs(AUTH, "ASUS EXPERTBOOK P5405CSA"), jobs()])
        asked, for_asus, for_mac = out["results"][len(ABLE):]
        self.assertEqual([call["method"] for call in asked["sent"]], ["sendMessage"])
        note = asked["sent"][0]["body"]
        self.assertEqual(note["text"], "<b>Asked Mac.</b>\n\n· It fetches this within a minute or two, and its answer comes here.\n· Dropped at 19:32 if it does not fetch it.")  # the computer heard from last
        self.assertEqual(note["reply_parameters"]["message_id"], 70)
        self.assertEqual(labels(note["reply_markup"]), [["Cancel"]])
        self.assertEqual(for_asus["body"], {"jobs": []})
        (job,) = for_mac["body"]["jobs"]
        self.assertEqual((job["kind"], job["text"]), ("ask", "what did I ship today?"))

        out = self.run_steps([*ABLE, said(42, "what did I ship today?", 70), jobs()])
        job = out["results"][-1]["body"]["jobs"][0]["id"]
        # the steps above are run again, so the job has another id: move this one
        steps = [*ABLE, said(42, "what did I ship today?", 70)]
        flow = self.run_flow(steps, lambda found: [
            moved("taken", found, offset=WIB), moved("done", found, ok=True, text="Two things: the importer and the dark mode."),
            moved("done", found, ok=True, text="again"), jobs(), moved("done", found, headers=AUTH, machine="ASUS EXPERTBOOK P5405CSA", text="not mine"),
        ])
        taken, done, twice, after, other = flow
        self.assertEqual([call["method"] for call in taken["sent"]], ["editMessageText"])
        self.assertEqual(taken["sent"][0]["body"]["text"], "Mac is on it since 19:02.")
        self.assertNotIn("reply_markup", taken["sent"][0]["body"])  # Cancel is gone once it runs
        answer = done["sent"][0]["body"]
        self.assertEqual((answer["chat_id"], answer["text"], answer["reply_parameters"]["message_id"]),
                         (42, "Mac:\n<b>Two things:</b> the importer and the dark mode.", 70))
        self.assertEqual((twice["status"], twice["sent"]), (404, []))  # an answer is handed in once
        self.assertEqual(after["body"], {"jobs": []})
        self.assertEqual((other["status"], other["sent"]), (404, []))  # and only by the computer that was asked
        self.assertTrue(job)

    def run_flow(self, steps, then):
        """Run `steps`, read the id of the job the last of them left, and run the steps `then(id)` gives after them."""
        found = json.loads(self.run_steps(steps)["kept"]["jobs"])[-1]["id"]
        # ids are random: the same steps are run once more with a fixed one
        fixed = self.run_steps([*steps, {"fix": found}, *then(found)])
        return fixed["results"][len(steps) + 1:]

    def test_a_file_goes_to_the_paired_chat_only_and_keeps_its_name(self):
        send = {"method": "POST", "path": "/file", "headers": MAC_AUTH, "now": LATER,
                "body": {"file": "UEsDBGJvb2s=", "name": "Tracker 1.xlsx", "caption": "Recap", "chat_id": 666}}
        wrong = lambda **more: {**send, "body": {**send["body"], **more}}  # noqa: E731
        out = self.run_steps([*ABLE, send, {**send, "headers": {}}, wrong(name="../x"), wrong(caption=" "), wrong(file="%%%"),
                              {**send, "refuse": "sendDocument"}])
        good, nobody, name, words, content, refused = out["results"][len(ABLE):]
        self.assertEqual((good["status"], [call["method"] for call in good["sent"]]), (200, ["sendDocument"]))
        body = good["sent"][0]["body"]
        self.assertEqual((body["chat_id"], body["caption"]), (42, "Recap"))
        self.assertEqual((body["document"]["file"], body["document"]["size"], body["document"]["head"]), ("Tracker 1.xlsx", 8, [80, 75, 3, 4]))
        self.assertEqual((nobody["status"], nobody["sent"]), (403, []))
        for bad in (name, words, content):
            self.assertEqual((bad["status"], bad["sent"]), (400, []))
        self.assertEqual(refused["status"], 502)

    def test_a_picture_sent_to_the_bot_is_kept_for_the_computers(self):
        def sent_in(chat, message_id, **content):
            step = said(chat, "", message_id)
            del step["body"]["message"]["text"]
            step["body"]["message"].update(content)
            return step

        sizes = [{"file_id": "small", "width": 90, "height": 120}, {"file_id": "large", "width": 960, "height": 1280, "file_size": 90000}]
        look = {"method": "GET", "path": "/photos", "headers": AUTH, "now": LATER}
        out = self.run_steps([*ABLE, sent_in(42, 60, photo=sizes, caption="for the face"),
                              sent_in(42, 61, document={"file_id": "doc", "mime_type": "image/png", "file_size": 5}),
                              sent_in(42, 62, document={"file_id": "pdf", "mime_type": "application/pdf"}), sent_in(666, 63, photo=sizes),
                              sent_in(42, 64, document={"file_id": "big", "mime_type": "image/png", "file_size": 20000001}),
                              look, {**look, "headers": {}}, {**look, "path": "/photos/file?id=60", "headers": MAC_AUTH}, {**look, "path": "/photos/file?id=63"}])
        photo, as_file, pdf, stranger, big, listed, nobody, file, missing = out["results"][len(ABLE):]
        self.assertIn("Got the picture", photo["sent"][0]["body"]["text"])
        self.assertIn("Got the picture", as_file["sent"][0]["body"]["text"])
        self.assertEqual((pdf["sent"], stranger["sent"]), ([], []))
        self.assertIn("over 20 MB", big["sent"][0]["body"]["text"])
        self.assertEqual([(entry["id"], entry["caption"]) for entry in listed["body"]["photos"]], [(61, ""), (60, "for the face")])
        self.assertNotIn("large", json.dumps(listed["body"]))
        self.assertEqual((nobody["status"], missing["status"]), (403, 404))
        self.assertEqual((file["status"], file["type"], file["bytes"]), (200, "image/jpeg", [255, 216, 255, 7]))
        self.assertEqual((file["sent"][0]["method"], file["sent"][0]["body"]), ("getFile", {"file_id": "large"}))
        gone = self.run_steps([*ABLE, sent_in(42, 60, photo=sizes), {"method": "POST", "path": "/off", "headers": AUTH, "now": LATER}])
        self.assertEqual([name for name in gone["kept"] if name.startswith("photo:")], [])

    def test_a_question_can_name_its_computer_and_says_why_when_one_cannot_take_it(self):
        out = self.run_steps([*ABLE, said(42, "/ask asus: is the app running", 71), said(42, "/do asus restart the app", 72),
                              said(42, "/ask", 73), said(666, "what is open", 74), jobs(AUTH, "ASUS EXPERTBOOK P5405CSA"),
                              said(42, "mac what is open", 75, now=T0 + 3 * HOUR)])
        named, refused, empty, stranger, for_asus, quiet = out["results"][len(ABLE):]
        self.assertEqual(named["sent"][0]["body"]["text"], "<b>Asked ASUS.</b>\n\n· It fetches this within a minute or two, and its answer comes here.\n· Dropped at 19:32 if it does not fetch it.")
        self.assertEqual(refused["sent"][0]["body"]["text"], "ASUS does not take orders from Telegram. On that computer: cairn telegram allow do")
        self.assertEqual(labels(refused["sent"][0]["body"]["reply_markup"]), [["Run on Mac instead"], ["Status"]])  # one press gives it to the one that can
        self.assertIn("Ask what?", empty["sent"][0]["body"]["text"])
        self.assertEqual(stranger["sent"], [])
        self.assertEqual([job["text"] for job in for_asus["body"]["jobs"]], ["is the app running"])
        self.assertEqual(quiet["sent"][0]["body"]["text"], "<b>Mac is quiet since 19:01 (asleep, off, or Cairn closed), so it cannot take this now.</b>\n\nTry again when /status shows it on.")
        later = self.run_steps([*ABLE, hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", now=T0 + 3 * HOUR, can=["ask"]), said(42, "/do tidy up", 77, now=T0 + 3 * HOUR)])
        self.assertEqual(later["results"][-1]["sent"][0]["body"]["text"],
                         "<b>Mac would take this but is quiet (asleep, off, or Cairn closed), and ASUS does not take orders.</b>\n\nSend it again when /status shows Mac on.")
        nobody = self.run_steps([*TWO, said(42, "what is open", 76, now=T0 + MINUTE)])["results"][-1]
        self.assertEqual(nobody["sent"][0]["body"]["text"], "No computer takes questions from Telegram yet. On one of them: cairn telegram allow ask")
        self.assertNotIn("jobs", self.run_steps([*TWO, said(42, "what is open", 76, now=T0 + MINUTE)])["kept"])

    def test_an_order_waits_for_a_press_on_run(self):
        steps = [*ABLE, said(42, "/do pull the repos and say what changed", 80)]
        out = self.run_steps([*steps, jobs()])
        asked, before = out["results"][len(ABLE):]
        ask = asked["sent"][0]["body"]
        self.assertEqual(ask["text"], "Have a computer do this?\n\u201cpull the repos and say what changed\u201d")
        self.assertEqual(labels(ask["reply_markup"]), [["Run on Mac"], ["Cancel"]])  # the ASUS takes questions only
        self.assertEqual(before["body"], {"jobs": []})  # nothing starts on a slip of the thumb
        flow = self.run_flow(steps, lambda found: [
            button(666, f"g:{found}:{MAC_ID}", photo=False, now=LATER), button(42, f"g:{found}:{ASUS_ID}", photo=False, now=LATER),
            button(42, f"g:{found}:{MAC_ID}", photo=False, now=LATER), jobs(), moved("done", found, ok=True, text="3 repos pulled, 2 changed."),
        ])
        stranger, wrong, pressed, fetched, done = flow
        self.assertEqual(stranger["sent"], [])
        self.assertIn("ASUS does not take orders", wrong["sent"][1]["body"]["text"])
        self.assertEqual(pressed["sent"][1]["body"]["text"], "Left for Mac. It fetches it within a minute or two; dropped at 19:32 if it does not.\n\u201cpull the repos and say what changed\u201d")
        self.assertEqual([(job["kind"], job["text"]) for job in fetched["body"]["jobs"]], [("do", "pull the repos and say what changed")])
        self.assertEqual(done["sent"][0]["body"]["text"], "Mac did it:\n3 repos pulled, 2 changed.")
        cancelled = self.run_flow(steps, lambda found: [button(42, f"x:{found}", photo=False, now=LATER), jobs(), button(42, f"g:{found}:{MAC_ID}", photo=False, now=LATER)])
        self.assertTrue(cancelled[0]["sent"][1]["body"]["text"].startswith("Cancelled."))
        self.assertEqual(cancelled[1]["body"], {"jobs": []})
        self.assertEqual(cancelled[2]["sent"][1]["body"]["text"], "That one is no longer waiting.")

    def test_an_order_in_plain_words_is_offered_with_run_and_never_started_without_the_press(self):
        steps = [*ABLE, said(42, "pull the repos and say what changed", 81)]
        out = self.run_steps([*steps, jobs(), said(42, "pull request 122, is it merged?", 82), said(42, "asus restart the app", 83)])
        offered, before, question, no_doer = out["results"][len(ABLE):]
        card = offered["sent"][0]["body"]
        self.assertEqual(card["text"], "This reads like an order. Have a computer do it?\n\u201cpull the repos and say what changed\u201d")
        self.assertEqual(labels(card["reply_markup"]), [["Run on Mac"], ["Only answer", "Cancel"]])
        self.assertEqual(before["body"], {"jobs": []})
        self.assertTrue(question["sent"][0]["body"]["text"].startswith("<b>Asked Mac.</b>"))  # it ends in a question mark
        self.assertTrue(no_doer["sent"][0]["body"]["text"].startswith("<b>Asked ASUS.</b>"))  # the ASUS takes no orders: it can still say how
        answered = self.run_flow(steps, lambda found: [button(42, f"q:{found}", photo=False, now=LATER), jobs(), button(42, f"g:{found}:{MAC_ID}", photo=False, now=LATER)])
        self.assertTrue(answered[0]["sent"][1]["body"]["text"].startswith("<b>Asked Mac.</b>\n\n· It fetches this within a minute or two"))
        self.assertEqual([(job["kind"], job["text"]) for job in answered[1]["body"]["jobs"]], [("ask", "pull the repos and say what changed")])
        self.assertEqual(answered[2]["sent"], [answered[2]["sent"][0]])  # Run on a card that became a question does nothing more

    def test_what_reads_as_an_order(self):
        reads = self.page.evaluate("""async ([source, lines]) => {
          const mod = await import(URL.createObjectURL(new Blob([source], { type: "text/javascript" })));
          return lines.map((line) => mod.readsAsOrder(line));
        }""", [self.source, ["pull the repos", "Please restart the tunnel", "tolong jalankan sync", "run the tests?", "what did I ship today",
                             "is the pull request merged", "status of the deploy", "show me the open tasks"]])
        self.assertEqual(reads, [True, True, True, False, False, False, False, False])

    def test_a_computer_over_its_load_limit_is_not_given_work_and_the_chat_is_told_why(self):
        tired = {"state": "over", "why": "processor 99% busy on average over the last 60 min (limit 75%)"}
        steps = [SETUP, hand_over("ASUS EXPERTBOOK P5405CSA", "ASUS", can=["ask", "do", "run"], limit=tired, actions=["sync"]), PAIR, JOIN, LET_IN]
        alone = self.run_steps([*steps, said(42, "what is open", 84, now=T0 + MINUTE), said(42, "/run", 85, now=T0 + MINUTE)])["results"][len(steps):]
        self.assertEqual(alone[0]["sent"][0]["body"]["text"], "ASUS is over its load limit (processor 99% busy on average over the last 60 min (limit 75%)), "
                         "so it starts no new work until it has rested.\n\nThe limit is the brain's: cairn vibe limit.")
        self.assertEqual(alone[1]["sent"][0]["body"]["text"], "Run which?")  # a listed command is small: it still runs
        both = self.run_steps([*steps, hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, can=["ask"]), said(42, "asus what is open", 86, now=T0 + MINUTE),
                               said(42, "what is open", 87, now=T0 + MINUTE)])["results"][len(steps) + 1:]
        self.assertTrue(both[0]["sent"][0]["body"]["text"].endswith("The limit is the brain's: cairn vibe limit."))
        self.assertEqual(labels(both[0]["sent"][0]["body"]["reply_markup"]), [["Ask Mac instead"], ["Status"]])
        self.assertTrue(both[1]["sent"][0]["body"]["text"].startswith("<b>Asked Mac.</b>"))
        given = self.run_flow([*steps, hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, can=["ask"]), said(42, "asus what is open", 86, now=T0 + MINUTE)],
                              lambda found: [button(42, f"g:{found}:{MAC_ID}", photo=False, now=T0 + MINUTE), jobs(now=T0 + MINUTE)])
        self.assertTrue(given[0]["sent"][1]["body"]["text"].startswith("Left for Mac."))
        self.assertEqual([(job["kind"], job["text"]) for job in given[1]["body"]["jobs"]], [("ask", "what is open")])

    def test_the_buttons_that_spare_a_command(self):
        out = self.run_steps([*ABLE, said(42, "/status", 88), button(42, "m:run", now=LATER), button(42, "p:off", photo=False, now=LATER),
                              hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + 20 * MINUTE, problems=["the session watcher stopped"]),
                              button(42, "p:on", photo=False, now=T0 + 21 * MINUTE)])
        report, menu, off, silent, on = out["results"][len(ABLE):]
        self.assertEqual(labels(report["sent"][0]["body"]["reply_markup"])[-1], ["Refresh", "Run a command"])  # a computer lists one
        self.assertEqual((menu["sent"][1]["body"]["text"], labels(menu["sent"][1]["body"]["reply_markup"])), ("Run which?", [["Mac: pull-repos"], ["Mac: sync"]]))
        self.assertEqual((off["sent"][1]["method"], off["sent"][1]["body"]["text"]), ("editMessageText", "Alerts are off. The daily report still says what needs a look."))
        self.assertEqual(silent["sent"], [])
        self.assertEqual(labels(on["sent"][1]["body"]["reply_markup"]), [["Turn alerts off"]])

    def test_run_offers_the_commands_listed_on_the_computers(self):
        steps = [*ABLE, said(42, "/run", 90)]
        out = self.run_steps([*steps, button(42, f"a:{MAC_ID}:sync", photo=False, now=LATER), jobs(), button(42, f"a:{ASUS_ID}:sync", photo=False, now=LATER),
                              button(42, f"a:{MAC_ID}:format-disk", photo=False, now=LATER), said(42, "/run nothing", 91)])
        menu, pressed, fetched, not_there, not_listed, unknown = out["results"][len(ABLE):]
        self.assertEqual(menu["sent"][0]["body"]["text"], "Run which?")
        self.assertEqual(labels(menu["sent"][0]["body"]["reply_markup"]), [["Mac: pull-repos"], ["Mac: sync"]])
        self.assertEqual(pressed["sent"][1]["body"]["text"], "<b>Left for Mac:</b> sync. It fetches it within a minute or two; dropped at 19:32 if it does not.")
        self.assertEqual([(job["kind"], job["text"]) for job in fetched["body"]["jobs"]], [("run", "sync")])
        for refused in (not_there, not_listed):  # only a command its owner listed, on a computer that is on
            self.assertIn("not offered right now", refused["sent"][1]["body"]["text"])
        self.assertEqual(unknown["sent"][0]["body"]["text"], "No computer that is on has a command named nothing.")
        done = self.run_flow([*steps, button(42, f"a:{MAC_ID}:sync", photo=False, now=LATER)], lambda found: [moved("done", found, ok=False, text="ended with code 1\nno network")])
        self.assertEqual(done[0]["sent"][0]["body"]["text"], "Mac could not:\nended with code 1\nno network")

    def test_what_no_computer_fetched_is_dropped_and_said(self):
        out = self.run_steps([*ABLE, said(42, "what is open", 95), said(42, "/do tidy the desktop", 96), {"daily": True, "now": LATER + 10 * MINUTE},
                              {"daily": True, "now": LATER + 31 * MINUTE}, jobs(now=LATER + 31 * MINUTE), {"daily": True, "now": LATER + 32 * MINUTE}])
        early, late, fetched, again = out["results"][len(ABLE) + 2:]
        self.assertEqual(early["sent"], [])
        told = [call["body"]["text"] for call in late["sent"] if call["method"] == "sendMessage"]
        self.assertEqual(told, ["Mac did not fetch this within 30 minutes (asleep, off, or Cairn closed), so it was dropped.\n\u201cwhat is open\u201d",
                                "<b>Not started:</b> nobody pressed Run within 30 minutes.\n\u201ctidy the desktop\u201d"])
        self.assertEqual(fetched["body"], {"jobs": []})
        self.assertEqual([call for call in again["sent"] if call["method"] == "sendMessage"], [])
        self.assertEqual(json.loads(out["kept"]["jobs"]), [])

    def test_a_long_answer_is_two_messages_and_no_more(self):
        flow = self.run_flow([*ABLE, said(42, "tell me everything", 97)], lambda found: [moved("done", found, ok=True, text="x" * 9000)])
        texts = [call["body"]["text"] for call in flow[0]["sent"]]
        self.assertEqual([len(text) <= 4096 for text in texts], [True, True])
        self.assertIn("more characters were cut", texts[1])

    def test_a_computer_fetches_only_its_own_jobs(self):
        out = self.run_steps([*ABLE, said(42, "mac what is open", 98), jobs(MAC_AUTH, "ASUS EXPERTBOOK P5405CSA"), jobs(AUTH), jobs({"Authorization": "Bearer wrong"})])
        own, unnamed, stranger = out["results"][len(ABLE) + 1:]
        self.assertEqual(len(own["body"]["jobs"]), 1)  # a computer's own key names it: what it says it is does not count
        self.assertEqual((unnamed["status"], stranger["status"]), (400, 403))

    def test_something_new_that_needs_a_look_is_said_once(self):
        trouble = lambda at, **over: hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + at * MINUTE, **over)  # noqa: E731
        out = self.run_steps([*TWO, trouble(10, problems=["the session watcher stopped"]), trouble(20, problems=["the session watcher stopped"]),
                              trouble(30, problems=["the session watcher stopped"], alerts=["1 check failed in today's sessions"]),
                              trouble(40), said(42, "/alerts off", 60, now=T0 + 41 * MINUTE), trouble(50, problems=["the brain has work that is not on GitHub yet"]),
                              said(42, "/alerts", 61, now=T0 + 51 * MINUTE), said(42, "/alerts on", 62, now=T0 + 52 * MINUTE),
                              trouble(60, problems=["the brain has work that is not on GitHub yet"])])
        first, same, more, none, off, silent, state, on, back = out["results"][len(TWO):]
        self.assertEqual(first["sent"][0]["body"]["text"], "Needs a look: the session watcher stopped (Mac).")
        self.assertEqual(labels(first["sent"][0]["body"]["reply_markup"]), [["Overview", "Turn alerts off"]])  # no "Get 2 ideas" / "Draft or check" under an alert
        self.assertEqual(same["sent"], [])
        self.assertEqual(more["sent"][0]["body"]["text"], "Needs a look: 1 check failed in today's sessions.")
        self.assertEqual((none["sent"], silent["sent"]), ([], []))
        self.assertIn("Alerts are off", off["sent"][0]["body"]["text"])
        self.assertEqual((state["sent"][0]["body"]["text"], labels(state["sent"][0]["body"]["reply_markup"])), ("Alerts are off.", [["Turn alerts on"]]))
        self.assertIn("Alerts are on", on["sent"][0]["body"]["text"])
        self.assertEqual(back["sent"][0]["body"]["text"], "Needs a look: the brain has work that is not on GitHub yet (Mac).")

    def test_alerts_stop_at_six_a_day(self):
        trouble = lambda at: hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + at * MINUTE, problems=[f"problem {'abcdefgh'[at - 1]}"])  # noqa: E731
        out = self.run_steps([*TWO, *[trouble(at) for at in range(1, 9)]])
        self.assertEqual([len(result["sent"]) for result in out["results"][len(TWO):]], [1, 1, 1, 1, 1, 1, 0, 0])

    def test_the_same_problem_with_another_figure_in_it_is_said_once(self):
        # 2026-12-01: "processor 75% busy", then 74%, 73%, 73%, 71%, ten minutes apart, were five messages
        busy = lambda at, percent: hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + at * MINUTE,  # noqa: E731
                                             problems=[f"the load is over the limit: processor {percent}% busy on average over the last 60 min (limit 75%)"])
        out = self.run_steps([*TWO, busy(10, 75), busy(20, 74), busy(30, 73), busy(40, 73), busy(13 * 60, 71)])["results"][len(TWO):]
        self.assertEqual([len(result["sent"]) for result in out], [1, 0, 0, 0, 1])  # again after half a day, with the figure of then
        self.assertEqual(out[0]["sent"][0]["body"]["text"], "Needs a look: the load is over the limit: processor 75% busy on average over the last 60 min (limit 75%) (Mac).")
        self.assertIn("processor 71% busy", out[4]["sent"][0]["body"]["text"])

    def test_nothing_is_sent_before_a_chat_is_paired(self):
        out = self.run_steps([SETUP, ASUS, {"daily": True, "now": T0 + 2 * HOUR}, {"method": "POST", "path": "/send", "headers": AUTH}])
        daily, send = out["results"][2:]
        self.assertEqual(daily["result"], {"sent": False, "why": "not_paired"})
        self.assertEqual((send["status"], send["sent"]), (409, []))

    def test_report_reopens_a_decision_without_making_a_second_one(self):
        report = message(42, "/status", now=LATER)
        show = button(42, "f:open", now=LATER)
        tap = button(42, "w:send-reminder:1", now=LATER, photo=False)
        out = self.run_steps([*ABLE, self.ask(now=LATER), report, show, tap, show, report])
        before, opened, picked, stale, after = out["results"][-5:]
        self.assertIn(["Answer a question (1)"], labels(before["sent"][0]["body"]["reply_markup"]))
        self.assertEqual(labels(opened["sent"][1]["body"]["reply_markup"])[0], ["Send"])
        self.assertEqual(len(json.loads(out["kept"]["asks"])), 1)
        self.assertEqual(len(stale["sent"]), 1)
        self.assertNotIn(["Answer a question (1)"], labels(after["sent"][0]["body"]["reply_markup"]))

    def test_follow_a_report_line_or_update_without_running_an_order_on_one_tap(self):
        post = {"method": "POST", "path": "/say", "headers": AUTH, "now": LATER,
                "body": {"text": "Status: importer ready", "quiet": True}}
        next_step = button(42, "f:next", now=LATER, photo=False)
        next_step["body"]["callback_query"]["message"]["text"] = "Status: importer ready"
        next_step["body"]["update_id"] = 58
        pick = button(42, "f:line:2", now=LATER)
        pick["body"]["callback_query"]["message"]["caption"] = "Tasks\n1. to do: other item\n2. in progress: importer"
        steps = [*ABLE, post, message(42, "/live", now=LATER), next_step, next_step, pick, jobs()]
        out = self.run_steps(steps)
        sent, live, asked, repeated, chosen, pending = out["results"][len(ABLE):]
        body = sent["sent"][0]["body"]
        self.assertEqual(body["text"], "<b>Status:</b> importer ready")
        self.assertTrue(body["disable_notification"])
        self.assertNotIn("reply_markup", body)  # what a program says comes with no choice under it
        self.assertIn(["▶ 1", "▶ 2"], labels(live["sent"][0]["body"]["reply_markup"]))
        self.assertEqual(len(repeated["sent"]), 1)
        current = json.loads(out["kept"]["jobs"])
        self.assertEqual([(j["kind"], j["state"]) for j in current], [("ask", "queued"), ("do", "asked")])
        self.assertIn("Status: importer ready", current[0]["text"])
        self.assertIn("Do not change anything", current[0]["text"])
        self.assertIn("2. in progress: importer", current[1]["text"])
        self.assertNotIn("other item", current[1]["text"])
        self.assertEqual(labels(chosen["sent"][1]["body"]["reply_markup"]), [["Run on Mac"], ["Cancel"]])
        self.assertFalse(any(job["kind"] == "do" for job in pending["body"]["jobs"]))

    def test_draft_or_check_waits_for_run_even_on_old_messages(self):
        tap = button(42, "f:continue", now=LATER, photo=False)
        tap["body"]["callback_query"]["message"]["text"] = "Review the budget"
        out = self.run_steps([*ABLE, tap, jobs()])
        confirm, pending = out["results"][-2:]
        preview = confirm["sent"][1]["body"]
        self.assertIn("Review the budget", preview["text"])
        self.assertIn("Tap Run to start or Cancel to skip", preview["text"])
        self.assertEqual(labels(preview["reply_markup"]), [["Run on Mac"], ["Cancel"]])
        self.assertEqual(pending["body"]["jobs"], [])

    def test_a_computer_says_one_thing_in_the_chat(self):
        say = lambda text, headers=MAC_AUTH, **more: {"method": "POST", "path": "/say", "headers": headers, "body": {"text": text, **more}, "now": LATER}  # noqa: E731
        out = self.run_steps([*TWO, say("Parked 3 tasks. 4 stay open."), say("Done.", AUTH, quiet=True), say("  "), say("x" * 3501),
                              say("hello", {"Authorization": "Bearer wrong"}), say("hello", {})])
        first, quiet, empty, long, wrong, nobody = out["results"][len(TWO):]
        self.assertEqual([call["method"] for call in first["sent"]], ["sendMessage"])
        self.assertEqual((first["sent"][0]["body"]["chat_id"], first["sent"][0]["body"]["text"]), (42, "Parked 3 tasks. 4 stay open."))
        self.assertNotIn("disable_notification", first["sent"][0]["body"])
        self.assertTrue(quiet["sent"][0]["body"]["disable_notification"])
        self.assertEqual([result["status"] for result in (first, quiet, empty, long, wrong, nobody)], [200, 200, 400, 400, 403, 403])
        self.assertEqual(sum(len(result["sent"]) for result in (empty, long, wrong, nobody)), 0)
        unpaired = self.run_steps([SETUP, ASUS, say("hello", AUTH)])["results"][-1]
        self.assertEqual((unpaired["status"], unpaired["sent"]), (409, []))

    def test_a_picture_with_words_and_map_links(self):
        png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2P4//8/AwAI/AL+KDvYAAAAAElFTkSuQmCC'
        body = {'photo': png, 'caption': 'Lunch', 'links': [{'text': 'Map', 'url': 'https://maps.example/a?q=1&r=2'}]}
        send = {'method': 'POST', 'path': '/photo', 'headers': MAC_AUTH, 'now': LATER, 'body': body}
        bad = [dict(send, body={**body, **change}) for change in (
            {'photo': 'R0lGODlh'}, {'caption': ' '}, {'caption': 'x' * 1001}, {'links': 'Map'},
            {'links': [{'text': 'Map', 'url': 'http://maps.example'}]}, {'links': [{'text': '', 'url': 'https://maps.example'}]}, {'links': body['links'] * 9})]
        steps = [*TWO, send, dict(send, body={'photo': png, 'caption': 'No link'}), dict(send, refuse='sendPhoto'), dict(send, headers={}), *bad]
        good, plain, refused, stranger, *wrong = self.run_steps(steps)['results'][len(TWO):]
        self.assertEqual([step['status'] for step in (good, plain, refused, stranger)], [200, 200, 502, 403])
        self.assertEqual([(step['status'], step['sent']) for step in wrong], [(400, [])] * len(bad))
        self.assertEqual([call['method'] for call in good['sent']], ['sendPhoto'])
        shown = good['sent'][0]['body']
        self.assertEqual((shown['chat_id'], shown['caption'], shown['photo']['type']), (42, 'Lunch', 'image/png'))
        self.assertEqual(shown['reply_markup'], {'inline_keyboard': [[{'text': 'Map', 'url': 'https://maps.example/a?q=1&r=2'}]]})
        self.assertNotIn('reply_markup', plain['sent'][0]['body'])
        unpaired = self.run_steps([SETUP, ASUS, dict(send, headers=AUTH)])['results'][-1]
        self.assertEqual((unpaired['status'], unpaired['sent']), (409, []))

    def test_a_video_goes_on_as_it_came(self):
        film = "0000ftypisom" + "0" * 40
        send = {'method': 'POST', 'path': '/video?caption=My+2026&width=1080&height=1920&duration=62', 'headers': MAC_AUTH, 'now': LATER, 'raw': film}
        bad = [dict(send, raw='not a film at all'), dict(send, path='/video?caption=+'), dict(send, path='/video?caption=' + 'x' * 1001)]
        steps = [*TWO, send, dict(send, path='/video?caption=Short&width=big'), dict(send, refuse='sendVideo'), dict(send, headers={}), *bad]
        good, plain, refused, stranger, *wrong = self.run_steps(steps)['results'][len(TWO):]
        self.assertEqual([step['status'] for step in (good, plain, refused, stranger)], [200, 200, 502, 403])
        self.assertEqual([(step['status'], step['sent']) for step in wrong], [(400, [])] * len(bad))
        self.assertEqual([call['method'] for call in good['sent']], ['sendVideo'])
        shown = good['sent'][0]['body']
        self.assertEqual((shown['chat_id'], shown['caption'], shown['width'], shown['height'], shown['duration']), (42, 'My 2026', 1080, 1920, 62))
        self.assertEqual((shown['video']['type'], shown['video']['size']), ('video/mp4', len(film)))
        self.assertNotIn('width', plain['sent'][0]['body'])
        unpaired = self.run_steps([SETUP, ASUS, dict(send, headers=AUTH)])['results'][-1]
        self.assertEqual((unpaired['status'], unpaired['sent']), (409, []))

    def test_daily_pilot_album(self):
        png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2P4//8/AwAI/AL+KDvYAAAAAElFTkSuQmCC'
        body = {'caption': 'Two pilots', 'photos': [png] * 3}
        send = {'method': 'POST', 'path': '/pilot-album', 'headers': MAC_AUTH, 'now': LATER, 'body': body}
        steps = [*TWO, dict(send, body={'photos': []}), dict(send, refuse='sendMediaGroup'), send, send,
                 dict(send, now=LATER + 24 * HOUR)]
        bad, refused, first, duplicate, tomorrow = self.run_steps(steps)['results'][len(TWO):]
        self.assertEqual([s['status'] for s in [bad, refused, first, duplicate, tomorrow]], [400, 502, 200, 200, 200])
        self.assertEqual(duplicate['sent'], [])
        self.assertEqual(len(tomorrow['sent']), 1)
        album = first['sent'][0]['body']
        self.assertEqual(album['chat_id'], 42)
        self.assertTrue(album['protect_content'])
        self.assertEqual(album['media'][0]['caption'], 'Two pilots')
        for i in range(3):
            self.assertEqual(album[f'photo{i}']['type'], 'image/png')

    def test_quiet_words_of_one_day_share_one_message(self):
        say = lambda text, now=LATER, quiet=True, **more: {"method": "POST", "path": "/say", "headers": MAC_AUTH, "body": {"text": text, "quiet": quiet}, "now": now, **more}  # noqa: E731
        out = self.run_steps([*TWO, say("Closed 2 tasks."), say("Parked: the budget review."), say("Ring me.", quiet=False), say("Drafted the reminder."),
                              say("The message is gone.", refuse="editMessageText", description="Bad Request: message to edit not found"),
                              say("x" * 3490), say("A new day.", now=LATER + 24 * HOUR)])
        results = out["results"][len(TWO):]
        first, second, loud, third, gone, full, tomorrow = results
        self.assertEqual([result["status"] for result in results], [200] * 7)
        self.assertEqual([[call["method"] for call in result["sent"]] for result in results],
                         [["sendMessage"], ["editMessageText"], ["sendMessage"], ["editMessageText"], ["editMessageText", "sendMessage"], ["sendMessage"], ["sendMessage"]])
        self.assertTrue(first["sent"][0]["body"]["disable_notification"])
        added = second["sent"][0]["body"]
        self.assertEqual((added["chat_id"], added["message_id"], added["text"]), (42, 500, "Closed 2 tasks.\n\n<b>Parked:</b> the budget review."))
        self.assertNotIn("reply_markup", added)
        self.assertNotIn("disable_notification", loud["sent"][0]["body"])  # words that ring stay a message of their own
        self.assertEqual(third["sent"][0]["body"]["text"], "Closed 2 tasks.\n\n<b>Parked:</b> the budget review.\n\nDrafted the reminder.")
        self.assertEqual((gone["sent"][1]["body"]["text"], gone["sent"][1]["body"]["disable_notification"]), ("The message is gone.", True))
        self.assertEqual(full["sent"][0]["body"]["text"], "x" * 3490)  # no room left under the one before
        self.assertEqual(json.loads(out["kept"]["notes"]), {"day": "2026-11-14", "message": 500, "lines": ["A new day."]})

    def ask(self, id="send-reminder", text="Send the reminder to the supplier?", choices=("Send", "Skip", "idk, you decide"), headers=MAC_AUTH, now=LATER):
        return {"method": "POST", "path": "/ask", "headers": headers, "body": {"id": id, "text": text, "choices": list(choices)}, "now": now}

    def test_a_question_has_a_button_for_each_choice_and_the_press_waits_for_the_computer(self):
        asks = {"method": "GET", "path": "/asks", "headers": MAC_AUTH, "now": LATER}
        press = lambda pick, chat=42: button(chat, "w:send-reminder:" + pick, now=LATER, photo=False, message_id=500)  # noqa: E731
        done = {"method": "POST", "path": "/asks/done", "headers": MAC_AUTH, "now": LATER, "body": {"id": "send-reminder", "text": "I kept the draft.  Nothing was sent."}}
        out = self.run_steps([*TWO, self.ask(), asks, press("1", chat=7), asks, press("1"), asks, press("c"), asks, press("2"), asks, done, asks, press("0"), done])
        asked, before, stranger, still, skip, after, change, none, idk, last, closed, empty, late, twice = out["results"][len(TWO):]
        question = asked["sent"][0]["body"]
        self.assertEqual((asked["body"], question["chat_id"], question["text"]), ({"ok": True, "asked": True}, 42, "Send the reminder to the supplier?"))  # no word on what a button does: as it was
        self.assertEqual(labels(question["reply_markup"]), [["Send"], ["Skip"], ["idk, you decide"], ["Type my answer"]])
        self.assertEqual([row[0]["callback_data"] for row in question["reply_markup"]["inline_keyboard"]], ["w:send-reminder:0", "w:send-reminder:1", "w:send-reminder:2", "w:send-reminder:t"])
        self.assertEqual(before["body"]["asks"], [{"id": "send-reminder", "text": "Send the reminder to the supplier?", "choices": ["Send", "Skip", "idk, you decide"],
                                                  "at": LATER, "answer": None, "answered": None}])
        self.assertEqual((stranger["sent"], still["body"]["asks"][0]["answer"]), ([], None))  # only the paired chat answers
        self.assertEqual([call["method"] for call in skip["sent"]], ["answerCallbackQuery", "editMessageText"])
        shown = skip["sent"][1]["body"]
        self.assertEqual(skip["sent"][0]["body"]["text"], "Got it: Skip")  # the press is taken: a word says so where the thumb is
        self.assertEqual((shown["message_id"], shown["text"], shown["parse_mode"]), (500, "Send the reminder to the supplier?\n\n<b>You answered:</b> Skip", "HTML"))
        self.assertEqual(labels(shown["reply_markup"]), [["Change my answer"]])
        self.assertEqual((after["body"]["asks"][0]["answer"], after["body"]["asks"][0]["answered"]), ("Skip", LATER))
        self.assertEqual(labels(change["sent"][1]["body"]["reply_markup"]), [["Send"], ["Skip"], ["idk, you decide"], ["Type my answer"]])  # the buttons are back
        self.assertIsNone(none["body"]["asks"][0]["answer"])
        self.assertEqual(last["body"]["asks"][0]["answer"], "idk, you decide")
        self.assertEqual(idk["sent"][1]["body"]["text"], "Send the reminder to the supplier?\n\n<b>You answered:</b> idk, you decide")
        self.assertEqual(closed["body"], {"ok": True, "answer": "idk, you decide"})
        under = closed["sent"][0]["body"]
        self.assertEqual((closed["sent"][0]["method"], under["message_id"]), ("editMessageText", 500))
        self.assertEqual(under["text"], "Send the reminder to the supplier?\n\n<b>You answered:</b> idk, you decide\nI kept the draft. Nothing was sent.")
        self.assertNotIn("reply_markup", under)
        self.assertEqual(empty["body"], {"asks": []})
        self.assertEqual([call["method"] for call in late["sent"]], ["answerCallbackQuery"])
        self.assertEqual(late["sent"][0]["body"]["text"], "This one is settled already.")
        self.assertEqual((twice["status"], twice["sent"]), (404, []))
        self.assertNotIn("asked:send-reminder", out["kept"])

    def test_the_same_question_is_asked_once_and_one_nobody_answered_can_be_taken_back(self):
        back = {"method": "POST", "path": "/asks/done", "headers": AUTH, "now": LATER, "body": {"id": "send-reminder"}}
        out = self.run_steps([*TWO, self.ask(), self.ask(headers=AUTH), self.ask(text="Something else?"), back, self.ask()])
        first, again, other, taken, anew = out["results"][len(TWO):]
        self.assertEqual((again["body"], again["sent"]), ({"ok": True, "asked": False}, []))
        self.assertEqual((other["status"], other["body"], other["sent"]), (409, {"error": "id_in_use"}, []))
        self.assertEqual(taken["sent"][0]["body"]["text"], "Send the reminder to the supplier?\n\nNot asked any more.")
        self.assertEqual((taken["body"], anew["body"]), ({"ok": True, "answer": None}, {"ok": True, "asked": True}))
        self.assertEqual(len(first["sent"]) + len(anew["sent"]), 2)

    def test_a_question_says_under_it_what_each_button_does_and_numbers_them(self):
        told = {"id": "reminder-1211", "text": "Send the reminder to Toyoplas now?", "choices": ["Send it now", "Not <yet>", "idk, you decide"],
                "notes": ["the mail goes out today", "the draft stays & nothing is sent", ""]}
        ask = lambda step=None, **more: {"method": "POST", "path": "/ask", "headers": MAC_AUTH, "body": {**told, **more}, "now": LATER, **(step or {})}  # noqa: E731
        asks = {"method": "GET", "path": "/asks", "headers": MAC_AUTH, "now": LATER}
        press = lambda pick: button(42, "w:reminder-1211:" + pick, now=LATER, photo=False, message_id=500)  # noqa: E731
        done = {"method": "POST", "path": "/asks/done", "headers": MAC_AUTH, "now": LATER, "body": {"id": "reminder-1211", "text": "Kept the draft."}}
        out = self.run_steps([*TWO, ask(), ask(), ask(notes=["it goes tomorrow", "", ""]), press("1"), asks, press("c"), done,
                              ask({"refuse": "sendMessage", "description": "Bad Request: can't parse entities: unclosed tag"}, id="unreadable")])
        asked, again, other, pressed, held, change, closed, unreadable = out["results"][len(TWO):]
        question = asked["sent"][0]["body"]
        open_text = ("Send the reminder to Toyoplas now?\n\n"
                     "1 \u00b7 <b>Send it now</b>: the mail goes out today\n"
                     "2 \u00b7 <b>Not &lt;yet&gt;</b>: the draft stays &amp; nothing is sent")
        self.assertEqual((question["text"], question["parse_mode"]), (open_text, "HTML"))
        self.assertEqual(labels(question["reply_markup"]), [["1 \u00b7 Send it now"], ["2 \u00b7 Not <yet>"], ["idk, you decide"], ["Type my answer"]])  # the number under the question is the number on the button
        self.assertEqual([row[0]["callback_data"] for row in question["reply_markup"]["inline_keyboard"]], ["w:reminder-1211:0", "w:reminder-1211:1", "w:reminder-1211:2", "w:reminder-1211:t"])
        self.assertEqual((again["body"], again["sent"]), ({"ok": True, "asked": False}, []))
        self.assertEqual((other["status"], other["body"]), (409, {"error": "id_in_use"}))  # the same id with other words under it
        self.assertEqual(pressed["sent"][0]["body"]["text"], "Got it: Not <yet>")
        self.assertEqual(pressed["sent"][1]["body"]["text"], "Send the reminder to Toyoplas now?\n\n<b>You answered:</b> Not &lt;yet&gt;")  # answered: the list has done its work
        self.assertEqual(held["body"]["asks"][0]["answer"], "Not <yet>")  # the computer reads the word as it was given, without the number
        self.assertEqual(held["body"]["asks"][0]["choices"], ["Send it now", "Not <yet>", "idk, you decide"])
        back = change["sent"][1]["body"]
        self.assertEqual((back["text"], labels(back["reply_markup"])[0]), (open_text, ["1 \u00b7 Send it now"]))  # changing the answer brings both back
        self.assertEqual(closed["sent"][0]["body"]["text"], "Send the reminder to Toyoplas now?\n\nKept the draft.")
        plain = unreadable["sent"][1]["body"]  # Telegram could not read the HTML: the same words go without it
        self.assertEqual(plain["text"], "Send the reminder to Toyoplas now?\n\n1 \u00b7 Send it now: the mail goes out today\n2 \u00b7 Not <yet>: the draft stays & nothing is sent")
        self.assertNotIn("parse_mode", plain)
        self.assertEqual(labels(plain["reply_markup"])[0], ["1 \u00b7 Send it now"])

    def test_an_answer_no_button_says_is_typed_after_a_press_or_as_a_reply_to_the_question(self):
        asks = {"method": "GET", "path": "/asks", "headers": MAC_AUTH, "now": LATER}
        press = lambda pick: button(42, "w:send-reminder:" + pick, now=LATER, photo=False, message_id=500)  # noqa: E731

        def said(text, now=LATER, reply=None, chat=42):
            words = {"chat": {"id": chat}, "message_id": 77, "text": text, **({"reply_to_message": {"message_id": reply}} if reply else {})}
            return {"method": "POST", "path": "/hook", "headers": HOOK, "body": {"message": words}, "now": now}

        done = {"method": "POST", "path": "/asks/done", "headers": MAC_AUTH, "now": LATER, "body": {"id": "send-reminder", "text": "Sent to Yussrie only."}}
        out = self.run_steps([*TWO, self.ask(), said("Before any press"), asks, press("t"), said("/tasks"), said("Send it on  Monday\n<after> the audit"), asks,
                              press("c"), asks, press("t"), press("c"), said("Back at the buttons"), asks,
                              press("t"), said("Half an hour later", now=LATER + 31 * MINUTE), said("To another message", reply=999), asks,
                              press("1"), said("After a press"), asks, said("Only to Yussrie", reply=500), said("A stranger", reply=500, chat=7), asks, done])
        (_, early, none, typing, command, typed, held, change, again, _, back, plain, still,
         _, late, other, open_, _, after, pressed, reply, stranger, last, closed) = out["results"][len(TWO):]
        told = lambda result: [call["body"].get("text", "") for call in result["sent"]]  # noqa: E731
        question = "Send the reminder to the supplier?"
        self.assertNotIn("Got it: Before any press", told(early))  # nothing is typed for: words are a question to a computer, as before
        self.assertIsNone(none["body"]["asks"][0]["answer"])
        self.assertEqual([call["method"] for call in typing["sent"]], ["answerCallbackQuery", "editMessageText"])
        self.assertEqual(typing["sent"][0]["body"]["text"], "Type your answer and send it here.")
        hint = typing["sent"][1]["body"]
        self.assertEqual((hint["message_id"], hint["text"]), (500, question + "\n\n<b>Type your answer</b> and send it here. Your next message is the answer."))
        self.assertEqual(labels(hint["reply_markup"]), [["Back to the buttons"]])
        self.assertFalse(any(text.startswith("Got it") for text in told(command)))  # a command is a command, the answer is still awaited
        self.assertEqual([call["method"] for call in typed["sent"]], ["editMessageText", "sendMessage"])
        shown, got = (call["body"] for call in typed["sent"])
        self.assertEqual((shown["message_id"], shown["text"]), (500, question + "\n\n<b>You answered:</b> Send it on Monday &lt;after&gt; the audit"))
        self.assertEqual(labels(shown["reply_markup"]), [["Change my answer"]])
        self.assertEqual((got["chat_id"], got["text"]), (42, "Got it: Send it on Monday <after> the audit"))
        self.assertNotIn("parse_mode", got)
        self.assertEqual(held["body"]["asks"][0], {"id": "send-reminder", "text": question, "choices": ["Send", "Skip", "idk, you decide"], "at": LATER,
                                                   "answer": "Send it on Monday <after> the audit", "answered": LATER, "typed": True})
        self.assertEqual(labels(change["sent"][1]["body"]["reply_markup"])[-1], ["Type my answer"])
        self.assertIsNone(again["body"]["asks"][0]["answer"])
        self.assertEqual(labels(back["sent"][1]["body"]["reply_markup"])[0], ["Send"])  # Back to the buttons: nothing is typed for any more
        for words, result in (("Back at the buttons", plain), ("Half an hour later", late), ("To another message", other)):
            self.assertFalse(any(text.startswith("Got it") for text in told(result)), words)
        self.assertEqual((still["body"]["asks"][0]["answer"], open_["body"]["asks"][0]["answer"]), (None, None))
        self.assertFalse(any(text.startswith("Got it: After a press") for text in told(after)))  # a button was pressed: the words after it are no answer
        self.assertEqual((pressed["body"]["asks"][0]["answer"], "typed" in pressed["body"]["asks"][0]), ("Skip", False))
        self.assertEqual(told(reply), [question + "\n\n<b>You answered:</b> Only to Yussrie", "Got it: Only to Yussrie"])  # a reply to the question answers it too
        self.assertEqual(stranger["sent"], [])
        self.assertEqual((last["body"]["asks"][0]["answer"], last["body"]["asks"][0]["typed"]), ("Only to Yussrie", True))
        self.assertEqual(closed["body"], {"ok": True, "answer": "Only to Yussrie"})
        self.assertEqual(closed["sent"][0]["body"]["text"], question + "\n\n<b>You answered:</b> Only to Yussrie\nSent to Yussrie only.")
        self.assertNotIn("typing", out["kept"])

    def test_a_question_that_is_not_one_is_refused_and_asks_nothing(self):
        bad = [self.ask(id="Not An Id"), self.ask(text=" "), self.ask(choices=[]), self.ask(choices=list("abcdefg")), self.ask(choices=["x" * 29]),
               self.ask(choices=["Yes", "yes"]), self.ask(text="x" * 1501), self.ask(headers={})]
        out = self.run_steps([*TWO, *bad])["results"][len(TWO):]
        self.assertEqual([result["status"] for result in out], [400] * 7 + [403])
        self.assertEqual(sum(len(result["sent"]) for result in out), 0)
        unpaired = self.run_steps([SETUP, ASUS, self.ask(headers=AUTH)])["results"][-1]
        self.assertEqual((unpaired["status"], unpaired["sent"]), (409, []))
        many = [self.ask(id=f"q{number}") for number in range(13)]
        out = self.run_steps([*TWO, *many])["results"][len(TWO):]
        self.assertEqual([result["status"] for result in out], [200] * 12 + [429])
        self.assertEqual(out[-1]["body"], {"error": "too_many_open"})

    # What an AI app hands in as one paragraph, and the same words as the chat shows them.
    WALL = ("GitHub free minutes: 1,394 of 2,000 used and it is day 10. At this pace they run out around the 14th. "
            "Three repos use most of them, e.g. cairn with 610 minutes. The app builds can run less often without losing a release. What do I do?")
    WALL_LAID_OUT = ("<b>GitHub free minutes: 1,394 of 2,000 used and it is day 10.</b>\n\n"
                     "· At this pace they run out around the 14th.\n"
                     "· Three repos use most of them, e.g. cairn with 610 minutes.\n"
                     "· The app builds can run less often without losing a release.\n\n"
                     "What do I do?")

    def arranged(self, texts):
        return self.page.evaluate("""async ([source, texts]) => {
          const mod = await import(URL.createObjectURL(new Blob([source], { type: "text/javascript" })));
          return texts.map((text) => mod.arrange(text));
        }""", [self.source, texts])

    def test_a_long_paragraph_is_laid_out_and_short_words_go_as_they_came(self):
        say = lambda text, **more: {"method": "POST", "path": "/say", "headers": MAC_AUTH, "body": {"text": text}, "now": LATER, **more}  # noqa: E731
        out = self.run_steps([*TWO, say(self.WALL), say("Parked 3 tasks. 4 stay open."), say("3 < 4 & so on"),
                              say(self.WALL, refuse="sendMessage", description="Bad Request: can't parse entities: unclosed tag"),
                              say(self.WALL, refuse="sendMessage", description="Forbidden: bot was blocked by the user")])
        wall, short, signs, unreadable, blocked = out["results"][len(TWO):]
        self.assertEqual([call["method"] for call in wall["sent"]], ["sendMessage"])
        self.assertEqual((wall["sent"][0]["body"]["text"], wall["sent"][0]["body"]["parse_mode"]), (self.WALL_LAID_OUT, "HTML"))
        for plain, text in ((short, "Parked 3 tasks. 4 stay open."), (signs, "3 < 4 & so on")):  # nothing to lay out: not touched
            self.assertEqual(plain["sent"][0]["body"]["text"], text)
            self.assertNotIn("parse_mode", plain["sent"][0]["body"])
        # Telegram cannot read the layout: the words go again as they came, so the layout never costs the message
        first, second = (call["body"] for call in unreadable["sent"])
        self.assertEqual((first["parse_mode"], second["text"]), ("HTML", self.WALL))
        self.assertNotIn("parse_mode", second)
        self.assertEqual(len(blocked["sent"]), 1)  # refused for another reason: asked once

    def test_what_arranging_does_with_each_kind_of_words(self):
        table = "| Repo | Minutes |\n|---|---|\n| cairn | 610 |\n| hone | 120 |"
        fence = "Run this:\n```\ngit pull --ff-only <here>\n```"
        own_lines = "Closed: the supplier follow-up.\nKept open: the contract, the recap.\nOpen tasks: 4."
        quoted_long = "Mac did not fetch this.\n\u201c" + "tidy the desktop. " * 14 + "\u201d"
        results = self.arranged([
            "Three things changed: 1) the watcher restarts itself 2) the report names open tasks 3) a tap closes a question",
            "## Shipped today\n- **Importer** for GPX files\n* Dark mode, see `settings.css`\n---\nMore at [the page](https://example.com/a?b=1).",
            table, fence, own_lines, quoted_long, "Version 1.3.3 is out, see example.com for it. It is fine.", "", "  \n ",
        ])
        self.assertEqual(results[0], "Three things changed:\n1) the watcher restarts itself\n2) the report names open tasks\n3) a tap closes a question")
        self.assertEqual(results[1], "<b>Shipped today</b>\n· <b>Importer</b> for GPX files\n· Dark mode, see <code>settings.css</code>\n\n"
                                     'More at <a href="https://example.com/a?b=1">the page</a>.')
        self.assertEqual(results[2], "<b>Repo · Minutes</b>\n· <b>cairn</b>: 610\n· <b>hone</b>: 120")
        self.assertEqual(results[3], "Run this:\n<pre>git pull --ff-only &lt;here&gt;</pre>")
        self.assertEqual(results[4], "<b>Closed:</b> the supplier follow-up.\n<b>Kept open:</b> the contract, the recap.\n<b>Open tasks:</b> 4.")
        self.assertEqual(results[5:], ["", "", "", ""])
        found = self.page.evaluate("""async ([source, lines]) => {
          const mod = await import(URL.createObjectURL(new Blob([source], { type: "text/javascript" })));
          return lines.map((line) => mod.sentences(line));
        }""", [self.source, ["Version 1.3.3 is out, see example.com for it. It is fine.", "Use a tool, e.g. Wrangler, vs. the page. Now go! Really? Yes.",
                             "\u6f0f\u6c14\u6d4b\u8bd5\u5df2\u5b8c\u6210\u3002\u7ed3\u679c\u5408\u683c\u3002", "one line. and a small letter after it"]])
        self.assertEqual(found, [["Version 1.3.3 is out, see example.com for it.", "It is fine."],
                                 ["Use a tool, e.g. Wrangler, vs. the page.", "Now go!", "Really?", "Yes."],
                                 ["\u6f0f\u6c14\u6d4b\u8bd5\u5df2\u5b8c\u6210\u3002", "\u7ed3\u679c\u5408\u683c\u3002"],
                                 ["one line. and a small letter after it"]])

    def test_a_long_question_is_laid_out_and_the_computer_still_reads_it_as_it_was_asked(self):
        asks = {"method": "GET", "path": "/asks", "headers": MAC_AUTH, "now": LATER}
        press = button(42, "w:builds-1211:1", now=LATER, photo=False, message_id=500)
        done = {"method": "POST", "path": "/asks/done", "headers": MAC_AUTH, "now": LATER, "body": {"id": "builds-1211", "text": "Left as it is."}}
        out = self.run_steps([*TWO, self.ask(id="builds-1211", text=self.WALL, choices=("Run them less often", "Leave it", "idk, you decide")),
                              asks, press, done, self.ask(id="builds-1211b", text=self.WALL, now=T0 + 2 * MINUTE), message(42, "/status", now=T0 + 5 * MINUTE)])
        asked, held, pressed, closed, _, status = out["results"][len(TWO):]
        question = asked["sent"][0]["body"]
        self.assertEqual((question["text"], question["parse_mode"]), (self.WALL_LAID_OUT, "HTML"))
        self.assertEqual(labels(question["reply_markup"]), [["Run them less often"], ["Leave it"], ["idk, you decide"], ["Type my answer"]])
        self.assertEqual(held["body"]["asks"][0]["text"], self.WALL)  # the layout is the chat's: what is kept is what was asked
        shown = pressed["sent"][1]["body"]
        self.assertEqual((shown["text"], shown["parse_mode"]), (self.WALL_LAID_OUT + "\n\n<b>You answered:</b> Leave it", "HTML"))
        self.assertEqual(closed["sent"][0]["body"]["text"], self.WALL_LAID_OUT + "\n\n<b>You answered:</b> Leave it\nLeft as it is.")
        # in the report it is one line: what it opens with, not its first 60 characters
        self.assertIn("· GitHub free minutes: 1,394 of 2,000 used and it is day 10.", status["sent"][0]["body"]["caption"].splitlines())

    def test_a_long_question_that_opens_long_is_cut_between_words_in_the_report(self):
        text = "Shall I move the weekly build of every app from the night of each day to the night of each Sunday only?"
        out = self.run_steps([*TWO, self.ask(text=text, now=T0 + 2 * MINUTE), message(42, "/status", now=T0 + 5 * MINUTE)])
        lines = out["results"][-1]["sent"][0]["body"]["caption"].splitlines()
        self.assertEqual(lines[lines.index("<b>Waiting for your tap</b> · 1 question") + 1], "· Shall I move the weekly build of every app from the night\u2026")  # 60 characters, the dots among them

    def test_an_answer_written_in_markdown_is_shown_as_what_it_meant_and_what_a_command_printed_is_not_touched(self):
        answer = "## Shipped today\n- **Importer** for GPX files\n- Dark mode, see `settings.css`\n\n| Repo | Minutes |\n|---|---|\n| cairn | 610 |"
        flow = self.run_flow([*ABLE, said(42, "what did I ship today?", 70)], lambda found: [moved("done", found, ok=True, text=answer)])
        body = flow[0]["sent"][0]["body"]
        self.assertEqual(body["text"], "Mac:\n\n<b>Shipped today</b>\n· <b>Importer</b> for GPX files\n· Dark mode, see <code>settings.css</code>\n\n"
                                       "<b>Repo · Minutes</b>\n· <b>cairn</b>: 610")
        self.assertEqual((body["parse_mode"], body["reply_parameters"]["message_id"]), ("HTML", 70))
        printed = "- pulled cairn\n- pulled `hone`\n" + "Already up to date. " * 12
        ran = self.run_flow([*ABLE, said(42, "/run", 90), button(42, f"a:{MAC_ID}:sync", photo=False, now=LATER)],
                            lambda found: [moved("done", found, ok=True, text=printed)])
        self.assertEqual(ran[0]["sent"][0]["body"]["text"], "Mac ran sync:\n" + printed.strip())
        self.assertNotIn("parse_mode", ran[0]["sent"][0]["body"])

    def test_several_things_that_need_a_look_are_a_list(self):
        both = ["the session watcher stopped", "the brain has work that is not on GitHub yet"]
        out = self.run_steps([*TWO, hand_over("MacBook Pro 15,4", "Mac", headers=MAC_AUTH, now=T0 + 10 * MINUTE, problems=both),
                              message(42, "/status", now=T0 + 11 * MINUTE), button(42, "v:" + MAC_ID, now=T0 + 11 * MINUTE)])
        alert, status, computer = out["results"][len(TWO):]
        told = alert["sent"][0]["body"]
        self.assertEqual((told["text"], told["parse_mode"]),
                         ("<b>Needs a look</b>\n· the session watcher stopped (Mac)\n· the brain has work that is not on GitHub yet (Mac)", "HTML"))
        self.assertEqual(status["sent"][0]["body"]["caption"].splitlines()[:7], [
            "<b>Cairn · Fri 13 Nov</b>",
            "",
            "<b>Needs a look</b>",
            "· the session watcher stopped (Mac)",
            "· the brain has work that is not on GitHub yet (Mac)",
            "",
            "<b>ASUS</b> on, light load, 3 sessions, 1 live",
        ])
        own = computer["sent"][1]["body"]["media"]["caption"]
        self.assertIn("\n\n<b>Needs a look</b>\n· the session watcher stopped\n· the brain has work that is not on GitHub yet", own)

    def test_what_the_computers_say_by_themselves_stops_at_forty_a_day(self):
        say = lambda number, now=LATER: {"method": "POST", "path": "/say", "headers": MAC_AUTH, "body": {"text": f"line {number}"}, "now": now}  # noqa: E731
        out = self.run_steps([*TWO, *[say(number) for number in range(41)], self.ask(), say(99, LATER + 24 * HOUR)])["results"][len(TWO):]
        self.assertEqual([result["status"] for result in out], [200] * 40 + [429, 429, 200])
        self.assertEqual((out[40]["body"], out[40]["sent"], out[41]["sent"]), ({"error": "too_many_today"}, [], []))

    def test_off_forgets_everything(self):
        out = self.run_steps([*TWO, JOIN, {"method": "POST", "path": "/off", "headers": AUTH}, message(42, "/status"), MAC])
        off, after, computer = out["results"][len(TWO) + 1:]
        self.assertEqual([call["method"] for call in off["sent"]], ["deleteWebhook"])
        self.assertEqual(out["kept"], {})
        self.assertEqual(after["sent"], [])
        self.assertEqual(computer["status"], 403)


if __name__ == "__main__":
    unittest.main()
