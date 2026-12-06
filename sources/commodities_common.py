"""Shared vocabulary and helpers for the cross-commodity adapters (cmdty_*).

These adapters read financial regulators and exchanges whose publications may
concern oil, metals or agricultural products alike. They all send
REGION = "COMMODITIES"; the server routes each document to the oil, metals or
agriculture monitor.

Same idea as sources/us_common.py. The monitor carries RULE CHANGES for
commodity derivative markets: position limits and position reporting, margin
and clearing rules, contract specifications, delivery and warehousing rules,
benchmark methodology, price-limit and trading-halt rules, commodity-specific
market-abuse rules, new and delisted contracts. It does not carry the news
flow of the bodies it reads. Two filters enforce that. This module is the
first, applied to titles (and, where a listing gives one, a summary) before
anything is fetched. The second is TRACK's own significance gate, which reads
the document.

Two entry points, because the sources are of two kinds:

  title_in_scope(text)   for regulators, whose listings are mostly about
                         securities, funds and crypto: the text must name a
                         commodity or an unmistakably commodity-market rule.
  notice_in_scope(text)  for derivatives exchanges, where every notice is
                         about a contract: a commodity name OR rule vocabulary
                         is enough, provided the notice is not about a
                         financial, power, gas or carbon product.

Power, gas and carbon are excluded on purpose: other adapters cover them.

The module also holds three small helpers shared by several adapters: RSS
item parsing, PDF/HTML document reading, and the ICE notices search.
"""
from __future__ import annotations

import html
import re
from datetime import datetime
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)

REGION = "COMMODITIES"

# Names of regulators, statutes and registration categories contain the word
# "commodity" without saying anything about commodities. They are removed
# before matching, or every CFTC title and abstract would pass.
_BOILERPLATE = re.compile(
    r"commodity futures trading commission|commodity exchange act|"
    r"commodity pool operators?|commodity pools?|commodity trading advis[oe]rs?|"
    r"retail commodity transactions?|securities and commodit\w+ authority|"
    r"commodity futures modernization act", re.I)

# Oil, metals and agricultural products, and the words that name them as a class.
PRODUCTS = re.compile(
    r"\b(commodit(?:y|ies)|agricultur\w*|softs|grains?|oilseeds?|livestock|"
    r"base metals?|precious metals?|non-ferrous|ferrous|metals?|bullion|"
    # oil and refined products
    r"crude|brent|wti|west texas|dubai crude|murban|oman crude|petroleum|"
    r"oil (?:futures|options|contracts?|products?|markets?)|oil|"
    r"gasoil|gas ?oil|diesel|gasoline|rbob|heating oil|fuel oil|bunker|jet fuel|"
    r"kerosene|naphtha|refined products?|bitumen|lsfo|propane|butane|lpg|"
    r"ethanol|biodiesel|biofuels?|"
    # metals
    r"copper|alumini?um|alumina|nickel|zinc|tin|steel|iron ore|rebar|wire rod|"
    r"hot[- ]rolled|stainless|scrap|gold|silver|platinum|palladium|lithium|cobalt|"
    r"molybdenum|manganese|polysilicon|industrial silicon|rare earths?|lead (?:futures|options|contracts?)|"
    # agriculture
    r"wheat|corn|maize|soybeans?|soyabeans?|soy|canola|rapeseed|colza|palm oil|"
    r"sunflower|sugar|coffee|cocoa|cotton|cattle|hogs?|pork|dairy|milk|butter|cheese|"
    r"rice|oats|barley|lumber|timber|orange juice|fcoj|rubber|wood ?pulp|pulp|"
    r"fertili[sz]ers?|urea|potato(?:es)?|eggs?|jujube|peanuts?)\b", re.I)

# Rule vocabulary that belongs to commodity derivative markets and to little
# else. Enough on its own for a regulator title.
COMMODITY_RULES = re.compile(
    r"\b(position limits?|position reporting|position management|"
    r"position accountability|accountability levels?|speculative limits?|"
    r"spot[- ]month|large trader report\w*|commitments? of traders|"
    r"bona fide hedg\w*|hedg(?:e|ing) exemptions?|ancillary activit\w*|"
    r"physical(?:ly)?[- ](?:settled|delivered|commodit\w+)|"
    r"delivery (?:points?|locations?|procedures?|rules?|specifications?|months?|terms)|"
    r"deliverable (?:grades?|supply|brands?)|warehous\w*|warrants?|load[- ]?out|"
    r"storage rates?|shipping certificates?|approved brands?|good delivery|"
    r"commodity derivatives?|commodity benchmarks?|commodity markets?|"
    r"price reporting agenc\w+|\bREMIT\b)\b", re.I)

# Rule vocabulary of any derivatives exchange. Enough on an exchange notice,
# where the subject is always a contract, but far too wide for a regulator.
EXCHANGE_RULES = re.compile(
    r"\b(margins?|margining|collateral|clearing rules?|clearing|settlement price\w*|"
    r"settlement procedures?|final settlement|price limits?|daily limits?|"
    r"price fluctuation|circuit breakers?|trading halts?|trading limits?|"
    r"contract specifications?|contract terms|contract rules?|rule amendments?|"
    r"amendments? to (?:the )?(?:rules?|chapter|regulations?|contract)|"
    r"revision of|revised rules?|rules? framework|rulebook|rules? \d[\d.]*|chapter \d+|"
    r"rule amendments?|amendments?|terms and conditions|advisory notices?|"
    r"futures (?:and options? )?contracts?|options? contracts?|detailed rules|"
    r"(?:trading|delivery|clearing|settlement|risk management|hedging) rules|"
    r"new (?:futures|options|contracts?|products?)|listing of|list(?:ing)? and trad\w*|"
    r"launch\w*|delist\w*|de-list\w*|expiry|expiration|last trading day|"
    r"block trad\w*|exchange for (?:physical|related)|\bEFPs?\b|\bEFRPs?\b|"
    r"minimum (?:price|tick|block)|tick size|lot size|contract size|"
    r"benchmark|methodolog\w*|assessment|index methodology|"
    r"seeking public comments?|consultation|market risk)\b", re.I)

# Products other adapters cover (power, gas, carbon) or that are not
# commodities at all (equity, rates, crypto, FX, event contracts). A text that
# names one of these and no oil, metal or agricultural product is out.
NOT_OURS = re.compile(
    r"\b(electricit\w+|power|natural gas|\bgas\b(?! ?oil)|\blng\b|\bttf\b|\bnbp\b|"
    r"henry hub|utility markets?|emissions?|carbon|allowances?|\beua\b|\bcorsia\b|"
    r"renewable energy certificates?|guarantees? of origin|"
    r"equit(?:y|ies)|single stock|stocks?|shares?|bonds?|treasur\w+|gilts?|"
    r"interest rates?|\bsofr\b|\bsonia\b|euribor|\bestr\b|swaptions?|credit default|"
    r"municipal|yield|\bmsci\b|\bftse\b|\bnyse\b|russell|equity index|stock index|"
    r"index futures|crypto\w*|bitcoin|ether(?:eum)?|digital assets?|tokens?|"
    r"tokenis\w+|tokeniz\w+|stablecoins?|perpetual\w*|"
    r"\bfx\b|currenc(?:y|ies)|foreign exchange|"
    r"event contracts?|prediction markets?|sports?|elections?|gaming|freight|scfis|"
    r"mortgage\w*|economic indicators?|securities|overnight rate|rate indexed|"
    r"nikkei|e-mini|e-nano|dividends?|dollar index|usdx|okx|"
    r"wind|solar|weather|henry|baseload|peakload|base contracts?|"
    r"rental index|compute|gpu)\b",
    re.I)

# Never a rule change, whatever else the title says: people, ceremonies,
# housekeeping, and enforcement against named firms and individuals.
NOISE = re.compile(
    r"\b(appoint\w*|reappoint\w*|elects?|elected|names |named |welcomes|retire\w*|"
    r"joins|departs?|departure|sworn in|nominat\w*|vacanc\w*|careers?|recruit\w*|"
    r"speech|remarks|keynote|testimony|statement of|statement by|"
    r"dissent\w*|concurr\w*|interview|podcast|video|webinar|conference|roundtable|"
    r"seminar|workshop|training|forum|summit|newsletter|annual report|"
    r"celebrat\w*|anniversary|award\w*|scholarship|whistleblower|"
    # enforcement against firms and individuals
    r"(?:cftc|fca|sec|doj|commission) charges|charged with|sanctioned|"
    r"sanctions (?:\w+ )?(?:individuals?|firms?|traders?|brokers?|compan\w+)|fines|fined|penalt\w+|"
    r"orders? .{0,80} to pay|to pay \$|settles?|settlement with|fraud\w*|ponzi|"
    r"scam\w*|misappropriat\w*|spoofing|sentenced|convicted|guilty|pleads?|"
    r"indict\w*|lawsuit|sues|sued|complaint|judgment|court|disciplinary|"
    r"self-regulation information|unregistered|red list|"
    # housekeeping
    r"holiday|trading schedule|trading calendar|trading hours over|christmas|"
    r"new year|reminder|fee schedule|fee caps?|fee waivers?|fee discounts?|fee incentive|"
    r"(?:member|transaction|exchange|clearing) fees?|rebates?|icymi|\bmou\b|"
    r"memorandum of understanding|"
    r"(?:incentive|development|liquidity|rebate|discount|waiver|broker|participant|"
    r"options|portfolio|growth) program\w*|market maker\w*|liquidity provider\w*|"
    r"reply form|response form|application form|call for candidates|"
    r"call for expressions? of interest|compliance table|"
    r"membership|rehearsal|mock trading|opening times?|open time|delayed open\w*|exam|"
    r"system (?:upgrade|maintenance|test\w*)|"
    r"disaster recovery|connectivity|"
    r"information collection|paperwork reduction|privacy act|sunshine act|"
    r"system of records|advisory committee|freedom of information|official seal)\b",
    re.I)


def _clean(text: str) -> str:
    return _BOILERPLATE.sub(" ", text or "")


def names_product(text: str) -> bool:
    """True when the text names an oil, metal or agricultural product."""
    return bool(PRODUCTS.search(_clean(text)))


def not_ours(text: str) -> bool:
    """True when the text is about power, gas, carbon or a financial product
    and names no oil, metal or agricultural product alongside it."""
    t = _clean(text)
    return bool(NOT_OURS.search(t)) and not PRODUCTS.search(t)


def title_in_scope(text: str) -> bool:
    """Regulator filter: a commodity or a commodity-market rule must be named."""
    t = _clean(text)
    if NOISE.search(t):
        return False
    if COMMODITY_RULES.search(t):
        return not (NOT_OURS.search(t) and not PRODUCTS.search(t))
    return bool(PRODUCTS.search(t))


def notice_in_scope(text: str) -> bool:
    """Exchange filter: a commodity name or rule vocabulary, and not a notice
    about a financial, power, gas or carbon product."""
    t = _clean(text)
    if NOISE.search(t):
        return False
    if PRODUCTS.search(t):
        return True
    if NOT_OURS.search(t):
        return False
    return bool(COMMODITY_RULES.search(t) or EXCHANGE_RULES.search(t))


# ---------------------------------------------------------------------------
# RSS
# ---------------------------------------------------------------------------

_ITEM = re.compile(r"<item\b[^>]*>(.*?)</item>", re.S)


def _unescape(text: str) -> str:
    return html.unescape(text)


def rss_tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}\b[^>]*>(?:\s*<!\[CDATA\[)?(.*?)(?:\]\]>\s*)?</{name}>", block, re.S)
    return " ".join(_unescape(m.group(1)).split()) if m else ""


def rss_items(xml: str) -> list[dict]:
    """title, link, date (ISO or None) and plain-text description of each item."""
    out = []
    for block in _ITEM.findall(xml):
        out.append({
            "title": rss_tag(block, "title"),
            "link": rss_tag(block, "link"),
            "date": rss_date(rss_tag(block, "pubDate")),
            # A description is escaped HTML: unescape once more to drop the tags.
            "description": " ".join(BeautifulSoup(
                rss_tag(block, "description"), "html.parser").get_text(" ").split()),
        })
    return out


def rss_date(raw: str) -> str | None:
    """RFC 822 as the standard has it, or the FCA's 'Friday, December 4, 2026 - 10:02'."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        pass
    m = re.search(r"([A-Z][a-z]+ \d{1,2}, 20\d{2})", raw)
    if m:
        try:
            return datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

def read_document(session, url: str, selectors: tuple[str, ...] = (),
                  timeout: int = 60) -> str:
    """The text of a PDF or an HTML page, routed on what the response is."""
    r = get_with_retry(session, url, timeout=timeout)
    if looks_like_pdf(r):
        return extract_pdf_text(r.content)
    soup = BeautifulSoup(r.text, "html.parser")
    for sel in selectors:
        node = soup.select_one(sel)
        if node and len(node.get_text(strip=True)) >= 200:
            return html_to_text(node)
    return html_to_text(soup.find("main") or soup.find("article") or soup)


# ---------------------------------------------------------------------------
# ICE notices search (ICE Futures Europe circulars, ICE Futures U.S. notices)
# ---------------------------------------------------------------------------

ICE_SEARCH = "https://www.ice.com/api/sitesearchservice/v1/search/websitenotices"


def ice_notices(session, collection: str, years: list[int], per_year: int = 100) -> list[dict]:
    """Rows of an ICE notices table, newest first.

    This is the request the public circulars page makes for its own table
    (a POST with the filters in the query string and no body); ice.com's
    robots.txt does not restrict /api/. Each row carries pubDate ("Dec 4
    2026"), title, url (a PDF under /publicdocs/) and, for circulars, a number
    in `name` and a category in `topic`.
    """
    rows: list[dict] = []
    for year in years:
        params = {"searchCollections": collection, "year": str(year), "topic": "",
                  "filterToken": "", "max": str(per_year), "offset": "0",
                  "pageNumber": "1", "sortOrder": "DESC", "sortType": "pubDate"}
        last: Exception | None = None
        data = None
        for _ in range(2):
            try:
                r = session.post(ICE_SEARCH, params=params, timeout=45,
                                 headers={"Accept": "application/json"})
                r.raise_for_status()
                data = r.json()
                break
            except Exception as exc:          # requests errors and invalid JSON alike
                last = exc
        if data is None:
            raise UpstreamUnavailable(f"ICE notices search failed for {collection} {year}: {last}")
        rows += (data.get("results") if isinstance(data, dict) else data) or []
    return rows


def ice_date(raw: str) -> str | None:
    raw = " ".join((raw or "").replace(",", " ").split())
    for fmt in ("%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


__all__ = [
    "REGION", "PRODUCTS", "COMMODITY_RULES", "EXCHANGE_RULES", "NOT_OURS", "NOISE",
    "names_product", "not_ours", "title_in_scope", "notice_in_scope",
    "rss_items", "rss_tag", "rss_date", "read_document",
    "ice_notices", "ice_date", "ICE_SEARCH",
    "Candidate", "CollectorError", "slugify", "MAX_CONTENT_CHARS",
]
