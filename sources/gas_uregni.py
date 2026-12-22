"""Utility Regulator, gas — Northern Ireland, the gas counterpart of
sources/uregni.py.

Discovery: the same server-rendered news list sources/uregni.py reads, four
pages, newest first. sources/uregni.py drops the gas items; this adapter
keeps them: the gas distribution price controls (GD23, GD29) of Phoenix
Energy, firmus energy and Evolve, the gas transmission price control (GT22,
GT27) of GNI (UK) and Mutual Energy, the gas network codes and the single
transmission code, conveyance licence modifications, connection policy,
biomethane injection and gas security of supply.

Dropped: the regulated retail gas tariffs of the supply companies and their
supply price controls, consumer campaigns and support, newsletters and
corporate notices. Gas network items come a few times a year, so a quiet run
is common. The item page carries the summary and links the papers.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401
from sources.gas_common_west import is_retail

INSTITUTION = "Utility Regulator (Northern Ireland)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.uregni.gov.uk"
LISTING = f"{BASE}/news"
PAGES = 4                                    # twenty rows a page
MAX_ITEMS = 20

_ITEM = re.compile(r"^/news-centre/([^/?#]+)$")
_GAS = re.compile(
    r"\bgas\b|biomethane|firmus|Phoenix Energy|\bPhoenix\b|\bSGN\b|Evolve|GNI \(UK\)|\bGNI\b|"
    r"Mutual Energy|Premier Transmission|\bGD(17|23|29)\b|\bGT(17|22|27)\b|conveyance", re.I)
_OFF_TOPIC = re.compile(
    r"newsletter|charter|extra support|lived experience|reminder to consumers|"
    r"regulated (electricity and )?gas (tariff|price|supplier)|"
    r"gas (tariff|price) (increase|decrease|reduction|review|change)|tariff reviews?|Gas Supply\b|\(Supply\)|supply price control|"
    r"NI Water|recruit|board member|annual report|forward work programme|corporate strategy", re.I)


def discover(session, pages=None, stop_before=None):
    found: dict[str, Candidate] = {}
    rows = 0
    for page in (pages if pages is not None else range(PAGES)):
        try:
            r = get_with_retry(session, LISTING if page == 0 else f"{LISTING}?page={page}", timeout=45)
        except CollectorError:
            if page == 0:
                raise
            break
        soup = BeautifulSoup(r.text, "html.parser")
        page_days = []
        for row in soup.select("article.search-result"):
            a = row.select_one("h3 a[href]")
            m = _ITEM.match(a["href"]) if a else None
            if not m:
                continue
            rows += 1
            stamp = row.select_one("time[datetime]")
            page_days.append(stamp["datetime"][:10] if stamp else "")
            title = " ".join(a.get_text(" ", strip=True).split())
            if not _GAS.search(title) or _OFF_TOPIC.search(title) or is_noise(title) or is_retail(title):
                continue
            stamp = row.select_one("time[datetime]")
            day = stamp["datetime"][:10] if stamp else ""
            sid = f"gas-uregni-{slugify(m.group(1), 70)}"
            found.setdefault(sid, Candidate(
                sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
                urljoin(BASE, a["href"])))
        if stop_before:
            # Backfill: newest first, so stop once a page ends before the window.
            if not page_days or min(page_days) < stop_before:
                break
        elif len(found) >= MAX_ITEMS:
            break
    if not rows:
        raise UpstreamUnavailable("Utility Regulator news list showed no rows")
    if not found:
        raise QuietRun("No gas network item on the Utility Regulator news pages this run", seen=rows)
    return f"{LISTING} (gas filter)", list(found.values())[:None if stop_before else MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = soup.select_one("main") or soup
    text = html_to_text(body)
    if len(text.strip()) < 200:
        raise CollectorError(f"Utility Regulator page yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the news list with ?page=N (twenty a page, newest first)."""
    _, found = discover(session, pages=range(0, 40), stop_before=start)
    return f"{LISTING}?page=N (gas filter)", found
