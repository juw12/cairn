"""Separate boundaries for cross-assistant memory and collaborative brainstorming.

Memory sees only dedicated Markdown records. A Circle sees only one dedicated
private repository's first issue. Neither takes a file path from an assistant.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
from pathlib import Path


SECRET = re.compile(
    r'gh[pousr]_[\w-]{20,}|github_pat_[\w-]{20,}|sk-[\w-]{20,}|AKIA[0-9A-Z]{16}'
    r'|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:password|passwd|api[_-]?key|secret|token)\s*[:=]\s*\S{6,}', re.I)
ROOM = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/cairn-circle-[a-z0-9][a-z0-9-]{0,60}')
MARKER = 'Cairn Circle · '


def clean(text: str, limit: int = 4000) -> str:
    if not isinstance(text, str) or not 0 < len(text.strip()) <= limit or '\x00' in text:
        raise ValueError(f'Enter 1–{limit} characters.')
    if SECRET.search(text):
        raise ValueError('Not saved. Remove anything that looks like a password or key.')
    return text.strip()


class Memory:
    """Append only. Repeating the same normalized fact returns its existing record."""

    def __init__(self, folder: Path):
        self.folder = folder.resolve()

    def remember(self, fact: str, source: str) -> str:
        fact = clean(fact, 1000)
        source = ' '.join(clean(source, 60).split())
        digest = hashlib.sha256(' '.join(fact.split()).encode()).hexdigest()[:32]
        name = f'memory-{digest}.md'
        self.folder.mkdir(parents=True, exist_ok=True)
        today = dt.date.today().isoformat()
        title = json.dumps(' '.join(fact.split())[:80], ensure_ascii=False)
        body = (f'---\ntitle: {title}\ntype: note\ntags: [ai-memory]\ncreated: {today}\n---\n'
                f'From {source} · {today}\n\n{fact}\n')
        try:
            with (self.folder / name).open('x', encoding='utf8') as note:
                note.write(body)
        except FileExistsError:
            return 'Already recorded: ' + name
        return 'Saved: ' + name

    def recall(self, query: str = '') -> list[str]:
        terms = query.casefold().split()
        candidates = []
        for path in self.folder.glob('memory-*.md'):
            if not re.fullmatch(r'memory-[a-f0-9]{32}\.md', path.name) or path.is_symlink():
                continue
            if path.is_file() and path.stat().st_size <= 8192:
                candidates.append((path.stat().st_mtime_ns, path))
        matches = []
        for _, path in sorted(candidates, reverse=True):
            body = path.read_text(encoding='utf8').partition('\n---\n')[2].strip()
            if body and not SECRET.search(body) and all(t in body.casefold() for t in terms):
                matches.append(body[:1200])
                if len(matches) == 10:
                    break
        return matches


def github(endpoint: str, payload: dict | None = None):
    command = ['gh', 'api', '--hostname', 'github.com', endpoint]
    if payload is not None:
        command += ['-X', 'POST', '--input', '-']
    try:
        result = subprocess.run(command, input=json.dumps(payload) if payload else '',
                                capture_output=True, encoding='utf8', timeout=20, check=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise ValueError('Check the GitHub CLI sign-in, repository access and connection. '
                         'Refresh before retrying a post.') from exc


def create_circle(slug: str, topic: str) -> str:
    title = ' '.join(clean(topic, 100).split())
    name = 'cairn-circle-' + slug
    if not ROOM.fullmatch('me/' + name):
        raise ValueError('Use lowercase letters, numbers and hyphens for the Circle name.')
    repo = github('user/repos', {'name': name, 'private': True, 'has_issues': True, 'auto_init': True})
    room = repo['full_name']
    if not ROOM.fullmatch(room) or repo.get('private') is not True:
        raise ValueError('Could not confirm a private Circle.')
    try:
        github(f'repos/{room}/issues', {'title': MARKER + title, 'body': 'Share only material meant for this Circle.'})
    except ValueError as exc:
        raise ValueError(f'Created {room}, but could not confirm its opening issue. Check it on GitHub.') from exc
    return room


class Circle:
    def __init__(self, room: str):
        if not ROOM.fullmatch(room):
            raise ValueError('Use the full Circle name, e.g. alex/cairn-circle-studio.')
        self.room = room
        self.base = 'repos/' + room

    def verify(self) -> dict:
        repo = github(self.base)
        if repo.get('private') is not True or repo['full_name'].lower() != self.room.lower():
            raise ValueError('Only private Circle repositories can be opened here.')
        issue = github(self.base + '/issues/1')
        if 'pull_request' in issue or not issue['title'].startswith(MARKER) or issue['state'] != 'open':
            raise ValueError('The first issue must be an open Cairn Circle.')
        return issue

    def read(self) -> dict:
        issue = self.verify()
        count = issue['comments']
        last_page = max(1, (count + 29) // 30)
        rows = []
        for page in range(max(1, last_page - 1), last_page + 1):
            rows.extend(github(self.base + f'/issues/1/comments?per_page=30&page={page}'))
        return {'room': self.room, 'topic': issue['title'][len(MARKER):], 'count': count,
                'messages': [{'author': (row.get('user') or {}).get('login', 'Deleted user'),
                              'text': (row.get('body') or '')[:4200], 'at': row['created_at']}
                             for row in rows[-30:]]}

    def post(self, text: str, kind: str, assistant: str = '') -> str:
        if kind not in ('Idea', 'Question', 'Result'):
            raise ValueError('Choose Idea, Question or Result.')
        label = ' · AI: ' + ' '.join(clean(assistant, 40).split()) if assistant else ''
        body = f'{kind}{label}\n\n{clean(text)}'
        self.verify()
        return github(self.base + '/issues/1/comments', {'body': body})['html_url']
