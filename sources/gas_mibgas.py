"""MIBGAS — the Iberian gas exchange (Mercado Ibérico del Gas), operator of
the organised gas market at the Spanish and Portuguese virtual balancing
points and of the LNG and underground-storage products.

Discovery: mibgas.es/en/news, a server-rendered list of ten items a page,
newest first, each with date (dd/mm/yyyy) and title; the first two pages are
read. MIBGAS announces here new products and expiries, changed trading hours
and sessions, changes to its market rules and resolutions approving them,
next to monthly volumes, auction results, new market makers and members,
which are dropped. There is no usable feed (/en/rss.xml is empty).

Kept: titles that name a product, session or rule change. The operator
filter (gas_common_tso.is_tso_rule) is widened here with the words an
exchange uses for a product change ("new products", "extension of trading
hours").
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date, read_document

INSTITUTION = "MIBGAS"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BASE = "https://www.mibgas.es"
LISTING = f"{BASE}/en/news"
PAGES = 2

_CHANGE = re.compile(
    r"\b(new (otc )?products?|products? (added|available)|new (expir\w+|maturit\w+|contracts?|"
    r"segment|market|session\w*)|launch(es|ed)? (of )?(a |the )?(new )?(product|market|segment|"
    r"contract|trading|auction mechanism)|extension of trading hours|trading hours|"
    r"market rules|resolution|rule change|starts? trading|begins? trading|will (list|offer|"
    r"start)|to (list|launch|offer))\b", re.I)
_NOISE = re.compile(
    r"\b(trades? more than|traded|volumes?|matched in|auction for|results?|market maker|"
    r"joins|new (member|agent|participant)s?|annual report|app\b|agreement to promote|"
    r"working group|record|anniversary|price signal)\b", re.I)


def _in_scope(title: str) -> bool:
    # gas_common's noise list drops "registration" (of events); here it is the
    # registration of OTC trades, so the exchange's own lists decide first.
    if _NOISE.search(title):
        return False
    return bool(_CHANGE.search(title)) or is_tso_rule(title)


def discover(session, pages=None, stop_before=None):
    """The first PAGES pages; for a backfill, `pages` walks further and stops
    once a page reaches back before `stop_before` (newest first)."""
    found: dict[str, Candidate] = {}
    seen = 0
    for page in (pages if pages is not None else range(PAGES)):
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={"page": str(page)})
        except CollectorError:
            if page == 0:
                raise
            break
        rows = BeautifulSoup(r.text, "html.parser").select("div.list-item")
        if not rows:
            break
        days = []
        for row in rows:
            a = row.select_one('.title a[href*="/news/"]')
            if not a:
                continue
            seen += 1
            date_el = row.select_one(".date")
            day = parse_date(date_el.get_text() if date_el else "")
            if day:
                days.append(day)
            title = " ".join(a.get_text(" ", strip=True).split())
            if len(title) < 10 or not _in_scope(title):
                continue
            url = urljoin(BASE, a["href"])
            sid = f"gas-mibgas-{slugify(urlparse(url).path.rstrip('/').split('/')[-1], 70)}"
            found.setdefault(sid, Candidate(sid, title, day, url))
        if stop_before and (not days or min(days) < stop_before):
            break
    if not seen:
        raise UpstreamUnavailable("MIBGAS news page listed no items (layout may have changed)")
    if not found:
        raise QuietRun(f"no product or rule item among the {seen} newest MIBGAS news items", seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    text = read_document(session, candidate.url, (".node__content", "main"),
                         follow_pdf='a[href$=".pdf"]')
    text = f"{candidate.title}\n\n{text}".strip()
    if len(text) < 200:
        raise CollectorError(f"MIBGAS news item yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the news list with ?page=N (ten a page, newest first)."""
    _, found = discover(session, pages=range(0, 40), stop_before=start)
    return f"{LISTING}?page=N", found
