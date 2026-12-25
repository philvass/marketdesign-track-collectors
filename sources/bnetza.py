"""BNetzA (Bundesnetzagentur) — German NRA.

Discovery: Beschlusskammer 6 (electricity market/balancing) and BK8 listing
pages, the news table of the Große Beschlusskammer Energie (GBK), and
electricity press releases. All server-rendered Government Site
Builder pages; dates DD.MM.YYYY; decisions are PDFs behind
``__blob=publicationFile`` links on case basepages.

The GBK (added 25 Dec 2026) is the chamber that since 2025 sets the general
methods: the electricity network-charge system (AgNes), storage network
charges, the regulatory framework. Its AgNes decision of 22 Dec 2026 reached
the monitor only through a press release. Its news table gives one dated row
per step (opening, consultation, draft, decision), so each row is a document:
the row's own text plus the paper it links. Hydrogen rows fall to
is_out_of_scope; revenue-regulation rows are left to the relevance gate.

Not read: BK4 (its news page is revenue regulation: productivity factors,
offshore levy cost audits) and BK7/BK9 (gas, read by `gas_bnetza`).
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, get_with_retry, extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS

INSTITUTION = "BNetzA"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.bundesnetzagentur.de/"
LISTINGS = [
    "DE/Beschlusskammern/BK06/BK6_01_Aktuell/BK6_Aktuelles.html",
    "DE/Beschlusskammern/BK06/BK6_11_LV/BK6_LV.html",
    "DE/Beschlusskammern/BK08/BK8_01_Aktuell/BK8_Aktuell.html",
]
GBK_NEWS = "DE/Beschlusskammern/GBK/GBK_Aktuell/start.html"
GBK_CASE_RE = re.compile(r"GBK-\d{2}-\d{2}-\d#\d")
GBK_MAX_ROWS = 12                # newest first; the table goes back to 2024
_MONTHS = {m: i + 1 for i, m in enumerate(
    ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august",
     "september", "oktober", "november", "dezember"])}
LONG_DATE_RE = re.compile(r"(\d{1,2})\.\s*([A-Za-zäÄ]+)\s+(20\d{2})")
_GBK_ROW_TEXT: dict[str, str] = {}
PRESS = "DE/Allgemeines/Presse/Pressemitteilungen/start.html"
CASE_RE = re.compile(r"(BK\d{1,2}-\d{2}-\d{3,4}[A-Za-z]?)", re.I)
DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(20\d{2})")


def _clean_url(url: str) -> str:
    parts = urlparse(url)
    return urlunparse(parts._replace(query="", fragment=""))


def _parse_date(text: str) -> str | None:
    m = DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(0), "%d.%m.%Y").date().isoformat()
    except ValueError:
        return None


def _source_id(url: str, title: str) -> str:
    case = CASE_RE.search(url) or CASE_RE.search(title)
    if case:
        return f"bnetza-{case.group(1).lower()}"
    path = urlparse(url).path.strip("/").removesuffix(".html").split("/")
    return f"bnetza-{slugify('-'.join(path[-2:]))}"


def _abs_url(href: str) -> str:
    # BNetzA hrefs are site-root paths without a leading slash ("DE/...",
    # "SharedDocs/..."); joining against the listing page URL mis-nests them.
    return _clean_url(urljoin(BASE, href.lstrip("/")))


def _rows_from_listing(html: str, page_url: str) -> list[Candidate]:
    soup = BeautifulSoup(html, "html.parser")
    out: list[Candidate] = []
    for row in soup.select("#content table tr"):
        link = row.select_one("a[href]")
        if not link:
            continue
        cells = row.find_all("td")
        title = " ".join(link.get_text(" ", strip=True).replace("\xad", "").split())
        if not title or len(title) < 8:
            continue
        url = _abs_url(link["href"])
        if "bundesnetzagentur.de" not in url:
            continue
        date = None
        for td in cells:
            date = _parse_date(td.get_text(" ", strip=True))
            if date:
                break
        out.append(Candidate(_source_id(url, title), title, date, url))
    return out


def _press_rows(html: str) -> list[Candidate]:
    soup = BeautifulSoup(html, "html.parser")
    out: list[Candidate] = []
    for row in soup.select("#content table tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        sector = cells[1].get_text(" ", strip=True)
        if not sector.lower().startswith("elektrizität"):
            continue
        link = cells[1].select_one("a[href]")
        if not link:
            continue
        title = " ".join(link.get_text(" ", strip=True).replace("\xad", "").split())
        url = _abs_url(link["href"])
        date = _parse_date(cells[0].get_text(" ", strip=True))
        out.append(Candidate(_source_id(url, title), title, date, url))
    return out


def _gbk_date(text: str) -> str | None:
    d = _parse_date(text)
    if d:
        return d
    m = LONG_DATE_RE.search(text or "")
    month = _MONTHS.get(m.group(2).lower()) if m else None
    if not month:
        return None
    try:
        return datetime(int(m.group(3)), month, int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def _gbk_rows(html: str, limit: int = GBK_MAX_ROWS) -> list[Candidate]:
    soup = BeautifulSoup(html, "html.parser")
    out: list[Candidate] = []
    for row in soup.select("#content table tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        date = _gbk_date(cells[0].get_text(" ", strip=True))
        links = cells[1].select("a[href]")
        if not date or not links:
            continue
        clean = lambda t: " ".join(t.replace("\xad", "").split())
        head = clean(" ".join(b.get_text(" ", strip=True) for b in cells[1].find_all("strong")))
        text = clean(cells[1].get_text(" ", strip=True))
        if not head:
            head = text[:160]
        # "Festlegung der Großen Beschlusskammer Energie" alone names nothing:
        # the linked paper's title says which one.
        named = clean(re.sub(r"\(Öffnet[^)]*\)", "", links[0].get("title") or ""))
        if named and named.lower() not in head.lower() and len(head) < 70:
            head = f"{head}: {named}"
        # The paper itself (under 1_GZ) rather than the standing procedure page,
        # which several rows share.
        doc = next((a for a in links if "/1_GZ/" in a["href"] or "/Downloads/" in a["href"]), links[0])
        case = GBK_CASE_RE.search(text)
        key = slugify(case.group(0).replace("#", "x") if case else head)[:40]
        sid = f"bnetza-gbk-{date}-{key}"
        _GBK_ROW_TEXT[sid] = f"{cells[0].get_text(' ', strip=True)}\n{text}"
        out.append(Candidate(sid, head[:300], date, _abs_url(doc["href"])))
        if len(out) >= limit:
            break
    return out


def _all_press_dates(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for row in soup.select("#content table tr"):
        cells = row.find_all("td")
        if cells:
            d = _parse_date(cells[0].get_text(" ", strip=True))
            if d:
                out.append(d)
    return out


def discover(session):
    found: dict[str, Candidate] = {}

    for rel in LISTINGS:
        try:
            r = get_with_retry(session, urljoin(BASE, rel))
        except CollectorError:
            continue
        for c in _rows_from_listing(r.text, r.url):
            found.setdefault(c.source_id, c)

    try:
        r = get_with_retry(session, urljoin(BASE, GBK_NEWS))
        for c in _gbk_rows(r.text):
            found.setdefault(c.source_id, c)
    except CollectorError:
        pass

    # Electricity press releases (sector label in second cell).
    try:
        r = get_with_retry(session, urljoin(BASE, PRESS))
        for c in _press_rows(r.text):
            found.setdefault(c.source_id, c)
    except CollectorError:
        pass

    if not found:
        raise CollectorError("BNetzA discovery returned no candidates")
    return urljoin(BASE, LISTINGS[0]), list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    row = _GBK_ROW_TEXT.get(candidate.source_id)
    if row:
        # A GBK row: its date and title come from the table and are kept; the
        # linked page is evidence added below the row's own statement.
        try:
            body = _page_text(session, candidate, keep_meta=True)
        except CollectorError:
            body = ""
        return (row + "\n\n" + body).strip()[:MAX_CONTENT_CHARS]
    return _page_text(session, candidate)


def _page_text(session, candidate: Candidate, keep_meta: bool = False) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    ctype = (r.headers.get("content-type") or "").lower()
    if "pdf" in ctype or candidate.url.lower().endswith(".pdf"):
        return extract_pdf_text(r.content).replace("\xad", "")

    soup = BeautifulSoup(r.text, "html.parser")
    h1 = None if keep_meta else soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).replace("\xad", "").split())
        if len(title) > 8:
            candidate.title = title
    if not candidate.publication_date and not keep_meta:
        candidate.publication_date = _parse_date(soup.get_text(" ", strip=True)[:3000])

    content_div = soup.select_one("#content") or soup
    page_text = html_to_text(content_div).replace("\xad", "")

    # Case basepages link the actual decision/consultation PDFs.
    pdf_link = content_div.select_one('a[href*="__blob=publicationFile"]')
    if pdf_link and len(page_text) < 4000:
        pdf_url = urljoin(r.url, pdf_link["href"])
        try:
            pr = get_with_retry(session, pdf_url, timeout=60)
            pdf_text = extract_pdf_text(pr.content).replace("\xad", "")
            if pdf_text:
                page_text = (page_text + "\n\n" + pdf_text)[:MAX_CONTENT_CHARS]
        except CollectorError:
            pass

    return page_text


def is_out_of_scope(candidate: Candidate) -> bool:
    t = candidate.title.lower()
    return any(x in t for x in ("wasserstoff", "gasnetz", "gasmarkt", "telekommunikation", "post", "eisenbahn"))


def discover_archive(session, start: str, end: str):
    """Backfill: BK6/BK8 listings already reach back past January 2026; press
    releases page with ?gtp=859560_list%253DN (10 a page, newest first).
    Survey forms (Erhebungsbögen) on BK8 are not market-design documents."""
    found: dict[str, Candidate] = {}
    for rel in LISTINGS:
        r = get_with_retry(session, urljoin(BASE, rel))
        for c in _rows_from_listing(r.text, r.url):
            if "erhebungsb" not in c.title.lower():
                found.setdefault(c.source_id, c)
    r = get_with_retry(session, urljoin(BASE, GBK_NEWS))
    for c in _gbk_rows(r.text, limit=200):
        found.setdefault(c.source_id, c)
    for page in range(1, 30):
        r = get_with_retry(session, urljoin(BASE, PRESS) + f"?gtp=859560_list%253D{page}")
        dates = _all_press_dates(r.text)
        for c in _press_rows(r.text):
            found.setdefault(c.source_id, c)
        if not dates or min(dates) < start:
            break
    return urljoin(BASE, PRESS) + " + BK6/BK8", list(found.values())
