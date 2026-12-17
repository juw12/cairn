"""Opt-in Observability daily meter. Keep only aggregate counts in the brain."""
import datetime as dt
import hashlib
import http.client
import json
import math
import os
import re
import urllib.request

from . import core
from .brain import Brain, ConflictError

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


def credential_name(brain):
    # Do not send one vault's usage to a different vault on this computer.
    folder = os.path.normcase(str(brain.dir.resolve()))
    return "Cairn/Observability/" + hashlib.sha256(folder.encode()).hexdigest()[:24]


def connection(brain):
    account = os.environ.get("CAIRN_CF_ACCOUNT_ID", "")
    token = os.environ.get("CAIRN_CF_READ_TOKEN")
    if account or token or os.name != "nt":
        return account, token
    try:
        import pywintypes
        import win32cred
    except ImportError:
        return "", None
    try:
        item = win32cred.CredRead(credential_name(brain), win32cred.CRED_TYPE_GENERIC)
        return item["UserName"], item["CredentialBlob"].decode("utf-16-le")
    except (pywintypes.error, KeyError, UnicodeError):
        return "", None


def sync(brain, now=None):
    # Never fall back to a deploy account or a generic Cloudflare environment variable.
    account, token = connection(brain)
    if not token or not re.fullmatch(r"[0-9a-fA-F]{32}", account):
        return False
    now = (now or dt.datetime.now(UTC)).astimezone(UTC)
    try:
        previous = current(brain, now)
        if previous and (now - dt.datetime.fromisoformat(previous["at"])).total_seconds() < 3600:
            return False
        record(brain, reading(account, token, now))
        return True
    except (OSError, http.client.HTTPException, ConflictError, KeyError, AttributeError, TypeError, ValueError, OverflowError):
        # A failed read must not reset the meter or stop session tracking.
        return False


def record(brain, result):
    old = brain.read(PATH) if (brain.dir / PATH).exists() else None
    if old and "cf_at" not in core.parse_note(old["text"])["meta"]:
        raise ValueError("Unrelated note")
    meta = {"title": "Cloudflare Observability", "type": "note", **result}
    body = (f"Daily ingestion: {result['cf_used']:,} of {result['cf_limit']:,} {result['cf_unit']}. "
            f"Status: {result['cf_status']}. Reset at 00:00 UTC. Not a billing total.\n")
    brain.write(PATH, core.serialize_note(meta, body), old["mtime"] if old else None)


def connect_windows(brain, account, token):
    import win32cred

    if not re.fullmatch(r"[0-9a-fA-F]{32}", account) or not token:
        raise ValueError("Missing account or token")
    result = reading(account, token, dt.datetime.now(UTC))
    record(brain, result)
    win32cred.CredWrite({
        "Type": win32cred.CRED_TYPE_GENERIC,
        "TargetName": credential_name(brain),
        "UserName": account,
        "CredentialBlob": token,  # CredWrite encodes the string; CredRead returns UTF-16 bytes.
        "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
    }, 0)
    return result


def setup_windows(brain):
    import tkinter as tk
    import webbrowser
    from tkinter import ttk
    from urllib.error import HTTPError

    root = tk.Tk()
    root.title("Cairn · Connect Cloudflare")
    frame = ttk.Frame(root, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Cloudflare Observability", font=("Segoe UI", 15, "bold")).pack(anchor="w")
    ttk.Label(frame, text="Create a custom token limited to one account: Account → Observability → Read.\n"
              "Only usage totals go to Cairn. The token stays in Windows Credential Manager.",
              wraplength=480).pack(anchor="w", pady=8)
    ttk.Button(frame, text="Open Cloudflare API Tokens", command=lambda: webbrowser.open(
        "https://dash.cloudflare.com/profile/api-tokens")).pack(anchor="w")
    ttk.Label(frame, text="Account ID").pack(anchor="w", pady=(14, 3))
    account = ttk.Entry(frame, width=54)
    account.pack(fill="x")
    ttk.Label(frame, text="Read-only API token").pack(anchor="w", pady=(12, 3))
    token = ttk.Entry(frame, show="•")
    token.pack(fill="x")
    status = ttk.Label(frame, text="", wraplength=460)
    status.pack(anchor="w", pady=10)

    def connect():
        button.configure(state="disabled")
        status.configure(text="Checking Cloudflare usage and daily limit…")
        root.update_idletasks()
        try:
            result = connect_windows(brain, account.get().strip(), token.get().strip())
        except HTTPError as error:
            status.configure(text=f"Cloudflare returned {error.code}. Check the account ID and read permission.")
        except Exception:
            status.configure(text="Could not connect. Check both fields and your network, then retry.")
        else:
            token.delete(0, "end")
            status.configure(text=f"Connected. {result['cf_used']:,} of {result['cf_limit']:,} "
                             f"{result['cf_unit']} used. The watcher will refresh hourly.")
            button.configure(text="Close", command=root.destroy)
        finally:
            button.configure(state="normal")

    button = ttk.Button(frame, text="Verify and connect", command=connect)
    button.pack(anchor="e")
    root.mainloop()


if __name__ == "__main__":
    import sys

    if os.name != "nt" or len(sys.argv) != 2:
        raise SystemExit("Windows: python -m cairn.cloudflare_usage <vault-folder>")
    setup_windows(Brain(sys.argv[1]))
