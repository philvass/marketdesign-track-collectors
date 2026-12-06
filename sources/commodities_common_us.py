"""Shared readers for the United States oil, metals and agriculture adapters.

Not a source. Three official listings are each read by more than one of the
US adapters, so the reading is written once here, together with the rule
that keeps any two adapters from yielding the same document:

  * the Federal Register API (federalregister.gov/api/v1), through
    metals_agri_common.fedreg_search. `fr_collect` runs an adapter's reads and
    drops (a) presidential documents, which the *_whitehouse adapters read at
    the source days earlier, and (b) every document an older adapter already
    yields (`older_claims`), decided on the document number;
  * the White House presidential-actions feed (a plain RSS feed carrying the
    full text of each order, proclamation and memorandum);
  * the US Trade Representative's press-release listing.

The White House and USTR publish for every sector, and their titles often do
not name one ("Notice of Action in the Section 301 Investigation of ..."). A
document is therefore filed by `sector_of`: under the sector its title names
or, failing that, the sector its text is mostly about. Each document gets at
most one sector, so the metals, oil and agriculture adapters that share a
listing can never yield the same item.

Who reads what from the Federal Register (document numbers never overlap):

  gas_fedreg            FERC gas rules, DOE gas export notices
  oil_doe, oil_epa_rfs  Department of Energy; EPA fuel rules
  cmdty_fedreg          CFTC
  metals_fedreg         BIS, USTR; Commerce on Section 232; any agency on
                        critical minerals (metals titles)
  agri_fedreg           USDA AMS, FSA, CCC, RMA, FCIC, FAS; USTR on
                        tariff-rate quotas (agriculture titles)
  oil_interior          BOEM, BLM, ONRR (oil leasing and royalties)
  oil_phmsa             PHMSA (hazardous-liquid pipelines)
  metals_ita            International Trade Administration (metals titles)
  agri_fedreg_trade     USTR and ITA (agriculture titles), other USDA offices,
                        Treasury on the clean fuel production credit
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources import agri_common, metals_common, oil_common
from sources.metals_agri_common import fedreg_candidate, fedreg_search

# --------------------------------------------------------------------------
# Vocabulary
# --------------------------------------------------------------------------

# The agriculture monitor's US adapters carry bulk commodities only.
AGRI_BULK = re.compile(
    r"\b(cereals?|grains?|wheat|maize|corn|barley|sorghum|rice|oats|oilseeds?|soy\w*|canola|"
    r"rapeseed|sunflower|vegetable oils?|sugar|ethanol|biofuels?|biodiesel|renewable diesel|"
    r"milk|dairy|butter|cheese|beef|cattle|pork|hogs?|swine|poultry|livestock|meat|lamb|"
    r"cotton|peanuts?|fertili[sz]ers?|potash|urea|feedstocks?)\b", re.I)
AGRI_NOT_BULK = re.compile(
    r"\b(wine|spirits|alcohol\w*|beer|whisk\w+|fruits?|vegetables?(?! oils?)|apples?|citrus|"
    r"oranges?|berries|blueberr\w+|tomato\w*|potato\w*|onions?|nuts?|almonds?|pecans?|"
    r"fish\w*|seafood|shellfish|shrimp|salmon|tobacco|honey|popcorn|dry beans?|dry peas?|"
    r"coffee|cocoa|nurser\w+|flowers?|hemp|organic|walnuts?|olives?|grapes?|raisins?|cherr\w+|"
    r"peach\w*|pears?|plums?|prunes?|avocados?|pistachios?|macadamia|cranberr\w+|strawberr\w+|"
    r"peppers?|cabbage|mint|hops|clams?|oysters?|forage|pasture|rangeland|apiculture|trees?|"
    r"orchards?|vineyards?|kiwi\w*|figs?|mustard|sesame)\b", re.I)


def agri_bulk_title(title: str) -> bool:
    """An agriculture title that is not only about a speciality product."""
    if not agri_common.title_in_scope(title):
        return False
    return bool(AGRI_BULK.search(title)) or not AGRI_NOT_BULK.search(title)


# Narrower than the title vocabularies: these count mentions in a body, where
# a bare "quota", "gold" or "event" would count the wrong things.
_BODY = {
    "METALS": re.compile(
        r"\b(steel|alumini?um|copper|nickel|zinc|cobalt|lithium|graphite|tungsten|gallium|"
        r"germanium|antimony|magnesium|titanium|rare[- ]earths?|critical minerals?|"
        r"processed minerals?|permanent magnets?|smelt\w+)\b", re.I),
    "OIL": re.compile(
        r"\b(crude oil|crude|petroleum|oil and gas|oil|gasoline|diesel|jet fuel|refiner\w+|"
        r"refined products?|price cap)\b", re.I),
    "AGRI": re.compile(
        r"\b(beef|dairy|milk|sugar|soybeans?|corn|wheat|grains?|rice|cotton|pork|poultry|"
        r"ethanol|biofuels?|fertili[sz]ers?|"
        r"agricultural (?:products?|commodit\w+|exports?|imports?|trade|goods))\b", re.I),
}
_NOT_OIL_BODY = re.compile(r"\b(vegetable|soybean|palm|olive|cooking|edible|essential) oils?\b", re.I)
# The oil vocabulary also accepts a bare "quota" or "export licence", which on
# a trade office's listing is sugar or steel: here the title must name a fuel.
_OIL_NAMED = re.compile(
    r"\b(oil|crude|petroleum|refin\w+|diesel|gasoline|petrol|\w*fuels?|price cap|tankers?|"
    r"shadow fleet|opec\+?|strategic (?:petroleum )?reserves?|naphtha|kerosene)\b", re.I)


def oil_title(title: str) -> bool:
    return oil_common.title_in_scope(title) and bool(_OIL_NAMED.search(title))


_TITLE = {
    "METALS": metals_common.title_in_scope,
    "OIL": oil_title,
    "AGRI": agri_bulk_title,
}
SECTORS = ("METALS", "OIL", "AGRI")      # order settles a tie
BODY_MIN_MENTIONS = 5

# Never a rule, whatever the text mentions.
CEREMONIAL = re.compile(
    r"\b(nominations?|appointments?|withdrawals? sent|(?:day|week|month)s?,? 20\d\d|"
    r"remembrance|anniversary|travel|to travel|readout|remarks|statement (?:by|from|on)|"
    r"op-ed|letter to the editor|praise[sd]?|applauds?|welcomes?|what they are saying|"
    r"icymi|fact sheet|congratulat\w+|meets? with|workers.? rights|labor)\b", re.I)


def sector_of(title: str, body: str | None = None) -> str | None:
    """The one monitor a cross-sector document belongs to, or None.

    The title decides when it names a sector. When the text is to hand it must
    bear the title out ("gold standard" is not bullion), and a title that
    names no sector is filed by the text alone if the text dwells on one.
    """
    if CEREMONIAL.search(title):
        return None
    counts = None
    if body:
        text = _NOT_OIL_BODY.sub(" ", body)
        counts = {s: len(_BODY[s].findall(text)) for s in SECTORS}
    for sector in SECTORS:
        if _TITLE[sector](title) and (counts is None or counts[sector] >= 2):
            return sector
    if not counts:
        return None
    best = max(SECTORS, key=lambda s: counts[s])       # first of equals wins
    dense = counts[best] * 2000 >= len(body)           # one mention per 2,000 characters
    return best if counts[best] >= BODY_MIN_MENTIONS and dense else None


# --------------------------------------------------------------------------
# Federal Register
# --------------------------------------------------------------------------

FR_LISTING = "https://www.federalregister.gov/api/v1/documents.json"
PRESIDENTIAL = "Presidential Document"
_USTR = "trade-representative-office-of-united-states"
_BIS = "industry-and-security-bureau"
_AGRI_FEDREG = {"agricultural-marketing-service", "farm-service-agency",
                "commodity-credit-corporation", "risk-management-agency",
                "federal-crop-insurance-corporation", "foreign-agricultural-service"}


def fr_slugs(item: dict) -> set[str]:
    return {a.get("slug") for a in item.get("agencies") or [] if a.get("slug")}


def _number(item: dict) -> str:
    return str(item.get("document_number") or "")


def older_claims(session, agencies: list[str], commerce: bool = False) -> set[str]:
    """Document numbers of `agencies` that an older adapter already yields.

    metals_fedreg takes any agency's document that mentions critical minerals
    (and Commerce's that mention Section 232) when its title names a metal;
    agri_fedreg takes USTR documents that mention a tariff-rate quota when the
    title names a farm commodity. Those are full-text conditions, so they are
    asked of the API rather than guessed from the title. A failed question
    raises: yielding a duplicate is worse than a quiet run.
    """
    from sources import metals_fedreg     # here, not at import: it is a source

    claimed: set[str] = set()
    term = '"critical minerals" | "section 232"' if commerce else '"critical minerals"'
    for item in fedreg_search(session, agencies=agencies, term=term):
        c = fedreg_candidate("x", item)
        if c and not metals_fedreg.is_out_of_scope(c):
            claimed.add(_number(item))
    if _USTR in agencies:
        for item in fedreg_search(session, agencies=[_USTR], term='"tariff-rate quota"'):
            if agri_common.title_in_scope(" ".join((item.get("title") or "").split())):
                claimed.add(_number(item))
    return claimed


def fr_collect(session, prefix: str, reads: tuple[dict, ...], in_scope,
               claimed: set[str] = frozenset()) -> tuple[dict[str, Candidate], int]:
    """Run the reads; keep what `in_scope(title, item)` accepts and nobody else yields."""
    from sources import metals_fedreg

    found: dict[str, Candidate] = {}
    seen = 0
    for n, conditions in enumerate(reads):
        try:
            results = fedreg_search(session, **conditions)
        except CollectorError:
            if n == 0:
                raise
            continue
        seen += len(results)
        for item in results:
            c = fedreg_candidate(prefix, item)
            if not c or _number(item) in claimed or item.get("type") == PRESIDENTIAL:
                continue
            slugs = fr_slugs(item)
            # Agencies an older adapter reads whole.
            if slugs & {_USTR, _BIS} and not metals_fedreg.is_out_of_scope(c):
                continue
            if slugs & _AGRI_FEDREG and agri_common.title_in_scope(c.title):
                continue
            if in_scope(c.title, item):
                found.setdefault(c.source_id, c)
    return found, seen


# --------------------------------------------------------------------------
# White House presidential actions
# --------------------------------------------------------------------------

WH_FEED = "https://www.whitehouse.gov/presidential-actions/feed/"
_WH_PATH = re.compile(r"/presidential-actions/(\d{4})/(\d{2})/([^/]+)/?$")
_WH_FOOTER = re.compile(r"\nThe post\n")
_WH_TEXT: dict[str, str] = {}


def whitehouse_actions(session, sector: str, prefix: str) -> tuple[list[Candidate], int]:
    """The newest presidential actions that belong to `sector`, and how many were read."""
    r = get_with_retry(session, WH_FEED, timeout=60)
    items = BeautifulSoup(r.content, "xml").find_all("item")
    if not items:
        raise UpstreamUnavailable("The White House presidential-actions feed carried no items")
    found: dict[str, Candidate] = {}
    for item in items:
        title = " ".join((item.title.get_text() if item.title else "").split())
        url = (item.link.get_text() if item.link else "").strip()
        m = _WH_PATH.search(url)
        if not title or not m:
            continue
        encoded = item.find("encoded")
        body = html_to_text(BeautifulSoup(encoded.get_text() if encoded else "", "html.parser"))
        body = _WH_FOOTER.split(body)[0].rstrip()      # the feed's own "The post ..." line
        if sector_of(title, body) != sector:
            continue
        try:
            day = parsedate_to_datetime(item.pubDate.get_text()).date().isoformat()
        except (TypeError, ValueError, AttributeError):
            day = None
        sid = f"{prefix}-{slugify('-'.join(m.groups()))}"
        kinds = [c.get_text() for c in item.find_all("category") if c.get_text() != "Presidential Actions"]
        _WH_TEXT[sid] = "\n\n".join(p for p in (title, ", ".join(kinds), body) if p)
        found.setdefault(sid, Candidate(sid, title, day, url))
    return list(found.values()), len(items)


def whitehouse_text(session, candidate: Candidate) -> str:
    text = _WH_TEXT.get(candidate.source_id)
    if not text:
        r = get_with_retry(session, candidate.url, timeout=60)
        soup = BeautifulSoup(r.text, "html.parser")
        text = f"{candidate.title}\n\n{html_to_text(soup.find('main') or soup)}"
    return text[:MAX_CONTENT_CHARS]


# --------------------------------------------------------------------------
# USTR press releases
# --------------------------------------------------------------------------

USTR_BASE = "https://ustr.gov"
USTR_LISTING = f"{USTR_BASE}/about-us/policy-offices/press-office/press-releases"
USTR_BODY_CHECK_DAYS = 21
USTR_BODY_CHECK_MAX = 6
_USTR_HREF = re.compile(r"/press-releases/(20\d\d)/([a-z]+)/([^/?#]+)")
_USTR_DATE = re.compile(r"(20\d\d-\d\d-\d\d)")
# The release announces an action, not a trip or a quotation.
_USTR_ACTION = re.compile(
    r"section 301|section 232|section 201|tariffs?|dut(?:y|ies)|quotas?|determinations?|"
    r"agreements?|investigations?|invites public comment|request for comments|"
    r"proposed (?:action|modification)|exclusions?|critical minerals?|safeguard|"
    r"dispute|panel|consultations", re.I)
_USTR_TEXT: dict[str, str] = {}


def _ustr_text(session, url: str, title: str) -> str:
    r = get_with_retry(session, url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    body = html_to_text(soup.find("article") or soup.find("main") or soup)
    return f"{title}\n\n{body}"


def ustr_releases(session, sector: str, prefix: str) -> tuple[list[Candidate], int]:
    """USTR press releases that belong to `sector`, and how many were read.

    A title that names the sector is enough. A recent title that announces an
    action without naming a sector is opened (a handful a run at most) and
    filed by what its text is about.
    """
    r = get_with_retry(session, USTR_LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    recent = (date.today() - timedelta(days=USTR_BODY_CHECK_DAYS)).isoformat()
    found: dict[str, Candidate] = {}
    seen = checked = 0
    for a in soup.find_all("a", href=_USTR_HREF):
        title = " ".join(a.get_text(" ", strip=True).split())
        m = _USTR_HREF.search(a["href"])
        row = a.find_parent("li")
        d = _USTR_DATE.search(row.get_text(" ", strip=True)) if row else None
        if not title or not d:
            continue
        seen += 1
        try:
            day = datetime.strptime(d.group(1), "%Y-%m-%d").date().isoformat()
        except ValueError:
            continue
        sid = f"{prefix}-{slugify('-'.join(m.groups()))}"
        url = urljoin(USTR_BASE, a["href"])
        if sid in found or CEREMONIAL.search(title):
            continue
        filed = sector_of(title)
        if (filed is None and day >= recent and checked < USTR_BODY_CHECK_MAX
                and _USTR_ACTION.search(title)):
            checked += 1
            try:
                text = _ustr_text(session, url, title)
            except CollectorError:
                continue
            filed = sector_of(title, text)
            if filed == sector:
                _USTR_TEXT[sid] = text
        if filed == sector:
            found[sid] = Candidate(sid, title, day, url)
    if not seen:
        raise UpstreamUnavailable("USTR press releases carried no dated rows (layout may have changed)")
    return list(found.values()), seen


def ustr_text(session, candidate: Candidate) -> str:
    text = _USTR_TEXT.get(candidate.source_id) or _ustr_text(session, candidate.url, candidate.title)
    return text[:MAX_CONTENT_CHARS]
