"""Which folder is the brain: a vault stays whole even when a brain/ folder turns up inside it."""

import shutil
import tempfile
import unittest
from pathlib import Path

from cairn.brain import Brain, find_brain_dir, holds_notes_at_top


class BrainFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, relative, text="---\ntitle: x\n---\n"):
        path = self.tmp / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_vault_with_obsidian_folder_ignores_a_later_brain_folder(self):
        (self.tmp / ".obsidian").mkdir()
        self.write("Home.md")
        self.write("brain/README.md")
        self.assertEqual(find_brain_dir(self.tmp), self.tmp.resolve())

    def test_synced_vault_without_obsidian_folder_stays_whole(self):
        # The copy on another computer: .obsidian is never synced, a brain/ folder was made inside it.
        self.write("journal/2026-12-19.md")
        self.write("decisions/0299-keep-one-brain.md")
        self.write("brain/README.md")
        self.write("brain/sessions/2026-12-20-a-session.md")
        self.assertTrue(holds_notes_at_top(self.tmp))
        self.assertEqual(find_brain_dir(self.tmp), self.tmp.resolve())
        self.assertEqual(Brain(self.tmp).dir, self.tmp.resolve())

    def test_tasks_and_journal_at_the_top_also_count(self):
        self.write("journal/2026-12-19.md")
        self.write("tasks/ship-v1.md")
        self.assertEqual(find_brain_dir(self.tmp), self.tmp.resolve())

    def test_journal_alone_is_not_enough(self):
        self.write("journal/2026-12-19.md")
        self.assertFalse(holds_notes_at_top(self.tmp))
        self.assertEqual(find_brain_dir(self.tmp), (self.tmp / "brain").resolve())

    def test_code_repository_keeps_its_brain_folder(self):
        self.write("src/app.py", "print('hi')\n")
        self.write("brain/tasks/ship-v1.md")
        self.write("brain/journal/2026-12-19.md")
        self.assertEqual(find_brain_dir(self.tmp), (self.tmp / "brain").resolve())

    def test_hidden_brain_folder_still_found(self):
        (self.tmp / ".brain").mkdir()
        self.assertEqual(find_brain_dir(self.tmp), (self.tmp / ".brain").resolve())

    def test_new_folder_gets_a_brain_folder(self):
        self.assertEqual(find_brain_dir(self.tmp), (self.tmp / "brain").resolve())

    def test_explicit_brain_wins(self):
        (self.tmp / ".obsidian").mkdir()
        self.assertEqual(find_brain_dir(self.tmp, "brain"), (self.tmp / "brain").resolve())

    def test_init_adds_no_readme_to_a_synced_vault(self):
        self.write("journal/2026-12-19.md")
        self.write("tasks/ship-v1.md")
        Brain(self.tmp).init()
        self.assertFalse((self.tmp / "README.md").exists())
        self.assertFalse((self.tmp / "brain").exists())

    def test_init_still_writes_the_readme_of_a_new_brain(self):
        brain = Brain(self.tmp)
        brain.init()
        self.assertTrue((self.tmp / "brain" / "README.md").is_file())


if __name__ == "__main__":
    unittest.main()
