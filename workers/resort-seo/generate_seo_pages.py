#!/usr/bin/env python3
"""Resort day-pass SEO PREVIEW pages: one canonical product page per product group
(Option 1: one page per property) plus the port's /resort-day-passes/ collection page.

    python3 <resort-seo dir>/generate_seo_pages.py [--config SITE.json] [--out DIR]

Preview only. Pages are written OUTSIDE the repository (default
~/Desktop/resort-for-a-day-data/previews/<site>/), carry noindex,nofollow, a TEST PREVIEW
banner, a self-canonical to the future URL on the owning site and a visible reviewer
panel. Nothing here is part of the tour site build or deploy.

Inputs (read-only):
  * the site config (default: site.json next to this script): which site, which product groups,
    links, price source, page chrome;
  * central copy, one JSON per product group / site / hub:
      ~/Desktop/resort-for-a-day-data/content/resort-seo/;
  * catalogue facts: catalogue-v3-2026-11-13/reports/master-catalogue.csv and booking-records.json;
  * prices: the resort Worker's pinned snapshot where the site has one (pin verified against
    snapshot-pin.ts), otherwise catalogue v3 booking-records.json (flagged "not pinned").

Page chrome: sites with a *_shell.py (config "shell_module") import it read-only (bytecode writing
disabled) and replace its tour navigation, footer, trust strip, images and site-wide JSON-LD.
Sites without one ("shell_module": null) get a standalone page using only /rfad-seo/ styles.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import json
import re
import shutil
import sys
from html import escape
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent


def _config_path() -> Path:
    if "--config" in sys.argv:
        return Path(sys.argv[sys.argv.index("--config") + 1]).expanduser().resolve()
    return HERE / "site.json"


CFG_PATH = _config_path()
CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
ROOT = (Path(CFG["repo_root"]).expanduser() if CFG.get("repo_root") else CFG_PATH.parent / CFG["repo_root_rel"]).resolve()
DATA = Path.home() / "Desktop" / "resort-for-a-day-data"
CONTENT = DATA / "content" / "resort-seo"
CATALOGUE = DATA / "catalogue-v3-2026-11-13" / "reports"
REFERENCE_PATTERN = "^W2RFD-[23456789ABCDEFGHJKMNPQRSTVWXYZ]{8}$"

if CFG.get("shell_module"):
    sys.path.insert(0, str(ROOT / "scripts"))
    shell = importlib.import_module(CFG["shell_module"])
    config = importlib.import_module(CFG["config_module"])
    APEX, DOMAIN, EMAIL, SITE = config.APEX, config.DOMAIN, config.EMAIL, config.SITE
else:
    shell = None
    DOMAIN, EMAIL, SITE = CFG["domain"], CFG["email"], CFG["site_name"]
    APEX = f"https://{DOMAIN}"
# Internal paths follow the site's own URL form (e.g. Curaçao, Grenada, Nassau, Cozumel drop the trailing slash).
TRAILING = CFG.get("trailing_slash", True)
HUB = "/resort-day-passes/" if TRAILING else "/resort-day-passes"


def site_path(p: str) -> str:
    return p if TRAILING or p == "/" else p.rstrip("/")


def canonical_url(path: str) -> str:
    return shell.canonical_url(path) if shell else f"{APEX}{site_path(path)}"


if DOMAIN != CFG["domain"]:
    raise SystemExit(f"site config domain {CFG['domain']} != {DOMAIN} in {CFG['config_module']}")

TEST_BANNER = "TEST PREVIEW — no real booking or payment can be made."
NOT_CONFIRMATION = (
    "Paying is not a booking confirmation. After you pay we place the supplier reservation and email you "
    "the official Resort for a Day voucher. Your booking is confirmed only when you have that voucher. "
    "Please do not go to the resort without it."
)
TBC = "To be confirmed with the resort."
DETAILS_STILL = (
    "Details still to be confirmed with the resort: opening hours, the full facility list beyond what the "
    "supplier card already states, exclusions, and how any balance can be paid on site."
)
PAY_FULL = "You pay the full day-pass price online when you book. Nothing more is due at the resort for the day pass."
PAY_DEPOSIT = (
    "You pay a deposit online when you book. The balance is paid in US dollars by you directly to the resort on the day. "
    "We do not charge this amount."
)
PAY_DEPOSIT_METHOD = "How the balance can be paid at the resort (cash or card) is to be confirmed with the resort."
BOOKING_UNAVAILABLE = (
    "Online booking is not yet available in this preview. {name} is not yet set up in our booking system, "
    "so no payment can be taken on this page. When online booking opens, you will pay here and receive "
    "the official resort voucher by email."
)
# Owner confirmation 2026-11-15 — supplier-wide (see content/resort-seo/policy/supplier-wide-policies.json).
CANCEL_POLICY = (
    "These Resort for a Day day passes are fully refundable up to 2 days before your cruise start date "
    "(not the resort visit date). They are also fully refundable if your cruise ship is not able to dock "
    "at this port during your cruise."
)
VOUCHER_POLICY = (
    "After you pay, we book your day pass with Resort for a Day through our affiliate account and email you "
    "the official supplier voucher. Please present that voucher at resort reception. Do not go to the resort "
    "without it. We may also send a copy by SMS or WhatsApp when we can."
)
POLICY_OPS_NOTE = (
    "Refund eligibility follows the supplier standard above. Automatic refunds are not switched on yet. "
    "Voucher fulfilment is still manual. Exact cutoff time of day, timezone, and supporting evidence for "
    "refunds remain open with operations."
)


def details_compact() -> bool:
    """W2+ customer copy: one compact 'still to confirm' note instead of repeated TBC fields."""
    return CFG.get("details_style") == "compact"

# Stage 3 booking-form wording (owner-approved), reused unchanged on pages whose product is in the pinned snapshot.
ACK_NOT_BOOKING = (
    "I understand that paying is not a booking confirmation. My booking is confirmed only when "
    "I receive the official resort voucher."
)
TERMS_UNVERIFIED_NOTE = (
    "Supplier-wide cancellation and voucher wording are shown on this page. Exact refund cutoff time, "
    "timezone and evidence rules are still open, and voucher fulfilment stays manual, so you are not asked "
    "to accept checkout terms here. Real storefront bookings stay closed until those ops details are signed off."
)

FLAG_LABELS = {
    "CHILD_AGE_BAND_UNDEFINED": "Child price shown without an age band: child bookings blocked (adult/unit rates unaffected).",
    "CHILD_PRICE_NOT_OBSERVED": "No child price on the supplier card.",
    "INFANT_POLICY_MISSING": "Infant policy absent.",
    "SINGLE_RATE_ALL_GUESTS": "Single per-person rate for all guests; age policy not stated.",
    "MINIMUM_AGE_ON_CARD(18+)": "Minimum age 18 from card copy.",
    "MINIMUM_AGE_ON_CARD(16+)": "Minimum age 16 from card copy.",
    "MINIMUM_AGE_ON_CARD(14+)": "Minimum age 14 from card copy.",
    "BALANCE_COLLECTOR_INFERRED_FROM_WORDING": "Balance collector and currency inferred from card wording ('Due on Arrival'; USD, medium confidence).",
    "PAYMENT_TERMS_PER_BAND": "Payment terms read per band from the price block.",
    "MULTI_DESTINATION_LISTING": "Listed for Falmouth and Montego Bay; no verified Falmouth-specific guidance.",
    "TRANSFER_DETAILS_MISSING": "Transfer details missing.",
    "SUPPLIER_CONTACT_MISSING": "Supplier contact missing.",
    "CONTENT_IMAGE_LICENSE_MISSING": "No licensed images: no image used.",
    "CANCELLATION_TERMS_ABSENT": "Cancellation terms absent.",
    "VOUCHER_CHECKIN_TERMS_ABSENT": "Voucher / check-in terms absent.",
    "SLUG_ANOMALY_TRAILING_HYPHEN": "Supplier slug has a trailing hyphen (clean slug used).",
    "SLUG_ANOMALY_MIXED_CASE": "Supplier slug is mixed case (clean slug used).",
    "UNIT_CAPACITY_NOT_STATED": "Unit capacity not stated (per-unit price).",
    "PROPERTY_IS_BEACH_CLUB_NOT_HOTEL_PER_SLUG": "Property is a beach club (from name/slug), not a hotel.",
    "FUTURE_SEASON_2027_CHECK_CURRENT_AVAILABILITY": "Rate is for 2027 travel only: check current availability before publication.",
    "RATES_PUBLISHED_FOR_2027_ONLY": "Rates published for 2027 only.",
    "PROPERTY_TYPE_UNCLEAR": "Property type unclear in the catalogue (described neutrally as a day venue).",
    "CAPACITY_PER_UNIT_MISSING": "Capacity per unit missing.",
}
SKIP_FLAGS = {"AFFILIATE_LINK_MISSING", "VIATOR_ELIGIBILITY_UNKNOWN", "CURRENCY_FROM_STORE_RULE(USD)"}
MISSING_SHORT = {
    "opening hours not verified": "hours",
    "inclusions only from the card teaser (not verified)": "what's covered",
    "exclusions not verified": "exclusions",
    "transfers not verified": "getting there",
    "cancellation terms absent": "cancellation",
    "voucher / check-in terms absent": "check-in",
    "infant policy absent": "infants",
    "unit capacity not stated": "capacity",
}
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


# ---------------------------------------------------------------- data
def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def canonical_json(o) -> str:
    if isinstance(o, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + canonical_json(o[k]) for k in sorted(o)) + "}"
    if isinstance(o, list):
        return "[" + ",".join(canonical_json(x) for x in o) + "]"
    return json.dumps(o, ensure_ascii=False)


def to_minor(s: str | None) -> int | None:
    if s in (None, ""):
        return None
    whole, _, frac = s.partition(".")
    return int(whole) * 100 + int((frac + "00")[:2])


def money(minor: int) -> str:
    return f"US${minor // 100:,}.{minor % 100:02d}"


def engine_price(supplier: int, deposit: int | None, markup_bp: int) -> tuple[int, int, int]:
    """vendor/resort-pricing rule: markup = round_half_up(supplier × bp / 10 000); online = deposit + markup."""
    markup = (supplier * markup_bp + 5000) // 10000
    total = supplier + markup
    if deposit is None:
        return total, total, 0
    return total, deposit + markup, supplier - deposit


def load_catalogue() -> tuple[dict, dict]:
    master = {r["listing_id"]: r for r in csv.DictReader((CATALOGUE / "master-catalogue.csv").open(encoding="utf-8"))}
    records: dict[str, list[dict]] = {}
    for row in json.loads((CATALOGUE / "booking-records.json").read_text(encoding="utf-8")):
        records.setdefault(row["listing_id"], []).append(row)
    return master, records


def load_snapshot() -> dict | None:
    src = CFG["price_source"]
    if src["type"] != "snapshot":
        return None
    path = (ROOT / src["snapshot"]).resolve()
    snap = json.loads(path.read_text(encoding="utf-8"))
    body = {k: v for k, v in snap.items() if k != "snapshot_sha256"}
    actual = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    pin = re.search(r'SNAPSHOT_SHA256 = "([0-9a-f]{64})"', (ROOT / src["pin"]).read_text(encoding="utf-8")).group(1)
    if actual != snap["snapshot_sha256"] or actual != pin:
        raise SystemExit(f"snapshot hash {actual} does not match its field {snap['snapshot_sha256']} / pin {pin}")
    return snap


def price_rows(lid: str, master: dict, records: dict, snap: dict | None) -> tuple[list[dict], str]:
    """Bands for one record with customer prices (minor units) and the source label."""
    rows = []
    for r in records.get(lid, []):
        if r["status"] != "computed":
            continue
        total, online, bal = to_minor(r["customer_total_usd"]), to_minor(r["online_payment_usd"]), to_minor(r["resort_balance_amount"])
        rows.append(
            {
                "band": r["band"],
                "option": r["option"],
                "unit": r["pricing_unit"],
                "mode": r["payment_mode"],
                "bookable": bool(r["band_bookable"]),
                "block": r["band_block_reason"],
                "total": total,
                "online": online,
                "balance": bal,
            }
        )
    source = f"catalogue v3 booking-records.json (sha256 {sha256_file(CATALOGUE / 'booking-records.json')[:12]}…); NOT in a pinned booking snapshot"
    if snap is not None:
        prod = next((p for p in snap["products"] if p["listing_id"] == lid), None)
        if prod is not None:
            bp = int(round(float(snap["pricing"]["markup_pct"]) * 100))
            for b in prod["bands"]:
                total, online, bal = engine_price(to_minor(b["unit_supplier_usd"]), to_minor(b["unit_deposit_usd"]), bp)
                match = next((x for x in rows if x["band"] == b["band"]), None)
                if match is None or (match["total"], match["online"], match["balance"]) != (total, online, bal):
                    raise SystemExit(f"{lid} {b['band']}: pinned snapshot price differs from catalogue booking records")
                if match["bookable"] != bool(b["bookable"]):
                    raise SystemExit(f"{lid} {b['band']}: bookable flag differs between snapshot and catalogue")
            source = f"pinned snapshot {snap['snapshot_id']} (sha256 {snap['snapshot_sha256'][:12]}…, matches snapshot-pin.ts)"
    return rows, source


def min_age(m: dict) -> int | None:
    hit = re.search(r"minimum guest age (\d+)", m.get("infant_policy", ""))
    return int(hit.group(1)) if hit else None


def is_sellable_record(m: dict) -> bool:
    return m["record_status"] == "active" and m["dev_test_eligible"] == "yes" and m["catalogue_category"] == "resort_day_pass" and not m["hold"]


def season_windows(m: dict) -> list[tuple[str, str]]:
    return re.findall(r"(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})", m.get("seasons", ""))


def fmt_date(s: str) -> str:
    y, mo, d = s.split("-")
    return f"{int(d)} {MONTHS[int(mo)]} {y}"


def season_sentence(windows: list[tuple[str, str]]) -> str:
    return " ".join(f"Valid for visits from {fmt_date(a)} to {fmt_date(b)}." for a, b in windows)


def season_short(windows: list[tuple[str, str]]) -> str:
    out = []
    for a, b in windows:
        if a[:4] == b[:4] and a[5:] == "01-01" and b[5:] == "12-31":
            out.append(f"{a[:4]} visits")
        else:
            out.append(f"visits {fmt_date(a)} to {fmt_date(b)}")
    return "; ".join(out)


# ---------------------------------------------------------------- copy helpers
def policy(tag: str, text: str, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f"<{tag}{c} data-rfad-policy>{escape(text)}</{tag}>"


def banner_html() -> str:
    return f'<div class="rfad-test-banner" role="note" data-rfad-test-banner>{escape(TEST_BANNER)}</div>'


def breadcrumb_html(items: list[tuple[str, str | None]]) -> str:
    parts = []
    for label, href in items:
        parts.append(f'<a href="{href}">{escape(label)}</a>' if href else f'<span aria-current="page">{escape(label)}</span>')
    return f'<nav class="rfad-breadcrumb" aria-label="Breadcrumb">{" <span aria-hidden=\"true\">›</span> ".join(parts)}</nav>'


def unit_word(row: dict) -> str:
    if row.get("unit_label"):
        return row["unit_label"]
    if row["band"] == "unit":
        return "per unit"
    if row["band"] == "adult" and row["option"] == "Adult / Child":
        return "per adult"
    return "per person"


def describe_price(row: dict) -> str:
    if row["mode"] == "full":
        return f"{money(row['total'])} {unit_word(row)}, paid in full online"
    return (
        f"{money(row['total'])} {unit_word(row)}: {money(row['online'])} paid online and "
        f"{money(row['balance'])} paid at the resort in US dollars"
    )


def age_text(m: dict, noun: str = "unit") -> tuple[str, bool]:
    """Customer wording for who can come, and whether it is fully factual (no 'to be confirmed')."""
    age = min_age(m)
    if age is not None:
        return f"This day pass is for guests aged {age} and over. Guests under {age} can't be booked.", True
    if m["pricing_basis"] == "per_unit" and m["child_bookable"] != "no":
        cap = m.get("capacity_max")
        size = f" for up to {cap} guests" if cap else ""
        return (
            f"This is priced per {noun}{size}. The resort has not stated an age policy, so whether children and infants "
            "can be among the guests is to be confirmed with the resort.",
            False,
        )
    if m["child_bookable"] == "no" and "CHILD_PRICE_NOT_OBSERVED" in m["flags"]:
        return (
            "Only an adult rate is listed and the resort has not stated a child policy, so children can't be booked online yet. "
            "Infants: to be confirmed with the resort.",
            False,
        )
    if m["child_bookable"] == "no":
        return (
            "The resort lists a child rate but has not said which ages it covers, so children can't be booked online yet. "
            "Infants: to be confirmed with the resort.",
            False,
        )
    return (
        "One price per person is listed and the resort has not stated an age policy. "
        "Whether children and infants can join is to be confirmed with the resort.",
        False,
    )


# ---------------------------------------------------------------- chrome (adapted from the Stage 3 generator)
def resort_nav_html(groups: list[dict]) -> str:
    links = [("All resort day passes", HUB)] + [(g["display_name"], g["path"]) for g in groups]
    if shell is None:
        items = "".join(f'<a href="{escape(h)}">{escape(t)}</a>' for t, h in links)
        return f"""<header class="rfad-site-header" data-rfad-nav>
  <nav aria-label="Primary">
    <a class="rfad-site-brand" href="/">{escape(SITE)}<span>Resort day passes</span></a>
    <a href="/">Site home</a>{items}
  </nav>
</header>
"""
    desktop = "".join(
        f'\n        <a href="{escape(h)}" class="text-gray-600 hover:text-ocean-600 transition-colors">{escape(t)}</a>' for t, h in links
    )
    mobile = "".join(f'\n      <a href="{escape(h)}">{escape(t)}</a>' for t, h in links)
    return f"""<nav class="fixed top-0 left-0 right-0 z-50 bg-white/90 border-b border-ocean-100 shadow-sm" aria-label="Primary" data-rfad-nav>
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
    <div class="flex items-center justify-between h-12">
      <a href="/" class="flex items-center gap-2" aria-label="{escape(SITE)} — site home">
        <span class="font-display font-semibold text-ocean-800 text-base leading-tight">{escape(CFG['nav_brand'])}<br/><span class="text-[10px] font-body font-normal text-pr-500 tracking-widest uppercase">Resort day passes</span></span>
      </a>
      <div class="hidden lg:flex items-center gap-5 text-sm font-medium">
        <a href="/" class="text-gray-600 hover:text-ocean-600 transition-colors">Site home</a>{desktop}
      </div>
      <button type="button" class="lg:hidden p-2 rounded-lg text-gray-600 hover:bg-sand-50" id="menu-toggle" aria-label="Open menu" aria-expanded="false" aria-controls="mobile-menu">
        <svg class="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16"/></svg>
      </button>
    </div>
  </div>
  <div class="mobile-menu lg:hidden" id="mobile-menu" hidden>
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 flex flex-col gap-3 text-sm font-medium border-t border-ocean-50 bg-white">
      <a href="/">Site home</a>{mobile}
    </div>
  </div>
</nav>
"""


def resort_footer_html() -> str:
    if shell is None:
        return f"""<footer class="rfad-site-footer" data-rfad-footer>
  <div class="rfad-site-footer__inner">
    <div>
      <a class="rfad-site-footer__brand" href="/">{escape(SITE)}</a>
      <p>Resort day passes for cruise passengers calling at {escape(CFG['port_label'])}. You pay online when you book; your booking is confirmed only when we email you the official resort voucher.</p>
      <p><a href="mailto:{EMAIL}">{EMAIL}</a></p>
    </div>
    <div>
      <h2>Resort day passes</h2>
      <ul>
        <li><a href="{HUB}">All resort day passes</a></li>
        <li><a href="{site_path('/contact/')}">Contact</a></li>
        <li><a href="{site_path('/privacy/')}">Privacy</a></li>
        <li><a href="{site_path('/terms/')}">Terms</a></li>
      </ul>
    </div>
  </div>
  <p class="rfad-site-footer__legal">&copy; 2026 {escape(SITE)} · <a href="{APEX}/">{DOMAIN}</a> · {escape(TEST_BANNER)}</p>
</footer>
"""
    return f"""<footer class="bg-gray-900 text-gray-400 py-14" data-rfad-footer>
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
    <div class="grid sm:grid-cols-2 gap-10 mb-12">
      <div>
        <a href="/" class="font-display font-semibold text-white text-lg">{escape(SITE)}</a>
        <p class="mt-3 text-sm leading-relaxed">Resort day passes for cruise passengers calling at {escape(CFG['port_label'])}. You pay online when you book; your booking is confirmed only when we email you the official resort voucher.</p>
        <p class="mt-3 text-sm"><a href="mailto:{EMAIL}" class="hover:text-white transition-colors">{EMAIL}</a></p>
      </div>
      <div>
        <h2 class="text-white text-sm font-semibold uppercase tracking-wider mb-4">Resort day passes</h2>
        <ul class="space-y-2 text-sm">
          <li><a href="{HUB}" class="hover:text-white transition-colors">All resort day passes</a></li>
          <li><a href="{site_path('/contact/')}" class="hover:text-white transition-colors">Contact</a></li>
          <li><a href="{site_path('/privacy/')}" class="hover:text-white transition-colors">Privacy</a></li>
          <li><a href="{site_path('/terms/')}" class="hover:text-white transition-colors">Terms</a></li>
        </ul>
      </div>
    </div>
    <div class="border-t border-gray-800 pt-8 text-xs text-center sm:text-left">
      <p>&copy; 2026 {escape(SITE)} · <a href="{APEX}/" class="hover:text-white">{DOMAIN}</a> · {escape(TEST_BANNER)}</p>
    </div>
  </div>
</footer>
"""


def standalone_page(title: str, description: str, path: str, h1: str, lead: str, eyebrow: str,
                    main: str, groups: list[dict], schema: list[dict]) -> str:
    canonical = canonical_url(path)
    graph = json.dumps({"@context": "https://schema.org", "@graph": schema}, indent=2, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{escape(title)}</title>
  <meta name="description" content="{escape(description)}" />
  <meta name="robots" content="noindex, nofollow" />
  <link rel="canonical" href="{canonical}" />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:title" content="{escape(title)}" />
  <meta property="og:description" content="{escape(description)}" />
  <meta property="og:site_name" content="{escape(SITE)}" />
  <meta name="twitter:card" content="summary" />
  <script type="application/ld+json">
{graph}
  </script>
  <link rel="stylesheet" href="/rfad-seo/chrome.css" />
  <link rel="stylesheet" href="/rfad-seo/seo.css" />
</head>
<body>
{resort_nav_html(groups)}<div class="rfad-hero">
  <p class="rfad-hero__eyebrow">{escape(eyebrow)}</p>
  <h1>{escape(h1)}</h1>
  <p class="rfad-hero__lead">{escape(lead)}</p>
</div>
<main id="main-content">{main}</main>
{resort_footer_html()}</body>
</html>
"""


def assemble(title: str, description: str, path: str, page_id: str, h1: str, lead: str, eyebrow: str,
             main: str, groups: list[dict], schema: list[dict]) -> str:
    if shell is None:
        return standalone_page(title, description, path, h1, lead, eyebrow, main, groups, schema)
    hero = shell.hero_band(eyebrow=eyebrow, title_html=escape(h1), lead=escape(lead), image=None,
                           aria_label=h1, breadcrumb=None, css_only=True)
    og = "/images/__none__.jpg" if CFG.get("og_image_required") else None
    html = shell.page_shell(title, description, path, page_id, hero, main, og, None, None,
                            robots="noindex, nofollow", include_trust=False)
    tour_footer, tour_nav = shell.footer_html(), shell.nav_html()
    if html.count(tour_footer) != 1 or html.count(tour_nav) != 1:
        raise SystemExit("could not find the site navigation/footer to replace on a resort page")
    html = html.replace(tour_footer, resort_footer_html(), 1).replace(tour_nav, resort_nav_html(groups), 1)
    # No images and no third-party requests: drop og/twitter image, image preload and web-font lines.
    drop = ('property="og:image"', 'name="twitter:image"', 'rel="preload" as="image"', "fonts.googleapis.com", "fonts.gstatic.com")
    html = "\n".join(l for l in html.split("\n") if not any(d in l for d in drop))
    html = html.replace('content="summary_large_image"', 'content="summary"')
    # Site-wide JSON-LD replaced by page-only, safe types.
    block = re.search(r'  <script type="application/ld\+json">\n.*?\n  </script>\n', html, flags=re.S)
    graph = json.dumps({"@context": "https://schema.org", "@graph": schema}, indent=2, ensure_ascii=False)
    html = html[: block.start()] + f'  <script type="application/ld+json">\n{graph}\n  </script>\n' + html[block.end():]
    assets = '  <link rel="stylesheet" href="/rfad-seo/seo.css" />\n'
    if CFG.get("booking_panel"):
        assets = (
            '  <link rel="stylesheet" href="/rfad/css/resort.css" />\n' + assets
            + '  <script src="/rfad/js/resort-config.js" defer></script>\n  <script src="/rfad/js/resort-booking.js" defer></script>\n'
        )
    return html.replace("</head>", f"{assets}</head>", 1)


def web_page(title: str, description: str, path: str) -> dict:
    return {"@type": "WebPage", "name": title, "description": description, "url": canonical_url(path), "inLanguage": "en-GB"}


def breadcrumbs(items: list[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": canonical_url(p)} for i, (n, p) in enumerate(items)
        ],
    }


def faq_schema(faqs: list[dict]) -> list[dict]:
    factual = [f for f in faqs if f["factual"]]
    if not factual:
        return []
    return [{"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in factual]}]


def faq_html(faqs: list[dict], heading: str) -> str:
    items = []
    for f in faqs:
        answer = f'<span data-rfad-policy>{escape(f["a"])}</span>' if f.get("policy") else escape(f["a"])
        flag = "" if f["factual"] else ' <span class="rfad-flag" title="Not in FAQ schema: answer still to be confirmed">TBC</span>'
        items.append(f"""<details class="rfad-faq" data-rfad-faq-factual="{'yes' if f['factual'] else 'no'}">
        <summary>{escape(f['q'])}{flag}</summary>
        <p>{answer}</p>
      </details>""")
    return f"""<section class="rfad-section" id="faq" aria-labelledby="faq-h" data-rfad-shared>
      <h2 id="faq-h">{escape(heading)}</h2>
      {"".join(items)}
    </section>"""


def related_html(links: list[tuple[str, str]], label: str) -> str:
    lis = "".join(f'<li><a href="{escape(h)}">{escape(t)}</a></li>' for h, t in links)
    return f'<nav class="rfad-related" aria-label="{escape(label)}"><h2>{escape(label)}</h2><ul>{lis}</ul></nav>'


def reviewer_panel(title: str, rows: list[str]) -> str:
    lis = "".join(f"<li>{r}</li>" for r in rows)
    return f"""<aside class="rfad-reviewer" data-rfad-reviewer aria-label="Reviewer panel">
      <h2>Reviewer panel — preview only, removed before publication</h2>
      <p class="rfad-reviewer__sub">{escape(title)}</p>
      <ul>{lis}</ul>
    </aside>"""


# ---------------------------------------------------------------- booking panel (Stage 3 form, pinned products only)
def booking_form_html(p: dict) -> str:
    if p["minimum_age"] is not None:
        who, note = f"Adults ({p['minimum_age']}+)", f"This resort day pass is for guests aged {p['minimum_age']} and over."
    else:
        who, note = "Adults", "Children and infants can't be booked online for this resort yet."
    max_guests = min(10, p["max_guests_per_booking"])
    return f"""<div class="booking-panel" data-rfad-booking-panel>
      <form class="booking-form" id="rfad-booking-form" data-listing-id="{escape(p['listing_id'])}" data-payment-mode="{escape(p['payment_mode'])}" data-terms-verified="false" novalidate>
        <fieldset class="booking-fieldset">
          <legend>Date</legend>
          <label for="rfad-date">Day of your visit
            <input type="date" name="travelDate" id="rfad-date" required />
          </label>
          <p class="help">Please book at least {p['min_notice_days']} days before your visit.</p>
        </fieldset>
        <fieldset class="booking-fieldset">
          <legend>Guests</legend>
          <label for="rfad-adults">{escape(who)}
            <input type="number" name="adults" id="rfad-adults" min="1" max="{max_guests}" value="2" required />
          </label>
          <p class="help">{escape(note)} Online bookings are limited to {max_guests} guests.</p>
        </fieldset>
        <div class="booking-review" id="rfad-quote" aria-live="polite" hidden></div>
        <fieldset class="booking-fieldset">
          <legend>Lead guest</legend>
          <label for="rfad-name">Full name
            <input type="text" name="name" id="rfad-name" required minlength="2" maxlength="200" autocomplete="name" />
          </label>
          <label for="rfad-email">Email
            <input type="email" name="email" id="rfad-email" required autocomplete="email" />
          </label>
          <label for="rfad-phone">Mobile <span class="muted">(optional)</span>
            <input type="tel" name="phone" id="rfad-phone" autocomplete="tel" />
          </label>
        </fieldset>
        <label class="consent"><input type="checkbox" name="ackNotBooking" id="rfad-ack-booking" required /> <span data-rfad-policy>{escape(ACK_NOT_BOOKING)}</span></label>
        <p class="help rfad-terms-unverified" data-rfad-terms-unverified data-rfad-policy>{escape(TERMS_UNVERIFIED_NOTE)}</p>
        <p id="rfad-error" class="booking-error" hidden role="alert"></p>
        <div class="booking-actions">
          <a class="btn btn--outline" href="{HUB}">Back</a>
          <button type="submit" class="btn btn--solid rfad-pay" id="rfad-pay" disabled aria-disabled="true">Pay online (test mode)</button>
        </div>
      </form>
    </div>"""


# ---------------------------------------------------------------- pages
def build_group(content: dict, master: dict, records: dict, snap: dict | None) -> dict:
    g = dict(content)
    g["path"] = f"/resort-day-passes/{content['group']}" + ("/" if TRAILING else "")
    g["recs"] = []
    not_offered = content.get("not_offered", {})
    for lid in content["records"]:
        m = master[lid]
        rows, source = price_rows(lid, master, records, snap)
        noun = content.get("unit_nouns", {}).get(lid, "unit")
        if lid in content.get("unit_nouns", {}):
            cap = m["capacity_max"]
            for row in rows:
                if row["band"] == "unit":
                    row["unit_label"] = f"per {noun}" + (f" (up to {cap} guests)" if cap else "")
        if lid in content.get("per_adult", []):
            for row in rows:
                if row["band"] == "adult":
                    row["unit_label"] = "per adult"
        blocked = lid in not_offered
        g["recs"].append({"id": lid, "m": m, "rows": rows, "source": source,
                          "label": content.get("section_labels", {}).get(lid, "Day pass"),
                          "noun": noun,
                          "note": content.get("option_notes", {}).get(lid),
                          "seasons": season_windows(m),
                          "shown": m["record_status"] == "active",
                          "blocked": blocked,
                          "blocked_reason": not_offered.get(lid),
                          "sellable": is_sellable_record(m) and not blocked})
    shown = [r for r in g["recs"] if r["shown"]]
    if not shown:
        raise SystemExit(f"{content['group']}: no active record; Option 1 gives no page until approval")
    if not any(r["sellable"] for r in shown) and not_offered:
        raise SystemExit(f"{content['group']}: every active option is blocked; no page until one is clear (tier C)")
    sellable_rows = [row for r in shown if r["sellable"] for row in r["rows"] if row["bookable"]]
    g["from_row"] = min(sellable_rows, key=lambda x: x["total"]) if sellable_rows else None
    g["lead"] = next((r for r in shown if not r["blocked"]), shown[0])
    return g


def priced_ids(recs: list[dict]) -> list[str]:
    return [r["id"] for r in recs if r["shown"] and not r["blocked"]]


def unpriced_ids(recs: list[dict]) -> list[str]:
    return [r["id"] for r in recs if r["shown"] and r["blocked"]]


def unpriced_attr(recs: list[dict]) -> str:
    ids = unpriced_ids(recs)
    return f' data-rfad-unpriced="{" ".join(ids)}"' if ids else ""


def price_section(g: dict) -> str:
    blocks = []
    for r in g["recs"]:
        if not r["shown"]:
            continue
        head = f"<h3>{escape(r['label'])}</h3>" if len([x for x in g["recs"] if x["shown"]]) > 1 else ""
        note = f'<p class="rfad-option-note">{escape(r["note"])}</p>' if r["note"] else ""
        if r["blocked"]:
            blocks.append(f"""<div class="rfad-option" data-rfad-option-unpriced>{head}{note}
        <p><strong>Not offered online yet.</strong> {escape(r['blocked_reason'])} We show no price for this option.</p></div>""")
            continue
        if not r["sellable"]:
            blocks.append(f"""<div class="rfad-option" data-rfad-option="{r['id']}">{head}
        <p><strong>Not offered online yet.</strong> {escape(TBC)} We show no price here because the listing does not say clearly whether it is charged per person or per package.</p></div>""")
            continue
        trs = []
        for row in r["rows"]:
            if row["bookable"]:
                guest = {"adult": "Adult" if row["option"] == "Adult / Child" else "Per person", "unit": "Per unit"}.get(row["band"], row["band"].title())
                if row.get("unit_label"):
                    guest = row["unit_label"][0].upper() + row["unit_label"][1:]
                trs.append(
                    f"<tr><th scope=\"row\">{guest}</th><td>{money(row['total'])}</td><td>{money(row['online'])}</td>"
                    f"<td>{money(row['balance']) + ' (US dollars, paid to the resort)' if row['mode'] == 'deposit' else 'Nothing for the day pass'}</td></tr>"
                )
            else:
                trs.append(f"<tr><th scope=\"row\">{escape(row['band'].title())}</th><td colspan=\"3\">Can't be booked online yet: the resort hasn't stated the age range for this rate.</td></tr>")
        mode = r["rows"][0]["mode"]
        dates = season_sentence(r["seasons"]) if r["seasons"] else "no dated seasons are listed for this option."
        dates = (". " + dates) if r["seasons"] else "; " + dates
        blocks.append(f"""<div class="rfad-option" data-rfad-option="{r['id']}">{head}{note}
        <table class="rfad-table"><thead><tr><th scope="col">Guest</th><th scope="col">Total price</th><th scope="col">Paid online when you book</th><th scope="col">Paid at the resort</th></tr></thead>
        <tbody>{''.join(trs)}</tbody></table>
        {policy("p", ("Full payment online." if mode == "full" else "Deposit online, balance at the resort.") + " Prices are in US dollars and are for a single visit" + dates, "rfad-note")}</div>""")
    return f"""<section class="rfad-section" aria-labelledby="prices-h"><h2 id="prices-h">Prices and options</h2>{''.join(blocks)}</section>"""


def product_faqs(g: dict) -> list[dict]:
    shown = [r for r in g["recs"] if r["shown"]]
    price_parts = []
    for r in shown:
        label = f"The {r['label']} is " if len(shown) > 1 else ""
        if not r["sellable"]:
            price_parts.append(f"The {r['label']} isn't offered online yet.")
            continue
        for row in r["rows"]:
            if row["bookable"]:
                text = describe_price(row)
                lead_in = text if text.startswith("US$") else text[0].lower() + text[1:]
                price_parts.append((label + lead_in if label else text[0].upper() + text[1:]) + ".")
    age, age_factual = age_text(g["lead"]["m"], g["lead"]["noun"])
    faqs = [
        {"q": f"How much is the {g['display_name']} day pass?", "a": " ".join(price_parts), "factual": True},
        {"q": f"Who can be booked online for {g['display_name']}?", "a": age, "factual": age_factual, "policy": True},
    ]
    if details_compact():
        faqs.append(
            {
                "q": f"Are hours and the full facility list listed for {g['display_name']}?",
                "a": DETAILS_STILL,
                "factual": False,
                "policy": True,
            }
        )
    else:
        faqs += [
            {"q": f"What does the {g['display_name']} pass cover?", "a": TBC, "factual": False},
            {"q": f"When is {g['display_name']} open to day-pass guests?", "a": TBC, "factual": False},
            {"q": f"How do I get from the cruise pier to {g['display_name']}?", "a": TBC, "factual": False},
        ]
    faqs.append(
        {
            "q": f"Can I cancel my {g['display_name']} day pass if my ship's plans change?",
            "a": CANCEL_POLICY,
            "factual": True,
            "policy": True,
        }
    )
    faqs.append({"q": "Is my payment a booking confirmation?", "a": NOT_CONFIRMATION, "factual": True, "policy": True})
    return faqs + [dict(f) for f in g.get("faq_extra", [])]


def reviewer_rows_for(g: dict, extra: list[str]) -> list[str]:
    out = []
    for r in g["recs"]:
        m = r["m"]
        if not r["shown"]:
            status = "DRAFT pending owner approval — hidden from this page"
        elif r["blocked"]:
            status = "active but BLOCKED by record data (rollout plan) — shown as 'not offered online yet', no price"
        else:
            status = m["record_status"]
        bits = [
            f"<strong>{r['id']}</strong> {escape(m['product_name'])} — {escape(status)}; dev/test eligible: {m['dev_test_eligible']}; publication_ready: {m['publication_ready']}",
            f"Price source: {escape(r['source'])}",
        ]
        if r["seasons"]:
            bits.append(f"Season (catalogue): {escape(m['seasons'])}")
        if m["weekday_weekend_restriction"]:
            bits.append(f"Weekday/weekend rule (catalogue): {escape(m['weekday_weekend_restriction'])}")
        if m["pricing_missing"]:
            bits.append(f"Pricing missing: {escape(m['pricing_missing'])}")
        if m["publication_missing"]:
            bits.append(f"Missing before publication: {escape(m['publication_missing'])}")
        flags = [f.strip() for f in m["flags"].split(";") if f.strip()]
        labels = [FLAG_LABELS.get(f) for f in flags if f not in SKIP_FLAGS and FLAG_LABELS.get(f)]
        other = [f for f in flags if f not in SKIP_FLAGS and f not in FLAG_LABELS]
        if labels:
            bits.append("Flags: " + escape(" ".join(labels)))
        if other:
            bits.append("Other flags: " + escape(", ".join(other)))
        if m["teaser"]:
            bits.append("Supplier card teaser exists but is unverified: not used in the copy (see report).")
        bits.append("Real dates: none verified (synthetic test range only).")
        if m["alias_listing_ids"]:
            bits.append(f"Alias (no page): {escape(m['alias_listing_ids'])}")
        out.append("<br/>".join(bits))
    return out + extra


def product_page(g: dict, groups: list[dict], snap: dict | None) -> str:
    port = CFG["port_label"]
    path = g["path"]
    faqs = product_faqs(g)
    lead = g["lead"]
    age, _ = age_text(lead["m"], lead["noun"])
    mode_rows = [row for r in g["recs"] if r["shown"] and r["sellable"] for row in r["rows"] if row["bookable"]]
    modes = {row["mode"] for row in mode_rows}
    pay_blocks = []
    if "full" in modes:
        pay_blocks.append(policy("p", PAY_FULL))
    if "deposit" in modes:
        pay_blocks.append(policy("p", PAY_DEPOSIT))
        if not details_compact():
            pay_blocks.append(policy("p", PAY_DEPOSIT_METHOD, "rfad-muted"))
    glance = [
        ("Port", escape(", ".join(CFG.get("ports_listed", {}).get(g["group"], [port])))),
        ("From", escape(describe_price(g["from_row"])) if g["from_row"] else "Not offered online yet"),
    ]
    dated = [r for r in g["recs"] if r["shown"] and r["sellable"] and r["seasons"]]
    if dated:
        multi = len([r for r in g["recs"] if r["shown"]]) > 1
        glance.append(("Valid dates", escape(" ".join((f"{r['label']}: " if multi else "") + season_sentence(r["seasons"]) for r in dated))))
    glance.append(("Who can book online", escape(age)))
    if details_compact():
        glance.append(("Other details", escape(DETAILS_STILL)))
    else:
        glance += [
            ("Opening hours", escape(TBC)),
            ("What's covered", escape(TBC)),
            ("Getting there from the ship", escape(TBC)),
        ]
    factual_glance = {"Port", "From", "Valid dates"}
    dl = "".join(
        f"<div><dt>{k}</dt><dd>{v if k in factual_glance else f'<span data-rfad-policy>{v}</span>'}</dd></div>"
        for k, v in glance
    )
    siblings = [(o["path"], f"{o['display_name']} day pass") for o in groups if o["group"] != g["group"]]
    links = [(HUB, f"All {port} resort day passes")] + siblings + [tuple(x) for x in CFG["tour_links"]] + [
        (CFG["hub_guide_url"], "Caribbean resort day passes by port")]
    pinned = snap is not None and any(p["listing_id"] == lead["id"] for p in snap["products"]) and CFG.get("booking_panel")
    if pinned:
        sp = next(p for p in snap["products"] if p["listing_id"] == lead["id"])
        booking = f"""<section class="rfad-section" aria-labelledby="book-h" data-rfad-shared><h2 id="book-h">Book (test mode)</h2>
      <p data-rfad-policy>Choose your date and number of guests to see the exact amount for your group. After a quote, Pay online (test mode) opens a local Stripe stub — no real payment is taken.</p>
      {booking_form_html(sp)}</section>"""
        booking_note = f"Booking panel: Stage 3 form, test mode, local Worker only (localhost:8796); product {lead['id']} is in the pinned snapshot."
    elif CFG.get("booking_state") == "unavailable_in_preview":
        booking = f"""<section class="rfad-section" aria-labelledby="book-h"><h2 id="book-h">Booking</h2>
      {policy("p", BOOKING_UNAVAILABLE.format(name=g['display_name']), "rfad-booking-off")}</section>"""
        booking = booking.replace('class="rfad-booking-off" data-rfad-policy', 'class="rfad-booking-off" data-rfad-policy data-rfad-booking-unavailable', 1)
        booking_note = "Booking panel: NOT shown — product is not in the resort Worker's pinned snapshot or storefront registry; the page shows the 'online booking not yet available in this preview' state (no technical change made)."
    else:
        booking = f"""<section class="rfad-section" aria-labelledby="book-h"><h2 id="book-h">Booking</h2>
      <p>Online booking for {escape(g['display_name'])} isn't open yet. When it opens, you will pay through this page and receive the official resort voucher by email.</p></section>"""
        booking_note = "Booking panel: NOT shown — product is not in the resort Worker's pinned snapshot or storefront registry (blocker; no technical change made)."
    tbc_faqs = [f["q"] for f in faqs if not f["factual"]]
    extra = [
        booking_note,
        "FAQ answers marked TBC (excluded from FAQPage schema): " + escape("; ".join(tbc_faqs)),
        f"Canonical (future): {escape(canonical_url(path))} — owner site {DOMAIN}. noindex,nofollow; not in sitemap; not linked from live pages.",
        f"Central copy: content/resort-seo/products/{g['group']}.json (sha256 {g['content_sha'][:12]}…).",
    ]
    extra += [escape(n) for n in g.get("reviewer_notes", [])]
    if g["group"] in CFG.get("falmouth_link_only", []):
        extra.append("Falmouth links only (owner decision 1): neutral link proposed as P-change; no Falmouth guidance on this page.")
    intro = "".join(f"<p>{escape(p)}</p>" for p in g["intro"])
    planning = "".join(f"<p>{escape(p)}</p>" for p in g["planning"])
    stated = g.get("supplier_stated") or []
    stated_html = ""
    if stated:
        lis = "".join(f"<li>{escape(s)}</li>" for s in stated)
        stated_html = f"""<section class="rfad-section" aria-labelledby="stated-h" data-rfad-supplier-fact data-rfad-shared>
    <h2 id="stated-h">What the supplier card lists</h2>
    <p data-rfad-policy>These points come from the saved Resort for a Day destination listing card. They are not a full brochure.</p>
    <ul class="rfad-stated">{lis}</ul>
  </section>"""
    main = f"""
<div class="rfad-main" data-rfad-page="product" data-rfad-site="{CFG['site_key']}" data-rfad-records="{' '.join(priced_ids(g['recs']))}"{unpriced_attr(g['recs'])}>
  {banner_html()}
  {breadcrumb_html([('Home', '/'), ('Resort day passes', HUB), (g['display_name'], None)])}
  <section class="rfad-section rfad-intro">{intro}</section>
  <section class="rfad-section" aria-labelledby="glance-h"><h2 id="glance-h">At a glance</h2><dl class="rfad-glance">{dl}</dl></section>
  {price_section(g)}
  <section class="rfad-section" aria-labelledby="pay-h"><h2 id="pay-h">How payment works</h2>
    {''.join(pay_blocks)}
    {policy('p', NOT_CONFIRMATION, 'rfad-not-confirmation')}
  </section>
  <section class="rfad-section" aria-labelledby="cancel-h"><h2 id="cancel-h">Cancellation and missed port</h2>
    {policy("p", CANCEL_POLICY)}
    {policy("p", POLICY_OPS_NOTE, "rfad-muted")}
  </section>
  <section class="rfad-section" aria-labelledby="voucher-h"><h2 id="voucher-h">Official voucher</h2>
    {policy("p", VOUCHER_POLICY)}
  </section>
  <section class="rfad-section" aria-labelledby="age-h"><h2 id="age-h">Age rules</h2>{policy("p", age)}</section>
  {stated_html}
  {"" if details_compact() or stated else f'''<section class="rfad-section" aria-labelledby="inc-h"><h2 id="inc-h">What the pass covers</h2>
    {policy("p", TBC + " We only list facilities and inclusions after the resort has sent them to us, so this section is deliberately empty for now.")}
  </section>'''}
  {f'''<section class="rfad-section" aria-labelledby="tbc-h"><h2 id="tbc-h">Details still to be confirmed</h2>
    {policy("p", DETAILS_STILL)}
  </section>''' if details_compact() else ""}
  <section class="rfad-section" aria-labelledby="plan-h"><h2 id="plan-h">Planning your cruise day</h2>{planning}</section>
  {booking}
  {faq_html(faqs, f"{g['display_name']} day pass: questions")}
  {related_html(links, f'More for your {port} port day')}
  {reviewer_panel(g['display_name'], reviewer_rows_for(g, extra))}
</div>
"""
    schema = [web_page(g["title"], g["meta_description"], path),
              breadcrumbs([("Home", "/"), ("Resort day passes", HUB), (g["display_name"], path)])] + faq_schema(faqs)
    return assemble(g["title"], g["meta_description"], path, f"resort-{g['group']}", g["h1"], g["hero_lead"],
                    f"Resort day pass · {port} · test preview", main, groups, schema)


def short_missing(g: dict) -> str:
    seen: list[str] = []
    for r in g["recs"]:
        if not r["shown"]:
            continue
        for item in r["m"]["publication_missing"].split(";"):
            s = MISSING_SHORT.get(item.strip())
            if s and s not in seen:
                seen.append(s)
        if r["m"]["pricing_missing"] and "price basis" not in seen:
            seen.append("price basis")
    return ", ".join(seen)


def collection_page(site: dict, groups: list[dict]) -> str:
    port = CFG["port_label"]
    rows = []
    for g in groups:
        for r in g["recs"]:
            if not r["shown"]:
                continue
            age, _ = age_text(r["m"], r["noun"])
            label = g["display_name"] + (f" — {r['label']}" if len([x for x in g["recs"] if x["shown"]]) > 1 else "")
            if r["blocked"]:
                rows.append(f"<tr><th scope=\"row\"><a href=\"{g['path']}\">{escape(label)}</a></th><td>{escape(r['label'])}</td><td colspan=\"3\">Not offered online yet</td><td>{escape(age)}</td><td>{escape(short_missing(g))}</td></tr>")
                continue
            if not r["sellable"]:
                rows.append(f"<tr><th scope=\"row\"><a href=\"{g['path']}\">{escape(label)}</a></th><td>Package (price basis unresolved)</td><td colspan=\"3\">Not offered online yet</td><td>{escape(age)}</td><td>{escape(short_missing(g))}</td></tr>")
                continue
            row = min((x for x in r["rows"] if x["bookable"]), key=lambda x: x["total"])
            kind = "Day pass" if r["label"] == "Day pass" else r["label"]
            when = f"; {season_short(r['seasons'])}" if r["seasons"] else ""
            rows.append(
                f"<tr><th scope=\"row\"><a href=\"{g['path']}\">{escape(label)}</a></th><td>{escape(kind)} ({unit_word(row)}{escape(when)})</td>"
                f"<td>{'Full payment online' if row['mode'] == 'full' else 'Deposit online, balance at the resort'}</td>"
                f"<td>{money(row['total'])}</td><td>{money(row['online'])}</td>"
                f"<td>{escape(age)}</td><td>{escape(short_missing(g))}</td></tr>"
            )
    table = f"""<div class="rfad-table-wrap"><table class="rfad-table rfad-compare">
      <thead><tr><th scope="col">Resort</th><th scope="col">Type</th><th scope="col">How you pay</th><th scope="col">From (total)</th><th scope="col">Paid online</th><th scope="col">Age rules</th><th scope="col">Still to be confirmed</th></tr></thead>
      <tbody>{''.join(rows)}</tbody></table></div>"""
    cards = "".join(
        f"""<li class="rfad-card"><a class="rfad-card__link" href="{g['path']}" data-rfad-card="{g['group']}">
        <strong class="rfad-card__title">{escape(g['display_name'])}</strong>
        <span class="rfad-card__meta">{escape(describe_price(g['from_row']) if g['from_row'] else 'Not offered online yet')}</span>
        <span class="rfad-card__cta">View day pass details <span aria-hidden="true">→</span></span></a></li>"""
        for g in groups
    )
    pay_lines = []
    for g in groups:
        for r in g["recs"]:
            if r["shown"] and r["sellable"]:
                row = min((x for x in r["rows"] if x["bookable"]), key=lambda x: x["total"])
                name = g["display_name"] + (f" {r['label']}" if r["label"] != "Day pass" else "")
                pay_lines.append(f"{name}: {'paid in full online' if row['mode'] == 'full' else 'deposit online, balance in US dollars at the resort'}.")
    age_lines = []
    age_factual = True
    for g in groups:
        a, f = age_text(g["lead"]["m"], g["lead"]["noun"])
        age_factual &= f
        age_lines.append(f"{g['display_name']}: {a}")
    faqs = [
        {"q": f"How do I pay for a {port} resort day pass?", "a": " ".join(pay_lines), "factual": True},
        {"q": "Can children use these passes?", "a": " ".join(age_lines), "factual": age_factual},
        {
            "q": "What if my ship misses the port or I need to cancel?",
            "a": CANCEL_POLICY,
            "factual": True,
            "policy": True,
        },
        {"q": "Is my payment a booking confirmation?", "a": NOT_CONFIRMATION, "factual": True, "policy": True},
    ]
    if details_compact():
        faqs.append(
            {
                "q": "Are opening hours and facilities listed yet?",
                "a": DETAILS_STILL,
                "factual": False,
                "policy": True,
            }
        )
    else:
        faqs.append({"q": "Are opening hours and facilities listed?", "a": TBC, "factual": False})
    faqs += [dict(f) for f in site.get("faq_extra", [])]
    intro = "".join(f"<p>{escape(p)}</p>" for p in site["intro"])
    planning = "".join(f"<p>{escape(p)}</p>" for p in site["planning"])
    links = [(g["path"], f"{g['display_name']} day pass") for g in groups] + [tuple(x) for x in CFG["tour_links"]] + [
        (CFG["hub_guide_url"], "Caribbean resort day passes by port")]
    all_recs = [r for g in groups for r in g["recs"]]
    extra = [
        f"Records on this page: {escape(', '.join(priced_ids(all_recs)))}; "
        + (f"shown without price (blocked): {escape(', '.join(unpriced_ids(all_recs)))}; " if unpriced_ids(all_recs) else "")
        + f"hidden drafts: {escape(', '.join(r['id'] for r in all_recs if not r['shown']) or 'none')}.",
        "Prices: " + escape("; ".join(sorted({r['source'] for r in all_recs if r['shown']}))),
        "FAQ answers marked TBC are excluded from FAQPage schema.",
        f"Canonical (future): {escape(canonical_url(HUB))}. noindex,nofollow; not in sitemap; not linked from live pages (see P-changes in the report).",
        f"Central copy: content/resort-seo/sites/{CFG['site_key']}.json (sha256 {site['content_sha'][:12]}…).",
    ]
    extra += [escape(n) for n in site.get("reviewer_notes", [])]
    main = f"""
<div class="rfad-main" data-rfad-page="collection" data-rfad-site="{CFG['site_key']}" data-rfad-records="{' '.join(priced_ids(all_recs))}"{unpriced_attr(all_recs)}>
  {banner_html()}
  {breadcrumb_html([('Home', '/'), ('Resort day passes', None)])}
  <section class="rfad-section rfad-intro">{intro}</section>
  <section class="rfad-section" aria-labelledby="compare-h"><h2 id="compare-h">Compare {escape(port)} resort day passes</h2>{table}
    {policy("p", "Totals are per adult, per person or per unit as shown on each resort page, in US dollars.", "rfad-note")}</section>
  <section class="rfad-section" aria-labelledby="cards-h"><h2 id="cards-h">Resort day pass pages</h2><ul class="rfad-cards">{cards}</ul></section>
  <section class="rfad-section" aria-labelledby="how-h"><h2 id="how-h">How booking works</h2>
    {policy('p', NOT_CONFIRMATION, 'rfad-not-confirmation')}
    {policy('p', VOUCHER_POLICY)}
  </section>
  <section class="rfad-section" aria-labelledby="cancel-h"><h2 id="cancel-h">Cancellation and missed port</h2>
    {policy("p", CANCEL_POLICY)}
    {policy("p", POLICY_OPS_NOTE, "rfad-muted")}
  </section>
  <section class="rfad-section" aria-labelledby="plan-h"><h2 id="plan-h">Planning around your ship</h2>{planning}</section>
  {faq_html(faqs, f"{port} resort day passes: questions")}
  {related_html(links, f'Plan your {port} port day')}
  {reviewer_panel(f'{port} collection page', extra)}
</div>
"""
    schema = [web_page(site["title"], site["meta_description"], HUB), breadcrumbs([("Home", "/"), ("Resort day passes", HUB)])] + faq_schema(faqs)
    return assemble(site["title"], site["meta_description"], HUB, "resort-collection", site["h1"], site["hero_lead"],
                    f"Resort day passes · {port} · test preview", main, groups, schema)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=HERE / "site.json")
    ap.add_argument("--out", type=Path, default=Path(CFG["out_dir"]).expanduser())
    args = ap.parse_args()
    out: Path = args.out.resolve()
    if ROOT == out or ROOT in out.parents:
        raise SystemExit(f"refusing to write inside the repository: {out}")
    master, records = load_catalogue()
    snap = load_snapshot()
    site_file = CONTENT / "sites" / f"{CFG['site_key']}.json"
    site = json.loads(site_file.read_text(encoding="utf-8"))
    site["content_sha"] = sha256_file(site_file)
    groups = []
    for slug in site["groups"]:
        f = CONTENT / "products" / f"{slug}.json"
        c = json.loads(f.read_text(encoding="utf-8"))
        if c["site"] != CFG["site_key"]:
            raise SystemExit(f"{slug} belongs to {c['site']}, not {CFG['site_key']}: other sites may only link to it")
        c["content_sha"] = sha256_file(f)
        for lid in c["records"]:
            if master[lid]["publication_ready"] != "no":
                raise SystemExit(f"{lid} is publication_ready; this generator builds previews only")
        groups.append(build_group(c, master, records, snap))
    root = out / "resort-day-passes"
    if root.exists():
        shutil.rmtree(root)
    pages = {HUB: collection_page(site, groups)}
    for g in groups:
        pages[g["path"]] = product_page(g, groups, snap)
    for path, html in pages.items():
        target = out / path.strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
    manifest = {
        "site": CFG["site_key"], "domain": DOMAIN, "pages": sorted(pages),
        "inputs": {
            "master-catalogue.csv": sha256_file(CATALOGUE / "master-catalogue.csv"),
            "booking-records.json": sha256_file(CATALOGUE / "booking-records.json"),
            "snapshot": snap["snapshot_sha256"] if snap else None,
            "content": {g["group"]: g["content_sha"] for g in groups} | {f"site:{CFG['site_key']}": site["content_sha"]},
        },
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(pages)} preview pages under {root}")


if __name__ == "__main__":
    main()
