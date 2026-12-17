"""Opt-in Observability daily meter. Keep only aggregate counts in the brain."""
import datetime as dt
import http.client
import json
import math
import os
import re
import urllib.request

from . import core
from .brain import ConflictError

PATH = "cloudflare-usage/observability.md"
UTC = dt.timezone.utc


def get(account, token, endpoint):
    request = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/{endpoint}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        data = json.load(response)
    if data.get("success") is not True:
        raise ValueError("No usage reading")
    return data["result"]


def quantity(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid usage quantity")
    return value


def reading(account, token, now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    first = int(start.timestamp() * 1000)
    last = int(now.timestamp() * 1000)
    info = get(account, token, "observability/usage/limit")
    limit = quantity(info["limit"]["daily"])
    unit = info["limit"]["unit"]
    if not limit or unit not in ("bytes", "events") or info["plan"] not in ("free", "paid"):
        raise ValueError("Unknown daily allowance")
    data = get(account, token, f"workers/observability/usage?from={first}&to={last}&tz=UTC")
    rows = data["breakdown"]
    events = quantity(data["events"])
    if not isinstance(rows, list) or (events and not rows):
        raise ValueError("Incomplete breakdown")
    used = events if unit == "events" else sum(quantity(row["eventSize"]) for row in rows)
    status = info["status"] if info["status"] in ("limited", "restricted") else "normal"
    return {
        "cf_at": now.isoformat(timespec="seconds"), "cf_unit": unit, "cf_plan": info["plan"],
        "cf_used": round(used), "cf_limit": round(limit), "cf_status": status,
    }


def current(brain, now):
    try:
        meta = core.parse_note(brain.read(PATH)["text"])["meta"]
        at = dt.datetime.fromisoformat(str(meta["cf_at"])).astimezone(UTC)
        now = now.astimezone(UTC)
        if now.date() != at.date() or not 0 <= (now - at).total_seconds() <= 7200:
            return None
        used, limit = int(meta["cf_used"]), int(meta["cf_limit"])
        if used < 0 or limit <= 0:
            return None
        return {"used": used, "limit": limit, "pct": used * 100 // limit,
                "unit": meta["cf_unit"], "status": meta["cf_status"], "at": at.isoformat()}
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        return None


def sync(brain, now=None):
    # Never fall back to a deploy account or a generic Cloudflare environment variable.
    account = os.environ.get("CAIRN_CF_ACCOUNT_ID", "")
    token = os.environ.get("CAIRN_CF_READ_TOKEN")
    if not token or not re.fullmatch(r"[0-9a-fA-F]{32}", account):
        return False
    now = (now or dt.datetime.now(UTC)).astimezone(UTC)
    try:
        previous = current(brain, now)
        if previous and (now - dt.datetime.fromisoformat(previous["at"])).total_seconds() < 3600:
            return False
        old = brain.read(PATH) if (brain.dir / PATH).exists() else None
        if old and "cf_at" not in core.parse_note(old["text"])["meta"]:
            return False
        result = reading(account, token, now)
        meta = {"title": "Cloudflare Observability", "type": "note", **result}
        body = (f"Daily ingestion: {result['cf_used']:,} of {result['cf_limit']:,} {result['cf_unit']}. "
                f"Status: {result['cf_status']}. Reset at 00:00 UTC. Not a billing total.\n")
        brain.write(PATH, core.serialize_note(meta, body), old["mtime"] if old else None)
        return True
    except (OSError, http.client.HTTPException, ConflictError, KeyError, AttributeError, TypeError, ValueError, OverflowError):
        # A failed read must not reset the meter or stop session tracking.
        return False
