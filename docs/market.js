// The market side of a project: its price and the launch sites it is listed on.
//
// Cairn keeps no price list of its own. It reads the file Makerstall (https://juw12.github.io/makerstall/)
// reads: makerstall.json in the maker's profile repo (name/name), or the copy Makerstall hosts for that maker.
// A price changed there shows in both apps. Everything in that file is somebody else's text, so it is cut to
// length here, every link must be https, and the pages only ever show it escaped.

export const STALL_SITE = "https://juw12.github.io/makerstall/";
export const MARKET_FILE = "makerstall.json";
const RAW = "https://raw.githubusercontent.com";
const HOUR = 60 * 60 * 1000;
const NAME = /^[a-z\d](?:[a-z\d]|-(?=[a-z\d])){0,38}$/i;

export const validOwner = (name) => typeof name === "string" && NAME.test(name);

// ============================================================ reading the file (pure, tested)

export function clean(value, max = 200) {
  if (typeof value !== "string" && typeof value !== "number") return "";
  const text = String(value).replace(/[\u0000-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g, " ").replace(/\s+/g, " ").trim();
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

// Only https links leave this file: "javascript:", "data:", plain http and anything that is not a link become "".
export function safeUrl(value) {
  if (typeof value !== "string" || value.length > 500) return "";
  try {
    const url = new URL(value.trim());
    return url.protocol === "https:" && url.hostname.includes(".") && !url.username && !url.password ? url.href : "";
  } catch {
    return "";
  }
}

const dayOf = (value) => (typeof value === "string" && /^\d{4}-\d\d-\d\d$/.test(value) && !Number.isNaN(Date.parse(value)) ? value : "");

// "free", "$0" -> free; "$5 or free", "pay what you want" -> choice (free to use, paying is up to the buyer);
// any other text -> paid, in the maker's own words; nothing -> unset. The same rules as Makerstall.
const CHOICE = /\bor free\b|\bpay what you (want|like|can)\b|\bname your (own )?price\b/i;
export function priceOf(text) {
  const label = clean(text, 40);
  if (!label) return { kind: "unset", label: "" };
  if (/^(free|gratis|\$?0(\.0+)?|open source)$/i.test(label)) return { kind: "free", label: "Free" };
  return { kind: CHOICE.test(label) ? "choice" : "paid", label };
}

function listing(raw) {
  if (!raw || typeof raw !== "object") return null;
  const site = clean(raw.site, 40);
  return site ? { site, status: clean(raw.status, 60), date: dayOf(raw.date), url: safeUrl(raw.url) } : null;
}

// A maker's makerstall.json made safe. Returns { projects: { "repo name in lower case": offer }, updated };
// an offer is { price: { kind, label }, buy, url, listings: [{ site, status, date, url }] }.
export function readMarket(raw) {
  const market = { projects: {}, updated: "" };
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return market;
  market.updated = dayOf(raw.updated);
  const projects = raw.projects && typeof raw.projects === "object" && !Array.isArray(raw.projects) ? raw.projects : {};
  for (const [repo, value] of Object.entries(projects).slice(0, 300)) {
    if (!/^[\w.-]{1,100}$/.test(repo) || !value || typeof value !== "object") continue;
    market.projects[repo.toLowerCase()] = {
      price: priceOf(value.price),
      buy: safeUrl(value.buy),
      url: safeUrl(value.url),
      listings: (Array.isArray(value.listings) ? value.listings.slice(0, 8) : []).map(listing).filter(Boolean),
    };
  }
  return market;
}

// What a repo has on the counter: its offer, or null when the maker set no price and listed it nowhere.
export function offerOf(market, repoName) {
  const offer = market?.projects?.[String(repoName || "").toLowerCase()];
  return offer && (offer.price.kind !== "unset" || offer.listings.length) ? offer : null;
}

// The filter choices an offer answers to. "$5 or free" is both priced and free, as on Makerstall.
export const MARKET_KINDS = { priced: "Has a price", free: "Free to use", listed: "Listed on a launch site" };
export function offerKinds(offer) {
  if (!offer) return [];
  const kind = offer.price.kind;
  return [
    kind === "paid" || kind === "choice" ? "priced" : "",
    kind === "free" || kind === "choice" ? "free" : "",
    offer.listings.length ? "listed" : "",
  ].filter(Boolean);
}

const shortDay = (date) => new Date(`${date}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

// "Product Hunt: scheduled, 9 Dec 2026". The status is the maker's own word for it.
export function listingText(entry) {
  const rest = [entry.status, entry.date ? shortDay(entry.date) : ""].filter(Boolean).join(", ");
  return rest ? `${entry.site}: ${rest}` : entry.site;
}

// The market in numbers, over the projects on the page: `offers` is a list of { name, offer } (offer may be null).
// `today` is "2026-12-04". coming = the listings dated today or later, soonest first.
export function marketSummary(offers, today) {
  const onCounter = offers.filter((entry) => entry.offer);
  const count = (kind) => onCounter.filter((entry) => offerKinds(entry.offer).includes(kind)).length;
  const sites = new Map();
  const coming = [];
  for (const { name, offer } of onCounter) {
    for (const entry of offer.listings) {
      sites.set(entry.site, (sites.get(entry.site) || 0) + 1);
      if (entry.date && entry.date >= today) coming.push({ name, ...entry });
    }
  }
  coming.sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name) || a.site.localeCompare(b.site));
  return {
    onCounter: onCounter.length,
    priced: count("priced"),
    free: count("free"),
    listed: count("listed"),
    sites: [...sites.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])),
    coming,
  };
}

// How many offers in the maker's file belong to repos that are not on the page. The stall shows every repo of
// the maker; a ranking may leave some out, so the two apps can count differently. `names` are the repos shown.
export function offersElsewhere(market, names) {
  const shown = new Set(names.map((name) => String(name).toLowerCase()));
  return Object.keys(market?.projects || {}).filter((name) => !shown.has(name) && offerOf(market, name)).length;
}

// The maker's stall on Makerstall: every project with its price, for a buyer.
export const stallUrl = (owner) => `${STALL_SITE}?u=${encodeURIComponent(owner)}`;

// ============================================================ loading

const SAVED_KEY = (owner) => `cairn.market:${owner.toLowerCase()}`;
const known = new Map(); // owner in lower case -> the market read on this visit
const asking = new Map();

function saved(owner) {
  try {
    return JSON.parse(localStorage.getItem(SAVED_KEY(owner)));
  } catch {
    return null;
  }
}

async function json(url) {
  try {
    const response = await fetch(url, { cache: "no-cache" });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

// What is known without asking: this visit's answer, else the copy kept from an earlier one, else null.
export function keptMarket(owner) {
  if (!validOwner(owner)) return null;
  const kept = known.get(owner.toLowerCase());
  if (kept) return kept;
  const before = saved(owner);
  return before ? readMarket(before.raw) : null;
}

// Read a maker's price list. Never throws: without a network the copy of the last visit is used, and a maker
// with no file gets an empty market. An answer is kept for an hour (`force` asks again now).
//   profileRepo: the maker has a repo named like the account, so their own makerstall.json may be in it.
//   Left out (a page that has not listed the repos), the file is looked for where it was found last time.
// Makerstall's makers/index.json names the makers it hosts a file for, so nobody else's is asked for.
export async function loadMarket(owner, { profileRepo, force = false } = {}) {
  if (!validOwner(owner)) return readMarket(null);
  const key = owner.toLowerCase();
  const before = saved(owner);
  if (!force && before && Date.now() - before.at < HOUR) {
    known.set(key, readMarket(before.raw));
    return known.get(key);
  }
  if (!asking.has(key)) {
    asking.set(key, (async () => {
      const own = profileRepo ?? Boolean(before?.own);
      let raw = own ? await json(`${RAW}/${owner}/${owner}/HEAD/${MARKET_FILE}`) : null;
      const fromProfile = Boolean(raw);
      let reached = fromProfile;
      if (!raw) {
        const index = await json(`${STALL_SITE}makers/index.json`);
        reached = Boolean(index);
        const hosted = Array.isArray(index?.makers) && index.makers.some((name) => String(name).toLowerCase() === key);
        if (hosted) {
          raw = await json(`${STALL_SITE}makers/${key}.json`);
          // Listed but not answering right now: keep the earlier copy instead of saving "no prices".
          if (!raw) reached = false;
        }
      }
      if (reached) {
        try {
          localStorage.setItem(SAVED_KEY(owner), JSON.stringify({ at: Date.now(), raw: raw || null, own: fromProfile }));
        } catch {
          /* storage full or blocked: the prices still show for this visit */
        }
      } else if (before) {
        raw = before.raw;
      }
      known.set(key, readMarket(raw));
      return known.get(key);
    })().finally(() => asking.delete(key)));
  }
  return asking.get(key);
}
