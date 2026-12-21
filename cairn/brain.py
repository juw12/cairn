"""The brain on disk: safe file access, the code inbox scan and git."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import threading
import time

from . import core

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    "dist", "build", "target", ".next", ".idea", ".vscode", ".obsidian", "vendor",
    ".mypy_cache", ".pytest_cache", ".tox", "coverage", "site-packages",
}
CODE_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java", ".kt", ".go", ".rs",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".m", ".scala", ".sh",
    ".ps1", ".bat", ".lua", ".sql", ".html", ".css", ".scss", ".vue", ".svelte", ".yml",
    ".yaml", ".toml", ".ini", ".f90", ".f", ".r", ".dart", ".ex", ".exs", ".hs", ".clj",
}
MAX_FILE_BYTES = 1_000_000
MAX_ATTACHMENT_BYTES = 50_000_000
# Attachments notes can embed (![[photo.png]]); served by /api/raw with their type.
ATTACHMENT_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".svg": "image/svg+xml", ".bmp": "image/bmp", ".avif": "image/avif",
    ".pdf": "application/pdf", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
    ".ogg": "audio/ogg", ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
    ".csv": "text/csv", ".txt": "text/plain",
}
MAX_TODOS = 500
# Files the app reads and writes: Markdown notes, and Obsidian canvases (JSON Canvas, jsoncanvas.org).
TEXT_SUFFIXES = (".md", ".canvas")
LOCAL_WRITE_TIMEOUT = 120  # add/commit of a big vault on a machine with busy antivirus
# A rebase or merge older than this was left by a pass that was cut off, not by one under way now. Longer
# than the longest local step, so the sync of another process (a handoff leaving, the CLI) is never closed.
LEFT_OPEN_SECONDS = 2 * LOCAL_WRITE_TIMEOUT + 60
NETWORK_TIMEOUT = 180  # one clone, or a fetch/push that may wait for a GitHub sign-in window
ROUTE_TIMEOUT = 75  # one fetch/push attempt over one network route before trying the next
# No console window flashing up for every git call when Cairn runs as a windowed app on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SYNC_LOCK = threading.RLock()  # one sync at a time in a process (the app's own rounds, a handoff leaving at once)
# Signs that git couldn't get through (as opposed to "GitHub said no"): worth trying another route.
NETWORK_ERRORS = (
    "unable to access", "could not resolve", "timed out", "connection was reset", "connection reset",
    "recv failure", "failed to connect", "proxy", "407", "early eof", "rpc failed", "unexpected disconnect",
    "the remote end hung up", "schannel", "ssl", "operation too slow",
)
PROXY_VARIABLES = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")

BRAIN_README = """# brain/

This folder is the project's second brain: ideas, tasks, decisions, notes and a journal,
kept as plain Markdown next to the code so they are versioned, reviewed and searchable
like everything else.

| Folder | What goes in it |
|---|---|
| `ideas/` | Half-formed thoughts. Status: raw, exploring, ready, parked |
| `tasks/` | Things to do. Status: todo, doing, done |
| `decisions/` | Lightweight decision records (context, options, decision, consequences) |
| `notes/` | Reference material, research, architecture |
| `journal/` | One page per day |
| `CONTEXT.md` | A generated brief for teammates and AI assistants (`cairn context`) |
| `AGENTS.md` | Where things are, for an AI assistant that starts with no memory |
| `<folder>/CONTEXT.md` | What goes in that folder, how a note there is made and how it is checked |

Every file starts with a small header (`title`, `type`, `status`, `tags`). Link notes
with `[[file-name]]`. You can edit these files in any editor; [Cairn](https://github.com/juw12/cairn)
just makes capturing, brainstorming and moving work along faster.
"""


class PathError(ValueError):
    """A requested path is outside the brain folder or not a Markdown file."""


class ConflictError(RuntimeError):
    """The file changed on disk since the client last read it."""

    def __init__(self, current_text: str | None, current_mtime: int):
        super().__init__("file changed on disk")
        self.current_text = current_text
        self.current_mtime = current_mtime


class SyncError(RuntimeError):
    """Sync stopped safely (offline, sign-in needed, or edits that clash with the remote)."""


def find_brain_dir(root: Path, explicit: str | None = None) -> Path:
    if explicit:
        path = Path(explicit)
        return (path if path.is_absolute() else root / path).resolve()
    # A vault is the brain as a whole, also when a brain/ folder turns up inside it later. On 19 Dec 2026 a
    # computer whose copy of the vault had no .obsidian folder (it is never synced) made brain/ there, and from
    # then on every computer wrote its new notes into that folder instead of next to the old ones.
    if is_vault(root) or holds_notes_at_top(root):
        return root.resolve()
    for name in ("brain", ".brain"):
        candidate = root / name
        if candidate.is_dir():
            return candidate.resolve()
    return (root / "brain").resolve()


def is_vault(root: Path) -> bool:
    """An Obsidian vault is opened as it is: the whole folder is the brain."""
    return (root / ".obsidian").is_dir()


def holds_notes_at_top(root: Path) -> bool:
    """A folder that is a brain already: a journal page and a task or a decision at its top level.

    A vault synced to another computer has no .obsidian folder there, but its notes say what it is. A code
    repository keeps its notes in brain/ and has none of these at the top."""

    def has_notes(kind: str) -> bool:
        folder = root / core.FOLDERS[kind]
        return folder.is_dir() and any(folder.glob("*.md"))

    return has_notes("journal") and (has_notes("task") or has_notes("decision"))


_windows_io = threading.Lock()


def _retry_busy(operation, *args):
    """Windows readers can block a replace. Avoid competing with our own readers
    and allow short-lived readers in other processes time to close the file.
    """
    if os.name != "nt":
        return operation(*args)
    with _windows_io:
        for delay in (0.002, 0.005, 0.01, 0.02, 0.04, 0.08):
            try:
                return operation(*args)
            except PermissionError:
                time.sleep(delay)
        return operation(*args)


def _snapshot(path: Path) -> tuple[bytes, int]:
    # Text and revision must refer to the same file even during a replace.
    with path.open("rb") as stream:
        return stream.read(), os.fstat(stream.fileno()).st_mtime_ns // 1_000_000


def _read_text(path: Path) -> str:
    # Keep line endings exactly as they are on disk (CRLF notes from Windows editors stay CRLF).
    return _retry_busy(path.read_bytes).decode("utf-8")


def _mtime_ms(path: Path) -> int:
    return path.stat().st_mtime_ns // 1_000_000


@contextlib.contextmanager
def _save_lock():
    """Serialize local Cairn writers, including separate CLI and server processes.

    Only held for a single note, never a vault scan or sync. Closing the handle
    (also on process exit) releases the OS lock. Keep it outside the vault.
    """
    state = Path(os.environ.get("CAIRN_HOME") or Path.home() / ".cairn")
    state.mkdir(parents=True, exist_ok=True)
    with (state / "save.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            deadline = time.monotonic() + 10
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except PermissionError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


class Brain:
    def __init__(self, root: str | Path = ".", brain_dir: str | None = None):
        self.root = Path(root).resolve()
        self.dir = find_brain_dir(self.root, brain_dir)

    # ------------------------------------------------------------ setup

    @property
    def project_name(self) -> str:
        return self.root.name or "project"

    def init(self) -> list[str]:
        """Create the folder layout. Never overwrites existing files."""
        created = []
        for folder in core.FOLDERS.values():
            target = self.dir / folder
            if not target.exists():
                target.mkdir(parents=True)
                created.append(f"{folder}/")
        readme = self.dir / "README.md"
        if not readme.exists() and not is_vault(self.dir) and not holds_notes_at_top(self.dir):
            readme.write_text(BRAIN_README, encoding="utf-8")
            created.append("README.md")
        return created

    # ------------------------------------------------------------ paths

    def resolve(self, relative: str) -> Path:
        if not relative or "\x00" in relative:
            raise PathError("empty path")
        relative = relative.replace("\\", "/")
        if relative.startswith("/") or (len(relative) > 1 and relative[1] == ":"):
            raise PathError("absolute paths are not allowed")
        if not relative.endswith(TEXT_SUFFIXES):
            raise PathError("only .md and .canvas files can be read or written")
        target = (self.dir / relative).resolve()
        if target != self.dir and self.dir not in target.parents:
            raise PathError("path escapes the brain folder")
        return target

    def relative(self, path: Path) -> str:
        return path.relative_to(self.dir).as_posix()

    def _inside(self, path: Path) -> bool:
        return path == self.dir or self.dir in path.parents

    def find_attachment(self, target: str, from_note: str = "") -> Path | None:
        """An image or other attachment a note embeds, found the way Obsidian finds it.

        Tries the path next to the note, then from the brain root, then any file with that name
        (shallowest first). Only files inside the brain with an allowed extension are returned.
        """
        name = (target or "").strip().replace("\\", "/")
        if not name or "\x00" in name or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
            return None
        while name.startswith("./"):
            name = name[2:]
        if Path(name).suffix.lower() not in ATTACHMENT_TYPES:
            return None
        folder = from_note.replace("\\", "/").rsplit("/", 1)[0] if "/" in (from_note or "") else ""
        for candidate in ([f"{folder}/{name}"] if folder else []) + [name]:
            path = (self.dir / candidate).resolve()
            if self._inside(path) and path.is_file():
                return path
        wanted = name.rsplit("/", 1)[-1].lower()
        best = None
        for current, dirs, names in os.walk(self.dir):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS)
            depth = len(Path(current).relative_to(self.dir).parts)
            if best is not None and depth >= best[0]:
                continue
            for entry in names:
                if entry.lower() == wanted:
                    best = (depth, Path(current) / entry)
                    break
        if best is None:
            return None
        path = best[1].resolve()
        return path if self._inside(path) else None

    # ------------------------------------------------------------ files

    def files(self) -> list[dict]:
        """Every note (.md) and canvas (.canvas) in the brain as {path, text, mtime}, sorted by path."""
        if not self.dir.exists():
            return []
        out = []
        # Re-reading every file on each call is what makes a big vault slow (the MCP server and the
        # local API call this per request), so unchanged files come from a cache keyed on mtime + size.
        previous = getattr(self, "_text_cache", {})
        cache = {}
        # On Windows scandir already has each file's size and timestamp. Retain
        # its entries instead of doing a second filesystem lookup per note.
        pending = [(self.dir, "")]
        while pending:
            folder, prefix = pending.pop()
            try:
                with os.scandir(folder) as scan:
                    entries = list(scan)
            except OSError:
                continue
            for entry in entries:
                name = entry.name
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if not name.startswith(".") and name not in SKIP_DIRS:
                            pending.append((entry.path, prefix + name + "/"))
                        continue
                    if not name.endswith(TEXT_SUFFIXES) or not entry.is_file():
                        continue
                    stat = entry.stat()
                    stamp = (stat.st_mtime_ns, stat.st_size)
                    hit = previous.get(entry.path)
                    text = hit[1] if hit and hit[0] == stamp else _read_text(Path(entry.path))
                except (OSError, UnicodeDecodeError):
                    continue
                cache[entry.path] = (stamp, text)
                out.append({"path": prefix + name, "text": text, "mtime": stamp[0] // 1_000_000})
        self._text_cache = cache
        return sorted(out, key=lambda item: item["path"])

    def notes(self) -> list[dict]:
        notes = (
            core.note_from_file(f["path"], f["text"], f["mtime"])
            for f in self.files()
            if f["path"].endswith(".md") and f["path"] not in core.SPECIAL_FILES
        )
        return [note for note in notes if not core.is_catalog(note)]

    def read(self, relative: str) -> dict:
        path = self.resolve(relative)
        data, mtime = _retry_busy(_snapshot, path)
        return {"path": relative, "text": data.decode("utf-8"), "mtime": mtime}

    def write(self, relative: str, text: str, expected_mtime: int | None = None) -> int:
        """Write a note. `expected_mtime=None` means "create": it fails if the file exists."""
        with _save_lock():
            return self._write_locked(relative, text, expected_mtime)

    def _write_locked(self, relative: str, text: str, expected_mtime: int | None) -> int:
        path = self.resolve(relative)
        if path.exists():
            current = _mtime_ms(path)
            if expected_mtime is None or int(expected_mtime) != current:
                raise ConflictError(_read_text(path), current)
        elif expected_mtime is not None:
            raise ConflictError(None, 0)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".cairn-tmp")
        try:
            # Write bytes so the client keeps its chosen line endings.
            temp.write_bytes(text.encode("utf-8"))
            # Two saves can occur in one millisecond. Do not let the old version
            # remain valid for a stale client after the first save.
            if expected_mtime is not None and _mtime_ms(temp) <= current:
                stamp = (current + 1) * 1_000_000
                os.utime(temp, ns=(stamp, stamp))
            _retry_busy(os.replace, temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return _mtime_ms(path)

    def delete(self, relative: str) -> None:
        with _save_lock():
            self.resolve(relative).unlink(missing_ok=True)

    def create(self, note_type: str, title: str, tags: list[str] | None = None,
               body: str = "", today: str = "", source: str = "") -> dict:
        existing = [f["path"] for f in self.files()]
        relative = core.note_path(note_type, title, existing, today)
        meta = {"title": title or today, "type": note_type}
        status = core.default_status(note_type)
        if status:
            meta["status"] = status
        meta["tags"] = list(tags or [])
        meta["created"] = today
        if source:
            meta["source"] = source
        text = core.serialize_note(meta, body if body else core.TEMPLATES.get(note_type, ""))
        mtime = self.write(relative, text, None)
        return {"path": relative, "text": text, "mtime": mtime}

    # ------------------------------------------------------------ journal

    def log(self, text: str, day: str, time: str) -> dict:
        """Append "- HH:MM text" to journal/<day>.md under "## Log", creating the page if needed."""
        relative = f"{core.FOLDERS['journal']}/{day}.md"
        with _save_lock():
            try:
                current = self.read(relative)
            except FileNotFoundError:
                # A day has one canonical path. Never scan and pick a numbered
                # sibling if a second writer created the page in the meantime.
                meta = {"title": day, "type": "journal", "tags": [], "created": day}
                updated = core.serialize_note(meta, core.append_log("", time, text))
                expected = None
            else:
                body = core.append_log(core.parse_note(current["text"])["body"], time, text)
                updated = core.update_note_text(current["text"], None, body)
                expected = current["mtime"]
            mtime = self._write_locked(relative, updated, expected)
            return {"path": relative, "text": updated, "mtime": mtime}

    # ------------------------------------------------------------ code inbox

    def scan_code(self, limit: int = MAX_TODOS) -> list[dict]:
        items: list[dict] = []
        for current, dirs, names in os.walk(self.root):
            current_path = Path(current)
            dirs[:] = sorted(
                d for d in dirs
                if d not in SKIP_DIRS and not d.startswith(".") and (current_path / d).resolve() != self.dir
            )
            for name in sorted(names):
                path = current_path / name
                if path.suffix.lower() not in CODE_EXTENSIONS:
                    continue
                try:
                    if path.stat().st_size > MAX_FILE_BYTES:
                        continue
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                items.extend(core.scan_todos(text, path.relative_to(self.root).as_posix()))
                if len(items) >= limit:
                    return items[:limit]
        return items

    # ------------------------------------------------------------ git

    def _git(self, *args: str, timeout: int = 20) -> subprocess.CompletedProcess:
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, env=env, creationflags=NO_WINDOW,
        )

    def _network(self, *args: str) -> subprocess.CompletedProcess:
        """git fetch / pull / push: tries every way out of this network (see git_over_network)."""
        remote = self._remote_name() or "origin"
        url = self._git("remote", "get-url", remote).stdout.strip()
        return git_over_network(list(args), self.root, url)

    def git_available(self) -> bool:
        if not shutil.which("git"):
            return False
        try:
            result = self._git("rev-parse", "--is-inside-work-tree")
        except (subprocess.TimeoutExpired, OSError):
            # A git that stalls or cannot start counts as "no git" for this call, so whoever
            # asked (/api/info on every page load) still gets an answer.
            return False
        return result.returncode == 0 and result.stdout.strip() == "true"

    def git_status(self) -> dict:
        if not self.git_available():
            return {"available": False, "branch": "", "changes": [], "remote": False, "ahead": 0, "behind": 0}
        brain_spec = self._brain_pathspec()
        status = self._git("status", "--porcelain", "-uall", "--", brain_spec)
        branch = self._git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
        if not branch:
            branch = self._git("rev-parse", "--short", "HEAD").stdout.strip() or "detached"
        top = Path(self._git("rev-parse", "--show-toplevel").stdout.strip()).resolve()
        changes = []
        for line in status.stdout.splitlines():
            if len(line) < 4:
                continue
            path = line[3:].strip().strip('"')
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            try:
                path = (top / path).resolve().relative_to(self.dir).as_posix()
            except ValueError:
                pass
            changes.append({"status": line[:2].strip() or "?", "path": path})
        ahead, behind = self._ahead_behind()
        return {
            "available": True,
            "branch": branch,
            "changes": changes,
            "remote": self._remote_name() is not None,
            "ahead": ahead,
            "behind": behind,
            "open": self.left_open(),
        }

    def _remote_name(self) -> str | None:
        remotes = self._git("remote").stdout.split()
        if not remotes:
            return None
        return "origin" if "origin" in remotes else remotes[0]

    def _upstream(self) -> str | None:
        result = self._git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else None

    def _link_upstream(self, remote: str, branch: str, has_commits: bool) -> str | None:
        """First sync on this device: connect the branch to the same branch on the remote."""
        fetch = self._network("fetch", remote)
        if fetch.returncode != 0:
            raise SyncError(_explain_git_failure(fetch, "fetch"))
        remote_ref = f"refs/remotes/{remote}/{branch}"
        if self._git("rev-parse", "--verify", "-q", remote_ref).returncode != 0:
            return None  # nothing there yet: the first push creates it
        if not has_commits:
            pull = self._network("pull", remote, branch)
            if pull.returncode != 0:
                raise SyncError(_explain_git_failure(pull, "pull"))
        self._git("branch", f"--set-upstream-to={remote}/{branch}", branch)
        return self._upstream()

    def _ahead_behind(self) -> tuple[int, int]:
        """Commits not yet pushed / not yet pulled, as of the last fetch (no network)."""
        if not self._upstream():
            return 0, 0
        result = self._git("rev-list", "--left-right", "--count", "HEAD...@{u}")
        try:
            ahead, behind = (int(n) for n in result.stdout.split())
            return ahead, behind
        except ValueError:
            return 0, 0

    def _brain_pathspec(self) -> str:
        try:
            return self.dir.relative_to(self.root).as_posix() or "."
        except ValueError:
            return str(self.dir)

    def git_commit(self, message: str) -> dict:
        if not self.git_available():
            raise RuntimeError("this folder is not a git repository")
        spec = self._brain_pathspec()
        added = self._git("add", "-A", "--", spec, timeout=LOCAL_WRITE_TIMEOUT)
        if added.returncode != 0:
            raise RuntimeError(added.stderr.strip() or "git add failed")
        if not self._git("diff", "--cached", "--name-only", "--", spec).stdout.strip():
            raise RuntimeError("nothing to commit in the brain folder")
        result = self._git("commit", "-m", message or "brain: update notes", "--", spec, timeout=LOCAL_WRITE_TIMEOUT)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "git commit failed")
        sha = self._git("rev-parse", "--short", "HEAD").stdout.strip()
        return {"commit": sha, "message": message}

    # ------------------------------------------------------------ syncing right away (handoffs, livesync.py)

    def sync_mode(self) -> str:
        """How this brain may be synced without asking, from `git config cairn.sync` in its repository:
        "" (not at all, the default), "auto" (Cairn's own commit, pull and push) or a command of the
        user's own that does it. The desktop app sets "auto" while its automatic sync is on."""
        if not self.git_available():
            return ""
        try:
            return self._git("config", "--get", "cairn.sync").stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            return ""

    def set_sync_mode(self, mode: str) -> None:
        """Write (or with "" remove) `cairn.sync` in this repository's own git config."""
        if not self.git_available():
            return
        if mode:
            self._git("config", "cairn.sync", mode)
        else:
            self._git("config", "--unset-all", "cairn.sync")

    def head(self) -> str:
        """The commit the brain's repository is on, or "" without git."""
        try:
            return self._git("rev-parse", "--verify", "-q", "HEAD").stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            return ""

    def changed_between(self, before: str, after: str) -> list[str]:
        """Brain files that differ between two commits, as paths inside the brain."""
        if not before or not after or before == after:
            return []
        spec = self._brain_pathspec()
        listed = self._git("diff", "--name-only", "--no-renames", "-z", before, after, "--", spec).stdout
        prefix = "" if spec == "." else spec.rstrip("/") + "/"
        return sorted(name[len(prefix):] for name in listed.split("\0") if name and name.startswith(prefix))

    def handoffs_unsent(self) -> bool:
        """A message for another computer is written here and not committed (or committed and not pushed).
        Also True when git did not answer in time: "unknown" must never read as "sent"."""
        folder = f"{self._brain_pathspec().rstrip('/')}/{core.HANDOFF_FOLDER}" if self._brain_pathspec() != "." else core.HANDOFF_FOLDER
        for limit in (20, 90):  # a busy computer: ask once more with a longer limit before giving up
            try:
                if self._git("status", "--porcelain", "--untracked-files=all", "--", folder, timeout=limit).stdout.strip():
                    return True
                if not self._upstream():
                    return False
                return bool(self._git("diff", "--name-only", "@{u}", "HEAD", "--", folder, timeout=limit).stdout.strip())
            except subprocess.TimeoutExpired:
                continue
            except OSError:
                return False
        return True  # git never answered: not known to be sent, so it counts as unsent and is tried again

    def remote_moved(self) -> bool:
        """The remote has commits this computer has not fetched: one small question to the remote.
        False when it cannot be asked (offline, no remote, no upstream)."""
        try:
            upstream = self._upstream()  # "origin/main"
            if not upstream or "/" not in upstream:
                return False
            remote, branch = upstream.split("/", 1)
            asked = self._network("ls-remote", "--heads", remote, branch)
            if asked.returncode != 0 or not asked.stdout.strip():
                return False
            theirs = asked.stdout.split()[0]
            known = self._git("rev-parse", "--verify", "-q", f"refs/remotes/{upstream}").stdout.strip()
            if theirs == known:
                return False
            # A commit this computer already has (it pushed it, another process fetched it) is no news.
            return self._git("cat-file", "-e", f"{theirs}^{{commit}}").returncode != 0 or \
                self._git("merge-base", "--is-ancestor", theirs, "HEAD").returncode != 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    def sync_now(self, timeout: int = 180) -> str:
        """Sync as `cairn.sync` says. Returns a sentence about what happened; raises SyncError when it
        could not be done. One sync at a time in this process."""
        mode = self.sync_mode()
        if not mode:
            raise SyncError("Syncing right away is not set up for this brain (git config cairn.sync).")
        with _SYNC_LOCK:
            if mode == "auto":
                result = self.git_sync()
                return f"committed {result['committed'] or 'nothing'}, pulled {result['pulled']}, pushed {result['pushed']}"
            try:
                done = subprocess.run(
                    mode, shell=True, cwd=str(self.root), capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=timeout, creationflags=NO_WINDOW,
                )
            except subprocess.TimeoutExpired:
                raise SyncError(f"The sync command took longer than {timeout} s.") from None
            except OSError as error:
                raise SyncError(f"The sync command could not start: {error}") from None
            lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
            if done.returncode != 0:
                raise SyncError(lines[-1] if lines else f"The sync command ended with code {done.returncode}.")
            return lines[-1] if lines else "synced"

    def _left_open(self) -> tuple[str, Path | None]:
        """('rebase' | 'merge', what git keeps while it is under way) when the repo stands in the middle
        of one, else ('', None)."""
        try:
            found = self._git("rev-parse", "--absolute-git-dir")
        except (subprocess.TimeoutExpired, OSError):
            return "", None
        if found.returncode != 0 or not found.stdout.strip():
            return "", None
        git_dir = Path(found.stdout.strip())
        for name in ("rebase-merge", "rebase-apply"):
            if (git_dir / name).is_dir():
                return "rebase", git_dir / name
        if (git_dir / "MERGE_HEAD").is_file():
            return "merge", git_dir / "MERGE_HEAD"
        return "", None

    def left_open(self) -> str:
        """'rebase' or 'merge' when the repo stands in the middle of one, '' when it does not."""
        return self._left_open()[0]

    def _close_left_open(self) -> str:
        """A pull that was cut off (the computer slept, the process was ended) leaves the repo in the
        middle of a rebase: HEAD is on no branch, so every later pass stopped at once and nothing was
        fetched or pushed until someone looked (ASUS, 2 Dec 2026: 14 hours, 15 handoffs waited). A pass
        that finds one closes it first, which puts the repo back as it was before that pull, with the
        local commits kept, and with what was written into the files since then put back on top.
        Returns what was closed ('rebase', 'merge' or '')."""
        kind, marker = self._left_open()
        if not kind:
            return ""
        try:
            age = time.time() - marker.stat().st_mtime
        except OSError:
            return ""  # it ended between the two looks
        if age < LEFT_OPEN_SECONDS:
            raise SyncError(f"A {kind} is under way in this brain (another sync, {int(age)} s ago). "
                            "This pass waits for it.")
        kept = self._keep_edits(kind, marker)
        try:
            closed = self._git(kind, "--abort", timeout=LOCAL_WRITE_TIMEOUT)
            if closed.returncode != 0 and kind == "rebase":
                # What is left is too little to go back by: forget the rebase and stay where HEAD is.
                closed = self._git("rebase", "--quit", timeout=LOCAL_WRITE_TIMEOUT)
        finally:
            self._put_edits_back(kept)
        if closed.returncode != 0 or self.left_open():
            last = ((closed.stderr or closed.stdout or "").strip().splitlines() or [""])[-1]
            raise SyncError(f"An earlier sync left a {kind} open and it could not be closed: {last}")
        return kind

    def _keep_edits(self, kind: str, marker: Path) -> tuple[Path, Path | None, list]:
        """Copies of the files that were written, added or removed since the rebase or merge stopped.
        Closing it resets the files to the commit it started from, which would throw those edits away
        (notes typed, sessions logged and handoffs written in the meantime). A file the rebase itself
        left with both versions in it is not kept: both versions are in the commits."""
        top = Path(self._git("rev-parse", "--show-toplevel").stdout.strip() or self.root)
        there = None  # the files of the commit it goes back to; an untracked file is only at risk when it is one
        if kind == "rebase":
            try:
                start = (marker / "orig-head").read_text(encoding="utf-8").strip()
                listed = self._git("ls-tree", "-r", "--name-only", "-z", start, timeout=LOCAL_WRITE_TIMEOUT)
                there = set(listed.stdout.split("\0")) if listed.returncode == 0 else None
            except OSError:
                there = None
        status = self._git("status", "--porcelain", "-z", "--no-renames", "-uall", timeout=LOCAL_WRITE_TIMEOUT)
        if status.returncode != 0:
            raise SyncError("An earlier sync left a " + kind + " open, and what was written since could "
                            "not be read, so it is left as it is.")
        folder, edits = None, []
        for entry in status.stdout.split("\0"):
            code, path = entry[:2], entry[3:]
            if not path or "U" in code or code in ("AA", "DD"):
                continue
            if code == "??" and (kind == "merge" or (there is not None and path not in there)):
                continue  # closing it does not touch a file that neither side keeps
            source = top / path
            if source.is_file():
                if folder is None:
                    folder = Path(tempfile.mkdtemp(prefix="cairn-left-open-"))
                copy = folder / str(len(edits))
                shutil.copy2(source, copy)
                edits.append((path, copy))
            elif not source.exists():
                edits.append((path, None))  # removed since
        return top, folder, edits

    def _put_edits_back(self, kept: tuple[Path, Path | None, list]) -> None:
        top, folder, edits = kept
        for path, copy in edits:
            target = top / path
            if copy is None:
                if target.is_file():
                    target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(copy, target)
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)

    def git_sync(self, message: str = "") -> dict:
        """Commit brain edits, pull others' edits, push. One sync at a time in this process."""
        with _SYNC_LOCK:
            return self._git_sync(message)

    def _git_sync(self, message: str = "") -> dict:
        """One step to be up to date everywhere: commit brain edits, pull others' edits, push.

        Only the brain folder is committed. Anything else in the working tree is left alone
        (it is stashed around the pull and put back). On a clash the pull is undone and the
        repo is left exactly as it was, with the local commit kept.
        """
        if not self.git_available():
            raise SyncError("This folder is not a git repository yet.")
        healed = self._close_left_open()
        committed = None
        pending = self.git_status()["changes"]
        if pending:
            count = len(pending)
            text = message or f"brain: update {count} note{'s' if count != 1 else ''}"
            committed = self.git_commit(text)["commit"]
        remote = self._remote_name()
        if remote is None:
            return {"committed": committed, "pulled": 0, "pushed": 0, "remote": False, "healed": healed}
        branch = self._git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
        if not branch:
            raise SyncError("Not on a branch (detached HEAD); switch to a branch to sync.")
        before = self._git("rev-parse", "--verify", "-q", "HEAD").stdout.strip()
        upstream = self._upstream() or self._link_upstream(remote, branch, has_commits=bool(before))
        if upstream:
            # Fetch over whichever network route works, then replay local commits on top (no network).
            fetch = self._network("fetch", remote)
            if fetch.returncode != 0:
                raise SyncError(_explain_git_failure(fetch, "pull"))
            rebase = self._git("rebase", "--autostash", "@{u}", timeout=LOCAL_WRITE_TIMEOUT)
            if rebase.returncode != 0:
                self._git("rebase", "--abort")
                raise SyncError(_explain_git_failure(rebase, "pull"))
        after_pull = self._git("rev-parse", "--verify", "-q", "HEAD").stdout.strip()
        pulled = 0
        if after_pull and before != after_pull:
            span = f"{before}..{after_pull}" if before else after_pull
            pulled = int(self._git("rev-list", "--count", span).stdout.strip() or 0)
        has_commits = bool(self._git("rev-parse", "--verify", "-q", "HEAD").stdout.strip())
        ahead, _ = self._ahead_behind() if upstream else ((1, 0) if has_commits else (0, 0))
        pushed = 0
        if ahead:
            push_args = ["push"] if upstream else ["push", "-u", remote, branch]
            push = self._network(*push_args)
            if push.returncode != 0:
                raise SyncError(_explain_git_failure(push, "push"))
            pushed = ahead
        return {"committed": committed, "pulled": pulled, "pushed": pushed, "remote": True, "healed": healed}


def _explain_git_failure(result: subprocess.CompletedProcess, step: str) -> str:
    text = (result.stderr or result.stdout or "").strip()
    lowered = text.lower()
    if "conflict" in lowered or "could not apply" in lowered:
        return ("Your edits and the remote's edits touch the same lines. Nothing was lost: your "
                "changes are committed locally. Resolve it in your git tool, then sync again.")
    if "authentication" in lowered or "terminal prompts disabled" in lowered or "403" in lowered:
        return "GitHub needs you to sign in. Sync again and approve the GitHub sign-in window."
    if is_network_failure(result):
        return "Couldn't reach the remote (offline?). Your edits are safe and will sync next time."
    last_line = text.splitlines()[-1] if text else f"git {step} failed"
    return f"git {step} failed: {last_line}"



# ------------------------------------------------------------ getting through office proxies

_last_route: dict[str, str] = {}  # remote host -> name of the route that worked last time


def _windows_system_proxy() -> list[str]:
    """Proxies from Windows' Internet settings (what Edge uses), e.g. ['proxy.corp:80']."""
    if os.name != "nt":
        return []
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            enabled = winreg.QueryValueEx(key, "ProxyEnable")[0]
            server = winreg.QueryValueEx(key, "ProxyServer")[0]
    except OSError:
        return []
    if not enabled or not server:
        return []
    found = []
    for part in str(server).split(";"):  # "proxy:80" or "http=proxy:80;https=proxy:443"
        part = part.strip()
        if "=" in part:
            scheme, _, part = part.partition("=")
            if scheme.strip().lower() not in ("http", "https"):
                continue
        if part:
            found.append(part)
    return found


def _proxy_url(proxy: str) -> str:
    """http://:@host:port: the empty user:password lets git sign in to the proxy as the Windows user."""
    proxy = proxy.strip()
    scheme, sep, rest = proxy.partition("://")
    if not sep:
        scheme, rest = "http", proxy
    rest = rest.split("@")[-1].rstrip("/")
    return f"{scheme}://:@{rest}"


def _remote_host(remote_url: str) -> str:
    if "://" not in remote_url:
        return ""
    return remote_url.split("://", 1)[1].split("/", 1)[0].split("@")[-1]


def network_routes(remote_url: str = "") -> list[tuple[str, tuple[str, ...]]]:
    """Ways to reach the remote: git as configured, every proxy this computer knows about
    (Windows settings, HTTPS_PROXY...), then no proxy. The one that worked last time goes first."""
    host = _remote_host(remote_url)
    scoped = [f"http.https://{host}/.proxy"] if host else []  # beats any per-host proxy in .gitconfig
    routes: list[tuple[str, tuple[str, ...]]] = [("as configured", ())]
    candidates = _windows_system_proxy() + [os.environ[name] for name in PROXY_VARIABLES[:4] if os.environ.get(name)]
    seen = set()
    for proxy in candidates:
        url = _proxy_url(proxy)
        if url in seen:
            continue
        seen.add(url)
        flags = ["-c", f"http.proxy={url}", "-c", "http.proxyAuthMethod=anyauth"]
        for key in scoped:
            flags += ["-c", f"{key}={url}"]
        routes.append((f"via {url.split('@')[-1]}", tuple(flags)))
    direct = ["-c", "http.proxy="]
    for key in scoped:
        direct += ["-c", f"{key}="]
    routes.append(("direct", tuple(direct)))
    remembered = _last_route.get(host)
    if remembered:
        routes.sort(key=lambda route: route[0] != remembered)
    return routes


def is_network_failure(result: subprocess.CompletedProcess) -> bool:
    text = (result.stderr or result.stdout or "").lower()
    if "authentication" in text or "terminal prompts disabled" in text or "403" in text or "repository not found" in text:
        return False
    return any(sign in text for sign in NETWORK_ERRORS)


def _run_git(args: list[str], cwd: Path | None, timeout: int, env: dict | None = None) -> subprocess.CompletedProcess:
    command = ["git", "-C", str(cwd), *args] if cwd is not None else ["git", *args]
    return subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=env, creationflags=NO_WINDOW,
    )


def git_over_network(args: list[str], cwd: Path | None, remote_url: str, timeout: int = ROUTE_TIMEOUT) -> subprocess.CompletedProcess:
    """Run a git command that talks to the remote, trying each network route until one gets through.

    Office networks often have more than one way out (the Windows proxy, a sign-in proxy, none),
    and any of them can stall for a while. The route that worked is remembered per host and tried
    first next time. A real answer from the server (bad password, conflict) stops the search.
    """
    host = _remote_host(remote_url)
    last: subprocess.CompletedProcess | None = None
    for name, flags in network_routes(remote_url):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        if name == "direct":
            for variable in PROXY_VARIABLES:
                env.pop(variable, None)
        try:
            result = _run_git([*flags, *args], cwd, timeout, env)
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess(args, 124, "", f"git {args[0]} timed out after {timeout}s ({name})")
        if result.returncode == 0:
            _last_route[host] = name
            return result
        last = result
        if not is_network_failure(result):
            return result
    return last if last is not None else subprocess.CompletedProcess(args, 1, "", "no network route")


def clone_repo(url: str, destination: Path) -> Path:
    """Clone a repo (e.g. a GitHub vault) into destination; returns the folder."""
    url = url.strip()
    if not url:
        raise SyncError("Paste the address of a repo, e.g. https://github.com/you/notes")
    if "://" not in url and not url.startswith("git@") and url.count("/") == 1:
        url = f"https://github.com/{url}.git"  # owner/repo shorthand
    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise SyncError(f"{destination} already exists and isn't empty.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = git_over_network(["clone", url, str(destination)], None, url, timeout=NETWORK_TIMEOUT)
    if result.returncode != 0:
        raise SyncError(_explain_git_failure(result, "clone"))
    return destination


def repo_folder_name(url: str) -> str:
    """notes from https://github.com/you/notes.git, you/notes or git@github.com:you/notes.git."""
    tail = url.strip().rstrip("/").replace(":", "/").split("/")[-1]
    name = tail[:-4] if tail.endswith(".git") else tail
    return "".join(ch for ch in name if ch.isalnum() or ch in "-_. ").strip() or "brain"
