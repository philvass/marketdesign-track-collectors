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
    m = _DATE_PL.search(text or "")
    try:
        if m:
            return datetime(int(m.group(3)), PL_MONTHS[m.group(2).lower()],
                            int(m.group(1))).date().isoformat()
        n = _DATE_NUM.search(text or "")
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


def discover(session):
    found: dict[str, Candidate] = {}
    errors, seen = [], 0
    try:
        for num, title, url in _links(session, NEWS, _NEWS_ARTICLE):
            seen += 1
            # The headline link carries the date; a later link to the same article carries the lead.
            head = _DATE_PL.split(title)[0].strip() or title
            if not names_gas("pl", head) or is_routine("pl", head):
                continue
            sid = f"gas-ure-{num}"
            found.setdefault(sid, Candidate(sid, head[:300], _date(title), url))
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
