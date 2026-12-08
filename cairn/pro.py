"""Cairn Pro: the paid part of Cairn is the Autopilot. Everything else stays free.

The first goal on a computer is free. After that the Autopilot takes new goals only with Cairn Pro,
which is a sponsorship on GitHub Sponsors (USD 8 a month, or USD 60 once for a year). The key is the
GitHub name that pays. Goals already handed over keep running.

The key is looked up in a public list, docs/pro-keys.json, which scripts/pro_sponsors.py writes from
the sponsorships about once an hour while the maker's computer is on. The list holds a SHA-256 per
key and the day it ends, no names, and it is downloaded whole, so the key never leaves this
computer. Someone who guesses a sponsor's GitHub name can test the guess against the list. A key
that is not on the list and is too long to be a GitHub name is asked about on Polar, where Cairn
Pro was sold first (no sale was made there; the path stays for the day that account opens).

A good answer is kept for 14 days (a laptop away from the network keeps working) and asked again
about once a day. A name that is not on the list yet is kept too and asked about once an hour, so
Pro turns on by itself after a new sponsorship is listed. Only the key and the yes or no are kept,
in ~/.cairn/pro.json; nothing else about the buyer. The source is open, so this is a fair-play
check, not copy protection. Standard library only.

The maker's own computers use an owner key: it turns Cairn Pro on without Polar and without an end.
Only its SHA-256 is in this file; the key itself is on those computers, in ~/.cairn/pro.json.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import precedent

ORGANIZATION_ID = "72517102-9db8-45d9-b955-eaacf4bca119"
# The two Cairn Pro tiers on GitHub Sponsors: USD 8 a month, and USD 60 once for a year.
CHECKOUT_URL = "https://github.com/sponsors/juw12/sponsorships?tier_id=693431"
CHECKOUT_YEAR_URL = "https://github.com/sponsors/juw12/sponsorships?tier_id=693432"
KEYS_URL = "https://juw12.github.io/cairn/pro-keys.json"
# GitHub's limit for a user name. A Polar licence key is longer (a prefix and a UUID).
GITHUB_NAME_MAX = 39
VALIDATE_URL = "https://api.polar.sh/v1/customer-portal/license-keys/validate"
PRICE = "USD 8 a month or USD 60 a year"
RECHECK_SECONDS = 24 * 3600
# After a check that got no answer, the next goal does not wait on the network again for an hour.
RETRY_SECONDS = 3600
GRACE_SECONDS = 14 * 24 * 3600
# Added 8 Dec 2026: the Polar account is parked, and the maker's own Autopilot was locked out with it.
OWNER_KEY_SHA256 = "ebd6a31e707b9cfdf09ef6ccf132b914101ca088a20d7800b707866d63db5317"
BLOCKED = (
    "Your free goal is used. New goals need Cairn Pro ("
    + PRICE
    + "): "
    + CHECKOUT_URL
    + " (a month) or "
    + CHECKOUT_YEAR_URL
    + " (a year). Then type your GitHub name on the Autopilot page, or run: cairn pro activate <your GitHub name>"
)
NOT_LISTED = (
    "This name is not on the Cairn Pro list. A new sponsorship shows up within a day: the name is "
    "kept on this computer and Cairn Pro turns on by itself once it is listed."
)

LOCK = threading.RLock()


class ProError(ValueError):
    """Shown to the person as is (the server answers 400 with this text)."""


class Unreachable(ProError):
    """The list or Polar gave no answer; nothing is known about the key."""


def path() -> Path:
    return precedent.home_dir() / "pro.json"


def _read() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temp, target)


def _past(stamp: str, now: float) -> bool:
    """True when an ISO time (`expires_at`) is behind us. No time means no end."""
    if not stamp:
        return False
    try:
        moment = dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.timezone.utc)
    return moment.timestamp() <= now


def key_hash(key: str) -> str:
    """How a key is named in docs/pro-keys.json. A GitHub name counts the same in any case, with or without @."""
    name = "".join(str(key or "").split()).lstrip("@").lower()
    return hashlib.sha256(("cairn-pro:" + name).encode("utf-8")).hexdigest()


def is_owner_key(key: str) -> bool:
    """True for the maker's key. It is never asked about on Polar and has no end."""
    digest = hashlib.sha256(str(key or "").encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, OWNER_KEY_SHA256)


def _routes() -> list:
    """The office proxy first when one is set (same as the widget and the relay), then straight out."""
    from . import widget

    routes = []
    proxy = widget.proxy_url()
    if proxy:
        routes.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
    routes.append(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    return routes


def ask_polar(key: str, timeout: float = 10) -> dict:
    """What Polar says about a key: `{"granted": bool, "expires_at": str}`.

    Only Polar's own answers count: 200 with a licence, or its 404 for a key it does not know (an
    ended subscription answers the same way). A proxy's error page or a timeout says nothing about
    the key, so that raises Unreachable and the last good answer stays in use.
    """
    body = json.dumps({"key": key, "organization_id": ORGANIZATION_ID}).encode("utf-8")
    request = urllib.request.Request(VALIDATE_URL, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "cairn-pro")
    problem = "no route"
    for opener in _routes():
        try:
            with opener.open(request, timeout=timeout) as response:
                answer = json.loads(response.read().decode("utf-8", "replace"))
            if isinstance(answer, dict) and "status" in answer:
                return {"granted": answer["status"] == "granted", "expires_at": str(answer.get("expires_at") or "")}
            problem = "an answer that is not a licence"
        except urllib.error.HTTPError as error:
            text = error.read().decode("utf-8", "replace")
            if error.code == 404 and "ResourceNotFound" in text:
                return {"granted": False, "expires_at": ""}
            problem = f"HTTP {error.code}"
        except (OSError, ValueError) as error:  # this route is down, or the page was not JSON
            problem = str(error)
    raise Unreachable(f"Couldn't reach Polar to check the key ({problem}). Try again when you are online.")


def ask_list(key: str, timeout: float = 10) -> dict:
    """What the public list says about a key, in the shape of `ask_polar`. The key itself is not sent.

    Only a page that is the list counts. Anything else (a proxy's error page, a timeout) says
    nothing about the key and raises Unreachable.
    """
    request = urllib.request.Request(KEYS_URL)
    request.add_header("User-Agent", "cairn-pro")
    problem = "no route"
    for opener in _routes():
        try:
            with opener.open(request, timeout=timeout) as response:
                answer = json.loads(response.read().decode("utf-8", "replace"))
            if isinstance(answer, dict) and isinstance(answer.get("keys"), dict):
                until = answer["keys"].get(key_hash(key))
                if not until:
                    return {"granted": False, "expires_at": ""}
                return {"granted": True, "expires_at": f"{until}T23:59:59+00:00"}
            problem = "a page that is not the list"
        except (OSError, ValueError) as error:  # this route is down, or the page was not JSON
            problem = str(error)
    raise Unreachable(f"Couldn't reach the Cairn Pro list ({problem}). Try again when you are online.")


def ask(key: str) -> dict:
    """The list first. Only a key too long to be a GitHub name is then asked about on Polar.

    So a GitHub name is never sent anywhere. For a long key a no counts when both answered, or when
    the list did and Polar is not there.
    """
    is_name = len(key) <= GITHUB_NAME_MAX
    listed = None
    try:
        listed = ask_list(key)
    except Unreachable:
        if is_name:
            raise
    if listed and (listed["granted"] or is_name):
        return listed
    try:
        return ask_polar(key)
    except Unreachable:
        if listed is None:
            raise
        return listed


def is_active(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    data = _read()
    if is_owner_key(data.get("key")):
        return True
    if not data.get("key") or not data.get("granted"):
        return False
    return now - float(data.get("checked_at", 0)) < GRACE_SECONDS and not _past(data.get("expires_at", ""), now)


def refresh(now: float | None = None, force: bool = False) -> None:
    """Ask again when the last answer is a day old. Network trouble changes nothing."""
    now = time.time() if now is None else now
    with LOCK:
        data = _read()
        if not data.get("key") or is_owner_key(data["key"]):
            return
        due = now - float(data.get("checked_at", 0)) >= RECHECK_SECONDS and now - float(data.get("tried_at", 0)) >= RETRY_SECONDS
        if not (force or due):
            return
        data["tried_at"] = now
        _write(data)
        try:
            answer = ask(data["key"])
        except Unreachable:
            return
        if not answer["granted"] and data.get("waiting"):
            return  # still not listed: asked again in an hour
        data.pop("waiting", None)
        data.update(granted=answer["granted"], expires_at=answer["expires_at"], checked_at=now)
        _write(data)


def allowed(now: float | None = None) -> bool:
    """May a new goal start? Yes with Cairn Pro, or while the free goal is unused."""
    refresh(now)
    return is_active(now) or not _read().get("trial_used")


def check(now: float | None = None) -> None:
    if not allowed(now):
        raise ProError(BLOCKED)


def goal_started(now: float | None = None) -> None:
    """A goal was accepted: without Cairn Pro that was the free one."""
    now = time.time() if now is None else now
    with LOCK:
        if is_active(now):
            return
        data = _read()
        if not data.get("trial_used"):
            data["trial_used"] = dt.datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")
            _write(data)


def activate(key: str, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    key = "".join(str(key or "").split())
    if not key or len(key) > 200:
        raise ProError("Type the GitHub name you sponsor with, or paste your key.")
    if is_owner_key(key):
        with LOCK:
            data = _read()
            data.update(key=key, granted=True, expires_at="", checked_at=now, tried_at=now)
            _write(data)
        return status(now)
    answer = ask(key)
    if not answer["granted"] or _past(answer["expires_at"], now):
        with LOCK:
            if not is_active(now):  # a key that works is not swapped for one that does not
                data = _read()
                data.update(key=key, granted=False, expires_at="", checked_at=0, tried_at=now, waiting=True)
                _write(data)
        raise ProError(NOT_LISTED)
    with LOCK:
        data = _read()
        data.pop("waiting", None)
        data.update(key=key, granted=True, expires_at=answer["expires_at"], checked_at=now, tried_at=now)
        _write(data)
    return status(now)


def remove() -> dict:
    """Take the key off this computer. The sponsorship itself is managed on GitHub."""
    with LOCK:
        data = _read()
        for name in ("key", "granted", "expires_at", "checked_at", "tried_at", "waiting"):
            data.pop(name, None)
        _write(data)
    return status()


def status(now: float | None = None) -> dict:
    """For the Autopilot page and `cairn pro`. The key is never sent back whole."""
    now = time.time() if now is None else now
    data = _read()
    key = str(data.get("key") or "")
    checked = float(data.get("checked_at", 0))
    return {
        "active": is_active(now),
        "trial_left": not data.get("trial_used"),
        "key": f"...{key[-4:]}" if key else "",
        "checked": dt.datetime.fromtimestamp(checked).strftime("%Y-%m-%d") if checked else "",
        "price": PRICE,
        "checkout": CHECKOUT_URL,
        "checkout_year": CHECKOUT_YEAR_URL,
        "waiting": bool(data.get("waiting")) and not is_active(now),
    }
