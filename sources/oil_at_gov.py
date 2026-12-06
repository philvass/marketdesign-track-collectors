"""Austrian Federal Ministry of Economy, Energy and Tourism (BMWET), oil —
the fuel price brake, compulsory oil stocks and fuel rules.

The oil counterpart of sources/at_gov.py, on the same route: the
server-rendered list "Aktuelle Pressemeldungen", ten cards a page with date
and headline; the first two pages are read. robots.txt closes only the
search, syndication and test folders.

The ministry is responsible for the price rules on motor fuels (the
Spritpreisbremse and the ordinance that limits when filling stations may
raise prices), for the Erdölbevorratungsgesetz under which importers must
hold compulsory emergency reserves (carried out by ELG, the central
stockholding company) and for releases of those reserves by ordinance. The
list shows no lead, so the test works on headlines alone.

Not covered: ELG (elg.at) publishes no dated rule stream, only its service
pages.
"""
from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify
from sources import at_gov as _at
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, names_oil

INSTITUTION = "Austrian Federal Ministry of Economy, Energy and Tourism (BMWET), oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = _at.BASE
LISTING = _at.LISTING
PAGES = _at.PAGES


def discover(session):
    found: dict[str, Candidate] = {}
    cards = 0
    for url in PAGES:
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if url == LISTING:
                raise
            break                                   # the second page is a bonus
        for li in BeautifulSoup(r.text, "html.parser").select("li.overview-item"):
            a = li.find("a", href=True)
            head = li.select_one(".card-title-heading")
            day = li.select_one(".card-date")
            if not a or not head:
                continue
            cards += 1
            title = clean(head.get_text(" ", strip=True))
            if is_noise(title) or not names_oil(title, "de"):
                continue
            slug = a["href"].rstrip("/").split("/")[-1].removesuffix(".html")
            sid = f"oil-at-gov-{slugify(slug)}"
            found.setdefault(sid, Candidate(sid, title, _at._date(day.get_text() if day else ""),
                                            urljoin(BASE, a["href"])))
    if not cards:
        raise CollectorError("BMWET press list showed no cards: markup changed")
    if not found:
        raise QuietRun(f"No oil or fuel item among the {cards} latest BMWET press releases",
                       seen=cards)
    return LISTING, list(found.values())


# The release pages are the same whatever their subject.
fetch_content = _at.fetch_content
