"""EEX (eex.com) — European Energy Exchange.

Discovery: the newsroom, read through a rendered fetch. EEX runs the EU ETS
primary auctions and the guarantee-of-origin and power derivatives markets, so
its customer information and market notices are where product and calendar
changes are announced first.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse, parse_qs

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, html_to_text, render_html,
                  slugify, MAX_CONTENT_CHARS)

INSTITUTION = "EEX"
DOCUMENT_TYPE = "MARKET_OPERATOR"
NEEDS_BROWSER = True

BASE = "https://www.eex.com"
LISTING = f"{BASE}/en/newsroom"
_DATE = re.compile(r"(\d{1,2})[./](\d{1,2})[./](20\d{2})")


def _news_uid(url: str) -> str:
    q = parse_qs(urlparse(url).query)
    for key, value in q.items():
        if "news" in key and value and value[0].isdigit():
            return value[0]
    return slugify(urlparse(url).path.rstrip("/").split("/")[-1] or url)


def discover(session):
    soup = BeautifulSoup(render_html(LISTING, timeout=90, virtual_time_ms=15000), "html.parser")

    found: dict[str, Candidate] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/newsroom/detail" not in href:
            continue
        title = " ".join(a.get_text(" ", strip=True).split())
        # Cards concatenate headline, date and teaser; the headline ends where
        # the date begins.
        cut = _DATE.search(title)
        if cut:
            title = title[:cut.start()].strip(" -–—|")
        title = title.split(" Read more")[0].strip()
        if len(title) < 20:
            continue
        url = urljoin(BASE, href)
        sid = f"eex-{_news_uid(url)}"
        found.setdefault(sid, Candidate(sid, title, None, url))

    if not found:
        raise CollectorError("EEX newsroom carried no items")
    return LISTING, list(found.values())


DATE_REFINED_ON_FETCH = True


def fetch_content(session, candidate: Candidate) -> str:
    soup = BeautifulSoup(render_html(candidate.url, timeout=90, virtual_time_ms=12000),
                         "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup
    text = html_to_text(body)

    if not candidate.publication_date:
        m = _DATE.search(text[:2500])
        if m:
            try:
                candidate.publication_date = datetime(
                    int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
            except ValueError:
                pass
    if len(text.strip()) < 300:
        raise CollectorError(f"EEX article yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


# Backfill. The newsroom's news list takes a date window as plain GET
# parameters and is server-rendered (no browser needed); each page links its
# successor with a cHash, so the pager links are followed rather than built.
# Read a month at a time to keep each pager short.
ARCHIVE_LIST = f"{BASE}/en/newsroom/news"
# Notices only: the newsroom also carries settlement prices, ECarbix
# corrections, volume and trading reports, auction results and data alerts,
# none of which may be collected (exchange price data is licensed); and the
# DataSource licence-reporting reminders, which are not market news.
_ARCHIVE_DROP = re.compile(
    r"price|ecarbix|volume|trading results|auction results|results of the|"
    r"monthly report|market data|data alert|statistic|turnover|mandatory reporting|products usage reporting|sftp discontinuation", re.I)


def _month_windows(start: str, end: str):
    y, m = int(start[:4]), int(start[5:7])
    while f"{y}-{m:02d}" <= end[:7]:
        nxt = (y + (m == 12), m % 12 + 1)
        last = (datetime(*nxt, 1) - datetime(y, m, 1)).days
        yield max(start, f"{y}-{m:02d}-01"), min(end, f"{y}-{m:02d}-{last:02d}")
        y, m = nxt


def discover_archive(session, start: str, end: str):
    from core import get_with_retry
    found: dict[str, Candidate] = {}
    for lo, hi in _month_windows(start, end):
        url = ARCHIVE_LIST
        params = {"tx_news_pi1[search][subject]": "",
                  "tx_news_pi1[search][fromDate]": lo, "tx_news_pi1[search][toDate]": hi}
        for _ in range(30):
            r = get_with_retry(session, url, timeout=60, params=params)
            soup = BeautifulSoup(r.text, "html.parser")
            for row in soup.select("table.news-list tr"):
                a = row.select_one('a[href*="/newsroom/detail"]')
                stamp = row.select_one("time[datetime]")
                if not a or not stamp:
                    continue
                day = stamp["datetime"][:10]
                title = " ".join((a.get("title") or a.get_text(" ", strip=True)).split())
                if not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", day) or len(title) < 20 \
                        or _ARCHIVE_DROP.search(title):
                    continue
                link = urljoin(BASE, a["href"])
                sid = f"eex-{_news_uid(link)}"
                found.setdefault(sid, Candidate(sid, title, day, link))
            nxt = soup.select_one('li.next a[href*="currentPage"]')
            if not nxt:
                break
            url, params = urljoin(BASE, nxt["href"]), None
    return f"{ARCHIVE_LIST}?tx_news_pi1[search][fromDate/toDate] (monthly, paged)", list(found.values())
