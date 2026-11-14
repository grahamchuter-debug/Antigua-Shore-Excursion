#!/usr/bin/env python3
"""QA for the resort day-pass SEO previews of ONE site, plus cross-site checks against every
other preview set that exists under ~/Desktop/resort-for-a-day-data/previews/.

    python3 <resort-seo dir>/qa_seo_pages.py [--json REPORT.json]

Per page: noindex,nofollow + self-canonical; JSON-LD limited to WebPage / BreadcrumbList /
FAQPage (no Product, Offer, AggregateRating, Review); FAQPage answers factual only; TEST
PREVIEW banner and the not-a-confirmation notice present (product + collection pages);
no banned claims (getting-there, journey time, distance, inclusions, guarantees, unqualified
"confirmed"); title 30-60 and description 70-160 characters; exactly one H1; no images and
no third-party requests; no internal record codes in customer text; every link resolves;
every US$ amount matches the price source exactly (and every bookable amount is shown).

Across all preview sets: titles, descriptions and H1s unique; no identical customer
paragraph (10+ words; table cells excluded) on two sites; 5-word shingle overlap of customer text between pages
on different sites below 0.35. Plus: the site's sitemap.xml and live HTML never mention
/resort-day-passes/. Exit code 1 on any failure.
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
CFG = json.loads((HERE / "site.json").read_text(encoding="utf-8"))
ROOT = (HERE / CFG["repo_root_rel"]).resolve()
DATA = Path.home() / "Desktop" / "resort-for-a-day-data"
PREVIEWS = DATA / "previews"
CATALOGUE = DATA / "catalogue-v3-2026-11-13" / "reports"
CW = Path.home() / "Desktop" / "Caribbean-World-2.0"

# Where each domain's links resolve during preview (resort previews first, then the site's own pages).
DOMAINS = {
    "montegobayshoreexcursion.com": [PREVIEWS / "montego-bay", CW / "Montego-Bay-Shore-Excursion-resort-seo"],
    "curacaocruiseexcursions.com": [PREVIEWS / "curacao", CW / "curacao-cruise-excursions-resort-seo"],
    "grenadashoreexcursion.com": [PREVIEWS / "grenada", CW / "Grenada-Shore-Excursion-resort-seo"],
    "antiguashoreexcursion.com": [PREVIEWS / "antigua", CW / "Antigua-Shore-Excursion-resort-seo"],
    # Hub: Next.js static export; the worktree has no build output, so the last export in the
    # original repo's out/ is read (never written) to resolve existing hub routes.
    "caribbeanshoreexcursion.com": [PREVIEWS / "caribbean-hub", CW / "caribbean-shore-excursions" / "out"],
}
ALLOWED_TYPES = {"WebPage", "BreadcrumbList", "ListItem", "FAQPage", "Question", "Answer"}
TEST_BANNER = "TEST PREVIEW — no real booking or payment can be made."
NOT_CONFIRMATION = (
    "Paying is not a booking confirmation. We book your day pass with the resort after you pay. "
    "Your booking is confirmed only when we email you the official resort voucher. "
    "Please do not go to the resort without it."
)
CONFIRM_ALLOWED = [
    r"is my payment a booking confirmation\?",
    r"paying is not a booking confirmation",
    r"(your|my|booking is) (booking is )?confirmed only when",
    r"(is |are |still |answer still )?to be confirmed",
    r"not confirmed yet",
    r"until they are confirmed",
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
        if "data-rfad-policy" in a:
            flags.add("policy")
        if "data-rfad-nav" in a or "data-rfad-footer" in a or tag in ("nav", "footer"):
            flags.add("chrome")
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


def resolve_asset(href: str) -> bool:
    if href.startswith("/rfad-seo/"):
        return (HERE / "assets" / href[len("/rfad-seo/"):]).is_file()
    if href.startswith("/rfad/"):
        return bool(CFG.get("rfad_assets_rel")) and (ROOT / CFG["rfad_assets_rel"] / href[len("/rfad/"):]).is_file()
    return href.startswith("/") and (ROOT / href.lstrip("/")).is_file()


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
        low = full.lower()
        for rx in CONFIRM_ALLOWED:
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
        html = f.read_text(encoding="utf-8")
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
        internal = [h for h in p.links if h.startswith("/") or CFG["domain"] in h]
        rows.append({
            "site": CFG["site_key"], "url": url, "canonical": expect, "title": p.title, "description": d,
            "h1": p.h1[0] if p.h1 else "", "title_len": len(p.title), "description_len": len(d),
            "words_main": len(norm_words(" ".join(p.main_text))),
            "words_customer": len(norm_words(text)),
            "links_internal": len(set(internal)), "links_cross_domain": len({h for h in p.links if h.startswith("http") and CFG["domain"] not in h}),
            "amounts": [f"{a / 100:.2f}" for a in sorted(found)], "records": recs,
        })
    if not rows:
        fails.append(f"{CFG['site_key']}: no preview pages found in {site_dir}")
    return rows


def cross_site(fails: list[str], notes: list[str]) -> dict:
    pages = []
    for sd in sorted(p for p in PREVIEWS.iterdir() if p.is_dir()):
        for f in sorted(sd.rglob("index.html")):
            p = parse(f)
            pages.append((sd.name, page_url(sd, f), p))
    seen: dict[str, dict[str, str]] = {"title": {}, "description": {}, "h1": {}}
    for site, url, p in pages:
        for key, val in (("title", p.title), ("description", p.meta.get("description", "")), ("h1", p.h1[0] if p.h1 else "")):
            k = val.strip().lower()
            if k in seen[key]:
                fails.append(f"duplicate {key} on {site}{url} and {seen[key][k]}: {val}")
            seen[key][k] = f"{site}{url}"
    paras: dict[str, str] = {}
    for site, url, p in pages:
        for t in p.paras:
            if len(norm_words(t)) < 10:
                continue
            k = " ".join(norm_words(t))
            if k in paras and not paras[k].startswith(site + "/"):
                fails.append(f"identical paragraph on {site}{url} and {paras[k]}: {t[:80]}…")
            paras.setdefault(k, f"{site}{url}")
    worst = (0.0, "", "")
    sh = [(site, url, shingles(" ".join(p.main_text))) for site, url, p in pages]
    for i in range(len(sh)):
        for j in range(i + 1, len(sh)):
            if sh[i][0] == sh[j][0] or not sh[i][2] or not sh[j][2]:
                continue
            jac = len(sh[i][2] & sh[j][2]) / len(sh[i][2] | sh[j][2])
            if jac > worst[0]:
                worst = (jac, f"{sh[i][0]}{sh[i][1]}", f"{sh[j][0]}{sh[j][1]}")
            if jac > 0.35:
                fails.append(f"near-duplicate pages ({jac:.2f}): {sh[i][0]}{sh[i][1]} vs {sh[j][0]}{sh[j][1]}")
    return {"pages_compared": len(pages), "sites": sorted({s for s, _, _ in pages}),
            "max_cross_site_jaccard": round(worst[0], 3), "max_pair": worst[1:]}


def live_isolation(fails: list[str], notes: list[str]) -> None:
    """No sitemap, live page, component or config outside the resort-only path mentions the preview URLs."""
    resort_path = CFG["build_check"]["resort_path"]
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.split("\n")
    files = [f for f in files if f and not f.startswith(resort_path) and not f.startswith("workers/") and (ROOT / f).is_file()]
    hits = []
    for f in files:
        try:
            if "resort-day-passes" in (ROOT / f).read_text(encoding="utf-8"):
                hits.append(f)
        except (UnicodeDecodeError, OSError):
            continue
    if hits:
        fails.append(f"files outside {resort_path} mention resort-day-passes (sitemap/live link risk): {hits[:5]}")
    sitemaps = [f for f in files if "sitemap" in f.lower()]
    notes.append(f"live isolation: {len(files)} repo files outside {resort_path} and workers/ scanned (incl. {len(sitemaps)} sitemap files/generators); none mention resort-day-passes")


def main() -> None:
    ap = argparse.ArgumentParser()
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
    result = {"site": CFG["site_key"], "pages": rows, "cross_site": cross, "notes": notes, "failures": fails,
              "result": "PASS" if not fails else "FAIL"}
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
