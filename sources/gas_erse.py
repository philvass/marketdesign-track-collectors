"""ERSE, gas — Portuguese regulator, the gas counterpart of sources/erse.py.

Discovery: the same two server-rendered listings sources/erse.py reads
(Comunicados and Destaques, two pages each), with the title filter turned
round: sources/erse.py drops what is only about gas, this adapter keeps what
names gas. That is the yearly gas tariffs and prices decision (which sets the
network access tariffs), the gas regulations and their public consultations,
ERSE's opinions on the gas network development plans (PDIRG, PDIRD-G), the
rules for injecting renewable gases, and the gas measurement and data guide.

Bottled gas (GPL), road fuels, appointments to the consultative council, the
newsletter, consumer items and the quarterly update of the regulated retail
price are dropped. Most Comunicados are a PDF, a few
are a page.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, unquote

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_west import names_gas_west

INSTITUTION = "ERSE"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.erse.pt"
LISTS = (("Comunicado", f"{BASE}/comunicacao/comunicados/"),
         ("Destaque", f"{BASE}/comunicacao/destaques/"))
PAGES = 2                                    # fifteen cards a page

_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(20\d{2})")
_MEDIA = re.compile(r"/media/([a-z0-9]+)/([^/?#]+)\.pdf", re.I)
_PAGE = re.compile(r"/comunicacao/(?:comunicados|destaques)/([^/?#]+)/?$")
_DROP = re.compile(
    r"newsletter|censos s[ée]nior|convocat[óo]ria|tomou posse|eleit[oa]|balan[çc]o sancionat|"
    r"boletim|conselho consultivo|conselho tarif[áa]rio|contraordena|coima|"
    r"mudan[çc]a de comercializador|consumidores? dom[ée]stic|mercado regulado", re.I)


def _wanted(title: str) -> bool:
    return names_gas_west(title) and not _DROP.search(title)


def _card(card, a, head) -> Candidate | None:
    href = unquote(a["href"])
    title = " ".join(head.get_text(" ", strip=True).split())
    media, page_m = _MEDIA.search(href), _PAGE.search(href)
    if media:
        sid = f"gas-erse-{media.group(1).lower()}-{slugify(media.group(2), 50)}"
    elif page_m:
        sid = f"gas-erse-{slugify(page_m.group(1), 70)}"
    else:
        return None
    if not title:
        return None
    when = card.select_one(".card-data")
    d = _DATE.search(when.get_text(" ", strip=True)) if when else None
    pub = f"{d.group(3)}-{int(d.group(2)):02d}-{int(d.group(1)):02d}" if d else None
    return Candidate(sid, title[:300], pub, urljoin(BASE, a["href"]))


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    cards_seen = 0
    for kind, url in LISTS:
        for page in range(PAGES):
            try:
                r = get_with_retry(session, url, timeout=45, params={"page": page} if page else None)
            except CollectorError as exc:
                errors.append(f"{kind}: {exc}")
                break
            soup = BeautifulSoup(r.text, "html.parser")
            for card in soup.select("div.card.listagem"):
                a = card.select_one("a[href]")
                head = card.select_one(".card-title")
                if a is None or head is None:
                    continue
                cards_seen += 1
                c = _card(card, a, head)
                if c is None or not _wanted(c.title) or c.source_id in found:
                    continue
                found[c.source_id] = c
    if not cards_seen:
        raise UpstreamUnavailable("ERSE listings yielded no cards. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas item on the ERSE listings this run", seen=cards_seen)
    return " + ".join(u for _, u in LISTS) + " (gas filter)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    if _MEDIA.search(unquote(candidate.url)):
        text = extract_pdf_text(r.content).strip()
        if len(text) < 200:
            raise CollectorError(f"ERSE PDF yielded too little text: {candidate.url}")
        return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
    soup = BeautifulSoup(r.text, "html.parser")
    body = soup.select_one("#content") or soup.select_one("main") or soup
    text = html_to_text(body)
    if len(text) < 200:
        raise CollectorError(f"ERSE page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: both lists by year (?filtro=YYYY) and ?page=N, fifteen cards a
    page, newest first (the route sources/erse.py uses); stop once a page ends
    before the window."""
    found: dict[str, Candidate] = {}
    for year in range(int(end[:4]), int(start[:4]) - 1, -1):
        for _, url in LISTS:
            for page in range(1, 30):
                r = get_with_retry(session, f"{url}?filtro={year}&page={page}", timeout=45)
                soup = BeautifulSoup(r.text, "html.parser")
                days = []
                for card in soup.select("div.card.listagem"):
                    a, head = card.select_one("a[href]"), card.select_one(".card-title")
                    c = _card(card, a, head) if a is not None and head is not None else None
                    if c is None or not c.publication_date:
                        continue
                    days.append(c.publication_date)
                    if start <= c.publication_date <= end and _wanted(c.title):
                        found.setdefault(c.source_id, c)
                if not days or min(days) < start:
                    break
    return " + ".join(f"{u}?filtro=YYYY&page=N (gas filter)" for _, u in LISTS), list(found.values())
