"""Closing tasks that are finished: `cairn task`, and the autopilot's look at the ones left alone."""

import datetime as dt
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cairn import autopilot, tasks
from cairn.brain import Brain

NOW = dt.datetime(2026, 12, 28, 10, 0)


class TaskTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.brain = Brain(Path(folder.name) / "brain-root")
        home = mock.patch.object(autopilot, "state_dir", return_value=Path(folder.name) / "autopilot")
        home.start()
        self.addCleanup(home.stop)
        allowed = mock.patch.object(autopilot.pro, "allowed", return_value=True)
        allowed.start()
        self.addCleanup(allowed.stop)
        self.task("old", "2026-12-01", "")
        self.task("written-in", "2026-12-01", "- 2026-12-26 09:00: called them, again on 2027-02-01")
        self.task("finished", "2026-12-01", "", "done")

    def task(self, slug, created, body, status="todo"):
        self.brain.write(f"tasks/{slug}.md", f"---\ntitle: {slug}\ntype: task\nstatus: {status}\ntags: []\ncreated: {created}\n---\n\n{body}\n", None)

    def status(self, slug):
        return next(note["status"] for note in self.brain.notes() if note["slug"] == slug)

    def test_only_open_tasks_nobody_wrote_in(self):
        left = tasks.left_alone(self.brain.notes(), 7, "2026-12-28")
        self.assertEqual([(note["slug"], note["touched"]) for note in left], [("old", "2026-12-01")])

    def test_closing_needs_a_reason_and_can_be_taken_back(self):
        with self.assertRaises(ValueError):
            tasks.write(self.brain, "old", "  ", "done")
        self.assertEqual(self.status("old"), "todo")
        saved = tasks.write(self.brain, "old", "pull request 7 was merged", "done", NOW)
        self.assertIn("- 2026-12-28 10:00: Closed. pull request 7 was merged", saved["text"])
        self.assertEqual(self.status("old"), "done")
        tasks.write(self.brain, "old", "it was another one", "todo", NOW)
        self.assertEqual(self.status("old"), "todo")
        with self.assertRaises(ValueError):
            tasks.write(self.brain, "nothing-like-it", "words")

    def test_off_until_asked_for_then_once_in_so_many_days(self):
        worker = autopilot.Autopilot(self.brain, engine=mock.Mock(), notifier=lambda *words: None)
        self.assertIsNone(worker.review_tasks(NOW))
        autopilot.update_settings({"task_review_days": "7"})
        job = worker.review_tasks(NOW)
        self.assertIn("old (last written in 2026-12-01)", job["goal"])
        self.assertNotIn("written-in", job["goal"])
        self.assertIsNone(worker.review_tasks(NOW + dt.timedelta(days=6)))
        self.assertIsNotNone(worker.review_tasks(NOW + dt.timedelta(days=7)))
        autopilot.update_settings({"task_review_days": 0})
        self.assertIsNone(worker.review_tasks(NOW + dt.timedelta(days=30)))

    def test_a_review_is_done_when_it_says_so(self):
        """No rounds to make it better: they would only write more lines into the tasks."""
        autopilot.update_settings({"task_review_days": 7})
        engine = mock.Mock()
        engine.run.return_value = ("| old | closed |\nSTATUS: DONE\nNEXT: nothing", "session", "")
        worker = autopilot.Autopilot(self.brain, engine=engine, notifier=lambda *words: None)
        job = worker.review_tasks(NOW)
        with mock.patch.object(autopilot, "first_prompt", return_value="go"), mock.patch.object(autopilot.precedent, "log_lesson"):
            worker.work_on(job)
        self.assertEqual(autopilot.get_job(job["id"])["status"], "done")

    def test_the_command_works_from_any_folder(self):
        script = Path(__file__).resolve().parents[1] / "Cairn-cli.py"
        done = subprocess.run([sys.executable, str(script), "--root", str(self.brain.root), "task", "note", "old", "waits", "for", "Ada"],
                              cwd=tempfile.gettempdir(), capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"}, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("waits for Ada", self.brain.read("tasks/old.md")["text"])
        self.assertEqual(self.status("old"), "todo")


if __name__ == "__main__":
    unittest.main()
