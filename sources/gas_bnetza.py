"""BNetzA, gas — the gas ruling chambers, counterpart of sources/bnetza.py.

sources/bnetza.py reads Beschlusskammer 6 and 8 (electricity). This adapter
reads the "Aktuelles" pages of the two gas chambers:

  BK7  gas network access: balancing (GaBi Gas), capacity products and
       allocation (KARLA, KASPAR), the conversion system (KONNI), LNG
       terminal access, storage decommissioning, TSO certification.
  BK9  gas network charges: reference price methodology (REGENT), multipliers
       and discounts (MARGIT), cost allocation between market areas (AMELIE),
       LNG terminal charges, the incentive-regulation determinations for gas
       networks.

Both pages are server-rendered bullet lists, newest first: a description,
a link to the case page, and the date in square brackets. A case has several
stages (opening, consultation, second consultation, decision), each with its
own page, so the id is built from the page name and not from the case number
alone: each stage is a document of its own.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, urlunparse, unquote

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "BNetzA"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.bundesnetzagentur.de/"
LISTINGS = [
    "DE/Beschlusskammern/BK07/BK7_01_Aktuell/BK7_Aktuell.html",
    "DE/Beschlusskammern/BK09/BK9_01_Aktuell/BK9_Aktuell.html",
]
MAX_PER_LISTING = 20

_DATE = re.compile(r"\[\s*(\d{2})\.(\d{2})\.(20\d{2})\s*\]")
_TRAIL = re.compile(r"[\s(\[]+$")


def _clean(text: str) -> str:
    return " ".join(text.replace("\xad", "").split())


def _abs_url(href: str) -> str:
    # BNetzA hrefs are site-root paths without a leading slash.
    parts = urlparse(urljoin(BASE, href.strip().lstrip("/")))
    return urlunparse(parts._replace(query="", fragment="", params=""))


def _source_id(url: str) -> str:
    name = unquote(urlparse(url).path).rstrip("/").split("/")[-1]
    name = re.sub(r"\.(html|pdf)$", "", name, flags=re.I)
    return f"gas-bnetza-{slugify(name, 70)}"


def _tidy(text: str) -> str:
    # Inline <abbr> tags leave stray spaces: "LNG -Anlage", "( BK7-26-01-010 )".
    text = re.sub(r"\s+([,.)])", r"\1", text).replace("( ", "(")
    return re.sub(r"(\w) -(\w)", r"\1-\2", text)


def _title(li, link) -> str:
    strong = li.find("strong")
    if strong and len(_clean(strong.get_text(" ", strip=True))) > 15:
        # A heading broken over a line is marked up as adjacent <strong> runs.
        parts = [strong.get_text(" ", strip=True)]
        for sib in strong.next_siblings:
            name = getattr(sib, "name", None)
            if name == "strong":
                parts.append(sib.get_text(" ", strip=True))
            elif name == "br" or (name is None and not str(sib).strip()):
                continue
            else:
                break
        return _tidy(_clean(" ".join(parts)))[:300]
    text = _clean(li.get_text(" ", strip=True))
    text = _DATE.split(text)[0]
    return _TRAIL.sub("", _tidy(text))[:300]


def discover(session, max_per_listing: int = MAX_PER_LISTING):
    found: dict[str, Candidate] = {}
    errors = []
    for rel in LISTINGS:
        try:
            r = get_with_retry(session, urljoin(BASE, rel), timeout=45)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        n = 0
        for li in soup.select("#content .bodyText li"):
            text = _clean(li.get_text(" ", strip=True))
            dates = _DATE.findall(text)
            link = (li.select_one('a[href*="Beschlusskammern/1_GZ"]')
                    or li.select_one('a[href*="Beschlusskammern"]'))
            if not link or not dates:
                continue
            d, m, y = dates[-1]
            title = _title(li, link)
            if len(title) < 15 or is_noise(title):
                continue
            url = _abs_url(link["href"])
            sid = _source_id(url)
            found.setdefault(sid, Candidate(sid, title, f"{y}-{m}-{d}", url))
            n += 1
            if n >= max_per_listing:
                break
    if not found:
        raise UpstreamUnavailable(
            "BNetzA BK7/BK9 pages listed no dated items" + (": " + "; ".join(errors) if errors else ""))
    return urljoin(BASE, LISTINGS[0]) + " + BK9", list(found.values())


def discover_archive(session, start: str, end: str):
    """Backfill: the BK7 and BK9 pages are the whole list, not a newest-N view
    (audit, Dec 2026: BK9 reaches back past January 2026, BK7 holds about ten
    items from October 2025), so the archive is the same pages without the cap.
    The runner keeps the window."""
    url, items = discover(session, max_per_listing=10_000)
    return url + " (all items)", items


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    if looks_like_pdf(r):
        return extract_pdf_text(r.content).replace("\xad", "")[:MAX_CONTENT_CHARS]
    soup = BeautifulSoup(r.text, "html.parser")
    content = soup.select_one("#content") or soup
    pdf_link = content.select_one('a[href*="__blob=publicationFile"]')
    pdf_url = urljoin(BASE, pdf_link["href"].lstrip("/")) if pdf_link else None
    text = html_to_text(content).replace("\xad", "")
    # Case pages are short and link the decision or consultation draft as a PDF.
    if pdf_url and len(text) < 6000:
        try:
            pr = get_with_retry(session, pdf_url, timeout=90)
            if looks_like_pdf(pr):
                pdf_text = extract_pdf_text(pr.content).replace("\xad", "")
                if pdf_text:
                    text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    if len(text) < 200:
        raise CollectorError(f"BNetzA case page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
