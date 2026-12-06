"""ESMA — the EU securities regulator, for the MiFID II commodity derivatives
regime: position limits and position management, the ancillary activity
exemption, position reporting, and technical standards and opinions on them.

Discovery: the ESMA document library (esma.europa.eu/databases-library/
esma-library), the register of everything ESMA publishes, with reference,
date, type and the document itself. It is asked, through its own search-text
field, for the documents that mention commodities and for those on position
limits, newest first. The news feed (rss.xml) is read as well, for the
announcement that accompanies a report. esma.europa.eu's robots.txt restricts
/search only, not the library.

ESMA publishes on commodity derivatives a few times a year, so most runs are
quiet. Titles pass the shared commodity filter; documents on power and gas
derivatives alone are left to the energy adapters.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  MAX_CONTENT_CHARS)
from sources.commodities_common import (REGION, read_document, rss_items,  # noqa: F401
                                        slugify, title_in_scope)

INSTITUTION = "ESMA (European Securities and Markets Authority)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.esma.europa.eu"
LIBRARY = f"{BASE}/databases-library/esma-library"
FEED = f"{BASE}/rss.xml"
QUERIES = ("commodity", "position limits")
WINDOW_DAYS = 1100          # the search reaches back to 2007; three years is plenty


def _library(session, query: str):
    r = get_with_retry(session, LIBRARY, timeout=60, params={
        "search_api_fulltext": query, "items_per_page": "50",
        "order": "created", "sort": "desc"})
    soup = BeautifulSoup(r.text, "html.parser")
    for tr in soup.select("table tbody tr"):
        cell = tr.select_one("td.views-field-title")
        when = tr.select_one("td.views-field-created time")
        a = cell.find("a", href=True) if cell else None
        if not a or not when:
            continue
        ref = tr.select_one("td.views-field-field-document-reference")
        kind = tr.select_one("td.views-field-field-document-type")
        yield {
            "title": " ".join(a.get_text(" ", strip=True).replace("​", "").split()),
            "url": urljoin(BASE, a["href"]),
            "date": (when.get("datetime") or "")[:10],
            "reference": " ".join(ref.get_text(" ", strip=True).split()) if ref else "",
            "type": " ".join(kind.get_text(" ", strip=True).split()) if kind else "",
        }


def discover(session):
    seen = 0
    errors: list[str] = []
    found: dict[str, Candidate] = {}
    oldest = (date.today() - timedelta(days=WINDOW_DAYS)).isoformat()
    for query in QUERIES:
        try:
            for row in _library(session, query):
                seen += 1
                if not row["title"] or not title_in_scope(row["title"]):
                    continue
                if row["date"] < oldest:
                    continue
                stem = row["url"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
                sid = f"cmdty-esma-{slugify(stem, 70)}"
                title = row["title"]
                if row["type"] and row["type"].lower() not in title.lower():
                    title = f"{title} ({row['type']})"
                day = row["date"] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]) else None
                found.setdefault(sid, Candidate(sid, title, day, row["url"]))
        except CollectorError as exc:
            errors.append(str(exc))
    try:
        r = get_with_retry(session, FEED, timeout=45)
        for item in rss_items(r.text):
            seen += 1
            if item["title"] and item["link"] and title_in_scope(item["title"]):
                sid = f"cmdty-esma-news-{slugify(item['link'].rstrip('/').split('/')[-1], 70)}"
                found.setdefault(sid, Candidate(sid, item["title"], item["date"], item["link"]))
    except CollectorError as exc:
        errors.append(str(exc))

    if not seen:
        raise UpstreamUnavailable(
            f"ESMA library and news feed unreadable ({'; '.join(errors)[:300] or 'no rows'})")
    if not found:
        raise QuietRun(f"no commodity-derivatives document among {seen} ESMA entries", seen=seen)
    return f"{LIBRARY} (search text: {', '.join(QUERIES)}) + {FEED}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    text = read_document(session, candidate.url, selectors=(".node__content", "article"))
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
