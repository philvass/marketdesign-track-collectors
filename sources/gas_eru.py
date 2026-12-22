"""ERÚ, gas — the Czech regulator, the gas counterpart of sources/eru.py.

Discovery: the same two routes sources/eru.py reads, with the opposite
filter.

1. The RSS feed of "Aktuální sdělení" (ten items with title, link and date):
   price decisions for gas, notices on the gas market rules.
2. "Veřejné konzultační procesy", the consultations now open: the ten-year
   development plan of the transmission system (NET4GAS), the network codes
   of the gas transmission, distribution and storage operators, draft price
   decisions and ordinances for gas. Titles only; the date stands at the head
   of each consultation page and is completed on fetch.

An item is kept when its title names gas (plyn, plynárenství, NET4GAS, the
transmission system, gas storage); a title naming gas and electricity
together is kept and is read by sources/eru.py as well, under its own id.
Statistics (storage filling levels, quarterly consumption), webinars and
consumer warnings are dropped. A consultation page is a short notice with the
consulted text attached, so the first attached PDF is read into the record.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "ERÚ (Energetický regulační úřad)"
DOCUMENT_TYPE = "REGULATOR"
# Consultation dates are only on the consultation pages.
DATE_REFINED_ON_FETCH = True

BASE = "https://eru.gov.cz"
FEED = f"{BASE}/aktualni-sdeleni/rss"
CONSULTATIONS = f"{BASE}/verejne-konzultacni-procesy"
MAX_CONSULTATIONS = 12

_DATE = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(20\d{2})\b")


def _wanted(title: str) -> bool:
    return names_gas("cs", title) and not is_routine("cs", title)


def _sid(url: str) -> str:
    return f"gas-eru-{slugify(url.rstrip('/').split('/')[-1], 120)}"


def _feed(session) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, FEED, timeout=45)
    try:
        items = ET.fromstring(r.content).findall(".//item")
    except ET.ParseError as exc:
        raise CollectorError(f"ERÚ feed did not parse: {exc}")
    if not items:
        raise CollectorError("ERÚ feed carried no items: format changed")
    out = []
    for item in items:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        if not title or not link or not _wanted(title):
            continue
        try:
            day = parsedate_to_datetime(item.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            day = None
        out.append(Candidate(_sid(link), title, day, link))
    return out, len(items)


def _consultations(session) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, CONSULTATIONS, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    links = (soup.find("main") or soup).select('a[href^="/navrh"]')
    if not links:
        raise CollectorError("ERÚ consultation page listed no drafts: markup changed")
    out = []
    for a in links:
        title = " ".join(a.get_text(" ", strip=True).split())
        if len(title) < 15 or not _wanted(title):
            continue
        url = urljoin(BASE, a["href"])
        out.append(Candidate(_sid(url), f"Veřejná konzultace ERÚ: {title}", None, url))
        if len(out) >= MAX_CONSULTATIONS:
            break
    return out, len(links)


def discover(session):
    found: dict[str, Candidate] = {}
    errors, seen = [], 0
    # The feed goes first: where a consultation is in both, its entry carries the date.
    for name, route in (("feed", _feed), ("consultations", _consultations)):
        try:
            items, n = route(session)
            seen += n
            for c in items:
                found.setdefault(c.source_id, c)
        except CollectorError as exc:
            errors.append(f"{name}: {exc}")
    if not seen:
        raise UpstreamUnavailable("ERÚ yielded nothing. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas item in the ERÚ notices and open consultations", seen=seen)
    return f"{FEED} + {CONSULTATIONS}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = soup.find("main") or soup
    attachment = body.select_one('a[href*="/sites/default/files/"][href$=".pdf"]')
    text = html_to_text(body)
    if not candidate.publication_date:
        m = _DATE.search(text[:600])
        if m:
            candidate.publication_date = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    if attachment and "konzultační proces" in text:
        url = urljoin(BASE, attachment["href"])
        try:
            pdf = extract_pdf_text(get_with_retry(session, url, timeout=90).content).strip()
            text += f"\n\n--- Konzultovaný dokument ({url}) ---\n{pdf}"
        except Exception as exc:  # the notice itself still stands
            text += f"\n\n(Přílohu se nepodařilo přečíst: {exc})"
    if len(text) < 300:
        raise CollectorError(f"ERÚ page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


NEWS = f"{BASE}/aktuality"


def discover_archive(session, start: str, end: str):
    """Backfill: the "Aktuality" listing (the feed's and the consultations'
    common archive) filtered to the gas sector (odvetvi[3]=3), ten a page,
    newest first, each row dated; walked by ?page=N until a page ends before
    the window."""
    found: dict[str, Candidate] = {}
    for page in range(40):
        r = get_with_retry(session, NEWS, timeout=45, params={"odvetvi[3]": "3", "page": page})
        soup = BeautifulSoup(r.text, "html.parser")
        days = []
        for row in (soup.find("main") or soup).select(".views-row-fieldset-content"):
            a, when = row.select_one("h3 a[href]"), row.select_one(".summary-date")
            m = _DATE.search(when.get_text(" ", strip=True)) if when else None
            if a is None or not m:
                continue
            day = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
            days.append(day)
            title = " ".join(a.get_text(" ", strip=True).split())
            if not (start <= day <= end) or not _wanted(title):
                continue
            if "konzultační proces" in row.get_text(" ", strip=True).lower():
                title = f"Veřejná konzultace ERÚ: {title}"
            url = urljoin(BASE, a["href"])
            found.setdefault(_sid(url), Candidate(_sid(url), title, day, url))
        if not days or min(days) < start:
            break
    return f"{NEWS}?odvetvi[3]=3&page=N (gas filter)", list(found.values())
