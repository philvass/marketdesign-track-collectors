"""ACER, gas — the gas counterpart of sources/acer.py.

sources/acer.py reads ACER's document search filtered to the electricity
area (area:45) and to decisions. This adapter reads the same search filtered
to the gas area (area:46) and keeps every publication type, because for gas
ACER's rule-making output is mostly not a formal decision: it is the
analysis of each national tariff consultation under the tariff network code,
opinions and recommendations on network-code amendments, and the monitoring
reports on balancing, capacity and congestion. Documents are PDFs.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse, unquote

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "ACER"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.acer.europa.eu"
SEARCH = f"{BASE}/documents/search?f%5B0%5D=area%3A46"
# The search shows nine documents a page. Its pager is "&page=,N" ("&page=N"
# returns the first page again); live runs read the first page only.
PAGES = 2   # two pages: the first alone missed decisions on busy days

_DATE = re.compile(r"\b(\d{2})\.(\d{2})\.(20\d{2})\b")
_DESCRIPTIONS: dict[str, str] = {}


def _source_id(url: str) -> str:
    name = unquote(urlparse(url).path).rstrip("/").split("/")[-1]
    return f"gas-acer-{slugify(re.sub(r'\.pdf$', '', name, flags=re.I), 70)}"


def discover(session, pages=None, stop_before=None):
    found: dict[str, Candidate] = {}
    for page in (pages if pages is not None else range(PAGES)):
        try:
            r = get_with_retry(session, f"{SEARCH}&page={page}" if page == 0 else f"{SEARCH}&page=,{page}",
                               timeout=45)
        except CollectorError:
            if page == 0:
                raise
            break
        rows = BeautifulSoup(r.text, "html.parser").select("div.views-row div.document")
        if not rows:
            break
        page_dates = []
        for row in rows:
            a = row.select_one("div.title a[href]")
            if not a:
                continue
            title = " ".join(a.get_text(" ", strip=True).split())
            date_el = row.select_one(".department_date .date")
            m = _DATE.search(date_el.get_text() if date_el else "")
            day = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None
            if day:
                page_dates.append(day)
            if len(title) < 8 or is_noise(title):
                continue
            url = urljoin(BASE, a["href"])
            kind_el = row.select_one(".department")
            kind = " ".join(kind_el.get_text(" ", strip=True).split()) if kind_el else ""
            sid = _source_id(url)
            desc_el = row.select_one(".description")
            _DESCRIPTIONS[sid] = "\n".join(x for x in (
                kind, " ".join(desc_el.get_text(" ", strip=True).split()) if desc_el else "") if x)
            found.setdefault(sid, Candidate(sid, title, day, url))
        if stop_before and (not page_dates or min(page_dates) < stop_before):
            break
    if not found:
        raise UpstreamUnavailable("ACER document search returned no gas documents (layout may have changed)")
    return SEARCH, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    if looks_like_pdf(r):
        body = extract_pdf_text(r.content)
    else:
        soup = BeautifulSoup(r.text, "html.parser")
        body = html_to_text(soup.find("main") or soup)
    lead = _DESCRIPTIONS.get(candidate.source_id, "")
    text = "\n\n".join(x for x in (candidate.title, lead, body) if x)
    if len(body) < 200:
        raise CollectorError(f"Too little source text extracted from {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the gas-area search with its "&page=,N" pager (nine a page,
    newest first) until a page reaches before the window."""
    _, found = discover(session, pages=range(0, 25), stop_before=start)
    return f"{SEARCH}&page=,N", found
