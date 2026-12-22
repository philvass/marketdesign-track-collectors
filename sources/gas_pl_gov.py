"""Polish Ministry of Energy, gas — the gas counterpart of sources/pl_gov.py.

Discovery: the same "Wiadomości" listing on gov.pl/web/energia that
sources/pl_gov.py reads (ten releases a page with date, title and lead; the
three newest pages), with a gas test on the title in place of the electricity
one. sources/pl_gov.py deliberately skips the gas items; this adapter keeps
them.

The ministry drafts the gas side of the Energy Law and the act on compulsory
stocks: the storage and stock obligations, the tariff and price-protection
legislation for gas, the rules for the LNG terminal and the Baltic Pipe, the
transposition of the EU hydrogen and gas package, and announces the Council
of Ministers' decisions on them.

Dropped by title: the daily maximum retail fuel price, summits, meetings and
visits, competitions and calls for applications, liquid-fuel stock items.

Content: the article page; when gov.pl answers with a redirect to its home
page, as it sometimes does, the record carries the title and the ministry's
lead from the listing and says so (the same fallback as sources/pl_gov.py).
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import names_gas_local, is_local_noise

INSTITUTION = "Polish Ministry of Energy"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = "https://www.gov.pl"
LISTING = f"{BASE}/web/energia/wiadomosci"
PAGES = 3
MAX_ITEMS = 15

_DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
_SKIP = re.compile(r"konkurs\w*|rozmow\w+|gospodarzem|dołącz do|wizyt\w+|konferencj\w+|"
                   r"paliw ciekłych|\bLPG\b|pozwoleni\w* na budowę", re.I)

_META: dict[str, str] = {}


def discover(session, pages=None, stop_before=None, limit=MAX_ITEMS):
    found: dict[str, Candidate] = {}
    rows = 0
    for page in (pages if pages is not None else range(1, PAGES + 1)):
        url = LISTING if page == 1 else f"{LISTING}?page={page}&size=10"
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if page == 1:
                raise
            break
        soup = BeautifulSoup(r.text, "html.parser")
        page_days: list[str] = []
        for when in (soup.select_one("main") or soup).select("span.date"):
            li = when.find_parent("li")
            a = li.select_one('.title a[href^="/web/energia/"]') if li else None
            d = _DATE.search(when.get_text(strip=True))
            if not a or not d:
                continue
            rows += 1
            page_days.append(f"{d.group(3)}-{d.group(2)}-{d.group(1)}")
            title = " ".join(a.get_text(" ", strip=True).split())
            intro = li.select_one(".intro")
            lead = " ".join(intro.get_text(" ", strip=True).split()) if intro else ""
            if _SKIP.search(title) or is_local_noise(title) or not names_gas_local(title):
                continue
            sid = f"gas-pl-gov-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            _META[sid] = lead
            found.setdefault(sid, Candidate(sid, title, f"{d.group(3)}-{d.group(2)}-{d.group(1)}",
                                            urljoin(BASE, a["href"])))
        # Backfill: newest first, so stop after the first page that reaches before the window.
        if stop_before and (not page_days or min(page_days) < stop_before):
            break
    if not rows:
        raise CollectorError("gov.pl energy ministry listing carried no dated items: markup changed")
    if not found:
        raise QuietRun(f"No gas item among the {rows} newest Polish energy ministry releases", seen=rows)
    return LISTING, list(found.values())[:limit]


def fetch_content(session, candidate: Candidate) -> str:
    lead = _META.get(candidate.source_id) or ""
    try:
        r = get_with_retry(session, candidate.url, timeout=45)
        served = urlparse(r.url).path.rstrip("/") == urlparse(candidate.url).path.rstrip("/")
    except CollectorError:
        r, served = None, False
    if served:
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
            tag.decompose()
        text = html_to_text(soup.select_one("article") or soup.select_one("main") or soup).strip()
        if len(text) >= 300:
            return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
    parts = [candidate.title, lead,
             "Uwaga: portal gov.pl nie udostępnił pełnej treści komunikatu; wpis zawiera tytuł i lead "
             "opublikowany przez Ministerstwo Energii. Pełny tekst pod adresem źródłowym. "
             "(Note: gov.pl did not serve the article page; this record carries the title and the "
             "ministry's published lead. Full text at the source URL.)"]
    return "\n\n".join(p for p in parts if p)[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the same listing with ?page=N&size=10, newest first, until a
    page reaches before the window (as sources/pl_gov.py); the runner filters
    by date."""
    url, found = discover(session, pages=range(1, 80), stop_before=start, limit=None)
    return f"{url}?page=N&size=10 (gas filter)", found
