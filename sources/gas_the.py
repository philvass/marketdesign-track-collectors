"""Trading Hub Europe (THE) — the German gas market-area manager.

THE runs the single German market area: the balancing regime and its
neutrality charges, the conversion fee and conversion levy between H-gas and
L-gas, the VTP fee, the gas storage levy and the storage filling instruments
(strategic storage-based options, LTO). Each change is announced on its news
page, next to tenders for balancing services and their results, market-forum
dates and press material.

Discovery: tradinghub.eu/en-gb/About-us/News/News, a server-rendered card
list (four cards a page, newest first; the first three pages are read). A
card carries a category, a headline, a teaser and a date. The headlines are
terse ("Press Release", "Tender SCB"), so the title sent on is "headline:
teaser" and the operator filter (gas_common_tso.is_tso_rule) is applied to
category, headline and teaser together.

The text is the article, followed by the PDF it attaches when the article is
short. There is no feed and no sitemap.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date, read_document

INSTITUTION = "Trading Hub Europe (THE)"
DOCUMENT_TYPE = "TSO"

BASE = "https://tradinghub.eu"
LISTING = f"{BASE}/en-gb/About-us/News/News"
PAGES = 3

_ARTICLE = re.compile(r"/ArticleID/(\d+)/", re.I)
_KEPT: set[str] = set()


def _cards(session, page: int):
    url = LISTING if page == 1 else f"{LISTING}/PgrID/2517/PageID/{page}"
    r = get_with_retry(session, url, timeout=45)
    return BeautifulSoup(r.text, "html.parser").select("div.card-body")


def discover(session, pages=None, stop_before=None):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in (pages if pages is not None else range(1, PAGES + 1)):
        try:
            cards = _cards(session, page)
        except CollectorError:
            if page == 1:
                raise
            break
        if not cards:
            break
        page_dates = []
        for card in cards:
            a = card.select_one(".card-title a[href]")
            if not a:
                continue
            m = _ARTICLE.search(a["href"] + "/")
            if not m:
                continue
            seen += 1
            headline = " ".join(a.get_text(" ", strip=True).split())
            cat_el = card.select_one(".card-category")
            teaser_el = card.select_one(".card-description")
            date_el = card.select_one(".card-date")
            day = parse_date(date_el.get_text() if date_el else "")
            if day:
                page_dates.append(day)
            category = " ".join(cat_el.get_text(" ", strip=True).split()) if cat_el else ""
            teaser = " ".join(teaser_el.get_text(" ", strip=True).split()) if teaser_el else ""
            if not is_tso_rule(category, headline, teaser):
                continue
            title = f"{headline}: {teaser}" if teaser else headline
            if len(title) > 220:
                title = title[:217].rsplit(" ", 1)[0] + "…"
            sid = f"gas-the-{m.group(1)}"
            _KEPT.add(sid)
            found.setdefault(sid, Candidate(sid, title, day, urljoin(BASE, a["href"])))
        if stop_before and (not page_dates or min(page_dates) < stop_before):
            break
    if not seen:
        raise UpstreamUnavailable("THE news page listed no articles (layout may have changed)")
    if not found:
        raise QuietRun(f"no rule-related item among the {seen} newest THE news items", seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return candidate.source_id not in _KEPT and not is_tso_rule(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    text = read_document(session, candidate.url, ("article.edn_article", ".articleWrapper"),
                         follow_pdf='a[href*="/Portals/0/"][href*=".pdf"]')
    if len(text) < 200:
        raise CollectorError(f"THE news item yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: /PgrID/2517/PageID/N (four cards a page, newest first) until
    a page reaches before the window."""
    _, found = discover(session, pages=range(1, 41), stop_before=start)
    return f"{LISTING}/PgrID/2517/PageID/N", found
