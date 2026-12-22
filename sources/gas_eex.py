"""EEX, gas — the European Energy Exchange's natural gas, LNG and hydrogen
product notices; the gas counterpart of sources/eex.py.

EEX runs the spot and futures markets at the continental gas hubs (TTF, THE,
PEG, PSV, PVB, CEGH, ZTP and others). Changes to those markets are announced
as "EEX Customer Information": new contracts and expiries, changed contract
specifications and lot sizes, new order types, position and expiry limits,
amendments to the exchange rules that concern gas.

Discovery: the newsroom's news table (eex.com/en/newsroom/news) filtered to
the Customer Information category and searched by subject for "gas", "LNG"
and "hydrogen". Unlike the newsroom front page that sources/eex.py reads
through a rendered fetch, this table is server-rendered: date, headline,
teaser and the PDF of the notice are in the row, newest first, so no browser
is needed. Kept: titles that name gas, LNG or hydrogen and a product or rule
change. Dropped: settlement prices, market-maker tenders, price lists and
incentive schemes, reminders.

The text is the customer-information PDF linked in the row, with the row's
teaser in front; the detail page is the fallback.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, parse_qs

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  MAX_CONTENT_CHARS)
from sources.gas_common import REGION, names_gas  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date, read_document

INSTITUTION = "EEX (gas)"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BASE = "https://www.eex.com"
LISTING = f"{BASE}/en/newsroom/news"
CATEGORY = "53"                                # EEX Customer Information
SUBJECTS = ("gas", "LNG", "hydrogen")

_PREFIX = re.compile(r"^\s*EEX Customer Information\s*[-–—:]\s*", re.I)
_SUBJECT = re.compile(r"\b(hydrogen|hydrix|h2)\b", re.I)
# What a product notice says when it changes the market.
_CHANGE = re.compile(
    r"\b(to launch|launch(es|ed)?|introduc\w+|to (expand|adjust|extend|harmonise|harmonize|amend|"
    r"delist|list)|expands?|adjust\w*|extension of|new (expir\w+|maturit\w+|products?|contracts?|"
    r"futures?|hub|market area)|contract specifications?|lot size|tick size|trade at index|"
    r"expiry limit|position limit|trading (hours|calendar) (for|of) .*gas|exchange rules|"
    r"rules and regulations|amendments?)\b", re.I)
_NOISE = re.compile(
    r"\b(final settlement prices?|settlement prices?|market mak\w+|tender|price list|"
    r"incentive schemes?|reminder|volumes?|maintenance|webinar|workshop|training|"
    r"records?|statistics?|turnover|trading results|results of|monthly report|market data|"
    r"data alert)\b", re.I)

_PDF: dict[str, str] = {}
_TEASER: dict[str, str] = {}


def _in_scope(title: str) -> bool:
    if _NOISE.search(title):
        return False
    if not (names_gas(title) or _SUBJECT.search(title)):
        return False
    return bool(_CHANGE.search(title)) or is_tso_rule(title)


def _news_id(url: str) -> str | None:
    for key, value in parse_qs(urlparse(url).query).items():
        if key.endswith("[news]") and value and value[0].isdigit():
            return value[0]
    return None


def discover(session, start="", end="", max_pages=1):
    """The newest page of each subject search; for a backfill, a date window
    (fromDate/toDate, as sources/eex.py) whose pager is followed up to `max_pages`."""
    found: dict[str, Candidate] = {}
    seen: set[str] = set()
    rows_read = 0
    for n, subject in enumerate(SUBJECTS):
        url, params = LISTING, {
            "tx_news_pi1[search][subject]": subject,
            "tx_news_pi1[search][filteredCategories]": CATEGORY,
            "tx_news_pi1[search][fromDate]": start,
            "tx_news_pi1[search][toDate]": end}
        for _ in range(max_pages):
            try:
                r = get_with_retry(session, url, timeout=45, params=params)
            except CollectorError:
                if n == 0 and params:
                    raise
                break
            soup = BeautifulSoup(r.text, "html.parser")
            rows_read += _read_rows(soup, found, seen)
            nxt = soup.select_one('li.next a[href*="currentPage"]')
            if not nxt:
                break
            url, params = urljoin(BASE, nxt["href"]), None
    if not rows_read:
        raise UpstreamUnavailable("EEX news table listed no customer information (layout may have changed)")
    if not found:
        raise QuietRun(f"no gas product or rule notice among {len(seen)} EEX customer-information items",
                       seen=len(seen))
    return f"{LISTING} (Customer Information, subject search)", list(found.values())


def _read_rows(soup, found: dict, seen: set) -> int:
    rows_read = 0
    for row in soup.select("tr"):
        a = row.select_one('a[href*="/newsroom/detail"]')
        if not a:
            continue
        rows_read += 1
        url = urljoin(BASE, a["href"])
        uid = _news_id(url)
        if not uid or uid in seen:
            continue
        seen.add(uid)
        title = _PREFIX.sub("", " ".join((a.get("title") or a.get_text(" ", strip=True)).split()))
        if len(title) < 12 or not _in_scope(title):
            continue
        time_el = row.find("time")
        sid = f"gas-eex-{uid}"
        found[sid] = Candidate(
            sid, title,
            parse_date((time_el.get("datetime") or time_el.get_text()) if time_el else ""), url)
        pdf = row.select_one('a[href*="/fileadmin/"]')
        if pdf:
            _PDF[sid] = urljoin(BASE, pdf["href"])
        teaser = row.find("p")
        if teaser:
            _TEASER[sid] = " ".join(teaser.get_text(" ", strip=True).split())
    return rows_read


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    sid = candidate.source_id
    parts = [candidate.title, _TEASER.get(sid, "")]
    document = ""
    if sid in _PDF:
        try:
            document = read_document(session, _PDF[sid], timeout=90)
        except CollectorError:
            document = ""
    if len(document) < 300:
        page = read_document(session, candidate.url, ("main",),
                             follow_pdf='a[href*="/fileadmin/"]')
        if len(page) > len(document):
            document = page
    parts.append(document)
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 300:
        raise CollectorError(f"EEX customer information yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: each subject search over the window, following its pager."""
    url, found = discover(session, start=start, end=end, max_pages=15)
    return f"{url} {start}..{end}", found
