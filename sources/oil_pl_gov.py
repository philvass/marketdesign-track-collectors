"""Polish Ministry of Energy, oil — compulsory fuel stocks, the biofuel
target, fuel-quality rules and the fuel price cap mechanism.

The oil counterpart of sources/pl_gov.py and sources/gas_pl_gov.py, on the
same route: the ministry's "Wiadomości" listing on gov.pl/web/energia (ten
releases a page with date, title and lead; the three newest pages). gov.pl's
robots.txt allows everything.

The ministry drafts the act on stocks of crude oil and petroleum products
(the intervention stocks that the strategic reserves agency RARS holds and
obligated companies fund through the stock fee), the biocomponents and
liquid biofuels act with its national indicative target (NCW), the fuel
quality regulations, and the rules of the maximum retail fuel price. The
electricity and gas adapters skip all of these; this one keeps them.

Dropped by title: the daily notice of the maximum retail fuel price itself,
which is a price bulletin (the cap is recalculated every working day by a
fixed formula; a change to the mechanism is announced separately and is
kept), summits, meetings and visits, competitions and calls for applications,
and gaseous-fuel items.

RARS's own pages on gov.pl/web/rars carry reserve logistics, aid deliveries
and events, and its notices register is filled by a script; it is not read.

Content: the article page; when gov.pl answers with a redirect to its home
page, as it sometimes does, the record carries the title and the ministry's
lead from the listing and says so (the same fallback as sources/pl_gov.py).
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, get_with_retry, html_to_text, slugify,
                  MAX_CONTENT_CHARS)
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, is_price_bulletin, names_oil

INSTITUTION = "Polish Ministry of Energy, oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = "https://www.gov.pl"
LISTING = f"{BASE}/web/energia/wiadomosci"
PAGES = 3
MAX_ITEMS = 15

_DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
_SKIP = re.compile(r"konkurs\w*|rozmow\w+|gospodarzem|dołącz do|wizyt\w+|konferencj\w+|szczyt\w*|"
                   r"paliw\w* gazow|paliw\w* jądrow|paliw\w* stał|paliw\w* węglow|pozwoleni\w* na budowę",
                   re.I)

_META: dict[str, str] = {}


def discover(session):
    found: dict[str, Candidate] = {}
    rows = 0
    for page in range(1, PAGES + 1):
        url = LISTING if page == 1 else f"{LISTING}?page={page}&size=10"
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if page == 1:
                raise
            break
        soup = BeautifulSoup(r.text, "html.parser")
        for when in (soup.select_one("main") or soup).select("span.date"):
            li = when.find_parent("li")
            a = li.select_one('.title a[href^="/web/energia/"]') if li else None
            d = _DATE.search(when.get_text(strip=True))
            if not a or not d:
                continue
            rows += 1
            title = clean(a.get_text(" ", strip=True))
            intro = li.select_one(".intro")
            lead = clean(intro.get_text(" ", strip=True) if intro else "")
            if is_price_bulletin(title) or _SKIP.search(title) or is_noise(title) \
                    or not names_oil(title, "pl"):
                continue
            sid = f"oil-pl-gov-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            _META[sid] = lead
            found.setdefault(sid, Candidate(sid, title, f"{d.group(3)}-{d.group(2)}-{d.group(1)}",
                                            urljoin(BASE, a["href"])))
    if not rows:
        raise CollectorError("gov.pl energy ministry listing carried no dated items: markup changed")
    if not found:
        raise QuietRun(f"No oil or fuel rule among the {rows} newest Polish energy ministry releases",
                       seen=rows)
    return LISTING, list(found.values())[:MAX_ITEMS]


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
