"""MIMIT — the Italian Ministry of Enterprises and Made in Italy: critical
raw materials, steel and scrap.

Discovery: two kinds of server-rendered listing on mimit.gov.it. robots.txt
disallows the CMS internals and the site search; neither is used.

1. "Normativa": the ministry's own acts, by kind (ministerial,
   interministerial and directorial decrees, circulars and notices). This is
   where the measures appear as texts: the committee and procedures under
   the critical raw materials decree-law, the export notification regime for
   metal scrap, steel safeguard and surveillance notices. Each title starts
   with the kind and date of the act, which is used as the publication date.
   Three pages of ten are read per kind, because metals acts are months apart.
2. The press room, for decisions announced by release (three pages of
   twenty).

The ministry covers all of industry, telecoms, space and consumer policy, so
an Italian metals filter does the selecting. In the press room a title must
also name an instrument, and the company crisis tables the ministry chairs
(single steelworks, single plants), incentives and visits are dropped.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from core import (Candidate, CollectorError, QuietRun, extract_pdf_text, get_with_retry,
                  looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.metals_common import REGION  # noqa: F401
from sources.metals_common_eu import metals_title, page_text, rule_title, soup_of

INSTITUTION = "MIMIT (Italian Ministry of Enterprises and Made in Italy)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = "https://www.mimit.gov.it"
PRESS = f"{BASE}/it/notizie-stampa"
PRESS_PAGES = 3
ACT_PAGES = 3                                # ten acts a page
ACTS = tuple(f"{BASE}/it/normativa/{s}" for s in (
    "decreti-ministeriali", "decreti-interministeriali", "decreti-direttoriali",
    "circolari-note-direttive-e-atti-di-indirizzo", "notifiche-e-avvisi"))

_MONTHS = {"gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
           "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12}
_DATE = re.compile(r"(\d{1,2})[°º]?\s+([a-z]+)\s+(20\d{2})", re.I)
# "Microchip" and "silicon" projects pass the metals vocabulary; they are not metals rules.
_NOT_METALS = re.compile(r"microchip|semicondutt|silicon box|chips? act", re.I)


def _day(raw: str) -> str | None:
    m = _DATE.search(raw or "")
    month = _MONTHS.get(m.group(2).lower()) if m else None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}" if month else None


def _rows(session, url):
    soup = soup_of(get_with_retry(session, url, timeout=45))
    for li in soup.select("li.list-title"):
        a = li.select_one("h2 a[href]")
        if a:
            when = li.select_one("p.list-date")
            yield (" ".join(a.get_text(" ", strip=True).split()), urljoin(BASE, a["href"]),
                   when.get_text(" ", strip=True) if when else "")


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    errors: list[str] = []
    for url in ACTS:
        for page in range(ACT_PAGES):
            try:
                for title, link, _ in _rows(session, url + (f"?start={page * 10}" if page else "")):
                    seen += 1
                    if metals_title(title) and not _NOT_METALS.search(title):
                        sid = f"metals-mimit-atto-{slugify(link.rstrip('/').split('/')[-1])}"
                        found.setdefault(sid, Candidate(sid, title, _day(title), link))
            except CollectorError as exc:
                errors.append(str(exc)[:120])
                break
    for page in range(PRESS_PAGES):
        try:
            for title, link, when in _rows(session, PRESS + (f"?start={page * 20}" if page else "")):
                seen += 1
                if rule_title(title) and not _NOT_METALS.search(title):
                    sid = f"metals-mimit-nota-{slugify(link.rstrip('/').split('/')[-1])}"
                    found.setdefault(sid, Candidate(sid, title, _day(when), link))
        except CollectorError as exc:
            errors.append(str(exc)[:120])
            break
    if not seen:
        raise CollectorError("MIMIT listings unreadable. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No metals act or release on the MIMIT listings this run", seen=seen)
    return f"{BASE}/it/normativa + {PRESS}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    text = page_text(session, candidate, selectors=(".item-page", "main"), minimum=200,
                     cut=("Questa pagina ti è stata utile", "'Non hai validato"))
    if "/normativa/" not in candidate.url:
        return text
    # An act's page is two lines and a PDF: the act is the PDF. Read the first one.
    try:
        soup = soup_of(get_with_retry(session, candidate.url, timeout=45))
        node = soup.select_one(".item-page") or soup
        link = next((a["href"] for a in node.select("a[href]")
                     if a["href"].lower().split("?")[0].endswith(".pdf")), None)
        if link:
            r = get_with_retry(session, urljoin(BASE, link), timeout=60)
            if looks_like_pdf(r):
                pdf = extract_pdf_text(r.content)
                if len(pdf) >= 200:
                    text = f"{text}\n\n{pdf}"
    except Exception:  # a scanned or missing PDF leaves the page text standing
        pass
    return text[:MAX_CONTENT_CHARS]
