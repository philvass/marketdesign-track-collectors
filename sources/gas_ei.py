"""Energimarknadsinspektionen (Ei), gas — the Swedish energy markets
regulator, the gas counterpart of sources/ei.py.

Discovery: the same news archive sources/ei.py reads (ei.se/om-oss/nyheter),
through the same server-rendered search form, but submitted with the word
"gas" instead of "*". The search is full-text, so it also returns electricity
items that mention gas in passing; a test on the title and the lead keeps the
ones that are about gas. Two pages are read, ten items each.

Sweden's gas market is small (the west-coast network and Stockholm's), and Ei
writes little on it: the revenue caps for the gas network companies, their
methodology, and the Swedish side of EU gas rules. A quiet run is the normal
state here.

Not read: the weekly electricity price commentary, reminders to report data,
and the e-diarium of individual case files.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import names_gas_local, is_local_noise

INSTITUTION = "Energimarknadsinspektionen (Ei)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://ei.se"
LISTING = f"{BASE}/om-oss/nyheter"
PAGES = (f"{LISTING}?query=gas&submitButton=", f"{LISTING}?query=gas&startAtHit=10")
MAX_ITEMS = 20

_DATE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for n, page in enumerate(PAGES):
        try:
            r = get_with_retry(session, page, timeout=60)
        except CollectorError:
            if n == 0:
                raise
            break                      # the first page alone is still a valid run
        soup = BeautifulSoup(r.text, "html.parser")
        for li in soup.select("li.ei-search-result-news__item"):
            a = li.select_one("a.ei-search-result-news__link[href]")
            if not a:
                continue
            seen += 1
            href = urljoin(BASE, re.sub(r";jsessionid=[^?#]*", "", a["href"]).split("?")[0])
            title = " ".join(a.get_text(" ", strip=True).split())
            day = li.select_one(".ei-search-result-news__date")
            lead = li.select_one(".ei-search-result-news__description")
            lead = " ".join(lead.get_text(" ", strip=True).split()) if lead else ""
            m = _DATE.search(day.get_text() if day else "") or _DATE.search(href)
            if not title or is_local_noise(title) or not names_gas_local(title):
                continue
            sid = f"gas-ei-{slugify(href.rstrip('/').split('/')[-1])}"
            found.setdefault(sid, Candidate(sid, title, "-".join(m.groups()) if m else None, href))
            if len(found) >= MAX_ITEMS:
                break
    if not seen:
        raise CollectorError("Ei news search listed no items: markup or search form changed")
    if not found:
        raise QuietRun("No gas item among the Ei news that mention gas", seen=seen)
    return PAGES[0], list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    # The print header carries the time of the request, which would change the
    # text on every fetch.
    for tag in soup.select(".ei-print-only"):
        tag.decompose()
    body = soup.select_one("main") or soup
    # Every article ends with a list of the latest other news, which changes
    # whenever Ei publishes anything.
    text = html_to_text(body).split("\nFler nyheter\n")[0]
    if len(text.strip()) < 200:
        raise CollectorError(f"Ei page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
