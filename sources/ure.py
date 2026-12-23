"""URE (ure.gov.pl) — Polish energy regulator.

Discovery: the server-rendered "aktualnosci" listing, whose article links carry
a numeric id and a slugged title. URE sets the tariffs, runs the renewable
auctions and publishes the president's positions on market rules.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)

INSTITUTION = "URE"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.ure.gov.pl"
LISTING = f"{BASE}/pl/urzad/informacje-ogolne/aktualnosci"
ARTICLE = re.compile(r"/aktualnosci/(\d+),")


def discover(session):
    r = get_with_retry(session, LISTING, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable("URE listing returned an empty response")
    soup = BeautifulSoup(r.text, "html.parser")

    found: dict[str, Candidate] = {}
    for a in soup.find_all("a", href=True):
        m = ARTICLE.search(a["href"])
        title = " ".join(a.get_text(" ", strip=True).split())
        if not m or len(title) < 20:
            continue
        sid = f"ure-{m.group(1)}"
        found.setdefault(sid, Candidate(sid, title, None, urljoin(BASE, a["href"])))

    if not found:
        raise UpstreamUnavailable("URE listing carried no article links")
    return LISTING, list(found.values())


# The listing gives no dates; they are read from the article page, so the
# freshness gate has to wait until after the fetch.
DATE_REFINED_ON_FETCH = True

PL_MONTHS = {"stycznia": 1, "lutego": 2, "marca": 3, "kwietnia": 4, "maja": 5,
             "czerwca": 6, "lipca": 7, "sierpnia": 8, "września": 9, "wrzesnia": 9,
             "października": 10, "pazdziernika": 10, "listopada": 11, "grudnia": 12}
_DATE_PL = re.compile(r"(\d{1,2})\s+(" + "|".join(PL_MONTHS) + r")\s+(20\d{2})", re.I)


def _last_date(text: str):
    """The publication date URE appends to a headline is its LAST date: the
    headline itself can name another ("... do 4 sierpnia 2036 r. 13 lipca
    2026"), and taking the first one dated two 2026 notices in 2036 and 2027."""
    found = list(_DATE_PL.finditer(text or ""))
    return found[-1] if found else None


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup
    text = html_to_text(body)

    if not candidate.publication_date:
        # URE writes dates in Polish words and appends them to the headline,
        # which is more reliable than the first numeric string in the body.
        m = _last_date(candidate.title) or _DATE_PL.search(text[:1500])
        if m:
            try:
                candidate.publication_date = datetime(
                    int(m.group(3)), PL_MONTHS[m.group(2).lower()],
                    int(m.group(1))).date().isoformat()
            except (ValueError, KeyError):
                pass
    if len(text.strip()) < 300:
        raise CollectorError(f"URE page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


ARCHIVE = f"{LISTING}?archiwum=1"


def _listing_rows(html: str):
    """(source id, title, date, url) for each article row of a listing page.
    The link text is the headline followed by the date in Polish words (the
    live run keeps it as the title, so it is kept here too)."""
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        m = ARTICLE.search(a["href"])
        title = " ".join(a.get_text(" ", strip=True).split())
        if not m or len(title) < 20:
            continue
        row = a.find_parent("li") or a.parent
        d = _last_date(title) or _last_date(" ".join(row.get_text(" ", strip=True).split()))
        day = None
        if d:
            try:
                day = datetime(int(d.group(3)), PL_MONTHS[d.group(2).lower()],
                               int(d.group(1))).date().isoformat()
            except (ValueError, KeyError):
                pass
        yield f"ure-{m.group(1)}", title, day, urljoin(BASE, a["href"])


def discover_archive(session, start: str, end: str):
    """Backfill. The news listing (?page=N, twenty a page) runs back only to
    30 June 2026; older items are in the archive view (?archiwum=1&page=N).
    Both are walked newest first until a page reaches before the window.
    Same source ids as the live run; the date is read from the row."""
    found: dict[str, Candidate] = {}
    for base, sep in ((LISTING, "?"), (ARCHIVE, "&")):
        for page in range(60):
            r = get_with_retry(session, base if page == 0 else f"{base}{sep}page={page}", timeout=45)
            days = []
            for sid, title, day, url in _listing_rows(r.text):
                if not day:
                    continue
                days.append(day)
                if start <= day <= end:
                    found.setdefault(sid, Candidate(sid, title, day, url))
            if not days or min(days) < start:
                break
    return f"{LISTING}?page=N + {ARCHIVE}&page=N", list(found.values())
