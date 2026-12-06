"""Energimyndigheten — the Swedish Energy Agency: the reduction obligation
(reduktionsplikten), fuel rules and the emergency oil stocks.

Discovery: the agency's news archive (energimyndigheten.se/nyhetsarkiv/), a
server-rendered list with title, lead, date and category; robots.txt closes
only the administration and search paths. The first two pages are read.

The agency is the supervisory authority for the reduction obligation on
petrol, diesel and aviation fuel, for the sustainability criteria of
biofuels and the fuel act (drivmedelslagen), and it decides each year who
must hold emergency stocks of oil and how much (beredskapslagring). It also
designates fuel depots of national interest and issues regulations
(föreskrifter) on all of these. Most of the archive is electricity, research
funding and efficiency, so the title and lead must name fuel or oil.
Statistics, quarterly reports and price commentary are dropped.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify, MAX_CONTENT_CHARS
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, names_oil, page_text

INSTITUTION = "Energimyndigheten (Swedish Energy Agency)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.energimyndigheten.se"
LISTING = f"{BASE}/nyhetsarkiv/"
PAGES = (LISTING, f"{LISTING}?page=2")

_MONTHS = {m: n for n, m in enumerate(
    ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september",
     "oktober", "november", "december"), 1)}
_DATE = re.compile(r"(\d{1,2})\s+([a-zå]+)\s+(20\d{2})", re.I)
_DROP = re.compile(r"statistik|kvartalsrapport|prisläget|läget på|månadsrapport|utlysning|"
                   r"forskning|nya analyser|elpris|elräkning|laddning|ladda ", re.I)


def _date(raw: str) -> str | None:
    m = _DATE.search(raw or "")
    month = _MONTHS.get(m.group(2).lower()) if m else None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}" if month else None


def discover(session):
    found: dict[str, Candidate] = {}
    listed = 0
    for n, url in enumerate(PAGES):
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if not n:
                raise
            break
        for a in BeautifulSoup(r.text, "html.parser").select("a.list-item[href]"):
            head = a.select_one(".list-item-title")
            title = clean(head.get_text(" ", strip=True) if head else "")
            if not title or "/nyhetsarkiv/" not in a["href"]:
                continue
            listed += 1
            lead_el = a.select_one(".list-item-text")
            lead = clean(lead_el.get_text(" ", strip=True) if lead_el else "")
            if _DROP.search(title) or is_noise(title) or not names_oil(f"{title} {lead}", "sv"):
                continue
            li = a.find_parent("li")
            when = li.select_one(".date") if li else None
            sid = f"oil-energimyndigheten-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            found.setdefault(sid, Candidate(sid, title, _date(when.get_text() if when else ""),
                                            urljoin(BASE, a["href"])))
    if not listed:
        raise CollectorError("Energimyndigheten news archive listed no items: markup changed")
    if not found:
        raise QuietRun(f"No fuel or oil item among the {listed} newest Energimyndigheten news items",
                       seen=listed)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    text = page_text(session, candidate.url, ("#article-body", ".ArticleBody", "#content"), "Energimyndigheten")
    return text[:MAX_CONTENT_CHARS]
