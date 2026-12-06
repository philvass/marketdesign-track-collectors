"""Croatian Ministry of Economy, oil — the government's caps on motor-fuel
prices and margins, compulsory oil stocks, refining and the JANAF pipeline.

The oil counterpart of sources/hr_gov.py, on the same route: the ministry's
"Vijesti" listing on mingo.gov.hr, three pages of ten server-rendered
entries, each a headline and a date. The site's robots.txt forbids a single
unrelated path.

Croatia caps the retail prices of petrol, diesel and LPG by a government
decree renewed every two weeks, with a capped trader margin. The ministry
proposes the decree and announces it here, together with changes to the
petroleum products market act, the compulsory oil stocks, biofuel
obligations and decisions about the Rijeka refinery and JANAF.

Kept: items that name a change to the rules (the decree's method, the
margin, excise, the stock obligation, a law or ordinance). Dropped: the
fortnightly notice of the prices that result ("Od utorka niže cijene
goriva"), which is a price bulletin, and ministerial meetings, visits and
conferences, where JANAF and oil are mentioned in passing.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, get_with_retry
from sources import hr_gov as _hr
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, is_price_bulletin, names_oil

INSTITUTION = "Ministry of Economy (Croatia), oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = _hr.BASE
LISTING = _hr.LISTING
PAGES = 3

_ITEM = re.compile(r"/vijesti/[^/?#]+/(\d+)$")
_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(20\d{2})")
_DROP = re.compile(r"ministarsk\w+ sastan|\bna \d+\. |P-TEC|CESEC|\w+ Dnevnik\w*|alternativn\w+ goriv", re.I)


def discover(session):
    found: dict[str, Candidate] = {}
    entries = 0
    for page in range(1, PAGES + 1):
        url = LISTING if page == 1 else f"{LISTING}?trazi=1&page={page}"
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if page == 1:
                raise
            break
        for item in BeautifulSoup(r.text, "html.parser").select(".news_item"):
            a = item.find("a", href=True)
            m = _ITEM.search(a["href"]) if a else None
            if not m:
                continue
            entries += 1
            title = clean(a.get_text(" ", strip=True))
            if not title or is_price_bulletin(title) or _DROP.search(title) or is_noise(title) \
                    or not names_oil(title, "hr"):
                continue
            when = item.select_one(".date")
            d = _DATE.search(when.get_text() if when else "")
            sid = f"oil-hr-gov-{m.group(1)}"
            found.setdefault(sid, Candidate(
                sid, title,
                f"{d.group(3)}-{int(d.group(2)):02d}-{int(d.group(1)):02d}" if d else None,
                urljoin(BASE, a["href"])))
    if not entries:
        raise CollectorError("Croatian ministry news listing carried no entries: markup changed")
    if not found:
        raise QuietRun(f"No oil or fuel rule among the {entries} newest Croatian ministry news items",
                       seen=entries)
    return LISTING, list(found.values())


# The article pages are the same whatever their subject.
fetch_content = _hr.fetch_content
