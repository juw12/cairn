"""The market side of the Projects page (docs/market.js): prices and listings read from the maker's Makerstall file."""

import json
import os
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webserver import MAKERSTALL, install_github_mock, launch_browser, start_static_server  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    if os.environ.get("CAIRN_REQUIRE_BROWSER"):
        raise
    sync_playwright = None

DAY = "2026-11-10T00:00:00Z"
HEADERS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept, If-None-Match", "Content-Type": "application/json"}


def repo(name, owner="juw12", **extra):
    base = {
        "name": name,
        "full_name": f"{owner}/{name}",
        "html_url": f"https://github.com/{owner}/{name}",
        "owner": {"login": owner},
        "description": "",
        "homepage": "",
        "has_pages": False,
        "license": None,
        "topics": [],
        "size": 300,
        "stargazers_count": 0,
        "forks_count": 0,
        "fork": False,
        "archived": False,
        "default_branch": "main",
        "created_at": "2026-01-01T00:00:00Z",
        "pushed_at": "2026-11-09T00:00:00Z",
        "language": "JavaScript",
    }
    base.update(extra)
    return base


REPOS = {
    "juw12": [
        repo("cairn", description="A second brain that lives inside your repo.", homepage="https://juw12.github.io/cairn/", license={"key": "mit"}, size=4000, stargazers_count=40),
        repo("rocket", description="Fast new idea", stargazers_count=12, created_at="2026-10-20T00:00:00Z"),
        repo("old-thing", description="Something from last year", created_at="2024-01-01T00:00:00Z", pushed_at="2025-01-01T00:00:00Z"),
        repo("unpriced", description="Nothing asked for it"),
        repo("juw12", description="Profile README", size=50),
    ],
    "friend": [repo("widget", owner="friend", description="A friend's thing")],
}

# What a maker's file may hold: real offers, and text nobody checked.
MARKET = {
    "updated": "2026-12-01",
    "projects": {
        "cairn": {
            "price": "$5 or free",
            "buy": "https://ko-fi.com/juw12",
            "listings": [
                {"site": "Product Hunt", "status": "scheduled", "date": "2099-01-05", "url": "https://www.producthunt.com/products/cairn"},
                {"site": "TinyLaunch", "status": "live", "date": "2020-11-01"},
            ],
        },
        # Capitals in the name, a link that is not https, and markup where a site name should be.
        "Rocket": {
            "price": "$12",
            "buy": "javascript:window.hacked = 1",
            "listings": [{"site": "<img src=x onerror=window.hacked=2>", "status": "live", "url": "http://plain.example/rocket"}],
        },
        "old-thing": {"price": "free"},
        "unpriced": {"price": "", "listings": []},
        "not-a-repo": {"price": "$3"},
    },
}
OWN = {"updated": "2026-12-02", "projects": {"cairn": {"price": "$9"}}}


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class MarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.url = start_static_server()
        cls.pw = sync_playwright().start()
        cls.browser = launch_browser(cls.pw)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()

    def open(self, address="?demo=1#/projects", hosted=MARKET, own=None, wait=".proj-card", viewport=(1440, 900), saved_owner="juw12"):
        """Open the app. `hosted`: the file Makerstall keeps for juw12 (None = it hosts none).
        `own`: makerstall.json in the profile repo juw12/juw12 (None = no such file)."""
        context = self.browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
        install_github_mock(context)
        self.site = {"up": True, "hosted": hosted, "own": own}
        self.stall_calls, self.raw_calls, self.api_calls = [], [], []

        def github(route):
            request = route.request
            path = unquote(urlparse(request.url).path)
            self.api_calls.append(path)
            parts = path.strip("/").split("/")
            if request.method == "OPTIONS":
                return route.fulfill(status=204, headers=HEADERS)
            if parts[0] == "users" and parts[-1] == "repos" and parts[1] in REPOS:
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps(REPOS[parts[1]]))
            if parts[0] != "repos" or parts[1] not in REPOS or (parts[1], parts[2]) == ("juw12", "cairn") and len(parts) == 3:
                return route.fallback()
            found = next((item for item in REPOS[parts[1]] if item["name"] == parts[2]), None)
            rest = parts[3:]
            if found and not rest:
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps(found))
            if found and rest == ["contents"]:
                names = ["README.md"] + (["makerstall.json"] if parts[2] == "juw12" and self.site["own"] else [])
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps([{"name": name} for name in names]))
            if found and rest[:2] == ["git", "trees"]:
                tree = [{"path": "README.md", "type": "blob", "size": 9, "sha": "0" * 40}]
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps({"tree": tree, "truncated": False}))
            if found and rest == ["contents", "README.md"]:
                return route.fulfill(status=200, headers={**HEADERS, "Content-Type": "text/html"}, body="<article><h1>Rocket</h1></article>")
            if found and rest[0] in ("releases", "issues", "commits", "branches"):
                return route.fulfill(status=200, headers=HEADERS, body="[]")
            return route.fulfill(status=404, headers=HEADERS, body=json.dumps({"message": "Not Found"}))

        def raw(route):
            path = urlparse(route.request.url).path
            if not path.endswith("/makerstall.json"):
                return route.fallback()
            self.raw_calls.append(path)
            if self.site["own"]:
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps(self.site["own"]))
            return route.fulfill(status=404, headers=HEADERS, body="Not Found")

        def makerstall(route):
            path = urlparse(route.request.url).path
            self.stall_calls.append(path)
            if not self.site["up"]:
                return route.abort()
            if path.endswith("/makers/index.json"):
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps({"makers": ["juw12"] if self.site["hosted"] else []}))
            if path.endswith("/makers/juw12.json") and self.site["hosted"]:
                return route.fulfill(status=200, headers=HEADERS, body=json.dumps(self.site["hosted"]))
            return route.fulfill(status=404, headers=HEADERS, body="Not Found")

        context.route("https://api.github.com/**", github)
        context.route("https://raw.githubusercontent.com/**", raw)
        context.route(MAKERSTALL, makerstall)
        context.set_default_timeout(90_000)
        page = context.new_page()
        self.errors = []
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        if saved_owner:
            page.add_init_script(f"localStorage.setItem('cairn.theme', 'light'); localStorage.setItem('cairn.projects.owner', '\"{saved_owner}\"')")
        page.goto(self.url + address, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_selector(wait)
        self.addCleanup(context.close)
        return page

    def card(self, name, owner="juw12"):
        return f'.proj-card[data-project="{owner}/{name}"]'

    # ------------------------------------------------------------------ the file, made safe

    def test_a_makers_file_is_made_safe_before_anything_reads_it(self):
        page = self.open(wait="#nav button")
        result = page.evaluate(
            """async (raw) => {
                const M = await import('./market.js');
                const market = M.readMarket(raw);
                const odd = M.readMarket({
                    updated: '<b>today</b>',
                    projects: {
                        'a b': { price: '$1' },
                        long: { price: 'x'.repeat(300), buy: 'https://user:secret@example.com/pay', url: 'data:text/html,<script>1</script>' },
                        list: { price: 5, listings: [null, 'text', { site: '' }, { site: 'S'.repeat(90), status: 'ok\\u202e\\u0000', date: '2026-13-45', url: 'ftp://example.com' }, ...Array(20).fill({ site: 'Many' })] },
                        text: 'not an object',
                    },
                });
                return {
                    names: Object.keys(market.projects),
                    updated: market.updated,
                    cairn: market.projects.cairn,
                    rocket: market.projects.rocket,
                    kinds: ['free', '$0', 'Free', 'open source', '$5 or free', 'Pay what you want', 'name your price', '$12', 'ask me', '', null, {}].map((text) => M.priceOf(text).kind),
                    odd,
                    nothing: [M.readMarket(null), M.readMarket([]), M.readMarket('x'), M.readMarket({ projects: [] })],
                    offers: ['cairn', 'CAIRN', 'unpriced', 'missing'].map((name) => Boolean(M.offerOf(market, name))),
                    offerKinds: ['cairn', 'rocket', 'old-thing', 'unpriced'].map((name) => M.offerKinds(M.offerOf(market, name))),
                    listings: market.projects.cairn.listings.map(M.listingText).concat(M.listingText({ site: 'Alone', status: '', date: '' })),
                    stall: M.stallUrl('juw12'),
                    elsewhere: [['cairn', 'Rocket', 'old-thing', 'unpriced'], ['CAIRN'], [], ['not-a-repo', 'cairn', 'rocket', 'old-thing']].map((names) => M.offersElsewhere(market, names)).concat(M.offersElsewhere(null, ['cairn'])),
                    owners: ['juw12', 'a-b', '-a', 'a--b', 'a/b', '', 'x'.repeat(40), null].map(M.validOwner),
                    urls: ['https://example.com/a', 'http://example.com', 'javascript:alert(1)', 'https://localhost', '//example.com', 'https://example.com/' + 'a'.repeat(600), 7].map(M.safeUrl),
                };
            }""",
            MARKET,
        )
        self.assertEqual(result["names"], ["cairn", "rocket", "old-thing", "unpriced", "not-a-repo"], "repo names are matched without their capitals")
        self.assertEqual(result["updated"], "2026-12-01")
        self.assertEqual(result["cairn"]["price"], {"kind": "choice", "label": "$5 or free"})
        self.assertEqual(result["cairn"]["buy"], "https://ko-fi.com/juw12")
        # Only https links leave the file.
        self.assertEqual(result["rocket"]["buy"], "")
        self.assertEqual(result["rocket"]["listings"][0]["url"], "")
        self.assertEqual(result["kinds"], ["free", "free", "free", "free", "choice", "choice", "choice", "paid", "paid", "unset", "unset", "unset"])
        odd = result["odd"]
        self.assertEqual(odd["updated"], "", "a date that is not a date is dropped")
        self.assertEqual(sorted(odd["projects"]), ["list", "long"], "a name GitHub would not allow, and a value that is no object, are skipped")
        self.assertEqual(len(odd["projects"]["long"]["price"]["label"]), 40)
        self.assertEqual([odd["projects"]["long"]["buy"], odd["projects"]["long"]["url"]], ["", ""])
        self.assertEqual(odd["projects"]["list"]["price"], {"kind": "paid", "label": "5"})
        kept = odd["projects"]["list"]["listings"]
        self.assertLessEqual(len(kept), 8, "a file cannot fill a card with listings")
        self.assertEqual(len(kept[0]["site"]), 40)
        self.assertEqual([kept[0]["status"], kept[0]["date"], kept[0]["url"]], ["ok", "", ""], "control characters, a wrong date and a link that is not https are dropped")
        for empty in result["nothing"]:
            self.assertEqual(empty, {"projects": {}, "updated": ""})
        self.assertEqual(result["offers"], [True, True, False, False], "no price and no listing is nothing on the counter")
        self.assertEqual(result["offerKinds"], [["priced", "free", "listed"], ["priced", "listed"], ["free"], []])
        self.assertEqual(result["listings"], ["Product Hunt: scheduled, 5 Jan 2099", "TinyLaunch: live, 1 Nov 2020", "Alone"])
        self.assertEqual(result["stall"], "https://juw12.github.io/makerstall/?u=juw12")
        self.assertEqual(result["elsewhere"], [1, 3, 4, 0, 0], "offers for repos that are not on the page, whatever the capitals")
        self.assertEqual(result["owners"], [True, True, False, False, False, False, False, False])
        self.assertEqual(result["urls"], ["https://example.com/a", "", "", "", "", "", ""])
        self.assertEqual(self.errors, [])

    def test_an_offer_rides_on_the_ranking_and_never_changes_it(self):
        page = self.open(wait="#nav button")
        result = page.evaluate(
            """async ([repos, raw, now]) => {
                const M = await import('./market.js');
                const P = await import('./projects.js');
                const at = Date.parse(now);
                const market = { ...M.readMarket(raw), owner: 'juw12' };
                const plain = P.rankProjects(repos, { now: at });
                const priced = P.rankProjects(repos, { now: at, market });
                const others = P.rankProjects(repos, { now: at, market: { ...market, owner: 'friend' } });
                const line = (list) => list.map((p) => [p.repo.name, p.rank, p.score.overall, p.score.solid, p.score.potential]);
                const names = (filter) => P.arrangeProjects(priced, { sort: 'name', filter }).groups.flatMap((g) => g.projects.map((p) => p.repo.name));
                return {
                    same: JSON.stringify(line(plain)) === JSON.stringify(line(priced)),
                    offers: Object.fromEntries(priced.map((p) => [p.repo.name, p.offer ? p.offer.price.label : null])),
                    plainOffers: plain.map((p) => p.offer),
                    otherOwner: others.map((p) => p.offer),
                    counts: P.filterCounts(priced).market,
                    noCounts: P.filterCounts(plain).market,
                    pricedOnly: names({ market: ['priced'] }),
                    freeOnly: names({ market: ['free'] }),
                    either: names({ market: ['free', 'listed'] }),
                    withTier: names({ market: ['priced'], text: 'fast' }),
                    note: P.rankingMarkdown('juw12', priced, '2026-12-04'),
                    plainNote: P.rankingMarkdown('juw12', plain, '2026-12-04'),
                    summary: M.marketSummary(priced.map((p) => ({ name: p.repo.name, offer: p.offer })), '2026-12-04'),
                    late: M.marketSummary(priced.map((p) => ({ name: p.repo.name, offer: p.offer })), '2100-01-01').coming.length,
                    hashes: ['#/projects/juw12', '#/projects/juw12/', '#/projects/juw12?x=1', '#/projects', '#/projects/juw12/cairn', '#/projects/a%2Fb', '#/projects/%E0', '#/vibe/juw12', '#/projects/-bad'].map(P.ownerOfHash),
                };
            }""",
            [REPOS["juw12"], MARKET, DAY],
        )
        self.assertTrue(result["same"], "ranks and scores are the same with and without prices")
        self.assertEqual(result["offers"], {"cairn": "$5 or free", "rocket": "$12", "old-thing": "Free", "unpriced": None})
        self.assertEqual(result["plainOffers"], [None] * 4)
        self.assertEqual(result["otherOwner"], [None] * 4, "one maker's price list says nothing about another maker's repo")
        self.assertEqual(result["counts"], [["priced", 2], ["free", 2], ["listed", 2]])
        self.assertEqual(result["noCounts"], [])
        self.assertEqual(result["pricedOnly"], ["cairn", "rocket"])
        self.assertEqual(result["freeOnly"], ["cairn", "old-thing"], "'$5 or free' is free to use too")
        self.assertEqual(result["either"], ["cairn", "old-thing", "rocket"])
        self.assertEqual(result["withTier"], ["rocket"], "the Market row narrows together with the other rows")
        self.assertIn("| # | Project | Tier | Overall | Solid | Potential | Price | Next step |", result["note"])
        self.assertIn("|---|---|---|---|---|---|---|---|", result["note"])
        self.assertRegex(result["note"], r"\| \$5 or free \|")
        self.assertIn("| # | Project | Tier | Overall | Solid | Potential | Next step |", result["plainNote"], "no prices: the table is the one it was")
        summary = result["summary"]
        self.assertEqual([summary["onCounter"], summary["priced"], summary["free"], summary["listed"]], [3, 2, 2, 2])
        self.assertEqual(summary["sites"][0][1], 1)
        self.assertEqual([[c["name"], c["site"], c["date"]] for c in summary["coming"]], [["cairn", "Product Hunt", "2099-01-05"]], "a launch date behind us is not ahead")
        self.assertEqual(result["late"], 0)
        self.assertEqual(result["hashes"], ["juw12", "juw12", "juw12", "", "", "", "", "", ""])
        self.assertEqual(self.errors, [])

    # ------------------------------------------------------------------ the page

    def test_the_page_shows_prices_listings_a_filter_and_the_market_block(self):
        page = self.open()
        page.wait_for_selector(f"{self.card('cairn')} .proj-price")
        price = lambda name: page.locator(f"{self.card(name)} .proj-price")
        self.assertEqual(price("cairn").inner_text(), "$5 or free")
        self.assertIn("price-choice", price("cairn").get_attribute("class"))
        self.assertEqual(price("rocket").inner_text(), "$12")
        self.assertIn("price-paid", price("rocket").get_attribute("class"))
        self.assertEqual(price("old-thing").inner_text(), "Free")
        self.assertEqual(price("unpriced").count(), 0)
        self.assertEqual(page.locator(f"{self.card('unpriced')} .proj-market").count(), 0)

        # Listings: a link when the maker gave an https one; who gets the money when paying is a choice.
        cairn = page.locator(f"{self.card('cairn')} .proj-market")
        self.assertIn("Product Hunt: scheduled, 5 Jan 2099", cairn.inner_text())
        self.assertIn("TinyLaunch: live, 1 Nov 2020", cairn.inner_text())
        links = cairn.locator("a").evaluate_all("els => els.map((a) => [a.textContent.trim(), a.getAttribute('href'), a.target, a.rel])")
        self.assertEqual(links, [
            ["Product Hunt: scheduled, 5 Jan 2099", "https://www.producthunt.com/products/cairn", "_blank", "noopener noreferrer"],
            ["Pay the maker", "https://ko-fi.com/juw12", "_blank", "noopener noreferrer"],
        ])
        # Somebody else's text stays text: no markup, no script link, no plain-http link.
        rocket = page.locator(f"{self.card('rocket')} .proj-market")
        self.assertIn("<img src=x onerror=window.hacked=2>: live", rocket.inner_text())
        self.assertEqual(rocket.locator("a, img").count(), 0)
        self.assertIsNone(page.evaluate("() => window.hacked ?? null"))

        # The Market block: the same numbers as the filter chips, the next launch, and the way to the stall.
        board = '.vibe-board[data-page="projects"]'
        block = page.locator(f'{board} .vibe-panel[data-panel="market"]')
        tiles = block.locator(".figure").evaluate_all("els => els.map((e) => e.innerText.replace(/\\s+/g, ' ').trim())")
        self.assertTrue(tiles[0].startswith("2 with a price"), tiles)
        self.assertTrue(tiles[1].startswith("2 free to use"), tiles)
        self.assertTrue(tiles[2].startswith("2 listed"), tiles)
        self.assertTrue(tiles[3].startswith("1 launch dates ahead"), tiles)
        self.assertIn("next: cairn, 5 Jan", tiles[3])
        text = block.inner_text()
        self.assertIn("cairn on Product Hunt", text)
        self.assertIn("last changed 2026-12-01", text)
        self.assertIn("A price never changes a score", text)
        # The file prices one repo the ranking does not show; the block says why its count is not the stall's.
        self.assertEqual(block.locator(".proj-market-elsewhere").inner_text(), "1 more on the stall is not ranked here. The ranking leaves out archived repos, forks and repos it cannot see.")
        stall = block.locator(".proj-market-actions a")
        self.assertEqual(stall.get_attribute("href"), "https://juw12.github.io/makerstall/?u=juw12")
        self.assertIn("Open @juw12's stall on Makerstall", stall.inner_text())

        # The filter row, counted over the same projects. Choices of the row add up.
        chip = lambda kind: page.locator(f'[data-action="projects-filter"][data-kind="market"][data-value="{kind}"]')
        self.assertEqual([chip(kind).inner_text().replace("\n", " ") for kind in ("priced", "free", "listed")], ["Has a price 2", "Free to use 2", "Listed on a launch site 2"])
        chip("priced").click()
        page.wait_for_function("() => document.querySelectorAll('.proj-card').length === 2")
        self.assertEqual(page.locator(".proj-card").evaluate_all("els => els.map((e) => e.dataset.project).sort()"), ["juw12/cairn", "juw12/rocket"])
        self.assertEqual(chip("priced").get_attribute("aria-pressed"), "true")
        self.assertIn("Showing 2 of 4", page.inner_text(".proj-filter-count"))
        chip("free").click()
        page.wait_for_function("() => document.querySelectorAll('.proj-card').length === 3")
        page.click('[data-action="projects-filter-clear"]')
        page.wait_for_function("() => document.querySelectorAll('.proj-card').length === 4")

        # Folded, the block is one line of the same numbers.
        page.click(f'{board} .vp-toggle[data-panel="market"]')
        page.wait_for_selector(f'{board} .vibe-panel.folded[data-panel="market"]')
        self.assertIn("2 with a price · 2 listed · next launch 5 Jan", page.inner_text(f'{board} [data-panel="market"] .vp-sum'))
        # Makerstall was asked for its list of makers and for this maker's file; the profile repo has no file, so it was not asked.
        self.assertEqual(sorted(set(self.stall_calls)), ["/makerstall/makers/index.json", "/makerstall/makers/juw12.json"])
        self.assertEqual(self.raw_calls, [])
        self.assertEqual(self.errors, [])

    def test_a_maker_without_a_price_list_gets_a_quiet_page(self):
        page = self.open(hosted=None)
        board = '.vibe-board[data-page="projects"]'
        page.wait_for_function("() => /no price or listing/.test(document.querySelector('.vibe-board[data-page=projects] [data-panel=market]')?.innerText || '')")
        self.assertEqual(page.locator(".proj-price").count(), 0)
        self.assertEqual(page.locator(".proj-market").count(), 0)
        self.assertEqual(page.locator('[data-action="projects-filter"][data-kind="market"]').count(), 0, "no Market row when there is nothing to choose")
        block = page.locator(f'{board} .vibe-panel[data-panel="market"]')
        self.assertIn("makerstall.json", block.inner_text())
        self.assertEqual(block.locator(".proj-market-elsewhere").count(), 0)
        self.assertEqual(block.locator(".proj-market-actions a").get_attribute("href"), "https://juw12.github.io/makerstall/?u=juw12")
        # Nobody's file was asked for: the list of makers said there is none. Nothing failed in the console.
        self.assertEqual(sorted(set(self.stall_calls)), ["/makerstall/makers/index.json"])
        self.assertEqual(self.raw_calls, [])
        self.assertEqual(self.errors, [])

    def test_prices_only_on_repos_the_ranking_leaves_out_are_counted_not_shown(self):
        page = self.open(hosted={"projects": {"gone": {"price": "$1"}, "Gone-Too": {"price": "free"}, "blank": {"price": ""}}})
        board = '.vibe-board[data-page="projects"]'
        block = page.locator(f'{board} .vibe-panel[data-panel="market"]')
        page.wait_for_selector(f'{board} [data-panel="market"] .proj-market-elsewhere')
        self.assertIn("no price or listing on these projects yet", block.inner_text())
        self.assertTrue(block.locator(".proj-market-elsewhere").inner_text().startswith("2 more on the stall are not ranked here."))
        self.assertEqual(page.locator(".proj-price").count(), 0)
        self.assertEqual(self.errors, [])

    def test_the_makers_own_file_in_the_profile_repo_wins(self):
        page = self.open(own=OWN)
        page.wait_for_selector(f"{self.card('cairn')} .proj-price")
        self.assertEqual(page.inner_text(f"{self.card('cairn')} .proj-price"), "$9")
        self.assertEqual(page.locator(f"{self.card('rocket')} .proj-price").count(), 0, "the hosted copy is not mixed in")
        self.assertEqual(self.raw_calls, ["/juw12/juw12/HEAD/makerstall.json"])
        self.assertEqual(self.stall_calls, [], "the maker's own file answered, so Makerstall was not asked")
        self.assertIn("last changed 2026-12-02", page.inner_text('.vibe-board[data-page="projects"] .vibe-panel[data-panel="market"]'))
        self.assertEqual(self.errors, [])

    def test_prices_are_kept_for_an_hour_and_when_makerstall_is_down(self):
        page = self.open()
        page.wait_for_selector(f"{self.card('cairn')} .proj-price")
        asked = len(self.stall_calls)
        # Within the hour a new visit reads the kept copy.
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector(f"{self.card('cairn')} .proj-price")
        self.assertEqual(len(self.stall_calls), asked)
        # Re-rank asks again now. Makerstall is down: the kept prices stay.
        self.site["up"] = False
        self.errors.clear()
        page.click('[data-action="projects-refresh"]')
        page.wait_for_selector(f"{self.card('cairn')} .proj-price")
        page.wait_for_timeout(300)
        self.assertGreater(len(self.stall_calls), asked, "Re-rank reads the price list again")
        self.assertEqual(page.inner_text(f"{self.card('rocket')} .proj-price"), "$12")
        # Back up with a new price: the next Re-rank shows it.
        self.site["up"] = True
        self.site["hosted"] = {"projects": {"rocket": {"price": "$20"}}}
        page.click('[data-action="projects-refresh"]')
        page.wait_for_function("() => document.querySelector('.proj-card[data-project=\"juw12/rocket\"] .proj-price')?.textContent === '$20'")
        self.assertEqual(page.locator(f"{self.card('cairn')} .proj-price").count(), 0)

    def test_a_repo_page_shows_its_price_and_the_way_to_the_stall(self):
        page = self.open(address="?demo=1#/projects/juw12/rocket", wait=".repo-head")
        page.wait_for_selector(".repo-chips .proj-price")
        self.assertEqual(page.inner_text(".repo-chips .proj-price"), "$12")
        link = page.locator('.repo-chips a[href^="https://juw12.github.io/makerstall/"]')
        self.assertEqual(link.get_attribute("href"), "https://juw12.github.io/makerstall/?u=juw12")
        self.assertIn("on Makerstall", link.inner_text())
        self.assertIsNone(page.evaluate("() => window.hacked ?? null"))
        # A repo with nothing on the counter has neither.
        page.evaluate("() => { location.hash = '#/projects/juw12/unpriced'; }")
        page.wait_for_function("() => document.querySelector('.repo-head h1')?.textContent.includes('unpriced')")
        self.assertEqual(page.locator(".repo-chips .proj-price").count(), 0)
        self.assertEqual(page.locator('.repo-chips a[href^="https://juw12.github.io/makerstall/"]').count(), 0)

    # ------------------------------------------------------------------ links from a stall

    def test_an_address_names_the_owner_for_this_visit_only(self):
        page = self.open(address="?demo=1#/projects/friend", wait=self.card("widget", "friend"))
        self.assertEqual(page.input_value("#projects-owner"), "friend")
        self.assertEqual(page.locator(self.card("rocket")).count(), 0)
        self.assertEqual(page.evaluate("() => localStorage.getItem('cairn.projects.owner')"), '"juw12"', "the owner this device remembers is not changed by a link")
        # The friend has no price list, and juw12's prices do not show on Cairn's own card in a friend's ranking.
        page.wait_for_function("() => /@friend has put no price/.test(document.querySelector('.vibe-board[data-page=projects] [data-panel=market]')?.innerText || '')")
        self.assertEqual(page.locator(".proj-price").count(), 0)
        self.assertNotIn("/makerstall/makers/friend.json", self.stall_calls)
        # Typing another owner in the box takes over, and the address stops naming the first one.
        page.fill("#projects-owner", "juw12")
        page.click('#projects-form button[type="submit"]')
        page.wait_for_selector(f"{self.card('rocket')} .proj-price")
        self.assertEqual(page.locator(self.card("widget", "friend")).count(), 0)
        self.assertEqual(page.evaluate("() => location.hash"), "#/projects")
        self.assertEqual(self.errors, [])

    def test_a_link_from_a_stall_opens_for_someone_who_never_used_cairn(self):
        page = self.open(address="#/projects/juw12", saved_owner="", wait=self.card("rocket"))
        page.wait_for_selector(f"{self.card('rocket')} .proj-price")
        self.assertTrue(page.evaluate("() => document.getElementById('welcome')?.hidden ?? true"), "no welcome screen in the way")
        self.assertIsNone(page.evaluate("() => localStorage.getItem('cairn.mode')"), "nothing is decided for the visitor")
        self.assertEqual(self.errors, [])
        # A repo's own address opens the same way.
        page = self.open(address="#/projects/juw12/rocket", saved_owner="", wait=".repo-head")
        page.wait_for_selector(".repo-chips .proj-price")
        # Any other address still starts with the welcome screen.
        page = self.open(address="#/board", saved_owner="", wait="#welcome:not([hidden])")
        self.assertEqual(page.locator(".proj-card").count(), 0)

    def test_the_market_fits_a_phone(self):
        page = self.open(viewport=(360, 740))
        page.wait_for_selector(f"{self.card('cairn')} .proj-price")
        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(overflow, 0, f"the Projects page scrolls sideways by {overflow}px at 360px")
        # (The chips of a filter row scroll sideways inside the row on a phone, as the other rows do.)
        for selector in ('.vibe-panel[data-panel="market"] .proj-market-actions a', f"{self.card('cairn')} .proj-market", f"{self.card('cairn')} .proj-price", '.proj-filter-row[aria-label="Market"]'):
            box = page.locator(selector).first.bounding_box()
            self.assertGreaterEqual(box["x"], 0, selector)
            self.assertLessEqual(box["x"] + box["width"], 360.5 + (16 if "filter-row" in selector else 0), selector)
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
