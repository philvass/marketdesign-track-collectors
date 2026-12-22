"""OMIP — the Portuguese pole of the Iberian electricity market operator: the
derivatives exchange for MIBEL power (and PVB gas) futures, with its clearing
house OMIClear. It also runs Portuguese auctions (guarantees of origin, PRG,
storage). The spot market is OMIE's and is read by the `omie` adapter.

Discovery: two of the RSS feeds OMIP publishes, which robots.txt allows.

1. The news feed: releases on new contracts, changes to maturities and
   contract sizes, clearing recognitions, auction launches. Each item resolves
   to a PDF release, or occasionally a page.
2. The market-message feed restricted to market-structure changes, whose
   items carry the full text of the notice in the feed itself.

Not read: the "all market messages" feed, which is dominated by trading-session
events. Dropped by title: the monthly market report (statistics only).
Market-structure messages that consist of a contract code and nothing else are
left out, since there is no text to analyse.

Some news items have no attached release and their page answers "access
denied" to visitors who are not logged in (the site's own permission, not a
bot block). For those the record carries the lead from the feed and says so. The feed repeats an item once per
attachment; items are keyed by their own URL so each is collected once.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)

INSTITUTION = "OMIP"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BASE = "https://www.omip.pt"
NEWS_FEED = f"{BASE}/pt/publications-feed/all/feed.xml"
STRUCTURE_FEED = f"{BASE}/pt/market-messages-feed/trading-session-events/feed.xml"
MAX_ITEMS = 20
MIN_NOTICE_CHARS = 200

_PT_MONTHS = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8,
              "set": 9, "out": 10, "nov": 11, "dez": 12}
_DATE_NUM = re.compile(r"(\d{1,2})/(\d{1,2})/(20\d{2})")
_DATE_WORD = re.compile(r"(\d{1,2})\s+([A-Za-zç]{3})[a-zç]*\.?\s+(20\d{2})")
_DROP = re.compile(r"relat[óo]rio mensal|monthly report|relat[óo]rio e contas|assembleia geral", re.I)

_NOTICES: dict[str, str] = {}
_LEADS: dict[str, str] = {}


def _date(raw: str | None) -> str | None:
    raw = (raw or "").strip()
    m = _DATE_NUM.search(raw)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = _DATE_WORD.search(raw)
    month = _PT_MONTHS.get(m.group(2).lower()) if m else None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}" if month else None


def _items(session, url):
    r = get_with_retry(session, url, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable(f"OMIP feed returned an empty response: {url}")
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise CollectorError(f"OMIP feed did not parse ({url}): {exc}")
    out = []
    for item in root.findall(".//item"):
        head = item.find("title")
        # The feed wraps the title in an anchor element instead of escaping it.
        title = " ".join("".join(head.itertext()).split()) if head is not None else ""
        title = " ".join(BeautifulSoup(title, "html.parser").get_text(" ", strip=True).split())
        link = (item.findtext("link") or "").strip()
        body = BeautifulSoup(item.findtext("description") or "", "html.parser").get_text("\n", strip=True)
        if title and link:
            out.append((title, link, _date(item.findtext("pubDate")), body))
    return out


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    seen_any = False
    for kind, url in (("news", NEWS_FEED), ("notice", STRUCTURE_FEED)):
        try:
            items = _items(session, url)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        seen_any = seen_any or bool(items)
        for title, link, pub, body in items:
            if _DROP.search(title):
                continue
            slug = link.rstrip("/").split("/")[-1]
            if kind == "notice":
                if len(body) < MIN_NOTICE_CHARS:
                    continue
                sid = f"omip-notice-{slugify(slug)}"
                _NOTICES[sid] = body
                title = f"OMIP market notice: {title}"
            else:
                sid = f"omip-{slugify(slug)}"
                _LEADS[sid] = body
            found.setdefault(sid, Candidate(sid, title, pub, link))
            if len(found) >= MAX_ITEMS:
                break
    if not seen_any:
        raise CollectorError("OMIP feeds carried no items: format changed. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No market-rule item in the OMIP feeds this run")
    return f"{NEWS_FEED} + {STRUCTURE_FEED}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    notice = _NOTICES.get(candidate.source_id)
    if notice:
        return f"{candidate.title}\n\n{notice}"[:MAX_CONTENT_CHARS]
    try:
        r = get_with_retry(session, candidate.url, timeout=90, attempts=1)
    except CollectorError:
        lead = _LEADS.get(candidate.source_id) or ""
        if len(lead) < 80:
            raise
        return (f"{candidate.title}\n\n{lead}\n\nNota: esta notícia do OMIP não tem comunicado anexo e a "
                "página só está acessível a utilizadores registados; este registo contém o resumo "
                "oficial do feed. (Note: this OMIP news item has no attached release and its page is "
                "open only to registered users; this record carries the official lead from the feed. "
                "See the source URL.)")[:MAX_CONTENT_CHARS]
    if looks_like_pdf(r):
        text = extract_pdf_text(r.content).strip()
    else:
        soup = BeautifulSoup(r.text, "html.parser")
        text = html_to_text(soup.select_one("article") or soup.select_one("main") or soup)
    if len(text) < 200:
        raise CollectorError(f"OMIP release yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]


LISTING = f"{BASE}/pt/publicacoes"
_ARCHIVE_DROP_CATEGORY = re.compile(
    r"relat[óo]rios? mensa|relat[óo]rio anual|relat[óo]rio integrado|documenta[çc][ãa]o t[ée]cnica", re.I)


def discover_archive(session, start: str, end: str):
    """Backfill: the publications list (/pt/publicacoes?page=N, ten a page,
    newest first). Its rows link the release PDF itself rather than the
    publication page the news feed points at, so ids here are taken from the
    PDF name (the window predates the live run, so no live id is shadowed).
    The same title filter applies, and the monthly and annual reports
    (statistics), the integrated report and the technical documentation
    (browser set-up guides) are dropped by category. The market-structure feed already
    reaches back past the window and is read as in the live run."""
    from urllib.parse import urljoin

    found: dict[str, Candidate] = {}
    for page in range(40):
        r = get_with_retry(session, LISTING if page == 0 else f"{LISTING}?page={page}", timeout=45)
        soup = BeautifulSoup(r.text, "html.parser")
        days = []
        for row in soup.select(".list-item"):
            a = row.select_one("a.list-item-title[href]")
            head = row.select_one(".category-date")
            if not a or not head:
                continue
            category, _, raw = head.get_text(" ", strip=True).rpartition("|")
            day = _date(raw)
            if not day:
                continue
            days.append(day)
            title = " ".join(a.get_text(" ", strip=True).split())
            if (not title or not (start <= day <= end) or _DROP.search(title)
                    or _ARCHIVE_DROP_CATEGORY.search(category)):
                continue
            url = urljoin(BASE, a["href"])
            stem = url.rstrip("/").split("/")[-1].rsplit(".", 1)[0]
            sid = f"omip-{slugify(stem)}"
            lead = row.select_one(".title")
            _LEADS[sid] = lead.get_text("\n", strip=True) if lead else ""
            found.setdefault(sid, Candidate(sid, title, day, url))
        if not days or min(days) < start:
            break
    for title, link, pub, body in _items(session, STRUCTURE_FEED):
        if not pub or not (start <= pub <= end) or _DROP.search(title) or len(body) < MIN_NOTICE_CHARS:
            continue
        sid = f"omip-notice-{slugify(link.rstrip('/').split('/')[-1])}"
        _NOTICES[sid] = body
        found.setdefault(sid, Candidate(sid, f"OMIP market notice: {title}", pub, link))
    return f"{LISTING}?page=N + {STRUCTURE_FEED}", list(found.values())
