"""Joint Office of Gas Transporters — Uniform Network Code modifications (GB).

The Joint Office administers the UNC, the contract that sets the rules of the
GB gas market: capacity and charging on the National Transmission System,
balancing, gas quality, settlement and demand estimation. Every change is a
numbered modification that runs from proposal through workgroup and
consultation to a panel or Ofgem decision.

Discovery: gasgovernance.co.uk/modifications, a server-rendered listing of
five modifications a page. The listing carries number, title, summary and
status but no date. The modification page has "Last updated" and that is
taken as the publication date, so DATE_REFINED_ON_FETCH is set: every listed
modification is fetched and the freshness gate is applied afterwards. The id
is the modification number, so a status change (consultation opened, sent to
Ofgem, implemented) shows up as a changed document, not a new one.

The text is the modification page (status, timeline, summary) followed by the
modification proposal itself when it is served as a PDF.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401

INSTITUTION = "Joint Office of Gas Transporters"
DOCUMENT_TYPE = "MARKET_OPERATOR"
DATE_REFINED_ON_FETCH = True

BASE = "https://www.gasgovernance.co.uk"
LISTING = f"{BASE}/modifications"
PAGES = 4                                      # five modifications a page

_UPDATED = re.compile(
    r"Last updated:?\s*(\d{1,2})\s+(January|February|March|April|May|June|July|August|"
    r"September|October|November|December),?\s+(20\d{2})", re.I)
_NUMBER = re.compile(r"^\s*(\d{4}[A-Z]{0,3})\b")


def _parse_rows(html, found: dict) -> int:
    """Add the listed modifications to found (undated); return the rows read."""
    rows = BeautifulSoup(html, "html.parser").select("div.views-row a.node--type-modification[href]")
    for a in rows:
        h2 = a.find("h2")
        if not h2:
            continue
        heading = " ".join(h2.get_text(" ", strip=True).split())
        m = _NUMBER.match(heading)
        if not m:
            continue
        status_el = a.select_one(".field--name-field-status")
        status = " ".join(status_el.get_text(" ", strip=True).split()) if status_el else ""
        title = f"UNC Modification {heading}" + (f" ({status})" if status else "")
        sid = f"gas-unc-{m.group(1)[:4]}"
        found.setdefault(sid, Candidate(sid, title, None, urljoin(BASE, a["href"])))
    return len(rows)


def _updated(text: str) -> str | None:
    m = _UPDATED.search(" ".join(text.split()))
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def discover(session):
    found: dict[str, Candidate] = {}
    for page in range(PAGES):
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={"page": str(page)})
        except CollectorError:
            if page == 0:
                raise
            break
        if not _parse_rows(r.text, found):
            break
    if not found:
        raise UpstreamUnavailable("Joint Office modifications listing returned no rows (layout may have changed)")
    return LISTING, list(found.values())


ARCHIVE_PAGES = 3                              # fifty modifications a page


def discover_archive(session, start: str, end: str):
    """Backfill: the listing sorted by modification number, fifty a page, three
    pages (back to about 0800, audit Dec 2026). The listing has no date, so
    each modification page is read here for its "Last updated" date, the same
    date fetch_content takes; a modification updated after the window is
    left to the live run."""
    found: dict[str, Candidate] = {}
    for page in range(ARCHIVE_PAGES):
        r = get_with_retry(session, LISTING, timeout=45, params={
            "items_per_page": "50", "sort_by": "field_modification_code",
            "sort_order": "DESC", "page": str(page)})
        if not _parse_rows(r.text, found):
            break
    for c in found.values():
        try:
            r = get_with_retry(session, c.url, timeout=45)
        except CollectorError:
            continue
        main = BeautifulSoup(r.text, "html.parser").find("main")
        c.publication_date = _updated(main.get_text(" ") if main else r.text)
        time.sleep(0.3)
    return f"{LISTING} (sorted by number, 50 a page, {ARCHIVE_PAGES} pages)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup
    attachment = main.select_one('a[href*="/dl-mod-attachment/"]')
    attachment_url = urljoin(BASE, attachment["href"]) if attachment else None
    text = html_to_text(main)
    updated = _updated(text)
    if updated:
        candidate.publication_date = updated
    if attachment_url:
        try:
            ar = get_with_retry(session, attachment_url, timeout=90)
            if looks_like_pdf(ar):
                pdf_text = extract_pdf_text(ar.content)
                if pdf_text:
                    text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    if len(text) < 200:
        raise CollectorError(f"Modification page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
