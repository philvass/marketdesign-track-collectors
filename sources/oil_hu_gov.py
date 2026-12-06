"""Hungarian Ministry of Economy and Energy, oil — the strategic oil stocks,
fuel price and margin interventions, hydrocarbon concessions (kormany.hu).

The oil counterpart of sources/hu_gov.py, on the same route: two
server-rendered pages of the government portal, the ministry's own page with
its five latest items and the portal's front page with the ten latest items
of the whole government. The full news lists are filled by scripts from
/publicapi, which robots.txt closes to every agent, so they are not read.
The consequence is a short window: an item that leaves both cards before a
run is missed.

What appears here for oil: releases from and refilling of the strategic
crude and product stocks (held by the stockholding association MSZKSZ),
government decrees on fuel prices and retail margins (the price stop and the
margin cap), supply measures around the Druzhba pipeline and the Danube
refinery, and the hydrocarbon concession rounds. The headline and the lead
are tested together.

Not covered: MSZKSZ's own site did not present a valid certificate to the
collector, so it is not read.
"""
from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify
from sources import hu_gov as _hu
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, names_oil

INSTITUTION = "Hungarian Ministry of Economy and Energy, oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = _hu.BASE
PAGES = _hu.PAGES


def discover(session):
    found: dict[str, Candidate] = {}
    cards, errors = 0, []
    for url in PAGES:
        try:
            r = get_with_retry(session, url, timeout=60)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        for a in BeautifulSoup(r.text, "html.parser").select('a.article-card__link[href^="/hirek/"]'):
            head = a.select_one(".article-card__title")
            title = clean(head.get_text(" ", strip=True) if head else a.get("aria-label", ""))
            if not title:
                continue
            cards += 1
            lead_el = a.select_one(".article-card__description")
            lead = clean(lead_el.get_text(" ", strip=True) if lead_el else "")
            if is_noise(title) or not names_oil(f"{title} {lead}", "hu"):
                continue
            day = a.select_one(".article-card__date")
            sid = f"oil-hu-gov-{slugify(a['href'].rstrip('/').split('/')[-1], 140)}"
            found.setdefault(sid, Candidate(sid, title, _hu._date(day.get_text() if day else ""),
                                            urljoin(BASE, a["href"])))
    if not cards:
        raise CollectorError("kormany.hu pages showed no news cards: markup changed or pages now "
                             "script-built. " + " | ".join(errors)[:200])
    if not found:
        raise QuietRun(f"No oil or fuel item among the {cards} news cards on kormany.hu this run",
                       seen=cards)
    return " + ".join(PAGES), list(found.values())


# The article pages are the same whatever their subject.
fetch_content = _hu.fetch_content
