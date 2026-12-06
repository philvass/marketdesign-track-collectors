"""North Sea Transition Authority (NSTA) — the UK's upstream oil and gas
regulator: licensing rounds, strategy, guidance, consultations, levy.

Discovery: the "News and publications" listing on nstauthority.co.uk, server
rendered cards with a date, a title and a category; the first three pages
(54 items) are read. robots.txt closes only the site's system folders.

The authority awards and administers production licences on the UK
continental shelf, sets the stewardship expectations and the strategy that
licensees must follow, consults on changes to them and charges the industry
levy. Everything it publishes is oil and gas, so the test here is the other
way round: a title must name an instrument (a licensing round, a
consultation, a strategy or plan, guidance, expectations, a levy, a bill,
regulations, a direction). Dropped: the consent or fine that concerns one
named field or company, production and emissions reports, benchmarking and
cost statistics, technology and supply-chain items, recruitment, and the
carbon-storage rounds, which are not oil.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify, MAX_CONTENT_CHARS
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, page_text

INSTITUTION = "North Sea Transition Authority (NSTA)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.nstauthority.co.uk"
LISTING = f"{BASE}/news-publications/"
PAGES = 3

_INSTRUMENT = re.compile(
    r"licensing round|licen[cs]e (?:round|awards?|extension|terms|offers?)|offshore licen|"
    r"consult|strategy|\bplan\b|guidance|expectations?|requirements?|\blevy\b|fees?\b|"
    r"\bbill\b|\bact\b|regulations?|direction|polic(?:y|ies)|framework|interim arrangements|"
    r"production (?:consent|permit)s? (?:policy|regime)|flaring and venting (?:guidance|policy)|"
    r"tieback|new licen", re.I)
_DROP = re.compile(
    r"carbon storage|carbon dioxide|\bCCS\b|hydrogen|fined|fine[sd]? |sanction notice|"
    r"grants consent|consent for|approv\w+ (?:for|of) the|report\b|benchmark|unit operating cost|"
    r"emissions down|recruit|supply chain|technology|insights|awards? ceremony|"
    r"approach to consulting|business plan|annual|corporate plan|survey|data\b|wind", re.I)


def _date(raw: str) -> str | None:
    try:
        return datetime.strptime(clean(raw), "%d %b %Y").date().isoformat()
    except ValueError:
        return None


def discover(session):
    found: dict[str, Candidate] = {}
    cards = 0
    for page in range(1, PAGES + 1):
        try:
            r = get_with_retry(session, LISTING if page == 1 else f"{LISTING}?page={page}", timeout=45)
        except CollectorError:
            if page == 1:
                raise
            break
        for card in BeautifulSoup(r.text, "html.parser").select("div.article-content"):
            a = card.select_one("a.article-title[href]")
            if not a:
                continue
            cards += 1
            title = clean(a.get_text(" ", strip=True))
            if not title or _DROP.search(title) or not _INSTRUMENT.search(title):
                continue
            when = card.select_one(".article-meta")
            sid = f"oil-nsta-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            found.setdefault(sid, Candidate(sid, title, _date(when.get_text() if when else ""),
                                            urljoin(BASE, a["href"])))
    if not cards:
        raise CollectorError("NSTA news listing showed no cards: markup changed")
    if not found:
        raise QuietRun(f"No rule item among the {cards} newest NSTA publications", seen=cards)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    text = page_text(session, candidate.url, ("main", "#Main", "article"), "NSTA")
    return text[:MAX_CONTENT_CHARS]
