"""SHFE and INE — the Shanghai Futures Exchange and its subsidiary, the
Shanghai International Energy Exchange (English circulars).

SHFE lists the Chinese copper, aluminium, zinc, nickel, tin, gold, silver,
steel, fuel oil, bitumen and rubber contracts; INE lists crude oil,
low-sulphur fuel oil, bonded copper and TSR 20 rubber, the contracts open to
overseas participants. Their circulars change margins, price limits, trading
limits, hedging quotas, delivery warehouses and brands, and consult on rule
revisions.

Discovery: the English circular list, shfe.com.cn/eng/CircularNews/Circular/
(two static pages, about fifty circulars), which carries INE's circulars too.
The site publishes no robots.txt. Dates come from the address
(.../202612/t20261201_834291.html). Only circulars the exchange translates
appear here; the Chinese site carries more.

The shared exchange filter drops membership changes, market-maker
recruitment, rehearsals and the monthly self-regulation bulletins.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.commodities_common import REGION, notice_in_scope  # noqa: F401

INSTITUTION = "SHFE / INE (Shanghai Futures Exchange)"
DOCUMENT_TYPE = "MARKET_OPERATOR"

LISTING = "https://www.shfe.com.cn/eng/CircularNews/Circular/"
PAGES = (LISTING, f"{LISTING}index_1.html")
_ITEM = re.compile(r"/CircularNews/Circular/\d{6}/t(20\d{2})(\d{2})(\d{2})_(\d+)\.html")


def discover(session):
    seen: set[str] = set()
    errors: list[str] = []
    found: dict[str, Candidate] = {}
    for page in PAGES:
        try:
            r = get_with_retry(session, page, timeout=60)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            url = urljoin(page, a["href"])
            m = _ITEM.search(url)
            title = " ".join((a.get("title") or a.get_text(" ", strip=True)).split())
            if not m or len(title) < 12:
                continue
            sid = f"cmdty-shfe-{m.group(4)}"
            seen.add(sid)
            if not notice_in_scope(title):
                continue
            found.setdefault(sid, Candidate(
                sid, title, f"{m.group(1)}-{m.group(2)}-{m.group(3)}", url))
    if not seen:
        raise UpstreamUnavailable(
            f"SHFE circular list unreadable ({'; '.join(errors)[:300] or 'no circular links'})")
    if not found:
        raise QuietRun(f"no rule circular among {len(seen)} SHFE/INE circulars", seen=len(seen))
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=60)
    r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    node = soup.select_one(".TRS_Editor") or soup.select_one(".article-detail-text")
    body = html_to_text(node) if node else ""
    if len(body) < 120:
        raise CollectorError(f"SHFE circular body not found at {candidate.url}")
    return f"{candidate.title}\n\n{body}"[:MAX_CONTENT_CHARS]
