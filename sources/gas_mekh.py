"""MEKH, gas — the Hungarian regulator, the gas counterpart of sources/mekh.py.

mekh.hu is a single-page application filled by a public backend on
www-wb.mekh.hu (see sources/mekh.py). Two of its endpoints are read:

1. /pages, the index of every page of the site with its name, slug and
   publication date. The office publishes most of its gas output as notices
   and pages rather than as news (the system-use tariff decisions for the gas
   year, the discounts, multipliers and seasonal factors, the storage
   obligation and the quantities to be injected, storage tariffs, industry
   consultations on tariff rules, methodological guides), so the twenty-item
   news feed alone misses it. The index is one request; pages whose name
   names gas are kept, newest first.
2. /rss, the news feed sources/mekh.py reads, kept when the title or lead
   names gas.

The text of a page comes from the JSON endpoint /pages/content. Dropped:
licensee lists, monthly balances, storage stock levels, company data,
reporting calls, guarantees of origin for renewable gas. A page's date is the
date the office last published it, so a standing page that is revised (the
distribution tariff page, each August) comes back as a new document, which is
the change this monitor is after.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "MEKH (Hungarian Energy and Public Utility Regulatory Authority)"
DOCUMENT_TYPE = "REGULATOR"

API = "https://www-wb.mekh.hu/api/v1"
INDEX = f"{API}/pages"
FEED = f"{API}/rss"
PAGE = f"{API}/pages/content"
SITE = "https://mekh.hu/"
MAX_ITEMS = 15
INDEX_DAYS = 400          # the index goes back years; older pages are never news

_LEADS: dict[str, str] = {}


def _plain(markup: str) -> str:
    return " ".join(BeautifulSoup(markup or "", "html.parser").get_text(" ", strip=True).split())


def _sid(slug: str) -> str:
    return f"gas-mekh-{slugify(slug, 140)}"


def _index(session, floor: str | None = None) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, INDEX, params={"lang": "hu"},
                       headers={"Accept": "application/json"}, timeout=60)
    try:
        rows = r.json()
    except ValueError:
        raise UpstreamUnavailable("MEKH page index did not return JSON")
    if not isinstance(rows, list) or not rows:
        raise CollectorError("MEKH page index is empty: API changed")
    floor = floor or (date.today() - timedelta(days=INDEX_DAYS)).isoformat()
    out = []
    for row in rows:
        name = " ".join(str(row.get("name") or "").split())
        slug = str(row.get("slug") or "").strip()
        day = str(row.get("publicationDate") or "")[:10]
        if not name or not slug or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", day) or day < floor:
            continue
        if not names_gas("hu", name) or is_routine("hu", name):
            continue
        out.append(Candidate(_sid(slug), name, day, SITE + slug))
    return out, len(rows)


def _feed(session) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, FEED, timeout=45)
    try:
        items = ET.fromstring(r.content).findall(".//item")
    except ET.ParseError as exc:
        raise CollectorError(f"MEKH feed did not parse: {exc}")
    out = []
    for item in items:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        lead = _plain(item.findtext("description") or "")
        if not title or "mekh.hu/" not in link:
            continue
        if not names_gas("hu", f"{title} {lead}") or is_routine("hu", title):
            continue
        try:
            day = parsedate_to_datetime(item.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            day = None
        sid = _sid(link.split("mekh.hu/", 1)[1])
        _LEADS[sid] = lead
        out.append(Candidate(sid, title, day, link))
    return out, len(items)


def discover(session):
    found: dict[str, Candidate] = {}
    errors, seen = [], 0
    for name, route in (("feed", _feed), ("index", _index)):
        try:
            items, n = route(session)
            seen += n
            for c in items:
                found.setdefault(c.source_id, c)
        except CollectorError as exc:
            errors.append(f"{name}: {exc}")
    if not seen:
        raise UpstreamUnavailable("MEKH yielded nothing. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas page or news item at MEKH this run", seen=seen)
    items = sorted(found.values(), key=lambda c: c.publication_date or "", reverse=True)
    return f"{INDEX} + {FEED}", items[:MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    # The page's own slug, exactly as the backend writes it (some end in a hyphen).
    slug = candidate.url.split("mekh.hu/", 1)[1]
    r = get_with_retry(session, PAGE, params={"slug": slug, "lang": "hu"},
                       headers={"Accept": "application/json"}, timeout=45)
    try:
        page = r.json()
    except ValueError as exc:
        raise CollectorError(f"MEKH page endpoint did not return JSON for {slug}: {exc}")
    tags = ", ".join(t.get("text", "") for t in page.get("tags") or [] if t.get("text"))
    soup = BeautifulSoup(page.get("html") or "", "html.parser")
    docs = [f"- {' '.join(a.get_text(' ', strip=True).split())}: {a['href']}"
            for a in soup.find_all("a", href=True)
            if re.search(r"\.(pdf|docx?|xlsx?|zip)(\?|$)", a["href"], re.I)]
    body = html_to_text(soup)
    parts = [(page.get("name") or candidate.title).strip(),
             _plain(page.get("lead") or "") or _LEADS.get(candidate.source_id, ""),
             body,
             f"Rovat: {tags}" if tags else "",
             ("Csatolt dokumentumok (attached documents, not downloaded):\n" + "\n".join(docs[:40]))
             if docs else ""]
    text = "\n\n".join(p for p in parts if p)
    if len(body) < 100:
        text += ("\n\nMegjegyzés: az oldal teljes szövege a forrásoldalon olvasható; itt a cím és a bevezető áll. "
                 "(Note: only the title and lead were available; full text at the source URL.)")
    return text[:MAX_CONTENT_CHARS]


# Backfill: the page index carries every page with its date (one request);
# the news side is the site's section search on the same backend that
# sources/mekh.py uses (press section, date window tol/ig, ten a page).
SEARCH_SECTION = f"{API}/search-rovat/hu"
PRESS_SECTION = "3b08ad9e-31e9-473e-aa31-a6af08784d2c"


def discover_archive(session, start: str, end: str):
    """Backfill: the whole page index from `start`, and the press section between start and end, paged."""
    found: dict[str, Candidate] = {}
    for c in _index(session, floor=start)[0]:
        found.setdefault(c.source_id, c)
    page, pages = 0, 1
    while page < min(pages, 50):
        r = get_with_retry(session, SEARCH_SECTION, timeout=45, headers={"Accept": "application/json"},
                           params={"rovat": PRESS_SECTION, "pageNumber": str(page), "tol": start, "ig": end})
        data = r.json()
        pages = int(data.get("totalPages") or 0)
        for hit in data.get("data") or []:
            slug, day = hit.get("slug"), (hit.get("publicationDate") or "")[:10]
            title = " ".join((hit.get("title") or "").split())
            lead = _plain(hit.get("lead") or "")
            if not slug or not title or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                continue
            if not (start <= day <= end) or not names_gas("hu", f"{title} {lead}") or is_routine("hu", title):
                continue
            sid = _sid(slug)
            _LEADS[sid] = lead
            found.setdefault(sid, Candidate(sid, title, day, SITE + slug))
        page += 1
    return f"{INDEX} + {SEARCH_SECTION}?rovat=Sajtó&tol={start}&ig={end}", list(found.values())
