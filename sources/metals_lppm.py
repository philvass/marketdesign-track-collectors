"""LPPM — London Platinum and Palladium Market: Good Delivery, sponge
accreditation and responsible sourcing for platinum-group metals.

Discovery: the news archive, lppm.com/news (server rendered, five items a
page; the three newest pages are read). robots.txt allows everything except
/api/.

The LPPM keeps the Good Delivery lists for platinum and palladium plate and
ingot and the sponge accreditation lists, publishes the Responsible Platinum
and Palladium Guidance and its governance, and announces changes to the
administration of the LBMA Platinum and Palladium prices. The archive is
short and almost wholly rule items: list admissions and removals, guidance
revisions, price-auction changes. Events and membership items are dropped.

A list admission names one refiner. It is kept because the list is the
market rule: it decides whose metal is deliverable in London and Zurich.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from core import Candidate, CollectorError, QuietRun, get_with_retry
from sources.metals_common import REGION  # noqa: F401
from sources.metals_common_eu import page_text, soup_of

INSTITUTION = "LPPM (London Platinum and Palladium Market)"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BASE = "https://www.lppm.com"
LISTING = f"{BASE}/news"
PAGES = 3

_ID = re.compile(r"_(\d+)\.html")
_DROP = re.compile(
    r"\b(dinner|reception|seminar|conference|webinar|event|platinum week|golf|"
    r"new (?:full|associate|affiliate) member|joins? as|appoint\w*|chairman|chair\b|obituary)\b", re.I)


def _day(raw: str) -> str | None:
    try:
        return datetime.strptime(" ".join(raw.split()), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(1, PAGES + 1):
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={"pn": page} if page > 1 else None)
        except CollectorError:
            if page == 1:
                raise
            break
        for item in soup_of(r).select("div.item"):
            a = item.select_one("h4 a[href]")
            m = _ID.search(a["href"]) if a else None
            if not m:
                continue
            seen += 1
            title = " ".join(a.get_text(" ", strip=True).split())
            if not title or _DROP.search(title):
                continue
            when = item.select_one("p.dte")
            sid = f"metals-lppm-{m.group(1)}"
            found.setdefault(sid, Candidate(
                sid, title, _day(when.get_text(" ", strip=True)) if when else None,
                urljoin(BASE, a["href"])))
    if not seen:
        raise CollectorError("LPPM news archive listed no items: markup changed")
    if not found:
        raise QuietRun("No rule item in the LPPM news archive", seen=seen)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return page_text(session, candidate, selectors=(".content", "main"), minimum=200)
