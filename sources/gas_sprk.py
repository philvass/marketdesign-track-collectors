"""SPRK, gas — Sabiedrisko pakalpojumu regulēšanas komisija, the Latvian
Public Utilities Commission; the gas counterpart of sources/sprk.py.

Discovery: the same server-rendered news listing on sprk.gov.lv, narrowed
with the site's own sector filter to "Dabasgāze" (natural gas) where
sources/sprk.py asks for "Elektroenerģija". The filter is the commission's
own classification. Each card carries the date. Latvian is read; the first
page of the filtered list reaches back several months.

What arrives here: the transmission and distribution tariff decisions and
their calculation methodologies, the rules of use of the Inčukalns
underground storage, the certification of Conexus Baltic Grid and the
unbundling of the distribution operator, and consultations on all of them.
An item the commission files under both sectors is read by both adapters
under different ids.

Not read: the periodic market reviews (consumption and price trends), and
the register of individual council decisions.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import is_local_noise

INSTITUTION = "SPRK (Latvian Public Utilities Commission)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.sprk.gov.lv"
# 194 is the "Dabasgāze" sector in the listing's own filter form.
LISTING = f"{BASE}/lv/jaunumi?category%5B194%5D=194"
MAX_ITEMS = 15

_ITEM = re.compile(r"/lv/jaunums/([^/?#]+)")


def discover(session):
    found: dict[str, Candidate] = {}
    rows_seen = 0
    r = get_with_retry(session, LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for row in soup.select(".views-row"):
        a = row.select_one("h2 a[href]")
        m = _ITEM.search(a["href"]) if a else None
        if not m:
            continue
        rows_seen += 1
        title = " ".join(a.get_text(" ", strip=True).split())
        if is_local_noise(title):
            continue
        stamp = row.select_one("time[datetime]")
        day = (stamp["datetime"][:10] if stamp else "")
        sid = f"gas-sprk-{slugify(m.group(1))}"
        found.setdefault(sid, Candidate(
            sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
            urljoin(BASE, a["href"])))
    if not rows_seen:
        raise CollectorError("SPRK gas news listing showed no article cards: markup or filter changed")
    if not found:
        raise QuietRun("Only market reviews in the SPRK gas listing this run", seen=rows_seen)
    return LISTING, list(found.values())[:MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = soup.select_one("article") or soup.select_one("main") or soup.select_one("#main-content") or soup
    text = html_to_text(body)
    if len(text.strip()) < 200:
        raise CollectorError(f"SPRK page yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
