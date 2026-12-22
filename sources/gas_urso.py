"""ÚRSO, gas — the Slovak regulator, the gas counterpart of sources/urso.py.

Discovery: the same two server-rendered pages sources/urso.py reads.

1. Aktuality, the office's news: cards with date, headline and a one-line
   lead, ten a page. Gas is a small share of it (a handful of items a year:
   regulated gas prices, positions on gas import rules and security of
   supply, draft ordinances), so four pages are read where the electricity
   adapter reads two.
2. Verejné konzultačné procesy, where a notice is posted while a consultation
   is open (the operating rules of the gas network operators among them).
   Closed notices are commented out of the page by the office, so the page is
   often empty, which is a valid answer.

A card is kept when its headline or lead names gas. The cross-sector items
that set the gas framework together with the others (the regulatory policy
for the coming period, the yearly price proceedings, "ceny energií") are kept
as well and are also read by sources/urso.py under its own id. Meetings,
appointments and the annual report are dropped.

Not read: the registers of price and substantive decisions, thousands of
individual rulings per year addressed to named companies.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "ÚRSO (Úrad pre reguláciu sieťových odvetví)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.urso.gov.sk"
NEWS = f"{BASE}/aktuality/"
NEWS_PAGES = (NEWS, f"{NEWS}?page=2", f"{NEWS}?page=3", f"{NEWS}?page=4")
CONSULTATIONS = f"{BASE}/verejne-konzultacne-procesy/"

# Framework items that cover gas together with the other network industries.
_FRAMEWORK = re.compile(
    r"regulačn\w+ politik|regulačn\w+ obdob|ceny energií|cenov\w+ konan\w+ na rok|"
    r"energetick\w+ legislatív", re.I)
_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b")


def _wanted(title: str, lead: str) -> bool:
    both = f"{title} {lead}"
    if is_routine("sk", title):
        return False
    return names_gas("sk", both) or bool(_FRAMEWORK.search(both))


def _sid(href: str) -> str:
    return f"gas-urso-{slugify(href.strip('/').split('/')[-1], 140)}"


def _news(session, urls=NEWS_PAGES, stop_before=None) -> tuple[list[Candidate], int]:
    out, cards = [], 0
    for url in urls:
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if url == NEWS:
                raise
            break                                   # the later pages are a bonus
        soup = BeautifulSoup(r.text, "html.parser")
        page_dates = []
        for card in soup.select("article.card"):
            a = card.select_one(".card__title a[href]")
            when = card.find("time")
            if not a:
                continue
            cards += 1
            title = " ".join(a.get_text(" ", strip=True).split())
            lead_el = card.select_one(".card__text")
            lead = " ".join(lead_el.get_text(" ", strip=True).split()) if lead_el else ""
            day = (when.get("datetime") or "")[:10] if when else ""
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                page_dates.append(day)
            if not _wanted(title, lead):
                continue
            out.append(Candidate(_sid(a["href"]), title,
                                 day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
                                 urljoin(BASE, a["href"])))
        if stop_before and (not page_dates or min(page_dates) < stop_before):
            break
    if not cards:
        raise CollectorError("ÚRSO Aktuality showed no cards: markup changed")
    return out, cards


def _consultations(session) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, CONSULTATIONS, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")     # commented-out (closed) notices do not parse as links
    out, n = [], 0
    for a in (soup.find("main") or soup).select('a[href*="verejnej-konzultacie"]'):
        n += 1
        title = " ".join((a.get("title") or a.get_text(" ", strip=True)).split())
        block = a.find_parent("p")
        m = _DATE.search(block.get_text(" ", strip=True)) if block else None
        if not m:
            prev = block.find_previous_sibling("p") if block else None
            m = _DATE.search(prev.get_text(" ", strip=True)) if prev else None
        if len(title) < 20 or not names_gas("sk", title):
            continue
        out.append(Candidate(_sid(a["href"]), title,
                             f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None,
                             urljoin(BASE, a["href"])))
    return out, n


def discover(session):
    found: dict[str, Candidate] = {}
    errors, seen = [], 0
    for name, route in (("Aktuality", _news), ("konzultácie", _consultations)):
        try:
            items, n = route(session)
            seen += n
            for c in items:
                found.setdefault(c.source_id, c)
        except CollectorError as exc:
            errors.append(f"{name}: {exc}")
    if errors and not found:
        raise UpstreamUnavailable("ÚRSO yielded nothing. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas item among the latest ÚRSO news and no open gas consultation", seen=seen)
    return f"{NEWS} + {CONSULTATIONS}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    text = html_to_text(soup.find("main") or soup)
    if len(text) < 200:
        raise CollectorError(f"ÚRSO page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: Aktuality ?page=N (ten a page, newest first) until a page
    reaches before the window. The consultations page holds open notices
    only, so it has no archive."""
    urls = (NEWS,) + tuple(f"{NEWS}?page={n}" for n in range(2, 21))
    items, _ = _news(session, urls, stop_before=start)
    return f"{NEWS}?page=N", items
