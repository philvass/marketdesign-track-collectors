"""US DOE — natural gas import and export authorisations, and LNG export policy.

Under section 3 of the Natural Gas Act nobody exports or imports gas without
an order of the Department of Energy. The office that issues them (the
Hydrocarbons and Geothermal Energy Office, until 2026 the Office of Fossil
Energy and Carbon Management) decides how much US LNG may reach countries
without a free-trade agreement, which is the US gas-export policy in practice.

Two listings on energy.gov, both server-rendered and read plainly
(robots.txt allows them):

1. "Listing of DOE Authorizations/Orders/Notices Issued in <year>", a table
   of every order with its number, docket, date, holder and PDF. The page of
   the year is found through the e-Docket Room page, which links each year.
   About three quarters of the table are blanket (two-year, short-term)
   authorisations, and most of the rest are long-term authorisations to
   free-trade-agreement countries, which the Act requires DOE to grant
   without review. Neither is a decision. Kept: orders on exports to
   non-free-trade-agreement countries (grants, amendments, denials,
   commencement deadlines), orders on rehearing, and anything that is not an
   order on one company's authorisation (policy statements, studies).
2. The DOE newsroom, for releases that name natural gas or LNG: the same
   decisions in plain words, and policy announcements that never become an
   order.

sources/gas_fedreg.py covers the other half of the docket through the Federal
Register: the notices of application and DOE's published policy statements.
An order listed here is a different document from the notice that opened its
docket, so nothing is read twice. sources/doe.py and sources/oil_doe.py read
the same newsroom for electricity and oil and drop gas by title.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_us_common import REGION, is_us_noise, names_gas, us_date  # noqa: F401

INSTITUTION = "US DOE (natural gas import and export authorisations)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.energy.gov"
DOCKET_ROOM = f"{BASE}/hgeo/articles/electronic-docket-room-e-docket-room"
LISTING = BASE + "/hgeo/articles/listing-doe-authorizationsordersnotices-issued-{year}"
NEWSROOM = f"{BASE}/newsroom"
ORDER_PREFIX = "gas-us-doe-order"
NEWS_PREFIX = "gas-us-doe-news"

_ROUTINE = re.compile(
    r"blanket|blanet|request to vacate|name change|administrative notice|"
    r"notice of expiration|notice of withdrawal", re.I)
_DECISION = re.compile(
    r"non-free trade|rehearing|denying|deadline to commence|commencement|"
    r"policy|statement|study|procedur\w+|rule\b", re.I)
_AUTHORISATION = re.compile(r"authori[sz]ation", re.I)
_NEWS_GAS = re.compile(r"\blng\b|liquefied natural gas|natural gas|gas exports?|gas pipeline", re.I)


def order_in_scope(description: str) -> bool:
    if _ROUTINE.search(description):
        return False
    # An order on one authorisation counts only when it is a real decision;
    # anything else in the table (a policy statement, a study) is kept.
    return bool(_DECISION.search(description)) or not _AUTHORISATION.search(description)


def _listing_urls(session, years: list[int] | None = None) -> list[str]:
    """The order table of this year (and, in January, of last year)."""
    if years is None:
        today = date.today()
        years = [today.year] + ([today.year - 1] if today.month == 1 else [])
    urls: dict[int, str] = {}
    try:
        soup = BeautifulSoup(get_with_retry(session, DOCKET_ROOM, timeout=45).text, "html.parser")
        for a in (soup.find("main") or soup).find_all("a", href=True):
            text = a.get_text(strip=True)
            if text.isdigit() and int(text) in years and "listing-doe" in a["href"]:
                urls[int(text)] = urljoin(BASE, a["href"])
    except CollectorError:
        pass
    return [urls.get(y) or LISTING.format(year=y) for y in years]


def _orders(session, years: list[int] | None = None) -> tuple[list[Candidate], int]:
    found: dict[str, Candidate] = {}
    seen = 0
    for url in _listing_urls(session, years):
        try:
            r = get_with_retry(session, url, timeout=60)
        except CollectorError:
            continue                       # the new year's page appears with its first order
        soup = BeautifulSoup(r.text, "html.parser")
        for tr in (soup.find("main") or soup).select("table tr"):
            cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all("td")]
            link = tr.find("a", href=True)
            if len(cells) < 5 or not link:
                continue
            order, docket, issued, holder, description = cells[:5]
            day = us_date(issued)
            if not day:
                continue
            seen += 1
            if not order_in_scope(description):
                continue
            number = order if re.search(r"\d", order) else f"{docket}-{day}"
            sid = f"{ORDER_PREFIX}-{slugify(number, 60)}"
            label = f"DOE order {order}" if re.search(r"\d", order) else "DOE notice"
            title = f"{label}, {holder} (docket {docket}): {description}"
            found.setdefault(sid, Candidate(sid, title[:300], day, urljoin(BASE, link["href"])))
    return list(found.values()), seen


def _newsroom(session) -> tuple[list[Candidate], int]:
    """Newsroom cards that name gas, in either of the page's two card layouts."""
    r = get_with_retry(session, NEWSROOM, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        href = link["href"].split("?")[0]
        title = " ".join(link.get_text(" ", strip=True).split())
        if "/articles/" not in href or len(title) < 12:
            continue                       # "Read more" links repeat the card
        sid = f"{NEWS_PREFIX}-{slugify(href.rstrip('/').split('/')[-1])}"
        seen.add(sid)
        if sid in found or not _NEWS_GAS.search(title) or not names_gas(title):
            continue
        day = None
        card = link.find_parent(class_="collection-item") or link.find_parent(class_="views-row")
        if card:
            time_el = card.find("time", datetime=True)
            text_el = card.select_one(".collection-item__date")
            try:
                if time_el:
                    day = datetime.fromisoformat(
                        time_el["datetime"].replace("Z", "+00:00")).date().isoformat()
                elif text_el:
                    day = datetime.strptime(" ".join(text_el.get_text(" ", strip=True).split()),
                                            "%B %d, %Y").date().isoformat()
            except ValueError:
                day = None
        found[sid] = Candidate(sid, title, day, urljoin(BASE, href))
    return list(found.values()), len(seen)


def discover(session):
    orders, order_rows = _orders(session)
    try:
        news, news_seen = _newsroom(session)
    except CollectorError:
        news, news_seen = [], 0
    if not order_rows and not news_seen:
        raise UpstreamUnavailable("Neither the DOE order listing nor the newsroom listed anything")
    found = orders + news
    if not found:
        raise QuietRun("No gas export decision among the newest DOE orders and releases",
                       seen=order_rows + news_seen)
    return f"{LISTING.format(year=date.today().year)} + {NEWSROOM}", found


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    if looks_like_pdf(r):
        text = extract_pdf_text(r.content)
        if len(text) < 200:
            raise CollectorError(f"DOE order PDF carries no text layer: {candidate.url}")
        return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup.find("article") or soup
    return html_to_text(main)[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the order table of each year in the window, which lists
    every order of that year. The newsroom is not backfilled: its search is
    closed by robots.txt and the sitemap is a stale snapshot (regenerated in
    April 2026, lastmod is an edit date, no titles)."""
    years = list(range(int(start[:4]), int(end[:4]) + 1))
    orders, rows = _orders(session, years)
    if not rows:
        raise UpstreamUnavailable("The DOE order listing showed no rows for " + ", ".join(map(str, years)))
    return " + ".join(LISTING.format(year=y) for y in years), orders
