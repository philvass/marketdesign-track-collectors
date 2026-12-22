"""KEVR (EWRC), gas — the Bulgarian regulator, the gas counterpart of
sources/kevr.py.

Discovery: the two server-rendered pages on dker.bg that sources/kevr.py
reads.

1. Новини, the commission's news, kept when the headline names gas: the
   monthly regulated price at which the public supplier Bulgargaz sells, the
   pricing parameters and network development plan of the transmission
   operator Bulgartransgaz, rules for the gas market and the trading
   platform.
2. Решения за <year>, the list of this year's decisions as PDFs, with the
   decision number and date in the link text. The year in the address is
   taken from the calendar; in the first days of January the new page may not
   exist yet, and then only the news is read.

Most of the commission's gas decisions concern single companies. Dropped: the
individual series (licences Л, И-Л, Пр-Л, permissions Р, business plans БП,
certificates С), the prices of the local gas distribution companies (retail
tariffs of one distributor each), and the public discussions on them. What
remains are the Bulgargaz price decisions (Ц), the transmission pricing
parameters (М), the ten-year network plan (ДПРМ) and decisions under the
network codes (ТК).

Bulgarian is read because the English site is a partial translation.
"""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "KEVR (Bulgaria)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.dker.bg/"
NEWS = f"{BASE}novini"
DECISIONS = BASE + "bg/resheniya/resheniya-za-{year}-g.html"
SCAN_DECISIONS = 400      # one page holds the whole year; scanning it costs no request
MAX_DECISIONS = 10

_NEWS_ID = re.compile(r"/news/(\d+)/")
_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(20\d{2})")
_DECISION = re.compile(r"Решение\s*№\s*(.+?)\s*-\s*(\d+)\s+от\s+(\d{1,2})\.(\d{1,2})\.(20\d{2})", re.I)
_INDIVIDUAL = re.compile(r"^(С|Л|Р|И\d*-Л|Пр-Л|БП|БП-Ц|ПП|САП|ОФГ|ФГ|ПК|КБК)$", re.I)
# One distributor's network and supply prices: a retail tariff, not a market rule.
_DISTRIBUTOR = re.compile(r"газоразпределител\w+|цени на „(?!Булгар|Ай Си Джи Би)", re.I)


def _iso(d, m, y) -> str:
    return f"{y}-{int(m):02d}-{int(d):02d}"


def _wanted(title: str) -> bool:
    return names_gas("bg", title) and not is_routine("bg", title) and not _DISTRIBUTOR.search(title)


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    entries = 0

    try:
        soup = BeautifulSoup(get_with_retry(session, NEWS, timeout=45).text, "html.parser")
        for box in soup.select(".news-container-custom"):
            a = box.select_one(".NewsSummaryLink a[href]")
            m = _NEWS_ID.search(a["href"]) if a else None
            if not m:
                continue
            entries += 1
            title = " ".join((a.get("title") or a.get_text(" ", strip=True)).split())
            if not title or not _wanted(title):
                continue
            when = box.select_one(".NewsSummaryPostdate")
            d = _DATE.search(when.get_text() if when else "")
            sid = f"gas-kevr-news-{m.group(1)}"
            found.setdefault(sid, Candidate(sid, title, _iso(*d.groups()) if d else None,
                                            a["href"]))
    except CollectorError as exc:
        errors.append(f"news: {exc}")

    url = DECISIONS.format(year=date.today().year)
    try:
        soup = BeautifulSoup(get_with_retry(session, url, timeout=60).text, "html.parser")
        kept = 0
        for n, a in enumerate(soup.select("a.pdf[href], .content-custom a[href$='.pdf']")):
            if n >= SCAN_DECISIONS or kept >= MAX_DECISIONS:
                break
            title = " ".join(a.get_text(" ", strip=True).split())
            m = _DECISION.search(title)
            if not m:
                continue
            entries += 1
            series = re.sub(r"\s+", "", m.group(1))
            if _INDIVIDUAL.match(series) or not _wanted(title):
                continue
            sid = f"gas-kevr-res-{m.group(5)}-{slugify(a['href'].split('/')[-1].rsplit('.', 1)[0])}"
            if sid in found:
                continue
            found[sid] = Candidate(sid, title[:300], _iso(m.group(3), m.group(4), m.group(5)),
                                   urljoin(BASE, a["href"]))
            kept += 1
    except CollectorError as exc:
        errors.append(f"decisions: {exc}")

    if not entries:
        raise UpstreamUnavailable("KEVR pages yielded no entries. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas market item among the KEVR news and decisions", seen=entries)
    items = sorted(found.values(), key=lambda c: c.publication_date or "", reverse=True)
    return f"{NEWS} + {url}", items


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=120)
    if looks_like_pdf(r):
        text = extract_pdf_text(r.content).strip()
        if len(text) < 150:
            text += ("\n\nБележка: решението е сканиран документ без извличаем текст; пълният "
                     "текст е на адреса на източника. (Note: the decision is a scanned document "
                     "with no extractable text; see the source URL.)")
        return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
    soup = BeautifulSoup(r.text, "html.parser")
    body = soup.select_one(".content-custom") or soup.select_one(".inner-page")
    if body is None:
        raise CollectorError(f"KEVR news page has no body: {candidate.url}")
    text = f"{candidate.title}\n\n{html_to_text(body)}"
    if len(text) < 200:
        raise CollectorError(f"KEVR news page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


# Backfill: the site's own pager link for the news list, fifty a page (as in
# sources/kevr.py), and each window year's whole decision page.
NEWS_PAGE = (BASE + "index.php?mact=News,m14562,default,1&m14562category=news&m14562summarytemplate=news"
             "&m14562number=50&m14562detailpage=65&m14562pagenumber={page}&m14562returnid=65&page=65")


def discover_archive(session, start: str, end: str):
    """Backfill: news pages newest first until a page ends before the window,
    plus every decision of each window year (same filters and ids as discover)."""
    found: dict[str, Candidate] = {}
    for page in range(1, 21):
        soup = BeautifulSoup(get_with_retry(session, NEWS_PAGE.format(page=page), timeout=45).text,
                             "html.parser")
        days = []
        for box in soup.select(".news-container-custom"):
            a = box.select_one(".NewsSummaryLink a[href]")
            m = _NEWS_ID.search(a["href"]) if a else None
            if not m:
                continue
            when = box.select_one(".NewsSummaryPostdate")
            d = _DATE.search(when.get_text() if when else "")
            day = _iso(*d.groups()) if d else None
            if day:
                days.append(day)
            title = " ".join((a.get("title") or a.get_text(" ", strip=True)).split())
            if not title or not _wanted(title):
                continue
            found.setdefault(f"gas-kevr-news-{m.group(1)}",
                             Candidate(f"gas-kevr-news-{m.group(1)}", title, day, a["href"]))
        if not days or min(days) < start:
            break
    for year in range(int(start[:4]), int(end[:4]) + 1):
        soup = BeautifulSoup(get_with_retry(session, DECISIONS.format(year=year), timeout=60).text,
                             "html.parser")
        for a in soup.select("a.pdf[href], .content-custom a[href$='.pdf']"):
            title = " ".join(a.get_text(" ", strip=True).split())
            m = _DECISION.search(title)
            if not m or _INDIVIDUAL.match(re.sub(r"\s+", "", m.group(1))) or not _wanted(title):
                continue
            sid = f"gas-kevr-res-{m.group(5)}-{slugify(a['href'].split('/')[-1].rsplit('.', 1)[0])}"
            found.setdefault(sid, Candidate(sid, title[:300], _iso(m.group(3), m.group(4), m.group(5)),
                                            urljoin(BASE, a["href"])))
    return f"{NEWS_PAGE.format(page='N')} + {DECISIONS}", list(found.values())
