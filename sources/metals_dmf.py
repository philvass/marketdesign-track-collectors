"""Norwegian Directorate of Mining (Direktoratet for mineralforvaltning, DMF).

Discovery: the directorate's "Aktuelt" listing on dirmin.no (Drupal, server
rendered, twelve items a page; the two newest pages are read). robots.txt
restricts only CMS internals.

DMF administers the Norwegian Minerals Act: exploration and extraction
rights, operating licences, the annual fee on rights, supervision. It
announces here how the law is applied: the new Minerals Act in force from
1 July 2026 and its regulations, the annual fee and its deadlines,
exemptions granted by the ministry, guidance and consultations. Kept: titles
that name an instrument of that kind. Dropped: job adverts, opening hours,
cooperation agreements, resource statistics and events.

Not read: the ministry itself (regjeringen.no), which answers an automated
client with a bot challenge.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify
from sources.metals_common import REGION  # noqa: F401
from sources.metals_common_eu import NOISE_EU, page_text, soup_of

INSTITUTION = "Norwegian Directorate of Mining (DMF)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.dirmin.no"
LISTING = f"{BASE}/aktuelt"
PAGES = 2

_DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
# Everything the directorate publishes is about minerals, so the test is the instrument.
_RULE = re.compile(
    r"minerallov|\blov\b|loven|forskrift|høring|vederlag|årsavgift|avgift|unntak|regelverk|"
    r"veileder|retningslinje|driftskonsesjon|konsesjonsplikt|sikkerhetsstillelse|"
    r"økonomisk sikkerhet|frist|tilsyn|rapportering|strategi|mineralstrategi", re.I)
_DROP = re.compile(r"sommerjobb|åpningstider|stilling|lanserer|avtale med|oppdaterte tall|"
                   r"konferanse|seminar|saksbehandling$", re.I)


def _wanted(title: str) -> bool:
    return bool(_RULE.search(title)) and not (_DROP.search(title) or NOISE_EU.search(title))


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(PAGES):
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={"page": page} if page else None)
        except CollectorError:
            if not page:
                raise
            break
        for a in soup_of(r).select('a[rel="bookmark"][href^="/aktuelt/"]'):
            head = a.select_one(".teaser-title")
            title = " ".join((head or a).get_text(" ", strip=True).split())
            if not title:
                continue
            seen += 1
            if not _wanted(title):
                continue
            when = a.select_one(".publish-date")
            d = _DATE.search(when.get_text(" ", strip=True)) if when else None
            sid = f"metals-dmf-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            found.setdefault(sid, Candidate(
                sid, title, f"{d.group(3)}-{d.group(2)}-{d.group(1)}" if d else None,
                urljoin(BASE, a["href"])))
    if not seen:
        raise CollectorError("dirmin.no listing carried no items: markup changed")
    if not found:
        raise QuietRun("No rule item among the newest DMF announcements", seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return page_text(session, candidate, selectors=("main",), minimum=200,
                     cut=("Tilbake til toppen",))
