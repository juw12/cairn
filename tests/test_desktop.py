"""One-click sync, the desktop app's API and its first-run choices. Uses only temp folders."""

import hashlib
import http.client
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cairn import core, desktop, handoff, livesync, publish
from cairn.brain import LEFT_OPEN_SECONDS, Brain, SyncError, clone_repo, repo_folder_name
from cairn.cli import build_parser
from cairn.server import make_server

HAS_GIT = shutil.which("git") is not None


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


def note(title, body="hi"):
    return f"---\ntitle: {title}\ntype: note\n---\n{body}\n"


class Repos:
    """A bare 'GitHub' remote and two clones of it (two devices)."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.remote = self.tmp / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        self.laptop = self.clone("laptop")
        self.phone = self.clone("phone")

    def clone(self, name):
        folder = self.tmp / name
        subprocess.run(["git", "clone", "-q", str(self.remote), str(folder)], check=True, capture_output=True)
        git(folder, "config", "user.email", f"{name}@example.com")
        git(folder, "config", "user.name", name)
        git(folder, "checkout", "-q", "-B", "main")
        return folder

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


@unittest.skipUnless(HAS_GIT, "git not installed")
class SyncTests(unittest.TestCase):
    def setUp(self):
        self.repos = Repos()
        self.addCleanup(self.repos.cleanup)

    def test_sync_sends_and_receives_between_devices(self):
        laptop = Brain(self.repos.laptop)
        laptop.init()
        laptop.write("notes/first.md", note("First"))
        result = laptop.git_sync()
        self.assertTrue(result["remote"])
        self.assertTrue(result["committed"])
        self.assertEqual(result["pushed"], 1)

        phone = Brain(self.repos.phone)
        result = phone.git_sync()
        self.assertEqual(result["pulled"], 1)
        self.assertTrue((self.repos.phone / "brain" / "notes" / "first.md").exists())

        phone.write("notes/second.md", note("Second"))
        self.assertEqual(phone.git_sync()["pushed"], 1)
        self.assertEqual(laptop.git_sync()["pulled"], 1)
        self.assertTrue((self.repos.laptop / "brain" / "notes" / "second.md").exists())
        status = laptop.git_status()
        self.assertEqual((status["ahead"], status["behind"], status["changes"]), (0, 0, []))

    def test_sync_leaves_work_outside_the_brain_alone(self):
        laptop = Brain(self.repos.laptop)
        laptop.init()
        (self.repos.laptop / "code.py").write_text("x = 1\n", encoding="utf-8")
        git(self.repos.laptop, "add", "code.py")
        git(self.repos.laptop, "commit", "-qm", "code")
        laptop.write("notes/a.md", note("A"))
        laptop.git_sync()

        phone = Brain(self.repos.phone)
        phone.git_sync()
        phone.write("notes/b.md", note("B"))
        phone.git_sync()

        (self.repos.laptop / "code.py").write_text("x = 2  # not ready to commit\n", encoding="utf-8")
        result = laptop.git_sync()
        self.assertEqual(result["pulled"], 1)
        self.assertIn("x = 2", (self.repos.laptop / "code.py").read_text(encoding="utf-8"))
        self.assertIn("code.py", git(self.repos.laptop, "status", "--porcelain"))

    def test_clash_is_reported_and_nothing_is_lost(self):
        laptop = Brain(self.repos.laptop)
        laptop.init()
        laptop.write("notes/shared.md", note("Shared", "original"))
        laptop.git_sync()
        phone = Brain(self.repos.phone)
        phone.git_sync()

        current = laptop.read("notes/shared.md")
        laptop.write("notes/shared.md", note("Shared", "laptop version"), current["mtime"])
        laptop.git_sync()
        current = phone.read("notes/shared.md")
        phone.write("notes/shared.md", note("Shared", "phone version"), current["mtime"])
        with self.assertRaises(SyncError) as caught:
            phone.git_sync()
        self.assertIn("same lines", str(caught.exception))
        self.assertFalse((self.repos.phone / ".git" / "rebase-merge").exists(), "no half-finished rebase left behind")
        self.assertIn("phone version", (self.repos.phone / "brain" / "notes" / "shared.md").read_text(encoding="utf-8"))
        self.assertIn("phone version", git(self.repos.phone, "show", "HEAD:brain/notes/shared.md"))

    def two_devices_with_work_on_both(self):
        """The laptop has sent a note the phone does not have yet; the phone holds a commit of its own."""
        laptop = Brain(self.repos.laptop)
        laptop.init()
        laptop.write("notes/shared.md", note("Shared", "original"))
        laptop.write("notes/old.md", note("Old"))
        laptop.git_sync()
        phone = Brain(self.repos.phone)
        phone.git_sync()
        laptop.write("notes/from-laptop.md", note("From the laptop"))
        laptop.git_sync()
        phone.write("notes/from-phone.md", note("From the phone"))
        git(self.repos.phone, "add", "-A")
        git(self.repos.phone, "commit", "-qm", "phone")
        git(self.repos.phone, "fetch", "-q")
        return laptop, phone

    def make_old(self, marker):
        """As if it was left there by a pass that was cut off a while ago."""
        long_ago = time.time() - LEFT_OPEN_SECONDS - 5
        os.utime(marker, (long_ago, long_ago))

    def test_a_rebase_left_open_by_a_cut_off_sync_heals_by_itself(self):
        # ASUS, 2 Dec 2026: a cut-off pull left the brain in the middle of a rebase; nothing was fetched
        # or pushed for 14 hours and 15 handoffs waited.
        laptop, phone = self.two_devices_with_work_on_both()
        stopped = subprocess.run(["git", "-C", str(self.repos.phone), "rebase", "--exec", "exit 1", "@{u}"],
                                 capture_output=True, text=True)
        self.assertNotEqual(stopped.returncode, 0)
        marker = self.repos.phone / ".git" / "rebase-merge"
        self.assertTrue(marker.is_dir())
        self.assertEqual(phone.left_open(), "rebase")
        self.assertEqual(phone.git_status()["open"], "rebase")

        # One that began a moment ago may be another sync at work: this pass waits and touches nothing.
        with self.assertRaises(SyncError) as caught:
            phone.git_sync()
        self.assertIn("under way", str(caught.exception))
        self.assertTrue(marker.is_dir())

        # Written while it stood open: a note changed, a note added, a note removed. Closing the rebase
        # resets the files, so these would be gone if they were not put back.
        notes = self.repos.phone / "brain" / "notes"
        (notes / "shared.md").write_text(note("Shared", "changed while it stood open"), encoding="utf-8")
        (notes / "new.md").write_text(note("New", "added while it stood open"), encoding="utf-8")
        (notes / "old.md").unlink()

        self.make_old(marker)
        result = phone.git_sync()
        self.assertEqual(result["healed"], "rebase")
        self.assertFalse(marker.exists())
        self.assertEqual(git(self.repos.phone, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertTrue(result["pulled"] and result["pushed"], "it went on to fetch and push")
        status = phone.git_status()
        self.assertEqual((status["open"], status["ahead"], status["behind"], status["changes"]), ("", 0, 0, []))
        self.assertTrue((notes / "from-laptop.md").exists())
        self.assertIn("changed while it stood open", (notes / "shared.md").read_text(encoding="utf-8"))

        # The other device gets all of it: the phone's commit and what was written while it stood open.
        laptop.git_sync()
        there = self.repos.laptop / "brain" / "notes"
        self.assertTrue((there / "from-phone.md").exists())
        self.assertIn("changed while it stood open", (there / "shared.md").read_text(encoding="utf-8"))
        self.assertIn("added while it stood open", (there / "new.md").read_text(encoding="utf-8"))
        self.assertFalse((there / "old.md").exists())
        self.assertEqual(phone.git_sync()["healed"], "", "nothing to close on a pass that finds none")

    def test_a_merge_left_open_is_closed_too(self):
        laptop, phone = self.two_devices_with_work_on_both()
        subprocess.run(["git", "-C", str(self.repos.phone), "merge", "--no-commit", "--no-ff", "origin/main"],
                       capture_output=True, text=True)
        marker = self.repos.phone / ".git" / "MERGE_HEAD"
        self.assertTrue(marker.is_file())
        self.assertEqual(phone.git_status()["open"], "merge")
        with self.assertRaises(SyncError):
            phone.git_sync()
        self.make_old(marker)
        result = phone.git_sync()
        self.assertEqual(result["healed"], "merge")
        self.assertFalse(marker.exists())
        status = phone.git_status()
        self.assertEqual((status["open"], status["ahead"], status["behind"], status["changes"]), ("", 0, 0, []))
        self.assertTrue((self.repos.phone / "brain" / "notes" / "from-laptop.md").exists())
        laptop.git_sync()
        self.assertTrue((self.repos.laptop / "brain" / "notes" / "from-phone.md").exists())

    def test_without_a_remote_sync_just_commits(self):
        folder = self.repos.tmp / "solo"
        folder.mkdir()
        git(folder, "init", "-q")
        git(folder, "config", "user.email", "s@example.com")
        git(folder, "config", "user.name", "Solo")
        brain = Brain(folder)
        brain.init()
        brain.write("ideas/x.md", note("X"))
        result = brain.git_sync()
        self.assertFalse(result["remote"])
        self.assertTrue(result["committed"])
        self.assertFalse(brain.git_status()["remote"])

    def test_clone_repo(self):
        laptop = Brain(self.repos.laptop)
        laptop.init()
        laptop.write("notes/n.md", note("N"))
        laptop.git_sync()
        target = clone_repo(str(self.repos.remote), self.repos.tmp / "fresh")
        self.assertTrue((target / "brain" / "notes" / "n.md").exists())
        with self.assertRaises(SyncError):
            clone_repo(str(self.repos.remote), target)  # not empty any more


class DesktopApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.first = self.tmp / "first"
        self.second = self.tmp / "second vault"
        for folder in (self.first, self.second):
            folder.mkdir()
        (self.second / ".obsidian").mkdir()
        (self.second / "hello.md").write_text("# Hello\n", encoding="utf-8")
        self.documents = self.tmp / "Documents"
        for name, value in (("documents_dir", self.documents), ("obsidian_vaults", []), ("log", None)):
            patcher = mock.patch.object(desktop, name, return_value=value)  # never touch the real app's files
            patcher.start()
            self.addCleanup(patcher.stop)

        self.config = desktop.Config(self.tmp / "config.json")
        self.config.remember_folder(self.first)  # what the app does at start
        self.hooks = desktop.DesktopHooks(self.config)
        brain = Brain(self.first)
        brain.init()
        self.server = make_server(brain, port=0, desktop=self.hooks)
        self.hooks.server = self.server
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers={"X-Cairn": "1", "Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read() or b"{}")
        conn.close()
        return response.status, data

    def test_info_says_desktop(self):
        status, info = self.call("GET", "/api/info")
        self.assertEqual(status, 200)
        self.assertTrue(info["desktop"])
        self.assertEqual(Path(info["path"]), self.first.resolve())

    def test_open_switches_the_served_brain_and_is_remembered(self):
        status, result = self.call("POST", "/api/desktop", {"action": "open", "path": str(self.second)})
        self.assertEqual(status, 200)
        self.assertTrue(result["reload"])
        _, info = self.call("GET", "/api/info")
        self.assertEqual(info["project"], "second vault")
        self.assertEqual(info["brainDir"], ".", "an Obsidian vault opens as it is")
        _, files = self.call("GET", "/api/files")
        self.assertEqual([f["path"] for f in files["files"]], ["hello.md"])
        self.assertEqual(Path(self.config.get("folder")), self.second.resolve())
        _, state = self.call("GET", "/api/desktop")
        listed = [desktop.folder_key(p["path"]) for p in state["places"]]
        self.assertNotIn(desktop.folder_key(self.second), listed, "the open brain isn't offered again")
        self.assertIn(desktop.folder_key(self.first), listed, "the previous brain is one click away")

    def test_new_brain_lands_in_documents(self):
        status, result = self.call("POST", "/api/desktop", {"action": "new", "name": "Team notes"})
        self.assertEqual(status, 200)
        created = self.documents / "Cairn" / "Team notes"
        self.assertTrue((created / "brain" / "ideas").is_dir())
        _, info = self.call("GET", "/api/info")
        self.assertEqual(info["project"], "Team notes")

    def test_bad_requests_are_explained(self):
        status, result = self.call("POST", "/api/desktop", {"action": "open", "path": str(self.tmp / "missing")})
        self.assertEqual(status, 400)
        self.assertIn("isn't a folder", result["error"])
        status, _ = self.call("POST", "/api/desktop", {"action": "format-disk"})
        self.assertEqual(status, 400)
        status, state = self.call("POST", "/api/desktop", {"action": "auto-sync", "on": False})
        self.assertEqual((status, state["autoSync"]), (200, False))
        self.assertFalse(self.config.get("autoSync"))

    def test_plain_server_has_no_desktop_api(self):
        server = make_server(Brain(self.first), port=0)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("POST", "/api/desktop", body=json.dumps({"action": "open", "path": str(self.second)}),
                         headers={"X-Cairn": "1"})
            self.assertEqual(conn.getresponse().status, 404)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()


@unittest.skipUnless(HAS_GIT, "git not installed")
class LiveSyncInTheAppTests(unittest.TestCase):
    """The desktop app's part of sending a message at once, without its window: the setting it writes into
    the brain's repository, and the loop it starts. Two devices and their remote are folders on this disk."""

    def setUp(self):
        self.repos = Repos()
        self.addCleanup(self.repos.cleanup)
        for name, value in (("documents_dir", self.repos.tmp / "Documents"), ("obsidian_vaults", []), ("log", None)):
            patcher = mock.patch.object(desktop, name, return_value=value)  # never touch the real app's files
            patcher.start()
            self.addCleanup(patcher.stop)
        self.laptop = Brain(self.repos.laptop)
        self.laptop.init()
        git(self.repos.laptop, "add", "-A")
        git(self.repos.laptop, "commit", "-q", "-m", "start")
        git(self.repos.laptop, "push", "-q", "-u", "origin", "main")
        git(self.repos.phone, "pull", "-q", "origin", "main")
        git(self.repos.phone, "branch", "-q", "--set-upstream-to=origin/main", "main")
        self.other = Brain(self.repos.phone)
        self.config = desktop.Config(self.repos.tmp / "config.json")
        self.config.remember_folder(self.repos.laptop)
        self.hooks = desktop.DesktopHooks(self.config)
        self.server = make_server(self.laptop, port=0, desktop=self.hooks)
        self.hooks.server = self.server
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers={"X-Cairn": "1", "Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read() or b"{}")
        conn.close()
        return response.status, data

    def test_the_sync_setting_follows_automatic_sync_and_leaves_the_users_own_command_alone(self):
        self.assertEqual(self.laptop.sync_mode(), "")
        desktop.mark_auto_sync(self.laptop, True)
        self.assertEqual(self.laptop.sync_mode(), "auto")
        desktop.mark_auto_sync(self.laptop, True)
        self.assertEqual(self.laptop.sync_mode(), "auto")
        desktop.mark_auto_sync(self.laptop, False)
        self.assertEqual(self.laptop.sync_mode(), "")
        self.laptop.set_sync_mode("my-sync.cmd")
        for on in (True, False):
            desktop.mark_auto_sync(self.laptop, on)
            self.assertEqual(self.laptop.sync_mode(), "my-sync.cmd")
        # A folder that is no git repository is left as it is, quietly.
        plain = Brain(self.repos.tmp / "plain")
        plain.init()
        desktop.mark_auto_sync(plain, True)
        self.assertEqual(plain.sync_mode(), "")

    def test_the_switch_in_settings_and_opening_another_brain_write_the_setting(self):
        live = desktop.start_live_sync(self.server, self.config)
        self.addCleanup(live.stop)
        self.assertEqual(self.laptop.sync_mode(), "auto", "automatic sync is on by default")
        self.assertIs(self.server.RequestHandlerClass.live_sync, live)

        self.assertEqual(self.call("POST", "/api/desktop", {"action": "auto-sync", "on": False}), (200, {"autoSync": False}))
        self.assertEqual(self.laptop.sync_mode(), "")
        self.assertEqual(self.call("POST", "/api/desktop", {"action": "auto-sync", "on": True}), (200, {"autoSync": True}))
        self.assertEqual(self.laptop.sync_mode(), "auto")

        status, _ = self.call("POST", "/api/desktop", {"action": "open", "path": str(self.repos.phone)})
        self.assertEqual(status, 200)
        self.assertEqual(self.other.sync_mode(), "auto", "the brain opened next is set up the same way")

    def test_with_automatic_sync_off_nothing_is_written_or_sent(self):
        self.config.set("autoSync", False)
        live = desktop.start_live_sync(self.server, self.config)
        self.addCleanup(live.stop)
        self.assertEqual(self.laptop.sync_mode(), "")
        handoff.send(self.laptop, "Stays here", to=["all"], sender="Laptop")
        live.tick()
        self.assertEqual(live.tick(), "")
        self.assertEqual(git(self.repos.remote, "rev-list", "--count", "main"), "1")

    def test_a_message_saved_in_the_app_leaves_at_once_and_the_other_devices_answer_arrives(self):
        live = desktop.start_live_sync(self.server, self.config)
        live.stop()  # the rounds are made by hand here, so the test does not wait on a clock
        self.other.set_sync_mode("auto")
        self.assertEqual(live.tick(), "")

        # The page saves a message through the app, exactly as Today's form does.
        message = core.handoff_message("Laptop", "Check the pairing", "With the 4-digit code.", "2026-11-21T10:00:00", [],
                                       to=["all"], sent="2026-11-21T03:00:00Z")
        status, _ = self.call("PUT", f"/api/files?path={message['path']}", {"text": message["text"], "mtime": None})
        self.assertEqual(status, 200)
        self.assertEqual(live.wait_seconds(), livesync.TALKING_EVERY_SECONDS, "saving it asked for a round now")
        self.assertEqual(live.tick(), "synced")
        self.assertIn(message["path"], git(self.repos.remote, "ls-tree", "-r", "--name-only", "main"))

        # The other device has it after its next look, answers, and the answer reaches the open page.
        self.assertEqual(handoff.refresh(self.other), "")
        self.assertEqual(handoff.threads(self.other)[0]["title"], "Check the pairing")
        answer = handoff.answer(self.other, "pairing", "It works.", says="done", sender="Phone")
        self.assertEqual(handoff.deliver(self.other), "Sent: it is on the brain's remote now.")
        feed = self.server.RequestHandlerClass.changes
        before = feed.revision
        self.assertEqual(live.tick(), "synced")
        self.assertEqual(feed.since(before, feed.epoch, "a page")["paths"], [answer["path"]])
        self.assertEqual([m["says"] for m in handoff.threads(self.laptop)[0]["messages"]], ["note", "done"])


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_obsidian_vaults_most_recent_first(self):
        older, newer, gone = self.tmp / "older", self.tmp / "newer", self.tmp / "gone"
        older.mkdir()
        newer.mkdir()
        listing = self.tmp / "obsidian.json"
        listing.write_text(json.dumps({"vaults": {
            "a": {"path": str(older), "ts": 100},
            "b": {"path": str(newer), "ts": 200},
            "c": {"path": str(gone), "ts": 300},
        }}), encoding="utf-8")
        self.assertEqual(desktop.obsidian_vaults(listing), [newer, older])
        self.assertEqual(desktop.obsidian_vaults(self.tmp / "missing.json"), [])

    def test_obsidian_settings_are_looked_for_where_each_system_keeps_them(self):
        home = Path.home()
        self.assertEqual(desktop.obsidian_config_dir("darwin"), home / "Library" / "Application Support" / "obsidian")
        self.assertEqual(desktop.obsidian_config_dir("linux"), home / ".config" / "obsidian")
        with mock.patch.dict("os.environ", {"APPDATA": str(self.tmp)}):
            self.assertEqual(desktop.obsidian_config_dir("win32"), self.tmp / "obsidian")

    def test_a_mac_restarts_through_cairn_app(self):
        bundle = self.tmp / "Cairn.app"
        bundle.mkdir()
        with mock.patch.object(desktop.sys, "platform", "darwin"), mock.patch.dict("os.environ", {"CAIRN_APP_BUNDLE": str(bundle)}):
            self.assertEqual(desktop.mac_app_bundle(), bundle)
            self.assertEqual(desktop.restart_command(True), ["open", "-n", str(bundle)])
            self.assertEqual(desktop.restart_command(False), ["open", "-n", str(bundle), "--args", "--hidden"])
        with mock.patch.object(desktop.sys, "platform", "darwin"), mock.patch.dict("os.environ", {"CAIRN_APP_BUNDLE": str(self.tmp / "gone.app")}):
            self.assertIsNone(desktop.mac_app_bundle(), "a bundle that was moved away is not started")
        with mock.patch.object(desktop.sys, "platform", "win32"), mock.patch.dict("os.environ", {"CAIRN_APP_BUNDLE": str(bundle)}):
            command = desktop.restart_command(False)
            self.assertEqual(command[1:], [str(desktop.APP_ROOT / "Cairn.pyw"), "--hidden"])
            self.assertEqual(desktop.restart_command(True)[1:], [str(desktop.APP_ROOT / "Cairn.pyw")])

    def test_the_mac_installer_is_whole(self):
        root = desktop.APP_ROOT
        script = (root / "docs" / "mac-install.sh").read_text(encoding="utf-8")
        for needed in desktop.DEPENDENCIES:
            self.assertIn(needed, script, f"the Mac installer leaves out {needed}")
        self.assertIn("Cairn.pyw", script)
        self.assertIn("CAIRN_APP_BUNDLE", script, "the launcher tells Cairn which app it was started from")
        self.assertIn("scripts/mac_icon.py", script)
        self.assertTrue((root / "scripts" / "mac_icon.py").is_file())
        program = root / "mac" / "cairn-launcher"
        self.assertIn("mac/cairn-launcher", script, "Cairn.app's program is the one that runs Cairn inside the app")
        self.assertTrue(program.is_file(), "the installer copies mac/cairn-launcher into Cairn.app")
        self.assertIn(program.read_bytes()[:4], (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"), "one file for both chips")
        source = (root / "mac" / "launcher.c").read_text(encoding="utf-8")
        for needed in ("Py_BytesMain", "CAIRN_APP_BUNDLE", "__PYVENV_LAUNCHER__", "cairn-paths.txt"):
            self.assertIn(needed, source)
        self.assertIn("cairn-paths.txt", script)
        self.assertNotIn("sudo", script, "the Mac installer never asks for a password")
        self.assertNotIn("\r", script, "a script with Windows line endings does not run on a Mac")
        line = "curl -fsSL https://juw12.github.io/cairn/mac-install.sh | bash"
        self.assertIn(line, script)
        self.assertIn(line, (root / "README.md").read_text(encoding="utf-8"))
        self.assertIn(line, (root / "docs" / "welcome.js").read_text(encoding="utf-8"))
        if shutil.which("bash"):
            checked = subprocess.run(["bash", "-n", str(root / "docs" / "mac-install.sh")], capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_default_folder_prefers_last_then_vault_then_documents(self):
        config = desktop.Config(self.tmp / "config.json")
        vault = self.tmp / "vault"
        vault.mkdir()
        with mock.patch.object(desktop, "documents_dir", return_value=self.tmp / "Documents"):
            self.assertEqual(desktop.default_folder(config, vaults=[]), self.tmp / "Documents" / "Cairn")
            self.assertEqual(desktop.default_folder(config, vaults=[vault]), vault)
            config.remember_folder(self.tmp / "Documents" / "Cairn")
            self.assertEqual(desktop.default_folder(config, vaults=[vault]), self.tmp / "Documents" / "Cairn")

    def test_names_and_commands(self):
        self.assertEqual(repo_folder_name("https://github.com/you/notes.git"), "notes")
        self.assertEqual(repo_folder_name("git@github.com:you/my-vault.git"), "my-vault")
        self.assertEqual(repo_folder_name("you/brain"), "brain")
        command = desktop.autostart_command(Path("C:/Cairn/app/Cairn.pyw"))
        self.assertTrue(command.endswith('Cairn.pyw" --hidden'))
        self.assertEqual(build_parser().parse_args(["desktop", "--hidden"]).hidden, True)



class StartMenuShortcutTests(unittest.TestCase):
    """The Start-menu shortcut must carry Cairn's AppUserModelID or a pinned taskbar icon goes blank."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.config = desktop.Config(self.temp / "config.json")
        self.link = self.temp / "Cairn.lnk"

    def run_ensure(self):
        with mock.patch.object(desktop.sys, "platform", "win32"), \
             mock.patch.object(desktop, "start_menu_shortcut", return_value=self.link), \
             mock.patch.object(desktop, "stamp_shortcut") as stamp:
            stamp.side_effect = lambda link, *args, **kwargs: link.write_text("lnk")
            desktop.ensure_start_menu_shortcut(self.config)
        return stamp

    def test_writes_shortcut_with_app_id_once(self):
        stamp = self.run_ensure()
        stamp.assert_called_once()
        target, args, icon, workdir = stamp.call_args.args[1:5]
        self.assertTrue(args.endswith('Cairn.pyw"'))
        self.assertEqual(icon.name, "cairn.ico")
        self.assertEqual(self.config.get("shortcutStamp"), f"{desktop.AUMID}|{desktop.APP_ROOT}")
        self.assertFalse(self.run_ensure().called, "second start must not rewrite the shortcut")

    def test_rewrites_shortcut_when_it_goes_missing(self):
        self.run_ensure()
        self.link.unlink()
        self.assertTrue(self.run_ensure().called)

    def test_failure_is_logged_not_raised(self):
        with mock.patch.object(desktop.sys, "platform", "win32"), \
             mock.patch.object(desktop, "start_menu_shortcut", return_value=self.link), \
             mock.patch.object(desktop, "stamp_shortcut", side_effect=OSError("no powershell")), \
             mock.patch.object(desktop, "log") as log:
            desktop.ensure_start_menu_shortcut(self.config)
        self.assertIsNone(self.config.get("shortcutStamp"))
        self.assertIn("could not tag", log.call_args.args[0])


class NetworkRouteTests(unittest.TestCase):
    """Sync keeps working when one way out of an office network stalls."""

    URL = "https://github.com/you/vault.git"

    def setUp(self):
        from cairn import brain as brain_module

        self.brain = brain_module
        self.brain._last_route.clear()
        self.addCleanup(self.brain._last_route.clear)
        patcher = mock.patch.object(self.brain, "_windows_system_proxy", return_value=["proxy.corp:80"])
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(desktop.os.environ, {"HTTPS_PROXY": "http://localhost:3128"}, clear=False)
        env.start()
        self.addCleanup(env.stop)

    @staticmethod
    def done(code=0, err=""):
        return subprocess.CompletedProcess([], code, "", err)

    def test_routes_cover_every_proxy_then_direct(self):
        routes = self.brain.network_routes(self.URL)
        self.assertEqual([name for name, _ in routes][:1], ["as configured"])
        names = [name for name, _ in routes]
        self.assertIn("via proxy.corp:80", names)
        self.assertIn("via localhost:3128", names)
        self.assertEqual(names[-1], "direct")
        flags = dict(routes)["via proxy.corp:80"]
        self.assertIn("http.https://github.com/.proxy=http://:@proxy.corp:80", flags, "beats a per-host proxy in .gitconfig")

    def test_a_stalled_route_falls_through_to_the_next_and_is_remembered(self):
        calls = []

        def run(args, cwd, timeout, env=None):
            calls.append(args)
            if len(calls) == 1:
                raise subprocess.TimeoutExpired(args, timeout)
            if len(calls) == 2:
                return self.done(128, "fatal: unable to access 'https://github.com/': Recv failure: Connection was reset")
            return self.done(0)

        with mock.patch.object(self.brain, "_run_git", side_effect=run):
            result = self.brain.git_over_network(["fetch", "origin"], None, self.URL)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(calls), 3)
        winner = calls[2]
        self.assertIn("http.proxy=http://:@localhost:3128", winner)
        with mock.patch.object(self.brain, "_run_git", return_value=self.done(0)) as again:
            self.brain.git_over_network(["push"], None, self.URL)
        self.assertIn("http.proxy=http://:@localhost:3128", again.call_args.args[0], "the route that worked goes first")

    def test_a_real_answer_from_the_server_stops_the_search(self):
        with mock.patch.object(self.brain, "_run_git", return_value=self.done(128, "remote: Authentication failed")) as run:
            result = self.brain.git_over_network(["push"], None, self.URL)
        self.assertEqual(run.call_count, 1)
        self.assertIn("sign in", self.brain._explain_git_failure(result, "push"))

    def test_every_route_down_reads_as_offline(self):
        with mock.patch.object(self.brain, "_run_git", return_value=self.done(128, "fatal: unable to access: Could not resolve host")):
            result = self.brain.git_over_network(["fetch"], None, self.URL)
        self.assertIn("Couldn't reach the remote", self.brain._explain_git_failure(result, "pull"))

    def test_direct_route_drops_proxy_variables(self):
        seen = []

        def run(args, cwd, timeout, env=None):
            seen.append(env)
            return self.done(128, "fatal: unable to access: proxy CONNECT aborted")

        with mock.patch.object(self.brain, "_run_git", side_effect=run):
            self.brain.git_over_network(["fetch"], None, self.URL)
        self.assertIn("HTTPS_PROXY", seen[0])
        self.assertNotIn("HTTPS_PROXY", seen[-1])


class AutoPublishTests(unittest.TestCase):
    """Public notes go out on their own after a sync, and only when something public changed."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.vault = self.tmp / "vault"
        self.vault.mkdir()
        (self.vault / ".obsidian").mkdir()
        (self.vault / "open.md").write_text("---\ntitle: Open\npublish: true\n---\nShown. See [[secret]].\n", encoding="utf-8")
        (self.vault / "secret.md").write_text("---\ntitle: Secret\n---\nPrivate.\n", encoding="utf-8")
        patcher = mock.patch.object(desktop, "log")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config = desktop.Config(self.tmp / "config.json")
        self.hooks = desktop.DesktopHooks(self.config)
        self.server = make_server(Brain(self.vault), port=0, desktop=self.hooks)
        self.hooks.server = self.server
        self.addCleanup(self.server.server_close)
        self.reports = []

        def fake_publish(source, repo, http, today, dry_run=False):
            self.reports.append((Path(source), repo))
            return {
                "repo": repo, "created": False, "write": ["brain/open.md"], "delete": [], "commit": "abc1234def",
                "site": {"url": "https://juw12.github.io/brain/", "live": True, "note": ""},
            }

        for name, value in (("publish_to_github", fake_publish), ("find_token", lambda: "t"), ("make_http", lambda token: None)):
            patcher = mock.patch(f"cairn.publish.{name}", value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_repo_names_are_checked(self):
        self.assertEqual(desktop.valid_repo(" https://github.com/juw12/brain.git "), "juw12/brain")
        for bad in ("juw12", "juw12/brain/x", "ju w12/brain", "/brain"):
            with self.assertRaises(ValueError):
                desktop.valid_repo(bad)

    def test_auto_publish_only_when_public_notes_change(self):
        self.assertIsNone(self.hooks.maybe_publish(), "off until a repo is chosen")
        self.assertEqual(self.hooks.act("publish-settings", {"to": "juw12/brain", "auto": True}), {"publishTo": "juw12/brain", "autoPublish": True})
        first = self.hooks.maybe_publish()
        self.assertTrue(first["published"])
        self.assertEqual(self.reports, [(Brain(self.vault).dir, "juw12/brain")])
        self.assertEqual(self.hooks.maybe_publish(), {"published": False, "reason": "up to date"})
        (self.vault / "secret.md").write_text("---\ntitle: Secret\n---\nStill private, edited.\n", encoding="utf-8")
        self.assertFalse(self.hooks.maybe_publish()["published"], "private edits don't trigger a publish")
        (self.vault / "open.md").write_text("---\ntitle: Open\npublish: true\n---\nShown, now longer.\n", encoding="utf-8")
        self.assertTrue(self.hooks.maybe_publish()["published"])
        self.assertEqual(len(self.reports), 2)
        state = self.hooks.state()
        self.assertEqual(state["lastPublish"]["commit"], "abc1234")
        self.assertEqual((state["lastPublish"]["site"], state["lastPublish"]["siteLive"]), ("https://juw12.github.io/brain/", True))
        self.assertTrue(state["autoPublish"])

    def test_a_computer_that_published_before_the_web_page_existed_publishes_once_more(self):
        self.hooks.act("publish-settings", {"to": "juw12/brain", "auto": True})
        files = publish.unlink_private(publish.select_public(self.vault))
        before = hashlib.sha256()  # the fingerprint as Cairn wrote it up to build 84: the notes alone
        for path in sorted(files):
            before.update(path.encode("utf-8") + b"\0" + files[path].encode("utf-8") + b"\0")
        self.config.set("publishedDigest", before.hexdigest())
        self.assertTrue(self.hooks.maybe_publish()["published"])
        self.assertEqual(self.hooks.maybe_publish(), {"published": False, "reason": "up to date"})

    def test_publish_now_and_errors_are_reported(self):
        with self.assertRaises(ValueError):
            self.hooks.act("publish", {})
        self.hooks.act("publish-settings", {"to": "juw12/brain", "auto": False})
        self.assertIsNone(self.hooks.maybe_publish(), "manual only")
        self.assertTrue(self.hooks.act("publish", {})["published"])
        from cairn import publish

        with mock.patch("cairn.publish.find_token", side_effect=publish.PublishError("No GitHub token.")):
            with self.assertRaises(desktop.SyncError):
                self.hooks.act("publish", {})
        self.assertIn("No GitHub token", self.hooks.state()["lastPublish"]["error"])


def desktop_head(folder):
    return git(folder, "rev-parse", "--short", "HEAD")


@unittest.skipUnless(HAS_GIT, "git not installed")
class AutoUpdateTests(unittest.TestCase):
    """Updates install themselves: web-only changes reload the page, Python changes restart quietly."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin = self.tmp / "origin.git"
        self.dev = self.tmp / "dev"
        self.app = self.tmp / "app"
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", str(self.dev)], check=True)
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
            git(self.dev, "config", key, value)
        self.commit({"docs/app.js": "v1", "cairn/server.py": "v1", "Cairn.pyw": "v1"}, "first")
        git(self.dev, "branch", "-M", "main")
        git(self.dev, "remote", "add", "origin", str(self.origin))
        git(self.dev, "push", "-q", "-u", "origin", "main")
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")  # whatever init.defaultBranch says
        subprocess.run(["git", "clone", "-q", "-b", "main", str(self.origin), str(self.app)], check=True)
        self.assertTrue(desktop_head(self.app), "the app checkout has a commit")
        for patcher in (mock.patch.object(desktop, "APP_ROOT", self.app), mock.patch.object(desktop, "log")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.config = desktop.Config(self.tmp / "config.json")
        self.hooks = desktop.DesktopHooks(self.config)

    def commit(self, files, message):
        for name, text in files.items():
            path = self.dev / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git(self.dev, "add", "-A")
        git(self.dev, "commit", "-q", "-m", message)

    def publish(self, files, message):
        self.commit(files, message)
        git(self.dev, "push", "-q", "origin", "main")

    def test_which_changes_need_a_restart(self):
        self.assertFalse(desktop.needs_restart(["docs/app.js", "docs/styles.css", "README.md", "tests/test_x.py"]))
        self.assertTrue(desktop.needs_restart(["docs/app.js", "cairn/desktop.py"]))
        self.assertTrue(desktop.needs_restart(["Cairn.pyw"]))
        self.assertTrue(desktop.needs_restart(["pyproject.toml"]))

    def test_web_only_update_reloads_the_page_without_restarting(self):
        self.assertEqual(self.hooks.pending_update(), "")
        self.publish({"docs/app.js": "v2", "README.md": "new"}, "web change")
        restart = mock.Mock()
        self.hooks.request_restart = restart
        result = self.hooks.update()
        self.assertEqual(result, {"updated": True, "reload": True})
        self.assertEqual(self.hooks.page_head, desktop.app_head())
        self.assertNotEqual(self.hooks.loaded_head, self.hooks.page_head, "the Python code didn't change")
        self.assertEqual(self.hooks.pending_update(), "", "nothing left to do")
        self.assertFalse(self.hooks.update_waiting())
        restart.assert_not_called()

    def test_python_update_restarts(self):
        self.publish({"docs/app.js": "v2"}, "web change")
        self.hooks.update()
        self.publish({"cairn/server.py": "v2"}, "server change")
        restarted = threading.Event()
        self.hooks.request_restart = restarted.set
        result = self.hooks.update()
        self.assertEqual(result, {"updated": True, "restarting": True})
        self.assertTrue(restarted.wait(5))
        self.assertTrue(self.hooks.update_waiting())

    def test_page_can_only_ask_for_a_restart_when_one_is_due(self):
        restart = mock.Mock()
        self.hooks.request_restart = restart
        self.assertEqual(self.hooks.act("restart", {}), {"restarting": False})
        self.publish({"cairn/server.py": "v2"}, "server change")
        git(self.app, "pull", "-q", "--ff-only")
        with mock.patch.object(desktop.threading, "Timer") as timer:
            self.assertEqual(self.hooks.act("restart", {}), {"restarting": True})
        timer.assert_called_once_with(0.3, restart)

    def test_auto_update_setting(self):
        self.assertTrue(self.hooks.state()["autoUpdate"])
        self.assertEqual(self.hooks.act("auto-update", {"on": False}), {"autoUpdate": False})
        self.assertFalse(self.hooks.state()["autoUpdate"])

    def test_a_mac_copy_installed_without_git_says_how_to_update(self):
        """docs/mac-install.sh unpacks an archive on a Mac without Git. That copy has no .git and never
        takes a new build: the app must say so, with the install line."""
        with tempfile.TemporaryDirectory() as folder:
            unpacked = Path(folder) / "Cairn" / "app"
            unpacked.mkdir(parents=True)
            with mock.patch.object(desktop, "APP_ROOT", unpacked):
                with mock.patch.object(desktop.sys, "platform", "darwin"):
                    self.assertEqual(desktop.reinstall_line(), desktop.MAC_INSTALL_LINE)
                    state = self.hooks.state()
                    self.assertEqual((state["updates"], state["reinstall"]), (False, desktop.MAC_INSTALL_LINE))
                    (unpacked / ".git").mkdir()
                    self.assertEqual(desktop.reinstall_line(), "", "a Git checkout updates itself")
                    self.assertTrue(self.hooks.state()["updates"])
                    (unpacked / ".git").rmdir()
                with mock.patch.object(desktop.sys, "platform", "win32"):
                    self.assertEqual(desktop.reinstall_line(), "", "the install line is the Mac's")
            packaged = Path(folder) / "lib" / "python3.13" / "site-packages"
            packaged.mkdir(parents=True)
            with mock.patch.object(desktop, "APP_ROOT", packaged), mock.patch.object(desktop.sys, "platform", "darwin"):
                self.assertEqual(desktop.reinstall_line(), "", "a package manager updates that copy")
        self.assertIn(desktop.MAC_INSTALL_LINE, Path(desktop.__file__).resolve().parent.parent.joinpath("docs", "mac-install.sh").read_text(encoding="utf-8"))

    def test_build_is_read_without_running_git(self):
        build = git(self.app, "rev-parse", "HEAD")[:7]
        with mock.patch.object(desktop, "app_git", return_value=None) as busy_git:  # git timing out on a busy PC
            self.assertEqual(desktop.app_head(), build)
            git(self.app, "pack-refs", "--all")
            self.assertEqual(desktop.app_head(), build, "packed refs")
            git(self.app, "checkout", "-q", "--detach")
            self.assertEqual(desktop.app_head(), build, "detached HEAD")
        busy_git.assert_not_called()

    def test_update_still_applies_when_the_build_was_unknown_at_start(self):
        self.hooks.loaded_head = self.hooks.page_head = ""  # what a git timeout during start used to leave behind
        self.assertEqual(self.hooks.pending_update(), "restart")
        self.assertTrue(self.hooks.update_waiting())

    def make_app(self, visible):
        app = desktop.DesktopApp.__new__(desktop.DesktopApp)
        app.hooks = self.hooks
        app.visible = visible
        app.window = mock.Mock()
        app.restart = mock.Mock()
        return app

    def test_background_loop_reloads_the_page_for_web_updates(self):
        self.publish({"docs/app.js": "v2"}, "web change")
        app = self.make_app(visible=True)
        self.assertFalse(app.apply_update())
        script = app.window.evaluate_js.call_args.args[0]
        self.assertIn("applyUpdate({restart: false})", script)
        self.assertIn("location.reload()", script, "pages from before auto-update still pick it up")
        app.restart.assert_not_called()

    def test_background_loop_restarts_at_once_when_in_the_tray(self):
        self.publish({"cairn/server.py": "v2"}, "server change")
        app = self.make_app(visible=False)
        self.assertTrue(app.apply_update())
        app.restart.assert_called_once_with()
        app.window.evaluate_js.assert_not_called()

    def test_background_loop_waits_for_an_idle_moment_when_the_window_is_open(self):
        self.publish({"cairn/server.py": "v2"}, "server change")
        app = self.make_app(visible=True)
        self.assertFalse(app.apply_update())
        app.restart.assert_not_called()
        script = app.window.evaluate_js.call_args.args[0]
        self.assertIn("applyUpdate({restart: true})", script)
        self.assertNotIn("location.reload()", script)

    def test_restart_remembers_whether_the_window_was_open(self):
        app = desktop.DesktopApp.__new__(desktop.DesktopApp)
        app.visible = True
        app.quit = mock.Mock()
        app.restart()
        self.assertTrue(app.restart_requested)
        self.assertTrue(app.restart_visible)
        app.visible = False
        app.restart()
        self.assertFalse(app.restart_visible)


class SyncFailureNoticeTests(unittest.TestCase):
    """A background sync that keeps failing is shown, not only logged (ASUS, 21 and 22 Nov 2026)."""

    def make_app(self, outcomes):
        app = desktop.DesktopApp.__new__(desktop.DesktopApp)
        app.config = mock.Mock()
        app.config.get.return_value = True
        app.tray = mock.Mock()
        app.reload_page = mock.Mock()
        brain = mock.Mock()
        brain.git_status.return_value = {"available": True, "remote": True, "changes": []}
        brain.git_sync.side_effect = outcomes
        app.server = mock.Mock()
        app.server.RequestHandlerClass.brain = brain
        return app

    def test_the_third_failed_pass_in_a_row_is_shown_and_a_good_pass_starts_the_count_again(self):
        failure = desktop.SyncError("git timed out after 20 s")
        ok = {"committed": None, "pulled": 0, "pushed": 0, "remote": True}
        app = self.make_app([failure, failure, failure, ok, failure])
        with mock.patch.object(desktop, "log"):
            app.sync_once()
            app.sync_once()
            app.tray.notify.assert_not_called()
            app.sync_once()
            app.tray.notify.assert_called_once()
            message, title = app.tray.notify.call_args.args
            self.assertIn("3 passes in a row", title)
            self.assertIn("git timed out", message)
            app.sync_once()
            self.assertEqual(app.sync_failures, 0)
            app.sync_once()
        self.assertEqual(app.tray.notify.call_count, 1, "one failure after a good pass is quiet again")

    def test_a_sync_that_stays_down_is_shown_once_in_six_hours_not_on_every_pass(self):
        failure = desktop.SyncError("git timed out after 20 s")
        passes = desktop.SYNC_FAILS_BEFORE_NOTICE + desktop.SYNC_NOTICE_AGAIN  # 39: six and a half hours of failed passes
        app = self.make_app([failure] * passes)
        with mock.patch.object(desktop, "log"):
            for _ in range(passes - 1):
                app.sync_once()
            self.assertEqual(app.tray.notify.call_count, 1, "it was one notice on every pass from the third on")
            app.sync_once()
        self.assertEqual(app.tray.notify.call_count, 2)
        self.assertIn(f"{passes} passes in a row", app.tray.notify.call_args.args[1])
        self.assertEqual(app.sync_failures, passes)

    def test_the_count_goes_where_the_telegram_report_reads_it(self):
        failure = desktop.SyncError("git timed out after 20 s")
        ok = {"committed": None, "pulled": 0, "pushed": 0, "remote": True, "healed": "rebase"}
        app = self.make_app([failure, failure, failure, ok])
        app.hooks = mock.Mock(sync_failures=0)
        with mock.patch.object(desktop, "log") as log:
            for expected in (1, 2, 3):
                app.sync_once()
                self.assertEqual(app.hooks.sync_failures, expected)
            app.sync_once()
        self.assertEqual(app.hooks.sync_failures, 0)
        self.assertIn("closed a rebase", " ".join(str(call.args[0]) for call in log.call_args_list))

    def test_a_manual_sync_that_fails_is_shown_at_once(self):
        app = self.make_app([desktop.SyncError("offline")])
        with mock.patch.object(desktop, "log"):
            app.sync_once(manual=True)
        app.tray.notify.assert_called_once_with("offline", "Cairn couldn't sync")


if __name__ == "__main__":
    unittest.main()


class VibeWatchTests(unittest.TestCase):
    """The desktop app records OpenCode sessions itself, so no separate watcher needs installing."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = desktop.Config(self.tmp / "config.json")
        self.brain = Brain(self.tmp / "brain")
        self.brain.root.mkdir()
        self.brain.init()
        self.no_db = self.tmp / "missing-opencode.db"
        # The app's watcher also asks GitHub for the month's minutes; a test must not go online.
        patcher = mock.patch.object(desktop.watch.github_usage, "sync", return_value=False)
        self.github_sync = patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_vault_takes_sessions_from_every_folder_a_project_only_its_own(self):
        self.assertFalse(desktop.vibe_watch_options(self.config, self.brain.root)["everywhere"])
        (self.brain.root / ".obsidian").mkdir()
        options = desktop.vibe_watch_options(self.config, self.brain.root)
        self.assertTrue(options["everywhere"])
        self.assertTrue(options["opencode"])
        self.assertFalse(options["vector"], "Vector reports itself; process guessing stays opt-in")
        self.assertTrue(options["laptop"], "the load is noted unless switched off")
        self.config.set("vibeWatchLaptop", False)
        self.assertFalse(desktop.vibe_watch_options(self.config, self.brain.root)["laptop"])
        self.config.set("vibeWatchEverywhere", False)
        self.assertFalse(desktop.vibe_watch_options(self.config, self.brain.root)["everywhere"])

    def test_a_brain_without_obsidian_takes_sessions_from_every_folder_too(self):
        """Taking Obsidian and its settings folder away must not stop the recording."""
        root = self.tmp / "notes only"
        for path in ("journal/2026-12-28.md", "decisions/0001-a.md"):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text("words", encoding="utf-8")
        self.assertTrue(desktop.vibe_watch_options(self.config, root)["everywhere"])
        self.assertEqual(Brain(root).dir, root.resolve())

    def test_the_app_keeps_the_github_minutes_fresh_unless_switched_off(self):
        """Without this the figure on the Vibe page, and on the phone, only moved when someone ran the CLI."""
        self.assertTrue(desktop.vibe_watch_options(self.config, self.brain.root)["github"])
        desktop.vibe_watch_pass(self.brain, self.config, "app:1", db_path=self.no_db)
        self.github_sync.assert_called_once_with(self.brain)
        self.config.set("vibeWatchGithub", False)
        self.assertFalse(desktop.vibe_watch_options(self.config, self.brain.root)["github"])
        desktop.vibe_watch_pass(self.brain, self.config, "app:1", db_path=self.no_db)
        self.github_sync.assert_called_once()

    def test_a_setting_names_the_other_github_accounts(self):
        self.assertEqual(desktop.vibe_watch_options(self.config, self.brain.root)["github_accounts"], ())
        self.config.set("vibeWatchGithubAccounts", ["grace", " linus "])
        self.assertEqual(desktop.vibe_watch_options(self.config, self.brain.root)["github_accounts"], ("grace", "linus"))
        self.config.set("vibeWatchGithubAccounts", "grace, linus")
        self.assertEqual(desktop.vibe_watch_options(self.config, self.brain.root)["github_accounts"], ("grace", "linus"))
        self.config.set("vibeWatchGithub", False)
        desktop.vibe_watch_pass(self.brain, self.config, "app:1", db_path=self.no_db)
        self.assertEqual([call.kwargs.get("account") for call in self.github_sync.call_args_list], ["grace", "linus"])

    def test_a_pass_runs_only_when_switched_on_and_unclaimed(self):
        self.assertEqual(desktop.vibe_watch_pass(self.brain, self.config, "app:1", db_path=self.no_db), [])
        from cairn import watch

        self.assertFalse(watch.claim_watch(self.brain, "cli:2"), "the app now holds the brain")
        self.config.set("vibeWatch", False)
        self.assertIsNone(desktop.vibe_watch_pass(self.brain, self.config, "app:1", db_path=self.no_db))
        self.assertTrue(watch.claim_watch(self.brain, "cli:2"), "switching off hands the brain back")
        self.config.set("vibeWatch", True)
        self.assertIsNone(desktop.vibe_watch_pass(self.brain, self.config, "app:1", db_path=self.no_db))

    def test_the_setting_is_offered_and_saved(self):
        hooks = desktop.DesktopHooks(self.config)
        self.assertTrue(hooks.state()["vibeWatch"], "on by default")
        self.assertEqual(hooks.act("vibe-watch", {"on": False}), {"vibeWatch": False})
        self.assertFalse(hooks.state()["vibeWatch"])
