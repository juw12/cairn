"""Keep docs/pro-keys.json in step with the Cairn Pro sponsorships on GitHub Sponsors.

Cairn Pro is a sponsorship (cairn/pro.py): USD 8 or more a month, or USD 60 or more once for a year.
The key is the sponsor's GitHub name. This script reads the sponsorships with the `gh` command, which
must be signed in as the sponsored account, and writes the list on GitHub when it changed:

    python scripts/pro_sponsors.py                         # read the sponsorships, write the list
    python scripts/pro_sponsors.py --dry-run               # say what would change, write nothing
    python scripts/pro_sponsors.py --give NAME --days 366  # put a name or a key on the list by hand
    python scripts/pro_sponsors.py --note FILE             # also write the count of sponsors to FILE (JSON)

A monthly sponsor is listed for 40 days ahead, topped up while the sponsorship runs, so the list
changes about once a week per sponsor and a sponsorship that ends runs out by itself. A one-time
payment is listed for 366 days from the day it was paid. An entry past its day is taken off.
The list holds hashes and days only; names are printed here and nowhere else. Standard library only.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import subprocess
import sys

ACCOUNT = "juw12"
REPO = "juw12/cairn"
LIST_PATH = "docs/pro-keys.json"
MONTH_PRICE = 8
YEAR_PRICE = 60
MONTH_DAYS = 40
TOP_UP_BELOW_DAYS = 33
YEAR_DAYS = 366

QUERY = """
query($login: String!) {
  user(login: $login) {
    sponsorshipsAsMaintainer(first: 100, includePrivate: true, activeOnly: true) {
      nodes {
        isOneTimePayment
        isActive
        tier { monthlyPriceInDollars isOneTime }
        sponsorEntity { ... on User { login } ... on Organization { login } }
      }
    }
    sponsorsActivities(first: 100, period: ALL, actions: [NEW_SPONSORSHIP], includePrivate: true) {
      nodes {
        timestamp
        sponsor { ... on User { login } ... on Organization { login } }
        sponsorsTier { monthlyPriceInDollars isOneTime }
      }
    }
  }
}
"""


def key_hash(key: str) -> str:
    """The same as cairn.pro.key_hash (tests/test_pro.py holds the two together)."""
    name = "".join(str(key or "").split()).lstrip("@").lower()
    return hashlib.sha256(("cairn-pro:" + name).encode("utf-8")).hexdigest()


def gh(arguments: list, send: str | None = None) -> str:
    done = subprocess.run(["gh", *arguments], input=send, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode != 0:
        raise SystemExit(f"gh {' '.join(arguments[:3])} failed: {done.stderr.strip()[:300]}")
    return done.stdout


def sponsors(answer: dict) -> tuple[list, list]:
    """From the GraphQL answer: the names that pay by the month, and (name, day paid) for one-time payments."""
    user = answer["data"]["user"]
    monthly = []
    for node in user["sponsorshipsAsMaintainer"]["nodes"]:
        tier = node.get("tier") or {}
        login = (node.get("sponsorEntity") or {}).get("login")
        if login and not node.get("isOneTimePayment") and not tier.get("isOneTime") and (tier.get("monthlyPriceInDollars") or 0) >= MONTH_PRICE:
            monthly.append(login)
    yearly = []
    for node in user["sponsorsActivities"]["nodes"]:
        tier = node.get("sponsorsTier") or {}
        login = (node.get("sponsor") or {}).get("login")
        if login and tier.get("isOneTime") and (tier.get("monthlyPriceInDollars") or 0) >= YEAR_PRICE:
            yearly.append((login, dt.date.fromisoformat(str(node["timestamp"])[:10])))
    return monthly, yearly


def counted(answer: dict) -> dict:
    """All sponsorships, of any tier, as three numbers. These are promises on GitHub, not money in the bank yet."""
    user = answer["data"]["user"]
    monthly = [
        (node.get("tier") or {}).get("monthlyPriceInDollars") or 0
        for node in user["sponsorshipsAsMaintainer"]["nodes"]
        if not node.get("isOneTimePayment") and not (node.get("tier") or {}).get("isOneTime")
    ]
    one_time = [
        (node.get("sponsorsTier") or {}).get("monthlyPriceInDollars") or 0
        for node in user["sponsorsActivities"]["nodes"]
        if (node.get("sponsorsTier") or {}).get("isOneTime")
    ]
    return {"monthly_sponsors": len(monthly), "usd_a_month": sum(monthly), "one_time_payments": len(one_time), "one_time_usd": sum(one_time)}


def merged(keys: dict, monthly: list, yearly: list, today: dt.date) -> dict:
    """The list as it should be today: ended entries off, monthly sponsors topped up, one-time payments a year."""
    out = {digest: day for digest, day in keys.items() if str(day) >= today.isoformat()}
    for login in monthly:
        digest = key_hash(login)
        if out.get(digest, "") < (today + dt.timedelta(days=TOP_UP_BELOW_DAYS)).isoformat():
            out[digest] = (today + dt.timedelta(days=MONTH_DAYS)).isoformat()
    for login, paid in yearly:
        digest = key_hash(login)
        until = (paid + dt.timedelta(days=YEAR_DAYS)).isoformat()
        if until >= today.isoformat() and out.get(digest, "") < until:
            out[digest] = until
    return dict(sorted(out.items()))


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="say what would change, write nothing")
    parser.add_argument("--give", metavar="NAME", help="put this GitHub name or key on the list by hand")
    parser.add_argument("--days", type=int, default=YEAR_DAYS, help="with --give: how many days it is good for")
    parser.add_argument("--note", metavar="FILE", help="also write the count of all sponsors to this file, as JSON")
    args = parser.parse_args(argv)
    today = dt.datetime.now(dt.timezone.utc).date()

    answer = json.loads(gh(["api", "graphql", "-f", "query=" + QUERY, "-f", "login=" + ACCOUNT]))
    monthly, yearly = sponsors(answer)
    if args.note:
        note = dict(counted(answer), at=dt.datetime.now().astimezone().isoformat(timespec="seconds"))
        with open(args.note, "w", encoding="utf-8") as handle:
            json.dump(note, handle, indent=2)
    stored = json.loads(gh(["api", f"repos/{REPO}/contents/{LIST_PATH}"]))
    listing = json.loads(base64.b64decode(stored["content"]).decode("utf-8"))
    before = listing.get("keys") or {}
    after = merged(before, monthly, yearly, today)
    if args.give:
        after[key_hash(args.give)] = (today + dt.timedelta(days=args.days)).isoformat()
        after = dict(sorted(after.items()))

    print(f"Cairn Pro sponsors: {len(monthly)} by the month {sorted(monthly)}, {len(yearly)} one-time {sorted(name for name, _ in yearly)}.")
    if after == before:
        print(f"The list is right as it is: {len(before)} keys.")
        return 0
    print(f"The list changes: {len(before)} keys before, {len(after)} after.")
    if args.dry_run:
        return 0
    listing["keys"] = after
    body = {
        "message": f"Cairn Pro list: {len(after)} keys",
        "content": base64.b64encode((json.dumps(listing, indent=2) + "\n").encode("utf-8")).decode("ascii"),
        "sha": stored["sha"],
    }
    gh(["api", "-X", "PUT", f"repos/{REPO}/contents/{LIST_PATH}", "--input", "-"], send=json.dumps(body))
    print("Written to GitHub. The page takes a minute or two to show it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
