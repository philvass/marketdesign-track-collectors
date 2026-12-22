"""NYISO — New York ISO.

Discovery: the press-release asset publisher at /view-press. The listing
carries titles but no dates, so the date is read from the article page.
Operational notices (energy watches and warnings, heat, records) and the
annual Power Trends report are dropped by title; what remains is the
occasional capacity-market, pricing or FERC-filing release.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, UpstreamUnavailable, html_to_text,
                  render_html, slugify, MAX_CONTENT_CHARS)
from sources.us_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "NYISO"
DOCUMENT_TYPE = "ISO"
# A plain request works from a residential address and returns a page with no
# releases on it from a datacentre one, which is what the runners have: the
# collector reported "carried no releases" on every scheduled sweep while the
# same code worked locally. A rendered fetch returns the full listing from
# both. robots.txt allows this path, and does not name any crawler.
NEEDS_BROWSER = True

BASE = "https://www.nyiso.com"
LISTING = f"{BASE}/view-press"
_DATE = re.compile(r"(January|February|March|April|May|June|July|August|September|"
                   r"October|November|December)\s+(\d{1,2}),\s+(20\d{2})", re.I)

# Dates live on the article page, not in the listing.
DATE_REFINED_ON_FETCH = True


def _clean_title(t: str) -> str:
    t = " ".join(t.split())
    return re.sub(r"^\s*press release\s*\|\s*", "", t, flags=re.I)


def discover(session):
    soup = BeautifulSoup(render_html(LISTING, timeout=120, virtual_time_ms=15000), "html.parser")
    found: dict[str, Candidate] = {}
    for a in soup.select("a.asset-title[href]"):
        title = _clean_title(a.get_text(" ", strip=True))
        if len(title) < 12:
            continue
        url = urljoin(BASE, a["href"]).split("?", 1)[0]
        sid = f"nyiso-{slugify(url.rstrip('/').split('/')[-1])}"
        found.setdefault(sid, Candidate(sid, title, None, url))
    if not found:
        raise UpstreamUnavailable("NYISO press listing carried no releases")
    return LISTING, list(found.values())


# The asset publisher mixes NYISO's own releases with press coverage, which
# arrives titled "OUTLET | headline". Coverage is never a primary source.
_COVERAGE = re.compile(r"^[A-Z0-9 .&'’-]{3,40}\s*\|")


def is_out_of_scope(candidate: Candidate) -> bool:
    return bool(_COVERAGE.match(candidate.title)) or not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    soup = BeautifulSoup(render_html(candidate.url, timeout=120, virtual_time_ms=12000),
                         "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = _clean_title(h1.get_text(" ", strip=True))
        if len(title) > 8:
            candidate.title = title
    main = soup.find("main") or soup
    text = html_to_text(main)
    m = _DATE.search(text[:4000])
    if m and not candidate.publication_date:
        try:
            candidate.publication_date = datetime.strptime(
                f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date().isoformat()
        except ValueError:
            pass
    return text[:MAX_CONTENT_CHARS]


_PORTLET = "com_liferay_asset_publisher_web_portlet_AssetPublisherPortlet_INSTANCE_jHcutk7EwOHY"


def discover_archive(session, start: str, end: str):
    """Backfill: the asset publisher's own pager (_cur=N, twenty a page,
    newest first), rendered as live. The listing is undated, so the last
    release on each page is read for its date and paging stops once that is
    before the window. Coverage and out-of-scope titles are dropped here
    (the runner does not apply is_out_of_scope to undated candidates); the
    rest are dated on fetch, as live. Same source ids."""
    found: dict[str, Candidate] = {}
    for cur in range(1, 16):
        url = LISTING if cur == 1 else f"{LISTING}?p_p_id={_PORTLET}&p_p_lifecycle=0&_{_PORTLET}_cur={cur}"
        soup = BeautifulSoup(render_html(url, timeout=120, virtual_time_ms=15000), "html.parser")
        page: list[Candidate] = []
        for a in soup.select("a.asset-title[href]"):
            title = _clean_title(a.get_text(" ", strip=True))
            if len(title) < 12:
                continue
            link = urljoin(BASE, a["href"]).split("?", 1)[0]
            page.append(Candidate(f"nyiso-{slugify(link.rstrip('/').split('/')[-1])}", title, None, link))
        if not page:
            break
        for c in page:
            if not is_out_of_scope(c):
                found.setdefault(c.source_id, c)
        probe = Candidate(page[-1].source_id, page[-1].title, None, page[-1].url)
        try:
            fetch_content(session, probe)
        except Exception:
            continue
        if probe.publication_date and probe.publication_date < start:
            break
    return f"{LISTING} (_cur=N, rendered)", list(found.values())
