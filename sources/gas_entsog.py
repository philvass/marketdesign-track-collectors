"""ENTSOG — the European Network of Transmission System Operators for Gas.

Discovery: the press-releases page (entsog.eu/press-releases), one
server-rendered list of every release with its date. ENTSOG drafts and
monitors the gas network codes (capacity allocation, balancing, tariffs,
interoperability), runs their consultations and publishes the auction
calendar and the security-of-supply outlooks, and it announces each of these
here. There is no usable feed: /rss.xml lists the site's static pages.

A release links either to a page on the site (/media/<n>) or straight to the
PDF, so fetching routes on what comes back. Titles are filtered to rule
subjects (gas_common.is_rule_title); maps, events and project calls are
dropped.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse, unquote

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_rule_title  # noqa: F401

INSTITUTION = "ENTSOG"
DOCUMENT_TYPE = "TSO_ASSOCIATION"

BASE = "https://www.entsog.eu"
LISTING = f"{BASE}/press-releases"
MAX_ITEMS = 40

_PREFIX = re.compile(r"^\s*\*?\s*press release\s*\*?\s*[:\-–]?\s*", re.I)


def _date(raw: str) -> str | None:
    raw = " ".join((raw or "").split())
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _source_id(url: str) -> str:
    path = unquote(urlparse(url).path).strip("/")
    m = re.fullmatch(r"media/(\d+)", path)
    if m:
        return f"gas-entsog-media-{m.group(1)}"
    return f"gas-entsog-{slugify(path.split('/')[-1].removesuffix('.pdf'), 70)}"


def discover(session, max_items=MAX_ITEMS):
    r = get_with_retry(session, LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    rows = soup.select("div.accordion-wrapper")
    if not rows:
        raise UpstreamUnavailable("ENTSOG press-releases page listed no releases (layout may have changed)")
    items: list[Candidate] = []
    for row in rows:
        a = row.select_one(".section-title a[href]")
        date_el = row.select_one(".section-date")
        if not a or not a["href"].strip():
            continue
        title = _PREFIX.sub("", " ".join((a.get("title") or a.get_text(" ", strip=True)).split())).strip()
        url = urljoin(BASE, a["href"].strip())
        if len(title) < 12 or "entsog.eu" not in urlparse(url).netloc:
            continue
        items.append(Candidate(_source_id(url), title, _date(date_el.get_text() if date_el else ""), url))
    items.sort(key=lambda c: c.publication_date or "", reverse=True)
    found: dict[str, Candidate] = {}
    seen = 0
    for c in items[:max_items]:
        seen += 1
        if is_rule_title(c.title):
            found.setdefault(c.source_id, c)
    if not found:
        raise QuietRun("No rule-related release among the newest ENTSOG press releases", seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not is_rule_title(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=60)
    if looks_like_pdf(r):
        text = extract_pdf_text(r.content)
    else:
        soup = BeautifulSoup(r.text, "html.parser")
        body = soup.find("main") or soup.find("article") or soup.body or soup
        pdf = body.select_one('a[href*=".pdf"]')
        text = html_to_text(body)
        # A media page is sometimes only a frame around the release PDF.
        if pdf and len(text) < 1500:
            try:
                pr = get_with_retry(session, urljoin(r.url, pdf["href"].strip()), timeout=60)
                if looks_like_pdf(pr):
                    text = (text + "\n\n" + extract_pdf_text(pr.content)).strip()
            except CollectorError:
                pass
    if len(text) < 200:
        raise CollectorError(f"ENTSOG release yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the press-releases page already lists every release; lift the cap."""
    return discover(session, max_items=None)
