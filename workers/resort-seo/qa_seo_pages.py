#!/usr/bin/env python3
"""QA for the resort day-pass SEO previews of ONE site, plus cross-site checks against every
other preview set that exists under ~/Desktop/resort-for-a-day-data/previews/.

    python3 qa_seo_pages.py [--config SITE.json] [--json REPORT.json]

Per page: noindex,nofollow + self-canonical; JSON-LD limited to WebPage / BreadcrumbList /
FAQPage (no Product, Offer, AggregateRating, Review); FAQPage answers factual only; TEST
PREVIEW banner and the not-a-confirmation notice present; the "online booking not yet
available" notice on product pages of sites without a booking panel; no banned claims
(getting-there, journey time, distance, inclusions, guarantees, unqualified "confirmed");
title 30-60 and description 70-160 characters; exactly one H1; no images and no third-party
requests; no internal record codes in customer text; every link resolves and internal links
follow the site's trailing-slash convention; every US$ amount matches the price source
exactly (and every bookable amount is shown); one page per product group in the site's
central content.

Across all preview sets: titles, descriptions and H1s unique; no identical customer
paragraph (10+ words; table cells excluded) on two sites; 5-word shingle overlap of customer
text between pages on different sites below 0.35; every product page's canonical and owner
site agree with the Option 1 allocation matrix (documented URL-form corrections only).
Plus: no repo file outside the resort-only path mentions /resort-day-passes/.
Exit code 1 on any failure.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def _config_path() -> Path:
    if "--config" in sys.argv:
        return Path(sys.argv[sys.argv.index("--config") + 1]).expanduser().resolve()
    return HERE / "site.json"


CFG_PATH = _config_path()
CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
ROOT = (Path(CFG["repo_root"]).expanduser() if CFG.get("repo_root") else CFG_PATH.parent / CFG["repo_root_rel"]).resolve()
STATIC = (Path(CFG["static_root"]).expanduser() if CFG.get("static_root") else ROOT / CFG.get("static_root_rel", ".")).resolve()
DATA = Path.home() / "Desktop" / "resort-for-a-day-data"
PREVIEWS = DATA / "previews"
CATALOGUE = DATA / "catalogue-v3-2026-11-13" / "reports"
CONTENT = DATA / "content" / "resort-seo"
MATRIX = DATA / "reports" / "resort-site-seo-allocation-matrix.csv"
CW = Path.home() / "Desktop" / "Caribbean-World-2.0"

# Where each domain's links resolve during preview (resort previews first, then the site's own pages).
DOMAINS = {
    "montegobayshoreexcursion.com": [PREVIEWS / "montego-bay", CW / "Montego-Bay-Shore-Excursion-resort-seo"],
    "curacaocruiseexcursions.com": [PREVIEWS / "curacao", CW / "curacao-cruise-excursions-resort-seo"],
    "grenadashoreexcursion.com": [PREVIEWS / "grenada", CW / "Grenada-Shore-Excursion-resort-seo"],
    "antiguashoreexcursion.com": [PREVIEWS / "antigua", CW / "Antigua-Shore-Excursion-resort-seo"],
    "nassaucruiseexcursions.com": [PREVIEWS / "nassau", CW / "Nassau-Cruise-Excursions-resort-seo"],
    "stmaartenshoreexcursion.com": [PREVIEWS / "st-maarten", CW / "St-Maarten-Shore-Excursion-resort-seo"],
    "cozumelcruiseexcursion.com": [PREVIEWS / "cozumel", CW / "Cozumel-Cruise-Excursion-resort-seo" / "public"],
    "stkittsshoreexcursion.com": [PREVIEWS / "st-kitts", CW / "St-Kitts-Shore-Excursions-resort-seo"],
    "arubashoreexcursion.com": [PREVIEWS / "aruba", CW / "Aruba-Shore-Excursion-resort-seo"],
    "barbadosshoreexcursion.com": [PREVIEWS / "barbados", CW / "Barbados-Shore-Excursion-resort-seo" / "dist"],
    "stluciashoreexcursions.com": [PREVIEWS / "st-lucia", CW / "stluciashoreexcursions-resort-seo"],
    "stthomasshoreexcursion.com": [PREVIEWS / "st-thomas", CW / "st-thomas-shore-excursions-resort-seo"],
    # Hub: Next.js static export; the worktree has no build output, so the last export in the
    # original repo's out/ is read (never written) to resolve existing hub routes.
    "caribbeanshoreexcursion.com": [PREVIEWS / "caribbean-hub", CW / "caribbean-shore-excursions" / "out"],
}
# Preview folder -> (domain, trailing-slash convention). Matrix canonicals that differ only by the
# trailing slash are accepted solely for sites listed in SLASH_CORRECTIONS (evidence in the W1 report).
PREVIEW_SITES = {
    "montego-bay": ("montegobayshoreexcursion.com", True),
    "curacao": ("curacaocruiseexcursions.com", False),
    "grenada": ("grenadashoreexcursion.com", False),
    "antigua": ("antiguashoreexcursion.com", True),
    "nassau": ("nassaucruiseexcursions.com", False),
    "st-maarten": ("stmaartenshoreexcursion.com", True),
    "cozumel": ("cozumelcruiseexcursion.com", False),
    "st-kitts": ("stkittsshoreexcursion.com", True),
    "aruba": ("arubashoreexcursion.com", False),
    "barbados": ("barbadosshoreexcursion.com", True),
    "st-lucia": ("stluciashoreexcursions.com", True),
    "st-thomas": ("stthomasshoreexcursion.com", False),
    "caribbean-hub": ("caribbeanshoreexcursion.com", True),
}
SLASH_CORRECTIONS = {"cozumelcruiseexcursion.com"}
ALLOWED_TYPES = {"WebPage", "BreadcrumbList", "ListItem", "FAQPage", "Question", "Answer"}
TEST_BANNER = "TEST PREVIEW — no real booking or payment can be made."
NOT_CONFIRMATION = (
    "Paying is not a booking confirmation. After you pay we place the supplier reservation and email you "
    "the official Resort for a Day voucher. Your booking is confirmed only when you have that voucher. "
    "Please do not go to the resort without it."
)
BOOKING_UNAVAILABLE = "Online booking is not yet available in this preview."
CONFIRM_ALLOWED = [
    r"is my payment a booking confirmation\?",
    r"paying is not a booking confirmation",
    r"(your|my|booking is) (booking is )?confirmed only when",
    r"(is |are |still |answer still )?to be confirmed",
    r"details still to be confirmed",
    r"not confirmed yet",
    r"until they are confirmed",
    r"until those ops details are signed off",
    r"until ages are confirmed",
    r"owner confirmation",
    r"not operationally verified",
]
# Owner-confirmed supplier-wide cancellation (2026-11-15) — allow exact policy language only.
GUARANTEE_ALLOWED = [
    r"fully refundable up to 2 days before your cruise start date",
    r"fully refundable if your cruise ship is not able to dock",
    r"refund eligibility follows the supplier standard",
    r"automatic refunds are not switched on yet",
]
BANNED = {
    "getting-there claim": r"\b(transfers?|transport(ation)?|shuttles?|taxis?|walk(s|ing|able)?|drive|driving)\b",
    "time claim": r"\b(minutes?|mins?|hours? away|\d+\s*(h|hrs?|hours?)|\d{1,2}(:\d{2})?\s*(am|pm))\b",
    "distance claim": r"\b(km|kilomet(re|er)s?|miles?|close to (the )?(port|pier|ship|terminal)|near (the )?(port|pier|terminal)|steps from|next to the (port|pier))\b",
    "inclusion claim": r"\b(all[- ]inclusive|inclusive|includes?|included)\b",
    "guarantee claim": r"\b(guarantee[ds]?|free cancellation|refundable|money[- ]back|best price)\b",
    "confirmed claim": r"\bconfirm\w*",
}
RECORD_CODE = re.compile(r"\bL\d{3}\b")
AMOUNT = re.compile(r"US\$([\d,]+\.\d{2})")


def minor(s: str) -> int:
    whole, _, frac = s.replace(",", "").partition(".")
    return int(whole) * 100 + int((frac + "00")[:2])


def canonical_json(o) -> str:
    if isinstance(o, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + canonical_json(o[k]) for k in sorted(o)) + "}"
    if isinstance(o, list):
        return "[" + ",".join(canonical_json(x) for x in o) + "]"
    return json.dumps(o, ensure_ascii=False)


# ---------------------------------------------------------------- parsing
class Page(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    BLOCK = {"p", "li", "dd", "summary", "td", "th", "h1", "h2", "h3", "dt", "caption"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, set[str]]] = []
        self.title = ""
        self.meta: dict[str, str] = {}
        self.canonical = None
        self.links: list[str] = []
        self.assets: list[str] = []
        self.imgs = 0
        self.h1: list[str] = []
        self.ldjson: list[str] = []
        self.customer: list[str] = []     # visible customer text (no reviewer panel, no script/style)
        self.main_text: list[str] = []    # customer text inside <main>, excluding policy/standard notices
        self.paras: list[str] = []        # block texts inside <main>, excluding policy notices
        self.attrs_seen: set[str] = set()
        self._buf: list[str] | None = None
        self._h1: list[str] | None = None
        self._script_type = None

    def _flags(self) -> set[str]:
        out: set[str] = set()
        for _, f in self.stack:
            out |= f
        return out

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        flags = set()
        for k in a:
            if k.startswith("data-rfad-"):
                self.attrs_seen.add(k)
        if "data-rfad-reviewer" in a:
            flags.add("reviewer")
        if "data-rfad-policy" in a or "data-rfad-shared" in a or "data-rfad-supplier-fact" in a:
            # Shared store-wide policy / supplier-card boilerplate / FAQ shells are identical by design.
            flags.add("policy")
        if "data-rfad-nav" in a or "data-rfad-footer" in a or tag in ("nav", "footer"):
            flags.add("chrome")
        if tag == "form" or "data-rfad-booking-panel" in a:
            flags.add("policy")
        if a.get("id") == "faq" or a.get("class") == "rfad-faq" or (a.get("class") or "").find("rfad-faq") >= 0:
            flags.add("policy")
        if tag == "main":
            flags.add("main")
        if tag in ("script", "style"):
            flags.add("code")
            self._script_type = a.get("type")
        if tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
        if tag == "link":
            if a.get("rel") == "canonical":
                self.canonical = a.get("href")
            elif a.get("href"):
                self.assets.append(a["href"])
        if tag == "script" and a.get("src"):
            self.assets.append(a["src"])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "img":
            self.imgs += 1
        if tag == "h1":
            self._h1 = []
        if tag in self.BLOCK and tag not in ("td", "th") and self._buf is None:
            f = self._flags() | flags
            if "main" in f and not f & {"reviewer", "policy", "chrome", "code"}:
                self._buf = []
                flags.add("buf")
        if tag not in self.VOID:
            self.stack.append((tag, flags))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID or tag not in [t for t, _ in self.stack]:
            return
        while self.stack:
            t, f = self.stack.pop()
            if "buf" in f and self._buf is not None:
                text = " ".join("".join(self._buf).split())
                if text:
                    self.paras.append(text)
                self._buf = None
            if t == tag:
                break
        if tag == "h1" and self._h1 is not None:
            self.h1.append(" ".join("".join(self._h1).split()))
            self._h1 = None

    def handle_data(self, data):
        f = self._flags()
        if "title" in [t for t, _ in self.stack]:
            self.title += data
            return
        if "code" in f:
            if self._script_type == "application/ld+json":
                self.ldjson.append(data)
            return
        if self._h1 is not None:
            self._h1.append(data)
        if "reviewer" in f:
            return
        self.customer.append(data)
        if "main" in f and "policy" not in f and "chrome" not in f:
            self.main_text.append(data)
        if self._buf is not None and "policy" not in f:
            self._buf.append(data)


def parse(path: Path) -> Page:
    p = Page()
    p.feed(path.read_text(encoding="utf-8"))
    p.title = " ".join(p.title.split())
    return p


def norm_words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9$.']+", s.lower())


def shingles(text: str, n: int = 5) -> set[tuple[str, ...]]:
    w = norm_words(text)
    return {tuple(w[i : i + n]) for i in range(max(0, len(w) - n + 1))}


def page_url(site_dir: Path, f: Path) -> str:
    rel = f.parent.relative_to(site_dir).as_posix()
    return "/" if rel == "." else f"/{rel}/"


# ---------------------------------------------------------------- prices
def allowed_amounts() -> tuple[dict[str, set[int]], dict[str, set[int]], str]:
    """listing_id -> amounts that may appear / must appear, from the site's price source."""
    may: dict[str, set[int]] = {}
    must: dict[str, set[int]] = {}
    recs = json.loads((CATALOGUE / "booking-records.json").read_text(encoding="utf-8"))
    for r in recs:
        if r["status"] != "computed" or not r["band_bookable"]:
            continue
        vals = {minor(r["customer_total_usd"]), minor(r["online_payment_usd"])}
        if r["payment_mode"] == "deposit":
            vals.add(minor(r["resort_balance_amount"]))
        may.setdefault(r["listing_id"], set()).update(vals)
        must.setdefault(r["listing_id"], set()).update(vals)
    source = "catalogue v3 booking-records.json (not pinned)"
    src = CFG["price_source"]
    if src["type"] == "none":
        source = "none: this page must show no prices"
    if src["type"] == "snapshot":
        snap = json.loads((ROOT / src["snapshot"]).read_text(encoding="utf-8"))
        body = {k: v for k, v in snap.items() if k != "snapshot_sha256"}
        digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
        pin = re.search(r'SNAPSHOT_SHA256 = "([0-9a-f]{64})"', (ROOT / src["pin"]).read_text(encoding="utf-8")).group(1)
        if digest != pin:
            raise SystemExit(f"pinned snapshot hash {digest} != pin {pin}")
        bp = int(round(float(snap["pricing"]["markup_pct"]) * 100))
        for p in snap["products"]:
            vals: set[int] = set()
            for b in p["bands"]:
                if not b["bookable"]:
                    continue
                sup = minor(b["unit_supplier_usd"])
                markup = (sup * bp + 5000) // 10000
                total = sup + markup
                if b["unit_deposit_usd"] is None:
                    vals |= {total}
                else:
                    dep = minor(b["unit_deposit_usd"])
                    vals |= {total, dep + markup, sup - dep}
            if vals != must.get(p["listing_id"]):
                raise SystemExit(f"{p['listing_id']}: pinned snapshot amounts {sorted(vals)} != booking-records {sorted(must.get(p['listing_id'], []))}")
            may[p["listing_id"]] = must[p["listing_id"]] = vals
        source = f"pinned snapshot {snap['snapshot_id']} (pin {pin[:12]}… verified)"
    return may, must, source


# ---------------------------------------------------------------- checks
def resolve(href: str, here_domain: str) -> tuple[bool, str]:
    if href.startswith("mailto:") or href.startswith("#"):
        return True, ""
    u = urlparse(href)
    if u.scheme in ("http", "https"):
        dom = u.netloc
        if dom not in DOMAINS:
            return False, f"external link {href}"
    else:
        dom = here_domain
    path = u.path or "/"
    for base in DOMAINS[dom]:
        target = base / path.lstrip("/")
        if target.is_dir():
            target = target / "index.html"
        if target.is_file() or (not path.endswith("/") and target.with_suffix(".html").is_file()):
            return True, ""
    return False, f"unresolved link {href} ({dom})"


def slash_ok(href: str) -> bool:
    """Internal page links use the site's own URL form (no redirect hop)."""
    u = urlparse(href)
    if u.scheme or not href.startswith("/") or u.path == "/" or Path(u.path).suffix:
        return True
    return u.path.endswith("/") == bool(CFG.get("trailing_slash", True))


def resolve_asset(href: str) -> bool:
    if href.startswith("/rfad-seo/"):
        return (HERE / "assets" / href[len("/rfad-seo/"):]).is_file()
    if href.startswith("/rfad/"):
        return bool(CFG.get("rfad_assets_rel")) and (ROOT / CFG["rfad_assets_rel"] / href[len("/rfad/"):]).is_file()
    return href.startswith("/") and (STATIC / href.lstrip("/")).is_file()


def page_records(path: Path) -> list[str]:
    m = re.search(r'data-rfad-records="([^"]*)"', path.read_text(encoding="utf-8"))
    return m.group(1).split() if m else []


def check_site(site_dir: Path, fails: list[str], notes: list[str], may, must) -> list[dict]:
    rows = []
    prefixes = [x.strip("/") for x in CFG.get("preview_prefixes", ["/resort-day-passes"])]
    collection = site_dir / "resort-day-passes" / "index.html"
    site_recs = page_records(collection) if collection.is_file() else []
    # Amounts of this site's other resorts may appear in comparison FAQs; they must still match the price source.
    site_allowed = set().union(*(may.get(r, set()) for r in site_recs)) if site_recs else set()
    files = sorted(f for pre in prefixes for f in (site_dir / pre).rglob("index.html"))
    site_content = CONTENT / "sites" / f"{CFG['site_key']}.json"
    if site_content.is_file() and "resort-day-passes" in prefixes:
        groups = json.loads(site_content.read_text(encoding="utf-8"))["groups"]
        missing = [g for g in groups if not (site_dir / "resort-day-passes" / g / "index.html").is_file()]
        if missing or not collection.is_file():
            fails.append(f"{CFG['site_key']}: expected pages missing: {missing or ['collection']}")
        notes.append(f"pages: {len(groups)} product groups in central content + 1 collection = {len(groups) + 1}; generated {len(files)}")
    for f in files:
        url = page_url(site_dir, f)
        p = parse(f)
        tag = f"{CFG['site_key']}{url}"
        expect = f"https://{CFG['domain']}{url if CFG.get('trailing_slash', True) else url.rstrip('/')}"
        if p.meta.get("robots") != "noindex, nofollow":
            fails.append(f"{tag}: robots meta is {p.meta.get('robots')!r}")
        if p.canonical != expect:
            fails.append(f"{tag}: canonical {p.canonical} != {expect}")
        if p.meta.get("og:url") != expect:
            fails.append(f"{tag}: og:url {p.meta.get('og:url')} != {expect}")
        # schema
        types: set[str] = set()
        for block in p.ldjson:
            data = json.loads(block)

            def walk(o):
                if isinstance(o, dict):
                    t = o.get("@type")
                    if t:
                        types.update([t] if isinstance(t, str) else t)
                    if o.get("@type") == "Answer" and re.search(r"to be confirmed", o.get("text", ""), re.I):
                        fails.append(f"{tag}: FAQPage answer is not factual: {o['text'][:60]}")
                    for v in o.values():
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)

            walk(data)
            for node in data.get("@graph", []):
                if node.get("@type") in ("WebPage",) and node.get("url") != expect:
                    fails.append(f"{tag}: WebPage url {node.get('url')} != {expect}")
                if node.get("@type") == "BreadcrumbList" and node["itemListElement"][-1]["item"] != expect:
                    fails.append(f"{tag}: breadcrumb does not end at the page")
        bad = types - ALLOWED_TYPES
        if bad:
            fails.append(f"{tag}: disallowed schema types {sorted(bad)}")
        if not {"WebPage", "BreadcrumbList"} <= types:
            fails.append(f"{tag}: WebPage/BreadcrumbList missing")
        text = " ".join(" ".join(p.customer).split())
        full = f"{p.title} {p.meta.get('description', '')} {text}"
        if TEST_BANNER not in text:
            fails.append(f"{tag}: TEST PREVIEW banner missing")
        if NOT_CONFIRMATION not in text:
            fails.append(f"{tag}: not-a-confirmation notice missing")
        html = f.read_text(encoding="utf-8")
        if CFG.get("booking_state") == "unavailable_in_preview" and 'data-rfad-page="product"' in html:
            if BOOKING_UNAVAILABLE not in text or "data-rfad-booking-unavailable" not in html:
                fails.append(f"{tag}: 'online booking not yet available in this preview' notice missing")
            if "data-rfad-panel" in html or "<form" in html:
                fails.append(f"{tag}: booking panel/form present on a page without online booking")
        # Strip supplier-stated fact blocks and reviewer panels from banned-claim scanning.
        scan_html = re.sub(
            r'(?is)<(section|aside)[^>]*(data-rfad-supplier-fact|data-rfad-reviewer)[^>]*>.*?</\1>',
            " ",
            html,
        )
        scan_text = re.sub(r"(?s)<[^>]+>", " ", scan_html)
        scan_text = " ".join(scan_text.split())
        low = f"{p.title} {p.meta.get('description', '')} {scan_text}".lower()
        for rx in CONFIRM_ALLOWED + GUARANTEE_ALLOWED:
            low = re.sub(rx, " ", low)
        for name, rx in BANNED.items():
            for m in re.finditer(rx, low):
                fails.append(f"{tag}: {name}: …{low[max(0, m.start() - 40): m.end() + 30]}…")
        if RECORD_CODE.search(full):
            fails.append(f"{tag}: internal record code in customer text: {RECORD_CODE.search(full).group(0)}")
        if not 30 <= len(p.title) <= 60:
            fails.append(f"{tag}: title length {len(p.title)}")
        d = p.meta.get("description", "")
        if not 70 <= len(d) <= 160:
            fails.append(f"{tag}: description length {len(d)}")
        if len(p.h1) != 1:
            fails.append(f"{tag}: {len(p.h1)} H1 elements")
        if p.imgs or "og:image" in html or "twitter:image" in html or "url(" in html:
            fails.append(f"{tag}: image or background image present")
        for href in p.assets:
            if href.startswith("http"):
                fails.append(f"{tag}: third-party asset {href}")
            elif not resolve_asset(href):
                fails.append(f"{tag}: asset not found {href}")
        for href in p.links:
            ok, why = resolve(href, CFG["domain"])
            if not ok:
                fails.append(f"{tag}: {why}")
            if not slash_ok(href):
                fails.append(f"{tag}: internal link {href} breaks the site's trailing-slash convention")
        # prices
        recs = page_records(f)
        found = {minor(a) for a in AMOUNT.findall(full)}
        allowed = site_allowed | (set().union(*(may.get(r, set()) for r in recs)) if recs else set())
        extra = found - allowed
        if extra:
            fails.append(f"{tag}: amounts not in price source {sorted(extra)}")
        if 'data-rfad-page="product"' in html:
            for r in recs:
                missing = must.get(r, set()) - found
                if missing and r in must:
                    fails.append(f"{tag}: bookable amounts for this page not shown {sorted(missing)}")
            unpriced = re.search(r'data-rfad-unpriced="([^"]*)"', html)
            for r in (unpriced.group(1).split() if unpriced else []):
                leaked = {a for a in may.get(r, set()) if a not in allowed} & found
                if leaked:
                    fails.append(f"{tag}: price shown for an option marked not offered {sorted(leaked)}")
        internal = [h for h in p.links if h.startswith("/") or CFG["domain"] in h]
        rows.append({
            "site": CFG["site_key"], "url": url, "canonical": expect, "title": p.title, "description": d,
            "h1": p.h1[0] if p.h1 else "", "title_len": len(p.title), "description_len": len(d),
            "words_main": len(norm_words(" ".join(p.main_text))),
            "words_customer": len(norm_words(text)),
            "links_internal": len(set(internal)), "links_cross_domain": len({h for h in p.links if h.startswith("http") and CFG["domain"] not in h}),
            "link_targets": sorted(set(p.links)),
            "amounts": [f"{a / 100:.2f}" for a in sorted(found)], "records": recs,
        })
    if not rows:
        fails.append(f"{CFG['site_key']}: no preview pages found in {site_dir}")
    return rows


def matrix_check(pages: list, fails: list[str], notes: list[str]) -> dict:
    """Product-page canonicals and owners vs the Option 1 matrix (by group slug)."""
    rows = list(csv.DictReader(MATRIX.open(encoding="utf-8")))
    by_group: dict[str, set[tuple[str, str]]] = {}
    for r in rows:
        if r["group_id_option1"]:
            by_group.setdefault(r["group_id_option1"], set()).add((r["canonical_url_option1"], r["canonical_owner_site"]))
    checked, corrections = 0, []
    for site, url, p in pages:
        parts = [x for x in url.split("/") if x]
        if site not in PREVIEW_SITES or len(parts) != 2 or parts[0] != "resort-day-passes":
            continue
        # Reserved preview-only routes (e.g. post-stub confirmation) are not product groups.
        if parts[1] in {"booked"}:
            continue
        dom, _ = PREVIEW_SITES[site]
        want = by_group.get(parts[1])
        if not want or len(want) != 1:
            fails.append(f"matrix: {site}{url}: group {parts[1]} has {len(want or [])} distinct canonical rows")
            continue
        m_url, m_owner = next(iter(want))
        checked += 1
        if m_owner != dom:
            fails.append(f"matrix: {site}{url}: owner {m_owner} != preview site {dom}")
        if p.canonical == m_url:
            continue
        if p.canonical and p.canonical.rstrip("/") == m_url.rstrip("/") and dom in SLASH_CORRECTIONS:
            corrections.append(f"{m_url} -> {p.canonical}")
        else:
            fails.append(f"matrix: {site}{url}: canonical {p.canonical} != matrix {m_url}")
    notes.append(f"matrix: {checked} product pages checked against canonical_url_option1/canonical_owner_site; "
                 f"{len(corrections)} documented URL-form corrections")
    return {"checked": checked, "url_form_corrections": corrections}


def is_reserved_preview_route(url: str) -> bool:
    """Post-stub confirmation pages intentionally share the same wording across sites."""
    parts = [x for x in url.split("/") if x]
    return len(parts) == 2 and parts[0] == "resort-day-passes" and parts[1] in {"booked"}


def cross_site(fails: list[str], notes: list[str]) -> dict:
    pages = []
    for sd in sorted(p for p in PREVIEWS.iterdir() if p.is_dir()):
        for f in sorted(sd.rglob("index.html")):
            p = parse(f)
            pages.append((sd.name, page_url(sd, f), p))
    # Content uniqueness / near-dupe: exclude reserved confirmation routes (same copy by design).
    content_pages = [(s, u, p) for s, u, p in pages if not is_reserved_preview_route(u)]
    reserved_n = len(pages) - len(content_pages)
    if reserved_n:
        notes.append(f"cross-site: excluded {reserved_n} reserved /resort-day-passes/booked/ pages from uniqueness/near-dupe")
    seen: dict[str, dict[str, str]] = {"title": {}, "description": {}, "h1": {}}
    for site, url, p in content_pages:
        for key, val in (("title", p.title), ("description", p.meta.get("description", "")), ("h1", p.h1[0] if p.h1 else "")):
            k = val.strip().lower()
            if k in seen[key]:
                fails.append(f"duplicate {key} on {site}{url} and {seen[key][k]}: {val}")
            seen[key][k] = f"{site}{url}"
    paras: dict[str, str] = {}
    for site, url, p in content_pages:
        for t in p.paras:
            if len(norm_words(t)) < 10:
                continue
            k = " ".join(norm_words(t))
            if k in paras and not paras[k].startswith(site + "/"):
                fails.append(f"identical paragraph on {site}{url} and {paras[k]}: {t[:80]}…")
            paras.setdefault(k, f"{site}{url}")
    worst = (0.0, "", "")
    sh = [(site, url, shingles(" ".join(p.main_text))) for site, url, p in content_pages]
    for i in range(len(sh)):
        for j in range(i + 1, len(sh)):
            if sh[i][0] == sh[j][0] or not sh[i][2] or not sh[j][2]:
                continue
            jac = len(sh[i][2] & sh[j][2]) / len(sh[i][2] | sh[j][2])
            if jac > worst[0]:
                worst = (jac, f"{sh[i][0]}{sh[i][1]}", f"{sh[j][0]}{sh[j][1]}")
            if jac > 0.35:
                fails.append(f"near-duplicate pages ({jac:.2f}): {sh[i][0]}{sh[i][1]} vs {sh[j][0]}{sh[j][1]}")
    matrix = matrix_check(pages, fails, notes)
    return {"pages_compared": len(content_pages), "sites": sorted({s for s, _, _ in content_pages}),
            "max_cross_site_jaccard": round(worst[0], 3), "max_pair": worst[1:], "matrix": matrix}


def live_isolation(fails: list[str], notes: list[str]) -> None:
    """No sitemap, live page, component or config outside the resort-only path mentions the preview URLs."""
    resort_path = CFG["build_check"].get("resort_path")
    exclude = [resort_path] if resort_path else []
    exclude += CFG["build_check"].get("isolation_exclude", [])
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.split("\n")
    files = [f for f in files if f and not any(f.startswith(x) for x in exclude) and (ROOT / f).is_file()]
    hits = []
    for f in files:
        try:
            if "resort-day-passes" in (ROOT / f).read_text(encoding="utf-8"):
                hits.append(f)
        except (UnicodeDecodeError, OSError):
            continue
    if hits:
        fails.append(f"files outside {exclude or 'the repo'} mention resort-day-passes (sitemap/live link risk): {hits[:5]}")
    sitemaps = [f for f in files if "sitemap" in f.lower()]
    where = f"outside {', '.join(exclude)}" if exclude else "(whole repo: no resort files in it)"
    notes.append(f"live isolation: {len(files)} repo files {where} scanned (incl. {len(sitemaps)} sitemap files/generators); none mention resort-day-passes")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    fails: list[str] = []
    notes: list[str] = []
    may, must, source = allowed_amounts()
    notes.append(f"price source: {source}")
    site_dir = Path(CFG["out_dir"]).expanduser()
    rows = check_site(site_dir, fails, notes, may, must)
    cross = cross_site(fails, notes)
    live_isolation(fails, notes)
    result = {"site": CFG["site_key"], "config": str(CFG_PATH), "pages": rows, "cross_site": cross, "notes": notes,
              "failures": fails, "result": "PASS" if not fails else "FAIL"}
    if args.json:
        args.json.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for r in rows:
        print(f"  {r['url']:<48} title {r['title_len']:>2} · desc {r['description_len']:>3} · words {r['words_main']:>4} · links {r['links_internal']}+{r['links_cross_domain']}")
    for n in notes:
        print(f"  note: {n}")
    print(f"  cross-site: {cross['pages_compared']} pages across {cross['sites']}; max shingle overlap {cross['max_cross_site_jaccard']} {cross['max_pair']}")
    for f in fails:
        print(f"FAIL {f}")
    print(f"{CFG['site_key']}: {'PASS' if not fails else f'FAIL ({len(fails)})'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
