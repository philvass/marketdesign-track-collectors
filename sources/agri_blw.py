"""BLW — Bundesamt für Landwirtschaft (Swiss Federal Office for Agriculture).

Discovery: two server-rendered listings on blw.admin.ch, each a set of cards
with date, title and lead: the office's own media releases
(/de/medienmitteilungen) and the federal news stream the site embeds
(/de/newnsb), which carries the Federal Council's and the economics
department's decisions and consultations. robots.txt allows everything.

Swiss farm markets are run by border protection: tariff quotas and their
release for bread grain, feed grain, butter, meat and sugar, threshold and
reference prices, the minimum duty on sugar, the import rules for
sustainably produced palm oil, and the ordinance packages that change them.
The office announces these here, usually as a Federal Council decision or
the opening of a consultation.

The federal stream covers every department, and the office's own releases
are mostly direct payments, income statistics and awards, so title and lead
together must name an in-scope commodity and an instrument.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, get_with_retry, html_to_text, slugify,
                  MAX_CONTENT_CHARS)
from sources.agri_common import REGION  # noqa: F401
from sources.agri_common_eu import rule_in_scope

INSTITUTION = "BLW (Swiss Federal Office for Agriculture)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.blw.admin.ch"
LISTINGS = (f"{BASE}/de/medienmitteilungen", f"{BASE}/de/newnsb")
_MONTHS = {m: i for i, m in enumerate(
    ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september",
     "oktober", "november", "dezember"), 1)}
_DATE = re.compile(r"(\d{1,2})\.\s*([A-Za-zäÄ]+)\s+(20\d{2})")

_LEADS: dict[str, str] = {}


def _day(text: str) -> str | None:
    m = _DATE.search(text or "")
    month = _MONTHS.get(m.group(2).lower()) if m else None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}" if month else None


def _keep(title: str, lead: str) -> bool:
    return rule_in_scope(title, lead, "de")


def discover(session):
    found: dict[str, Candidate] = {}
    rows = 0
    for n, listing in enumerate(LISTINGS):
        try:
            r = get_with_retry(session, listing, timeout=45)
        except CollectorError:
            if n == 0:
                raise
            continue                    # the federal stream is the wider net, not the source
        soup = BeautifulSoup(r.text, "html.parser")
        for card in soup.select("div.card"):
            a = card.select_one("a[href*='/newnsb/']")
            h = card.select_one(".card__title")
            if not a or not h:
                continue
            rows += 1
            title = " ".join(h.get_text(" ", strip=True).replace("­", "").split())
            d = card.select_one(".card__description")
            lead = " ".join(d.get_text(" ", strip=True).replace("­", "").split()) if d else ""
            if not title or not _keep(title, lead):
                continue
            meta = card.select_one(".meta-info")
            sid = f"agri-blw-{slugify(a['href'].rstrip('/').split('/')[-1])}"
            _LEADS[sid] = lead
            found.setdefault(sid, Candidate(
                sid, title, _day(meta.get_text(" ", strip=True)) if meta else None,
                f"{BASE}{a['href']}" if a["href"].startswith("/") else a["href"]))
    if not rows:
        raise CollectorError("BLW listings carried no news cards: markup changed")
    if not found:
        raise QuietRun("No border-protection or market-rule item among the newest BLW and "
                       "federal releases", seen=rows)
    return LISTINGS[0], list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _keep(candidate.title, _LEADS.get(candidate.source_id, ""))


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    text = html_to_text(soup.find("main") or soup).replace("­", "").strip()
    if len(text) < 300:
        raise CollectorError(f"BLW release page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
