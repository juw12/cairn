#!/usr/bin/env python3
"""Past mistakes that fit the work, found without anybody thinking of searching for them. Read-only.

    lessons.py "what the work is about"

`recall.py rules --task`, `recall.py search` and `remember.py begin` print the best ones by themselves;
`remember.py mistake` saves a new one. A lesson is a note or decision tagged #lesson, on any computer of the
brain, or a line of a `lessons.md` that another skill next to this one keeps.
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ in the AI app's skills folder

SKILLS = Path(__file__).resolve().parents[1]
BESIDE = "skill:"
FOLDERS = ("notes", "decisions", "ideas", "devices/*/notes", "devices/*/decisions")
TAGGED = re.compile(r"#lesson\b|^tags:.*\blesson\b|^\s*-\s*lesson\s*$", re.MULTILINE)
WORD = re.compile(r"[a-z0-9]+(?:[.][a-z0-9]+)*|[\u4e00-\u9fff]{2}")
STOP = set("""a an and are as at be been but by can could did do does for from get go had has have he her him his how i if in
into is it its just make made me more my need new no not now of on one only or our out so than that the their them then
there these they this those to too two u ur up us use used uses was we were what when where which who why will with
would you your all also any after before again always never every each lesson lessons mistake mistakes
past work works working thing things please want still same like first time today chat""".split())


def words(text):
    found = []
    for word in WORD.findall(text.lower()):
        if word in STOP or (word.isdigit() and len(word) < 3):
            continue
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        found.append(word)
    return found


def load(brain_dir):
    """Every lesson as (where, title, body, weight)."""
    lessons = []
    for pattern in FOLDERS:
        for folder in Path(brain_dir).glob(pattern):
            for note in folder.glob("*.md"):
                try:
                    content = note.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if not TAGGED.search(content[:3000]):
                    continue
                named = re.search(r'^title:\s*"?(.+?)"?\s*$', content, re.MULTILINE)
                title = named.group(1) if named else note.stem
                body = re.sub(r"\A---.*?\n---\s*", "", content, flags=re.DOTALL)
                lessons.append((note.relative_to(brain_dir).as_posix(), title, body[:2500], 1.25))
    for kept in SKILLS.glob("*/lessons.md"):
        try:
            entries = re.split(r"\n(?=- |#)", kept.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        for entry in entries:
            if entry.startswith("- "):
                lessons.append((f"{BESIDE}{kept.parent.name}/lessons.md", " ".join(entry[2:].split()), "", 1.0))
    return lessons


def find(brain_dir, text, limit=5, only_brain=False):
    """The lessons that fit, as (score, share, where, title). share: how much of the text the title covers, 0 to 1."""
    asked = set(words(text))
    if not asked:
        return []
    lessons = load(brain_dir)
    prepared = []
    seen_in = Counter()
    for where, title, body, weight in lessons:
        in_title, in_body = set(words(title)), set(words(body))
        seen_in.update(in_title | in_body)
        prepared.append((where, title, in_title, in_body - in_title, weight))
    rarity = {word: math.log((max(len(lessons), 300) + 1) / (seen_in[word] + 1)) + 0.2 for word in asked}
    whole = sum(rarity.values())
    hits = []
    for where, title, in_title, in_body, weight in prepared:
        if only_brain and where.startswith(BESIDE):
            continue
        both = asked & (in_title | in_body)
        if len(both) < min(2, len(asked)):
            continue
        strong = sum(rarity[word] for word in asked & in_title)
        score = weight * (strong + 0.4 * sum(rarity[word] for word in asked & in_body))
        score /= 1 + 0.15 * math.log(1 + len(in_title) / 25)
        hits.append((score, strong / whole, where, title))
    hits.sort(key=lambda hit: -hit[0])
    kept, titles = [], set()
    for hit in hits:
        if hit[0] < 5 or hit[0] < hits[0][0] * 0.45 or hit[3][:60] in titles:
            continue
        titles.add(hit[3][:60])
        kept.append(hit)
    return kept[:limit]


def told(brain_dir, text, limit=5):
    """What a chat is told, "" when no lesson fits. Never the reason a command fails."""
    try:
        hits = find(brain_dir, text, limit)
    except Exception:  # noqa: BLE001 - recalling and remembering come first
        return ""
    if not hits:
        return ""
    lines = ["PAST MISTAKES that fit this work. Do not make them again:"]
    for _, _, where, title in hits:
        lines.append(f"- {title[:420]}{'...' if len(title) > 420 else ''}  [{where}]")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import common

    common.plain_output()
    if not common.has_local_brain():
        raise SystemExit('The brain\'s folder is not on this computer: recall.py search "..." --tag lesson')
    print(told(common.CONFIG["brain"], " ".join(sys.argv[1:]), 8) or "No lesson fits these words.")
