"""Cairn's status in Telegram, for every computer that shares the brain.

A bot of your own sends one short report a day: a picture, a few lines and buttons. The overview shows
each computer (on or quiet, how loaded, its sessions today) and the day's figures; a button opens one
computer or the day. `/status` in the chat gives the same at any moment.

The bot itself runs on a small Cloudflare Worker (worker/cairn-telegram.js), not on a computer, because
office networks often block Telegram and a computer that is off cannot report that it is off. This
module works out this computer's figures and hands them to the Worker when something changed (at least
every half hour); the Worker draws the picture, sends it at the chosen hour and shows a computer as
quiet once it stopped reporting.

    cairn telegram setup <bot token>    connect a bot from @BotFather, then open the link it prints
    cairn telegram join --worker URL    a second computer: report to the bot the first one set up
    cairn telegram add NAME             on a computer that holds the key: let a waiting computer in
    cairn telegram remove NAME          take a computer out of the report
    cairn telegram show                 print this computer's status (sends nothing)
    cairn telegram push                 hand the status over if it is due (for a scheduled task; quiet)
    cairn telegram send                 hand the status over and have the bot send its report now
    cairn telegram profile              write the bot's profile again (about, description, menu, photo)
    cairn telegram status               what is connected, and which computers report
    cairn telegram off                  forget the bot (on a joined computer: stop reporting from it)

What leaves the computer: session titles, counts, times, the load and the state of the app. No note
bodies, log lines, file names or paths. The Worker's address and key are kept in ~/.cairn/telegram.json
(the key encrypted for the Windows user; readable by its owner only elsewhere). The bot token goes
straight to the Worker and is never written on a computer. A computer that joins makes a key of its own
and gives the Worker only that key's SHA-256, so the first computer's key never travels.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__, activity, chat, core, github_usage, machine, publish, relay, vibe, watch

DEFAULT_HOUR = 21
CHECK_SECONDS = 5 * 60  # how often the desktop app looks whether a hand-over is due
MIN_GAP_SECONDS = 10 * 60  # a changed status is handed over at most this often
HEARTBEAT_SECONDS = 30 * 60  # an unchanged one is repeated this often: the Worker calls a computer quiet after 75 minutes
BRAIN_AHEAD_SECONDS = 30 * 60  # commits that wait this long for a push are worth a look; a sync in between is not
LOAD_NOTE_SECONDS = 20 * 60  # the watcher's own reading of this computer is used while it is this fresh
TITLE_CHARS = 60
MAX_LIVE = 3
TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
WORKER_RE = re.compile(r"^https://[A-Za-z0-9.-]+(?::\d+)?$")


class TelegramError(RuntimeError):
    pass


# ------------------------------------------------------------ settings on this computer


def config_path() -> Path:
    return chat.home() / "telegram.json"


def state_path() -> Path:
    return chat.home() / "telegram-state.json"


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=1), encoding="utf-8")
    if os.name != "nt":
        os.chmod(temporary, 0o600)  # the key is only sealed on Windows: elsewhere the file is its owner's alone
    os.replace(temporary, path)


def load_config() -> dict:
    """{"worker", "key", "hour", "bot" or "own"} once a Worker is known, else {}."""
    config = _read_json(config_path())
    return config if WORKER_RE.match(str(config.get("worker", ""))) and config.get("key") else {}


def reports(config: dict | None = None) -> bool:
    """True when this computer hands its status over: it set a bot up, or it joined one."""
    config = load_config() if config is None else config
    return bool(config and (config.get("bot") or config.get("own")))


def _worker_address(worker: str) -> str:
    worker = str(worker or "").strip().rstrip("/")
    if not WORKER_RE.match(worker):
        raise TelegramError("The Worker address should look like https://cairn-telegram.<you>.workers.dev")
    return worker


def save_worker(worker: str, key: str) -> dict:
    """Remember where the Worker is and its key (the CAIRN_KEY secret it was deployed with)."""
    worker = _worker_address(worker)
    if len(str(key or "").strip()) < 16:
        raise TelegramError("The key is the CAIRN_KEY secret the Worker was deployed with (16 characters or more).")
    config = _read_json(config_path())
    config.update({"worker": worker, "key": relay.seal_token(key.strip())})
    config.pop("own", None)
    config.setdefault("hour", DEFAULT_HOUR)
    _write_json(config_path(), config)
    return config


def _hour(value) -> int:
    try:
        hour = int(value)
    except (TypeError, ValueError):
        return DEFAULT_HOUR
    return hour if 0 <= hour <= 23 else DEFAULT_HOUR


# ------------------------------------------------------------ this computer's figures


def _short(text: str, limit: int = TITLE_CHARS) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _duration(minutes: int) -> str:
    hours, rest = divmod(max(0, int(minutes)), 60)
    return f"{hours}h {rest:02d}m" if hours else f"{rest}m"


def _whole(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def short_name(name: str) -> str:
    """What a button and a panel call the computer: "ASUS EXPERTBOOK P5405CSA" is ASUS, a MacBook is Mac."""
    parts = str(name or "").split()
    if not parts:
        return "PC"
    if parts[0].lower().startswith(("macbook", "imac")) or parts[0].lower() == "mac":
        return "Mac"
    return parts[0][:12]


def _folder_notes(brain, folder: str) -> list[dict]:
    """The notes of one folder of the brain, without reading the rest of a large vault."""
    notes = []
    for path in sorted((brain.dir / folder).glob("*.md")):
        try:
            notes.append(core.note_from_file(f"{folder}/{path.name}", path.read_text(encoding="utf-8-sig")))
        except (OSError, UnicodeDecodeError):
            continue
    return notes


def app_facts(hooks=None) -> dict:
    """What only the desktop app knows. `hooks` is its DesktopHooks; from a terminal the saved
    settings and a look at the app's port stand in."""
    from . import desktop

    config = hooks.config if hooks is not None else desktop.Config()
    phone = hooks.phone.status() if hooks is not None and hooks.phone is not None else None
    return {
        "version": __version__,
        "build": (hooks.loaded_head if hooks is not None else desktop.app_head()) or "",
        "running": True if hooks is not None else not desktop.port_free(desktop.PORT),
        "update": hooks.pending_update() if hooks is not None else "",
        "autoSync": bool(config.get("autoSync", True)),
        "vibeWatch": bool(config.get("vibeWatch", True)),
        "phoneAccess": bool(config.get("phoneAccess", False)),
        "phones": len(phone["devices"]) if phone else None,
        "phoneError": str(phone.get("error") or "") if phone else "",
    }


def _brain_facts(brain, problems: list[str], state: dict, now: dt.datetime) -> dict:
    try:
        status = brain.git_status()
    except Exception:  # a broken git install must not cost the whole report
        return {"ok": None, "text": "git could not be asked"}
    if not status["available"]:
        return {"ok": None, "text": "not a git repo, so nothing is backed up"}
    if not status["remote"]:
        return {"ok": None, "text": "no GitHub remote, so it stays on this computer"}
    waiting = len(status["changes"])
    if not status["ahead"]:
        state.pop("ahead_since", None)
    if not waiting and not status["ahead"] and not status["behind"]:
        return {"ok": True, "text": "in sync with GitHub"}
    parts = [_plural(waiting, "change") + " not committed"] if waiting else []
    parts += [_plural(status["ahead"], "commit") + " not pushed"] if status["ahead"] else []
    parts += [_plural(status["behind"], "commit") + " to pull"] if status["behind"] else []
    # A commit made a moment ago is pushed by the next sync: it is a problem once it has waited.
    since = float(state.setdefault("ahead_since", now.timestamp())) if status["ahead"] else None
    late = since is not None and now.timestamp() - since >= BRAIN_AHEAD_SECONDS
    if late or waiting > 50:
        problems.append("the brain has work that is not on GitHub yet")
    return {"ok": not (late or waiting > 50), "text": ", ".join(parts)}


def _watcher_facts(brain, app: dict, now: dt.datetime, problems: list[str]) -> dict:
    try:
        held = json.loads(watch._claim_path(brain).read_text(encoding="utf-8"))
        seen = float(held.get("at", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        seen = 0.0
    quiet = now.timestamp() - seen
    if seen and quiet < watch.CLAIM_STALE_SECONDS:
        return {"ok": True, "text": "running"}
    if not app.get("vibeWatch", True):
        return {"ok": None, "text": "switched off in Settings"}
    if not app.get("running", True):
        return {"ok": None, "text": "off, the app is closed"}  # it runs inside the app: nothing has gone wrong
    if not seen:
        return {"ok": None, "text": "has not run on this brain yet"}
    problems.append("the session watcher stopped")
    return {"ok": False, "text": f"stopped, last pass {dt.datetime.fromtimestamp(seen):%d %b %H:%M}"}


def _github_facts(brain, now: dt.datetime, alerts: list[str]) -> dict | None:
    try:
        meta = github_usage._note_meta(brain, f"{now:%Y-%m}")
    except Exception:
        meta = None
    if not meta or not str(meta.get("gh_used", "")).isdigit():
        return None
    level = str(meta.get("gh_level", ""))
    if level in ("warn", "critical", "over"):
        alerts.append({
            "warn": "GitHub Actions minutes are on course to run out this month",
            "critical": "GitHub Actions minutes are nearly used up",
            "over": "GitHub Actions minutes are used up",
        }[level])
    return {
        "used": int(meta["gh_used"]),
        "limit": _whole(meta.get("gh_limit")) or 0,
        "pct": _whole(meta.get("gh_pct")) or 0,
        "resets": str(meta.get("gh_resets") or ""),
        "level": level,
    }


def _strip_up(text: str) -> str:
    text = str(text or "")
    return text[3:] if text.lower().startswith("up ") else text


def read_load(brain, name: str, now: dt.datetime) -> dict:
    """How loaded this computer is. The watcher's note of it is used while it is fresh (it is written
    while a session is live); otherwise the computer is read here, which takes a few seconds."""
    found: dict = {}
    try:
        path = brain.dir / watch.MACHINE_FOLDER / f"{core.slugify(name) or 'this-computer'}.md"
        meta = core.parse_note(path.read_text(encoding="utf-8-sig"))["meta"]
        written = dt.datetime.fromisoformat(str(meta.get("machine_at", "")))
        if abs((now - written).total_seconds()) <= LOAD_NOTE_SECONDS and meta.get("load"):
            found = {"level": str(meta.get("load")), "cpu": _whole(meta.get("load_cpu")), "ram": _whole(meta.get("load_ram")),
                     "power": str(meta.get("load_power") or ""), "uptime": _strip_up(meta.get("machine_uptime")),
                     "why": str(meta.get("load_why") or ""), "net": str(meta.get("net") or "")}
    except (OSError, ValueError, KeyError):
        found = {}
    if not found:
        reading = machine.snapshot(net_wait=3) or {}
        if reading:
            found = {"level": str(reading.get("level") or ""), "cpu": _whole(reading.get("cpu_pct")), "ram": _whole(reading.get("ram_pct")),
                     "power": str(reading.get("power") or ""), "uptime": _strip_up(reading.get("uptime")),
                     "why": "; ".join(reading.get("reasons") or []), "net": str((reading.get("net") or {}).get("level") or "")}
    try:
        idle = activity.idle_seconds()
    except Exception:  # how long nobody touched it is a nicety
        idle = None
    if idle is not None:
        found["idle"] = int(idle // 60)
    return found


def _use(brain, name: str, day: str) -> dict | None:
    """Today's time at the keyboard, from the watcher's activity note of this computer."""
    try:
        text = (brain.dir / activity.note_path(name, watch.MACHINE_FOLDER)).read_text(encoding="utf-8-sig")
    except OSError:
        return None
    figures = activity.parse_days(text).get(day)
    if not figures or figures.get("screen") in ("", None):
        return None
    return {"screen": int(figures["screen"]), "hours": [int(value) for value in (figures.get("hours") or [])][:24]}


def facts(brain, app: dict | None = None, now: dt.datetime | None = None, load="read", state: dict | None = None) -> dict:
    """Everything this computer hands over, as figures the Worker turns into lines and pictures.
    `load` is this computer's load ("read" reads it); `state` carries what has to be remembered from one
    look to the next. No clock times are in it: the Worker adds how old it is."""
    now = now or dt.datetime.now()
    app = app_facts() if app is None else app
    state = {} if state is None else state
    name = machine.device_name()
    day = now.date().isoformat()
    problems: list[str] = []  # this computer's own
    alerts: list[str] = []  # the same from every computer: they come from the brain

    sessions = [note for note in vibe._notes(brain) if note["type"] == "session"]
    today = [note for note in sessions if core._session_day(note) == day]
    mine = [note for note in today if not vibe.elsewhere(note)]
    live = sorted((note for note in sessions if note["status"] == "live"), key=lambda note: str(note["meta"].get("started", "")), reverse=True)
    stats = core.vibe_stats(today, day, days=1)
    own = core.vibe_stats(mine, day, days=1)
    first = (now.date() - dt.timedelta(days=6)).isoformat()
    week = core.vibe_stats([note for note in sessions if first <= core._session_day(note) <= day], day, days=7)["daily"]
    if stats["failed"]:
        alerts.append(f"{_plural(stats['failed'], 'check')} failed in today's sessions")

    build = str(app.get("build") or "")[:7]
    if not app.get("running", True):
        app_state = "closed"
    elif app.get("update") == "restart":
        app_state = "restart"
        problems.append("an update is waiting for Cairn to restart")
    else:
        app_state = "running"
    brain_state = _brain_facts(brain, problems, state, now)
    watcher = _watcher_facts(brain, app, now, problems)
    found = {
        "v": 2,
        "name": name,
        "short": short_name(name),
        "day": day,
        "date": f"{now:%a} {now.day} {now:%b}",
        "app": {"version": str(app.get("version") or __version__), "build": build, "state": app_state},
        "brain": brain_state,
        "watcher": watcher,
        "load": (read_load(brain, name, now) if load == "read" else dict(load or {})),
        "mine": {"sessions": len(mine), "live": sum(1 for note in live if not vibe.elsewhere(note)), "minutes": own["daily"][-1]["minutes"]},
        "today": {
            "sessions": len(today),
            **{key: stats[key] for key in ("shipped", "partial", "dropped", "done", "live", "passed", "failed")},
            "minutes": stats["daily"][-1]["minutes"],
        },
        "liveNow": len(live),
        "live": [_short(note["title"]) for note in live[:MAX_LIVE]],
        "liveMore": max(0, len(live) - MAX_LIVE),
        # A session that ran on past midnight is counted on the day it started: a day is shown as 24 hours at most.
        "week": [{"d": f"{dt.date.fromisoformat(entry['day']):%a}", "m": min(24 * 60, entry["minutes"])} for entry in week],
    }
    if not app.get("autoSync", True):
        found["sync"] = "switched off in Settings"
    if app_state != "closed":  # phone access is the app's: with the app closed there is nothing to say
        if app.get("phoneAccess"):
            phones = app.get("phones")
            found["phone"] = {"on": True, "text": "on" + (f", {_plural(phones, 'phone')} paired" if phones is not None else "")}
            if app.get("phoneError"):
                problems.append("phone access could not start")
        else:
            found["phone"] = {"on": False, "text": "off"}
    use = _use(brain, name, day)
    if use:
        found["use"] = use
    tasks = _folder_notes(brain, core.FOLDERS["task"])
    todo = sum(1 for note in tasks if note["status"] == "todo")
    doing = sum(1 for note in tasks if note["status"] == "doing")
    if todo or doing:
        found["tasks"] = {"todo": todo, "doing": doing}
    github = _github_facts(brain, now, alerts)
    if github:
        found["github"] = github
    found["problems"] = problems
    found["alerts"] = alerts
    return found


def signature(found: dict) -> str:
    """The figures without the ones that move by themselves (a processor's percent, minutes worked,
    time at the keyboard). A status is handed over again when this changed, else only as a heartbeat."""
    steady = copy.deepcopy(found)
    for key in ("use", "week"):
        steady.pop(key, None)
    for key in ("cpu", "ram", "idle", "uptime", "power", "why"):
        steady.get("load", {}).pop(key, None)
    steady.get("mine", {}).pop("minutes", None)
    steady.get("today", {}).pop("minutes", None)
    return json.dumps(steady, sort_keys=True, ensure_ascii=True)


def text_of(found: dict) -> str:
    """This computer's status as a few lines: what `cairn telegram show` prints, and what a Worker from
    before the pictures still sends."""
    problems = list(found.get("problems") or []) + list(found.get("alerts") or [])
    today = found.get("today") or {}
    mine = found.get("mine") or {}
    load = found.get("load") or {}
    lines = [f"Cairn · {found.get('name', 'This computer')} · {found.get('date', '')}"]
    lines.append("Needs a look: " + "; ".join(problems) + "." if problems else "All good.")
    if today.get("sessions"):
        ended = [f"{today[name]} {name}" for name in ("shipped", "partial", "dropped", "done") if today.get(name)]
        ended += [f"{today['live']} still live"] if today.get("live") else []
        line = f"Today: {_plural(today['sessions'], 'AI session')} ({', '.join(ended)}), {_duration(today.get('minutes', 0))}"
        if today.get("passed") or today.get("failed"):
            line += f" · checks: {today.get('passed', 0)} passed, {today.get('failed', 0)} failed"
        lines.append(line)
    else:
        lines.append("Today: no AI sessions.")
    if found.get("live"):
        more = f" (+{found['liveMore']} more)" if found.get("liveMore") else ""
        lines.append("Live now: " + "; ".join(found["live"]) + more)
    here = []
    if load.get("level"):
        figures = [f"{label} {load[key]}%" for label, key in (("processor", "cpu"), ("memory", "ram")) if load.get(key) is not None]
        here.append(f"{load['level']} load" + (f" ({', '.join(figures)})" if figures else ""))
    here.append(f"{_plural(mine.get('sessions', 0), 'session')} here today")
    lines.append("This computer: " + ", ".join(here))
    app = found.get("app") or {}
    build = f" ({app['build']})" if app.get("build") else ""
    said = {"running": "running", "restart": "an update is waiting for a restart", "closed": "closed"}.get(app.get("state"), "")
    cairn = [f"app {app.get('version', '')}{build} {said}".strip(), "brain " + str((found.get("brain") or {}).get("text", "")),
             "watcher " + str((found.get("watcher") or {}).get("text", ""))]
    if found.get("sync"):
        cairn.append("automatic sync " + found["sync"])
    if found.get("phone"):
        cairn.append("phone access " + found["phone"]["text"])
    lines.append("Cairn: " + " · ".join(cairn))
    rest = []
    if found.get("tasks"):
        rest.append(f"Tasks: {found['tasks']['todo']} to do, {found['tasks']['doing']} in progress")
    if found.get("github"):
        github = found["github"]
        rest.append(f"GitHub Actions: {github['used']:,} of {github['limit']:,} free minutes ({github['pct']}%)"
                    + (f", starts again {github['resets']}" if github.get("resets") else ""))
    if rest:
        lines.append(" · ".join(rest))
    return "\n".join(lines)


def status_text(brain, app: dict | None = None, now: dt.datetime | None = None, load="read") -> str:
    """This computer's status as text. Reads the state a hand-over keeps, and changes none of it."""
    return text_of(facts(brain, app, now, load=load, state=dict(_read_json(state_path()))))


# ------------------------------------------------------------ talking to the Worker


def _routes() -> list:
    """The office proxy first (as the relay is set up), then the usual variables, then no proxy at
    all: whichever is up when the laptop moves between networks."""
    proxies = [str((relay.load_config() or {}).get("proxy", "") or "")]
    proxies.append(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "")
    # The Python from python.org on a Mac has no certificates of its own: macOS's are used there.
    context = publish.ssl_context()
    secure = [urllib.request.HTTPSHandler(context=context)] if context is not None else []
    routes = []
    for proxy in dict.fromkeys(p for p in proxies if p):
        routes.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}), *secure))
    routes.append(urllib.request.build_opener(urllib.request.ProxyHandler({}), *secure))
    return routes


def _call(method: str, path: str, body: dict | None = None, timeout: float = 20) -> tuple[int, dict]:
    config = load_config()
    if not config:
        raise TelegramError("No Worker is set up yet: see `cairn telegram --help`.")
    request = urllib.request.Request(
        config["worker"] + path,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        method=method,
    )
    request.add_header("Authorization", "Bearer " + relay.open_token(config["key"]))
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "cairn-telegram")
    last_error: Exception | None = None
    for opener in _routes():
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.status, _json(response.read())
        except urllib.error.HTTPError as error:
            return error.code, _json(error.read())
        except OSError as error:  # this route is down: try the next
            last_error = error
    raise TelegramError(f"Couldn't reach the Worker at {config['worker']}: {last_error}")


def _json(raw: bytes) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
        return value if isinstance(value, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def _utc_offset_minutes(now: float) -> int:
    offset = dt.datetime.fromtimestamp(now).astimezone().utcoffset()
    return int(offset.total_seconds() // 60) if offset is not None else 0


def _ask_in(config: dict, found: dict, state: dict, now: float, call) -> dict:
    """The Worker does not know this computer's own key: ask to be let in. The answer comes from the
    paired chat (a button) or from a computer that holds the Worker's key (`cairn telegram add`)."""
    mark = hashlib.sha256(relay.open_token(config["key"]).encode("utf-8")).hexdigest()
    state["tried"] = now
    try:
        status, answer = call("POST", "/join", {"machine": found["name"], "short": found["short"], "key": mark})
    except TelegramError as error:
        return {"sent": False, "why": str(error)}
    if status == 200 and answer.get("waiting"):
        state["code"] = str(answer.get("code", ""))
        return {"sent": False, "waiting": True, "code": state["code"],
                "why": f"waiting to be let in (code {state['code']}): press Add it in the bot's chat, or run "
                       f"`cairn telegram add \"{found['name']}\"` on the computer that set the bot up"}
    if status == 200 and answer.get("joined"):
        return {"sent": False, "why": "let in: the next pass hands the status over"}
    if status == 409:
        return {"sent": False, "why": "the Worker has no bot with a paired chat yet: set it up on the first computer"}
    return {"sent": False, "why": "the Worker is from before several computers could report: deploy worker/cairn-telegram.js "
                                  "again (see worker/README.md), then this computer asks by itself"}


def push(brain, app: dict | None = None, force: bool = False, now: float | None = None, call=None, load="read") -> dict:
    """Hand this computer's status to the Worker when it changed (or `force`). Never raises for network trouble."""
    config = load_config()
    if not reports(config):
        return {"sent": False, "why": "not set up"}
    call = call or _call
    now = time.time() if now is None else now
    state = _read_json(state_path())
    since = now - float(state.get("at", 0) or 0)
    if not force:
        if since < MIN_GAP_SECONDS or now - float(state.get("tried", 0) or 0) < MIN_GAP_SECONDS:
            return {"sent": False, "why": "waiting"}
    found = facts(brain, app, dt.datetime.fromtimestamp(now), load=load, state=state)
    mark = signature(found)
    if not force and mark == state.get("mark") and since < HEARTBEAT_SECONDS:
        return {"sent": False, "why": "unchanged"}
    text = text_of(found)
    body = {"machine": found["name"], "short": found["short"], "text": text, "facts": found,
            "hour": _hour(config.get("hour")), "offset": _utc_offset_minutes(now)}
    try:
        status, answer = call("PUT", "/status", body)
    except TelegramError as error:
        return {"sent": False, "why": str(error)}
    if status == 403 and config.get("own"):
        result = _ask_in(config, found, state, now, call)
        _write_json(state_path(), state)
        return result
    if status != 200:
        return {"sent": False, "why": f"the Worker answered {status} {answer.get('error', '')}".strip()}
    kept = {"at": now, "mark": mark, "body": text}
    if "ahead_since" in state:
        kept["ahead_since"] = state["ahead_since"]
    _write_json(state_path(), kept)
    return {"sent": True, "text": text}


def setup(token: str, brain, hour: int | None = None, call=None) -> dict:
    """Give the Worker a bot token from @BotFather. Returns the bot's name and the link that pairs
    your chat with it (the code in the link is single-use)."""
    token = str(token or "").strip()
    if not TOKEN_RE.match(token):
        raise TelegramError("That isn't a bot token. @BotFather gives one like 123456789:AAE... after /newbot.")
    config = _read_json(config_path())
    if hour is not None:
        config["hour"] = _hour(hour)
        _write_json(config_path(), config)
    code = secrets.token_urlsafe(12)
    status, answer = (call or _call)("POST", "/setup", {"token": token, "code": code})
    if status != 200:
        reasons = {
            "telegram_refused_token": "Telegram doesn't know that token. Copy it again from @BotFather.",
            "forbidden": "The Worker didn't accept this computer's key. Save it again with `cairn telegram setup --worker ... --key ...`.",
        }
        raise TelegramError(reasons.get(answer.get("error", ""), f"The Worker answered {status} {answer.get('error', '')}".strip()))
    config = _read_json(config_path())
    config["bot"] = str(answer.get("bot", ""))
    _write_json(config_path(), config)
    first = push(brain, force=True, call=call)
    return {"bot": config["bot"], "link": f"https://t.me/{config['bot']}?start={code}", "pushed": first.get("sent", False)}


def join(worker: str) -> dict:
    """Make this computer one more that reports to a bot another computer set up. It gets a key of its
    own; the Worker is given only that key's SHA-256 when the computer first asks to be let in."""
    worker = _worker_address(worker)
    config = load_config()
    if config and not config.get("own") and config.get("worker") == worker:
        raise TelegramError("This computer holds the Worker's key already: it reports without joining.")
    if config.get("own") and config.get("worker") == worker:
        return {"worker": worker, "new": False}  # joined before: the key it has is the one the Worker may know
    kept = {"worker": worker, "key": relay.seal_token(secrets.token_urlsafe(32)), "own": True,
            "hour": _hour(_read_json(config_path()).get("hour"))}
    _write_json(config_path(), kept)
    _write_json(state_path(), {})
    return {"worker": worker, "new": True}


def let_in(name: str, allow: bool = True, call=None) -> dict:
    """On a computer that holds the Worker's key: let a waiting computer in, or take one out."""
    if load_config().get("own"):
        raise TelegramError("Only the computer that set the bot up holds the key for this. Use the button in the bot's chat instead.")
    status, answer = (call or _call)("POST", "/computers", {"machine": str(name or ""), "allow": bool(allow)})
    if status == 200:
        return answer
    reasons = {
        "nothing_waiting": f"No computer named \"{name}\" is waiting. It asks by itself within 10 minutes of `cairn telegram join`.",
        "already_in": f"\"{name}\" reports already.",
        "unknown_computer": f"No computer named \"{name}\" reports or waits.",
        "too_many_computers": "The Worker keeps six computers at most: take one out first.",
        "not_found": "The Worker is from before several computers could report: deploy worker/cairn-telegram.js again.",
    }
    raise TelegramError(reasons.get(answer.get("error", ""), f"The Worker answered {status} {answer.get('error', '')}".strip()))


def profile(call=None) -> dict:
    """Have the Worker write the bot's profile again: what it says about itself, its menu, its photo."""
    status, answer = (call or _call)("POST", "/profile")
    if status == 200:
        return answer.get("done") or {}
    reasons = {"no_bot": "No bot is connected yet.", "forbidden": "Only the computer that set the bot up can do this.",
               "not_found": "The Worker is from before the bot had a profile: deploy worker/cairn-telegram.js again."}
    raise TelegramError(reasons.get(answer.get("error") or answer.get("why") or "", f"The Worker answered {status}"))


def send_now(brain, app: dict | None = None, call=None) -> dict:
    """Hand over a fresh status and have the bot send its report to the paired chat right away."""
    pushed = push(brain, app, force=True, call=call)
    if not pushed.get("sent"):
        return pushed
    status, answer = (call or _call)("POST", "/send")
    if status == 200 and answer.get("sent"):
        return {"sent": True, "text": pushed["text"]}
    why = answer.get("why") or answer.get("error") or status
    if why == "not_paired":
        why = "no chat is paired yet: run `cairn telegram setup <bot token>` and open the link it prints"
    if why == "forbidden":
        why = "handed over, but only the computer that set the bot up can have it sent now: send /status in the chat"
    return {"sent": False, "why": str(why)}


def off(call=None) -> bool:
    """Forget the bot on the Worker and stop handing statuses over. The Worker's address is kept.
    On a computer that joined, only this computer stops; the bot and the other computers go on."""
    config = _read_json(config_path())
    if config.get("own"):
        try:
            config_path().unlink()
        except OSError:
            pass
        _write_json(state_path(), {})
        return True
    had = bool(config.get("bot"))
    if load_config():
        (call or _call)("POST", "/off")
    config.pop("bot", None)
    _write_json(config_path(), config)
    _write_json(state_path(), {})
    return had


def status(call=None) -> dict:
    config = load_config()
    info = {"worker": config.get("worker", ""), "bot": config.get("bot", ""), "hour": _hour(config.get("hour")),
            "own": bool(config.get("own")), "code": str(_read_json(state_path()).get("code", ""))}
    if config:
        code, answer = (call or _call)("GET", "/state")
        if code == 403 and config.get("own"):
            info["let_in"] = False
            return info
        if code != 200:
            raise TelegramError(f"The Worker answered {code} {answer.get('error', '')}".strip())
        info.update({"bot": answer.get("bot", ""), "paired": bool(answer.get("paired")), "at": answer.get("at"),
                     "sent": answer.get("sent", ""), "hour": _hour(answer.get("hour", info["hour"])),
                     "computers": answer.get("computers") or [], "asking": answer.get("asking") or [], "let_in": True})
    return info


# ------------------------------------------------------------ the desktop app's worker


def run_loop(stop: threading.Event, current_brain, log=print, hooks=None, every: float = CHECK_SECONDS) -> None:
    """Keeps the Worker's copy of the status fresh. Quiet until a bot was set up or joined."""
    failures = 0
    wait = 30.0
    while not stop.wait(wait):
        wait = every
        if not reports():
            continue
        try:
            result = push(current_brain(), app_facts(hooks))
            if result.get("sent"):
                failures = 0
            elif result.get("why", "").startswith("Couldn't reach"):
                failures += 1
                if failures in (1, 12):
                    log(f"telegram: {result['why']}")
        except Exception as error:  # never let the report take the app down
            log(f"telegram failed: {error}")


def start_in_background(stop: threading.Event, current_brain, log=print, hooks=None) -> threading.Thread:
    thread = threading.Thread(target=run_loop, args=(stop, current_brain, log, hooks), daemon=True, name="cairn-telegram")
    thread.start()
    return thread
