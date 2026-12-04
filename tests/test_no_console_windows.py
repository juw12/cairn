"""Under pythonw (the desktop app) a console program started without CREATE_NO_WINDOW opens a console
window that takes the keyboard. Seen on 4 Dec 2026: 37 PowerShell windows in 25 seconds while a publish ran
its requests through PowerShell. Every subprocess call in the package must carry the flag, or be listed below
with the reason it needs none."""

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "cairn"
SPAWNERS = {"run", "Popen", "call", "check_call", "check_output"}

# file: {function: why no flag is needed}
NEEDS_NONE = {
    "activity.py": {"idle_seconds": "ioreg: macOS only"},
    "cloud_backup.py": {"_keychain": "security: macOS only", "make_key": "security: macOS only"},
    "cloud_terabox.py": {"start_window": "Chrome is a window program, not a console one",
                         "stop_window": "pkill: not Windows (the PowerShell call beside it carries the flag)"},
    "watch.py": {"process_running": "ps: not Windows (the tasklist call beside it carries the flag)"},
    "memory_skill/common.py": {"use_cairns_python": "hands the same console to the cairn command and exits"},
}


def spawn_calls(tree):
    """(function name, line, has the flag) for every subprocess.<spawner>(...) call."""
    found = []

    def visit(node, function):
        for child in ast.iter_child_nodes(node):
            inside = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else function
            if (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                    and isinstance(child.func.value, ast.Name) and child.func.value.id == "subprocess"
                    and child.func.attr in SPAWNERS):
                flagged = any(keyword.arg in ("creationflags", None) for keyword in child.keywords)
                found.append((inside, child.lineno, flagged))
            visit(child, inside)

    visit(tree, "<module>")
    return found


class NoConsoleWindows(unittest.TestCase):
    def test_every_spawn_has_the_flag_or_a_reason(self):
        missing = []
        unflagged = {}
        for path in sorted(PACKAGE.rglob("*.py")):
            name = path.relative_to(PACKAGE).as_posix()
            for function, line, flagged in spawn_calls(ast.parse(path.read_text(encoding="utf-8"))):
                if flagged:
                    continue
                unflagged.setdefault(name, {}).setdefault(function, []).append(line)
                if function not in NEEDS_NONE.get(name, {}):
                    missing.append(f"cairn/{name}:{line} in {function}()")
        self.assertEqual(missing, [], "subprocess calls that would open a console window under pythonw")
        # The list must not outlive the code it excuses.
        stale = [f"{name}: {function}" for name, functions in NEEDS_NONE.items() for function in functions
                 if function not in unflagged.get(name, {})]
        self.assertEqual(stale, [], "NEEDS_NONE names calls that are gone or now carry the flag")

    def test_one_unflagged_call_per_listed_function(self):
        """A listed function excuses one call. A second console call added to it must carry the flag."""
        for path in sorted(PACKAGE.rglob("*.py")):
            name = path.relative_to(PACKAGE).as_posix()
            counts = {}
            for function, _line, flagged in spawn_calls(ast.parse(path.read_text(encoding="utf-8"))):
                if not flagged:
                    counts[function] = counts.get(function, 0) + 1
            for function in NEEDS_NONE.get(name, {}):
                self.assertLessEqual(counts.get(function, 0), 1, f"cairn/{name} {function}()")

    def test_the_scan_sees_a_call_without_the_flag(self):
        tree = ast.parse("import subprocess\ndef go():\n    subprocess.run(['powershell'])\n"
                         "def quiet():\n    subprocess.run(['powershell'], creationflags=1)\n"
                         "def spread():\n    subprocess.Popen(['gh'], **hidden())\n")
        self.assertEqual(spawn_calls(tree), [("go", 3, False), ("quiet", 5, True), ("spread", 7, True)])


if __name__ == "__main__":
    unittest.main()
