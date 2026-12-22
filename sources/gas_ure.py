"""URE, gas — the Polish regulator, the gas counterpart of sources/ure.py.

Discovery: three server-rendered listings on ure.gov.pl, whose article links
carry a numeric id and a slugged title.

1. Aktualności, the listing sources/ure.py reads, kept here when the headline
   names gas ("Rynek gazu: ..." is the office's own prefix): consultations on
   the discounts, multipliers and seasonal factors of the transmission tariff,
   the tariff decisions for GAZ-SYSTEM, storage and LNG.
2. Paliwa gazowe / Europejski rynek gazu / Decyzje: the president's decisions
   under the EU gas network codes (congestion management procedures, the list
   of relevant points, incremental capacity projects, trading on adjacent
   balancing areas).
3. Paliwa gazowe / Europejski rynek gazu / Konsultacje: the consultations
   opened under the same codes.

The article id is the same wherever an article is listed, so an item on two
listings is one candidate. News headlines end with their date in Polish
words; the two gas listings give none, so it is read from the article page.

Dropped: supplier-switching figures, average prices, reporting duties,
individual concessions and certificates. Not read: the "Informacje" page of
the same section (summaries of ACER reports) and the tariff register on
bip.ure.gov.pl (individual decisions).
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "URE"
DOCUMENT_TYPE = "REGULATOR"
# The gas listings give no dates; they are read from the article page.
DATE_REFINED_ON_FETCH = True

BASE = "https://www.ure.gov.pl"
NEWS = f"{BASE}/pl/urzad/informacje-ogolne/aktualnosci"
GAS_SECTION = f"{BASE}/pl/paliwa-gazowe/europejski-rynek-gazu-1"
GAS_LISTINGS = (f"{GAS_SECTION}/decyzje", f"{GAS_SECTION}/konsultacje")
MAX_PER_GAS_LISTING = 4

_NEWS_ARTICLE = re.compile(r"/aktualnosci/(\d+),")
_GAS_ARTICLE = re.compile(r"/europejski-rynek-gazu-1/(?:decyzje|konsultacje)/(\d+),")
PL_MONTHS = {"stycznia": 1, "lutego": 2, "marca": 3, "kwietnia": 4, "maja": 5,
             "czerwca": 6, "lipca": 7, "sierpnia": 8, "września": 9, "wrzesnia": 9,
             "października": 10, "pazdziernika": 10, "listopada": 11, "grudnia": 12}
_DATE_PL = re.compile(r"(\d{1,2})\s+(" + "|".join(PL_MONTHS) + r")\s+(20\d{2})", re.I)
_PUBLISHED = re.compile(r"Data publikacji\s*:\s*(\d{2})\.(\d{2})\.(20\d{2})")
_DATE_NUM = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b")


def _date(text: str) -> str | None:
    # A listing headline ends with its publication date; an earlier date in
    # it is a deadline or term ("do 4 sierpnia 2036 r. 13 lipca 2026"), so
    # the last date is the one wanted.
    pl = list(_DATE_PL.finditer(text or ""))
    m = pl[-1] if pl else None
    try:
        if m:
            return datetime(int(m.group(3)), PL_MONTHS[m.group(2).lower()],
                            int(m.group(1))).date().isoformat()
        num = list(_DATE_NUM.finditer(text or ""))
        n = num[-1] if num else None
        if n:
            return datetime(int(n.group(3)), int(n.group(2)), int(n.group(1))).date().isoformat()
    except (ValueError, KeyError):
        pass
    return None


def _links(session, url: str, pattern):
    r = get_with_retry(session, url, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable(f"URE listing returned an empty response: {url}")
    soup = BeautifulSoup(r.text, "html.parser")
    for a in soup.find_all("a", href=True):
        m = pattern.search(a["href"])
        title = " ".join(a.get_text(" ", strip=True).split())
        if m and len(title) >= 20:
            yield m.group(1), title, urljoin(BASE, a["href"])


def _news(session, url: str, found: dict, last_date: bool = False) -> tuple[int, list[str]]:
    """Add the gas headlines of one news page to found; return (links read, dates seen).

    last_date (archive): the headline's own date is the one it ends on; a
    headline can name another date before it ("... do 4 sierpnia 2036 r.
    13 lipca 2026") and a lead can quote any date, so leads give no date to
    the paging stop."""
    seen, dates = 0, []
    for num, title, link in _links(session, url, _NEWS_ARTICLE):
        seen += 1
        # The headline link carries the date; a later link to the same article carries the lead.
        head = _DATE_PL.split(title)[0].strip() or title
        day = _date(title)
        if last_date:
            # Only a headline ends on its date; a lead can quote any date.
            hits = list(_DATE_PL.finditer(title))
            if hits and hits[-1].end() == len(title):
                head = title[:hits[-1].start()].strip() or title
                day = _date(hits[-1].group(0))
                dates.append(day)
        elif day and head != title:
            dates.append(day)
        if not names_gas("pl", head) or is_routine("pl", head):
            continue
        sid = f"gas-ure-{num}"
        found.setdefault(sid, Candidate(sid, head[:300], day, link))
    return seen, dates


def discover(session):
    found: dict[str, Candidate] = {}
    errors, seen = [], 0
    try:
        seen += _news(session, NEWS, found)[0]
    except CollectorError as exc:
        errors.append(str(exc))
    for listing in GAS_LISTINGS:
        try:
            n = 0
            for num, title, url in _links(session, listing, _GAS_ARTICLE):
                seen += 1
                if n >= MAX_PER_GAS_LISTING or is_routine("pl", title):
                    continue
                sid = f"gas-ure-{num}"
                if sid not in found:
                    found[sid] = Candidate(sid, title[:300], None, url)
                n += 1
        except CollectorError as exc:
            errors.append(str(exc))
    if not seen:
        raise UpstreamUnavailable("URE listings carried no article links. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas item on the URE news and gas-market listings", seen=seen)
    # Article ids rise with time, so the newest come first whichever listing they are on.
    items = sorted(found.values(), key=lambda c: int(c.source_id.rsplit("-", 1)[1]), reverse=True)
    return f"{NEWS} + {GAS_LISTINGS[0]} + {GAS_LISTINGS[1]}", items


def discover_archive(session, start: str, end: str):
    """Backfill (audit, Dec 2026). The news listing pages back to about 30 June
    (?page=N); older news sits in the archive view (?archiwum=1&page=N), both
    ten a page, newest first. Paging stops once a page reaches before start.
    The gas decisions page with ?page=N; the consultations fit on one page.
    Those two give no date, so each article is read here for its
    "Data publikacji", as fetch_content does."""
    found: dict[str, Candidate] = {}
    for params in ("page={}", "archiwum=1&page={}"):
        for page in range(12):
            seen, dates = _news(session, f"{NEWS}?{params.format(page)}", found, last_date=True)
            if not seen or (dates and min(dates) < start):
                break
            time.sleep(0.5)
    gas: dict[str, Candidate] = {}
    for listing in (f"{GAS_LISTINGS[0]}?page={{}}", GAS_LISTINGS[1]):
        for page in range(6):
            before = len(gas)
            for num, title, url in _links(session, listing.format(page), _GAS_ARTICLE):
                sid = f"gas-ure-{num}"
                if sid not in found and not is_routine("pl", title):
                    gas.setdefault(sid, Candidate(sid, title[:300], None, url))
            # Past the last page the site serves the last page again.
            if len(gas) == before or "{}" not in listing:
                break
            time.sleep(0.5)
    for c in gas.values():
        try:
            r = get_with_retry(session, c.url, timeout=45)
        except CollectorError:
            continue
        m = _PUBLISHED.search(r.text)
        c.publication_date = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None
        found[c.source_id] = c
        time.sleep(0.5)
    return f"{NEWS} (+archiwum) + {GAS_LISTINGS[0]} (paged) + {GAS_LISTINGS[1]}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup
    text = html_to_text(body)
    if not candidate.publication_date:
        # The page footer states "Data publikacji : dd.mm.yyyy"; dates in the body
        # are those of the decision or of its entry into force.
        m = _PUBLISHED.search(r.text)
        candidate.publication_date = (f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m
                                      else _date(text[:1500]))
    if len(text.strip()) < 300:
        raise CollectorError(f"URE page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
