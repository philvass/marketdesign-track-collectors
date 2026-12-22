"""ARERA, gas — Italian regulator, the gas counterpart of sources/arera.py.

Discovery: the same server-rendered listing of acts sources/arera.py reads,
filtered to the gas sector (settore=2) instead of electricity (settore=4),
for delibere and consultation documents (DCO). Each row carries the act's
sigla, and the sigla says what kind of act it is:

  /R/gas   regulation of the gas sector: transmission, storage and
           regasification tariffs and access rules, balancing, settlement,
           distribution tariffs and tenders, default services.
  /R/com   regulation common to gas and electricity.

Those two are kept. Sanctions (/S/), administration (/A), inquiries (/E) and
single-company approvals (/C) are not rules and are dropped, as are the
retail and consumer acts that also carry /R/gas: the monthly update of the
regulated supply price, the social bonus, commercial service quality, and
the valuations of single municipal distribution concessions.

The act text is PDF-only, linked from the detail page.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_west import is_retail

INSTITUTION = "ARERA"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.arera.it"
LISTING = f"{BASE}/atti-e-provvedimenti"
TYPES = ["Delibera", "Consultazione"]
SECTOR_GAS = "2"
SIGLA_KEEP = re.compile(r"/R/(gas|com)\b", re.I)
# The valuation of one municipality's distribution concession, several a month.
_SINGLE_CASE = re.compile(r"valore di rimborso", re.I)
_DATE = re.compile(r"(\d{2})/(\d{2})/(20\d{2})")


def _parse_listing(html, found: dict) -> int:
    """Add the kept acts of one listing page to found; return the rows read."""
    soup = BeautifulSoup(html, "html.parser")
    rows = 0
    for link in soup.select('a[href^="/atti-e-provvedimenti/dettaglio/"]'):
        sigla_el = link.select_one(".sigla-atto")
        title_el = link.select_one(".testo-atto p") or link.select_one(".testo-atto")
        date_el = link.select_one(".data-atto")
        sigla = " ".join(sigla_el.get_text(" ", strip=True).split()) if sigla_el else ""
        title = " ".join(title_el.get_text(" ", strip=True).split()) if title_el else ""
        if not sigla or not title:
            continue
        rows += 1
        if not SIGLA_KEEP.search(sigla) or is_retail(title) or _SINGLE_CASE.search(title):
            continue
        date = None
        m = _DATE.search(date_el.get_text(" ", strip=True)) if date_el else None
        if m:
            try:
                date = datetime.strptime(m.group(0), "%d/%m/%Y").date().isoformat()
            except ValueError:
                pass
        sid = f"gas-arera-{slugify(sigla)}"
        found.setdefault(sid, Candidate(sid, f"{sigla} — {title}"[:300], date,
                                        urljoin(BASE, link["href"])))
    return rows


def discover(session):
    found: dict[str, Candidate] = {}
    rows = 0
    errors = []
    for tipologia in TYPES:
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={
                "tipologia": tipologia, "settore": SECTOR_GAS, "numelements": "25"})
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        rows += _parse_listing(r.text, found)
    if not rows:
        raise UpstreamUnavailable(
            "ARERA gas listing showed no acts" + (": " + "; ".join(errors)[:300] if errors else ""))
    if not found:
        raise QuietRun("No /R/gas or /R/com act among the newest ARERA gas-sector acts", seen=rows)
    return f"{LISTING} (Delibera+Consultazione, settore gas)", list(found.values())


def discover_archive(session, start: str, end: str):
    """Backfill: as sources/arera.py, the listing takes a year and 100 rows a page."""
    found: dict[str, Candidate] = {}
    for year in range(int(start[:4]), int(end[:4]) + 1):
        for tipologia in TYPES:
            for page in range(1, 11):
                r = get_with_retry(session, LISTING, timeout=60, params={
                    "tipologia": tipologia, "settore": SECTOR_GAS, "anno": str(year),
                    "numelements": "100", "pagina": str(page)})
                if _parse_listing(r.text, found) < 100:
                    break
    return f"{LISTING} (settore gas, anno, numelements=100)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    text = html_to_text(soup.find("main") or soup)
    pdf_link = soup.select_one('a[href^="/fileadmin/allegati/docs/"][href$=".pdf"]')
    if pdf_link:
        try:
            pr = get_with_retry(session, urljoin(BASE, pdf_link["href"]), timeout=90)
            pdf_text = extract_pdf_text(pr.content)
            if pdf_text:
                text = pdf_text + "\n\n" + text
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]
