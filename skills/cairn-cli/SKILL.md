---
name: cairn-cli
description: Use the Cairn command line to capture ideas, tasks and decisions, write the daily journal, list notes, find TODO comments, refresh the context pack and publish notes from a Cairn brain. Use when the user asks to add, log, list or publish something in Cairn from a terminal, or when no Cairn MCP tools are available.
---

# Cairn command line

`cairn` works on the brain of the current project. It needs Python 3.13 or newer and has no other dependencies.

## Before using it

1. Run `cairn --version`. If the command is missing, Cairn may be a clone that is not installed: run it as `python -m cairn` from inside the clone, or with `PYTHONPATH=<path to the clone>` set.
2. Choose the brain with the two global options, placed before the command:
   - `--root <folder>`: the project folder (default: the current folder).
   - `--brain <folder>`: the brain folder relative to the root (default: `brain/`). For an Obsidian vault that is the brain itself, use `--root <vault> --brain .`.
3. Every command below except `list`, `todos`, `log` with no text, `context --stdout`, `handoff` with no action and `handoff show` changes files (those two fetch the other computers' notes first where the brain is set up to sync by itself; `--offline` stops that). If your instructions say the brain is read-only on this device, use only those.

Pass note text as one quoted argument, never as shell syntax.

## Capture

```bash
cairn add "todo: ship v1 #release"        # tasks/ship-v1.md, status todo, tag release
cairn add "decision: use SQLite"          # decisions/0001-use-sqlite.md, status proposed
cairn add "idea: offline maps"            # ideas/offline-maps.md, status raw
cairn add "note: how the cache works"     # notes/how-the-cache-works.md
```

The prefix picks the type (`idea:`, `todo:` or `task:`, `decision:` or `decide:`, `note:`, `feedback:` or `fb:`); no prefix means an idea. `#words` become tags.

## Journal

```bash
cairn log "fixed the GPX bug #beta"       # a timestamped line in today's journal page
cairn log "todo: book the train"          # creates the task and logs a link to it
cairn log                                 # show today's log
cairn log --day yesterday                 # or --day 2026-11-05
cairn log --days 7                        # the last seven days
```

## Read

```bash
cairn list --type task --status doing     # types: idea task decision note journal session feedback
cairn todos                               # TODO, FIXME and HACK comments in the code, with file:line
cairn context --stdout                    # print the one-page brief without writing it
```

## Other computers

One brain can be shared by several computers and a phone. They leave each other messages: what one found, what is left hanging, what only another one can do.

```bash
cairn handoff                                         # what the other computers left for this one
cairn handoff show "<a few words of its name>"        # one conversation in full
cairn handoff pickup "<a few words>"                  # this computer has taken it on
cairn handoff done "<a few words>" "what was done"    # this computer's part is finished
cairn handoff reply "<a few words>" "a question or an answer"
cairn handoff close "<a few words>" "why"             # over, for every computer
cairn handoff send "what it must know or do" --to "<computer>" -m "the details"   # --to all: every computer
```

`--to` takes a computer's name or a few words of it, and can be given several times. Run `cairn handoff` at the start of a piece of work. When you stop with something only another computer can do or check, leave it with `send` instead of only telling the user. Say `done` with the result in it: the other computer reads that, not your chat.

Each command ends by saying whether the message was sent now or goes with the brain's next sync. It is sent at once only where the brain's repository says so (`git config cairn.sync`); do not set that yourself unless the user asks. `--offline` skips the network.

## Maintain

```bash
cairn init                                # create the brain folder layout; never overwrites
cairn context                             # write CONTEXT.md: doing now, up next, decisions in force, open questions (never over 8,000 tokens)
cairn doctor                              # is the brain in order for an assistant with no memory? exit 1 when something is in its way
cairn doctor --fix                        # first write AGENTS.md and a CONTEXT.md per folder of notes; a file that exists is left alone
cairn index sessions                      # write sessions/_index.md: counts by status and month, the newest by name
cairn scaffold pipeline "Podcast" --stages "research,script,production"   # numbered steps with a contract and a check each (also: library, map)
cairn publish --dry-run                   # show which notes marked "publish: true" would go to the public brain
cairn publish --to owner/repo             # copy those notes to the public repo in one commit, with a web page of them (search box, sitemap) at https://owner.github.io/repo/
cairn publish --site folder --url https://example.org/   # the same web page as plain files, for any web host
cairn obsidian <vault folder>             # import an Obsidian vault and keep it in sync both ways (--dry-run to preview)
cairn connect --status                    # which AI apps on this computer use this brain as their memory (changes nothing)
cairn connect claude                      # put the cairn-memory skill in one app: vector, claude, opencode, codex (--remove takes it out)
cairn connect vector --cloud owner/repo   # the same on a computer that has no folder of the brain: the skill reads and saves on GitHub
cairn vibe hand                           # which computer does the work of this computer's chats (changes nothing)
cairn vibe hand "<computer>"              # the user's switch: every chat here leaves its work for that computer; `hand here` takes it back. Only when the user says so
cairn vibe rank                           # the running sessions in the user's order of importance, the most important first (changes nothing)
cairn vibe rank "<session>" --to top      # the user's order: move one session (top, up, down, bottom, or a number). Only when the user says so
cairn vibe limit                          # the load limit of the brain's computers and where each stands against it (changes nothing)
cairn vibe limit --processor 70           # the user's limit: change it (--processor, --minutes, --memory, --restart-hours; `limit off` | `on`). Only when the user says so
cairn cloud                               # the second copy in a cloud drive: what it holds and when it was sent (changes nothing)
cairn cloud sync                          # send the brain there now, locked first; only after the user ran `cairn cloud setup` (--repos: their GitHub repos too)
cairn serve --port 4777                   # open the app in the browser (the default command)
```

## Good habits

- Run `cairn context --stdout` at the start of a piece of work to learn what is in progress and which decisions are binding.
- Log what you finished with `cairn log`, in one plain sentence, as soon as it is done.
- Use `--dry-run` first wherever it exists (`publish`, `obsidian`).
- `cairn publish` sends notes to a public repository. Run it only when the user asks for it.
- Read a command's own help (`cairn <command> --help`) before using an option that is not listed here.
