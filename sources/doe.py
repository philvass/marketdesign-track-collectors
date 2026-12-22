"""US DOE — Department of Energy.

Discovery: the newsroom (energy.gov/newsroom) is a Drupal listing of
`views-row` cards, each with a display-date <time> and a title link under
/articles/ (or an office sub-path like /em/articles/). Server-rendered, so a
plain request is enough.

DOE is a broad department and most of its newsroom is not wholesale
market design — the US title filter and TRACK's US significance gate keep only
the grid / transmission / interconnection / market-policy items, which are few.
That sparseness is expected: DOE is a policy body, not a market operator.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, UpstreamUnavailable, get_with_retry, html_to_text, slugify, MAX_CONTENT_CHARS
from sources.us_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "US DOE"
DOCUMENT_TYPE = "GOVERNMENT"

BASE = "https://www.energy.gov"
LISTING = f"{BASE}/newsroom"
MAX_ITEMS = 40


def _date(iso: str) -> str | None:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).date().isoformat()
    except (ValueError, AttributeError):
        return None


def discover(session):
    r = get_with_retry(session, LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    for row in soup.select(".views-row"):
        link = row.select_one(".views-field-title a[href]")
        if not link:
            continue
        href = link.get("href", "")
        if "/articles/" not in href:
            continue
        title = " ".join(link.get_text(" ", strip=True).split())
        time_el = row.select_one(".views-field-field-display-date time[datetime]")
        date = _date(time_el["datetime"]) if time_el else None
        url = urljoin(BASE, href)
        sid = f"doe-{slugify(href.rstrip('/').split('/')[-1])}"
        if title:
            found.setdefault(sid, Candidate(sid, title, date, url))
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise UpstreamUnavailable("DOE newsroom carried no article cards (layout may have changed)")
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        t = " ".join(h1.get_text(" ", strip=True).split())
        if len(t) > 8:
            candidate.title = t
    main = soup.find("main") or soup.find("article") or soup
    return html_to_text(main)[:MAX_CONTENT_CHARS]


# Backfill. The newsroom page shows only the newest few cards and its listing
# is filled client-side from the site's search API (/api/v1/search, allowed by
# robots.txt, which closes only /search/ and /search?). That API answers at
# most 200 results (20 pages of 10) per query, which for all press releases
# reaches only the last four months; keyword queries sorted by date reach
# much further, so the archive is read as the union of a few market-design
# keyword queries over press releases. The runner then applies the same
# title filter (is_out_of_scope) as the live run.
SEARCH_API = f"{BASE}/api/v1/search"
PRESS_RELEASE = "article_type:1"
ARCHIVE_KEYWORDS = ("electricity", "grid", "transmission", "FERC", "data center",
                    "tariff", "market", "storage", "large load", "capacity")


def discover_archive(session, start: str, end: str):
    found: dict[str, Candidate] = {}
    for keyword in ARCHIVE_KEYWORDS:
        for page in range(20):                       # the API stops at page 19
            r = get_with_retry(session, SEARCH_API, timeout=45, params={
                "keywords": keyword, "f[0]": PRESS_RELEASE,
                "sort_by": "date", "sort_order": "DESC", "page": str(page)})
            rows = (r.json() or {}).get("rows") or []
            days = []
            for row in rows:
                try:
                    day = datetime.strptime(row.get("date") or "", "%B %d, %Y").date().isoformat()
                except ValueError:
                    continue
                days.append(day)
                link = BeautifulSoup(row.get("title") or "", "html.parser").find("a", href=True)
                if not link or "/articles/" not in link["href"] or not (start <= day <= end):
                    continue
                href = link["href"]
                title = " ".join(link.get_text(" ", strip=True).split())
                sid = f"doe-{slugify(href.rstrip('/').split('/')[-1])}"
                if title:
                    found.setdefault(sid, Candidate(sid, title, day, urljoin(BASE, href)))
            if len(rows) < 10 or not days or min(days) < start:
                break
    return f"{SEARCH_API} (press releases, keyword queries by date)", list(found.values())
