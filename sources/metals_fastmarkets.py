"""Fastmarkets — pricing notices for metals and battery raw materials.

Discovery: the pricing-notice category of fastmarkets.com/insights (server
rendered, ten notices a page; the four newest pages are read). The notices
are public without a login. robots.txt names crawlers it bars and leaves
every other agent free of all but the site search (/*?s=), which is not used.

Fastmarkets is a price-reporting agency: its assessments settle physical
contracts and exchange futures for steel, scrap, aluminium premiums, copper
concentrates, lithium, cobalt and rare earths. A pricing notice is how it
changes them. Kept: consultations and proposals to amend a methodology or a
specification, decisions on them, launches and discontinuations of prices.
Dropped: notices that change no rule (delayed publication, corrections,
holiday schedules) and the notices for its agriculture and forest-products
prices, which belong to other monitors. Prices themselves are behind the
subscription and are not read.
"""
from __future__ import annotations

import re
from datetime import datetime

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify
from sources.metals_common import REGION, METALS  # noqa: F401
from sources.metals_common_eu import page_text, soup_of

INSTITUTION = "Fastmarkets (price-reporting agency)"
DOCUMENT_TYPE = "MARKET_OPERATOR"

LISTING = "https://www.fastmarkets.com/insights/category/pricing-notice/"
PAGES = 4

# Products Fastmarkets prices that the shared vocabulary does not name.
_PRODUCTS = re.compile(
    r"\b(ferrous|billet|rebar|wire rod|slab|coil|hrc|crc|hdg|plate|ore|pellets?|coking coal|"
    r"met(?:allurgical)? coke|alloys?|concentrates?|cathodes?|blister|premiums?|warrants?|"
    r"neodymium|praseodymium|dysprosium|terbium|ndpr|black mass|spodumene|carbonate|hydroxide|"
    r"lipf6|hexafluorophosphate|selenium|bismuth|indium|tellurium|cadmium|minor metals|"
    r"base metals|noble alloys|battery)\b", re.I)
_OTHER_SECTORS = re.compile(
    r"\b(soy\w*|palm|grains?|corn|wheat|oilseeds?|vegetable oils?|coconut|tallow|meals?|biofuels?|"
    r"biodiesel|ethanol|lumber|pulp|paper|packaging|containerboard|wood|timber|panels?|hides?|"
    r"hemp|cannabinoids?|sugar|animal fats?|used cooking oil|uco|feedstocks?|tissue|"
    r"recovered paper|nonwovens|fluff)\b", re.I)
_NO_RULE = re.compile(
    r"\b(delayed? publication|early publication|delay in|correction|corrected|holiday schedule|"
    r"publication schedule|pricing schedule|reminder)\b", re.I)


def _wanted(title: str) -> bool:
    if _NO_RULE.search(title) or _OTHER_SECTORS.search(title):
        return False
    return bool(METALS.search(title) or _PRODUCTS.search(title))


def _day(raw: str) -> str | None:
    try:
        return datetime.strptime(" ".join(raw.split()), "%B %d, %Y").date().isoformat()
    except ValueError:
        return None


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(1, PAGES + 1):
        url = LISTING if page == 1 else f"{LISTING}page/{page}/"
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if page == 1:
                raise
            break
        for promo in soup_of(r).select("div.PagePromoB"):
            a = promo.select_one(".PagePromo-title a[href]")
            if not a:
                continue
            seen += 1
            title = " ".join(a.get_text(" ", strip=True).split())
            title = re.sub(r":\s*pricing notice\s*$", "", title, flags=re.I)
            if not title or not _wanted(title):
                continue
            when = promo.select_one(".PagePromo-date")
            sid = f"metals-fastmarkets-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            found.setdefault(sid, Candidate(
                sid, title, _day(when.get_text(" ", strip=True)) if when else None, a["href"]))
    if not seen:
        raise CollectorError("Fastmarkets pricing-notice listing carried no notices: markup changed")
    if not found:
        raise QuietRun("No metals methodology notice among the newest Fastmarkets pricing notices",
                       seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return page_text(session, candidate, selectors=(".RichTextArticleBody", "main"), minimum=200)
