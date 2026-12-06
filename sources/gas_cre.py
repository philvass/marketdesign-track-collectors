"""CRE, gas — French regulator, the gas counterpart of sources/cre.py.

Discovery: the same two server-rendered listings sources/cre.py reads
(délibérations and consultations publiques, newest 25 each). Each card
carries a sector label; sources/cre.py keeps "Électricité" and this adapter
keeps "Gaz". That covers the transmission, distribution, storage and LNG
terminal tariffs (ATRT, ATRD, ATS, ATTM), capacity allocation and balancing
rules on the GRTgaz and Teréga networks, and the storage obligations.

Document pages are metadata stubs linking the PDF of the deliberation, so the
text is the stub followed by the PDF. A card labelled both sectors is read by
both adapters under different ids.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "CRE"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.cre.fr/"
LISTINGS = [
    "documents/deliberations.html",
    "documents/consultations-publiques.html",
]


def _iso_date(time_el) -> str | None:
    raw = (time_el.get("datetime") or "").strip() if time_el else ""
    try:
        return datetime.fromisoformat(raw).date().isoformat() if raw else None
    except ValueError:
        return None


def _source_id(url: str, number: str | None) -> str:
    if number:
        return f"gas-cre-{slugify(number.replace('°', ''))}"
    last = urlparse(url).path.strip("/").split("/")[-1]
    return f"gas-cre-{slugify(last.removesuffix('.html'), 70)}"


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for rel in LISTINGS:
        r = get_with_retry(session, urljoin(BASE, rel))
        soup = BeautifulSoup(r.text, "html.parser")
        for item in soup.select("#tx-solr-results > li"):
            link = item.select_one("h3.card-title a")
            if not link:
                continue
            seen += 1
            labels = {x.get_text(" ", strip=True) for x in item.select(".card-labels .label")}
            if "Gaz" not in labels:
                continue
            title = " ".join(link.get_text(" ", strip=True).split())
            if is_noise(title):
                continue
            url = urljoin(r.url, link["href"])
            times = item.select("p.card-data time.card-time")
            number_el = item.select_one("strong.card-number")
            number = number_el.get_text(" ", strip=True) if number_el else None
            c = Candidate(_source_id(url, number), title, _iso_date(times[0]) if times else None, url)
            found.setdefault(c.source_id, c)
    if not seen:
        raise UpstreamUnavailable("CRE listings returned no cards (layout may have changed)")
    if not found:
        raise QuietRun("No gas item among the newest CRE deliberations and consultations", seen=seen)
    return urljoin(BASE, LISTINGS[0]), list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title
    main = soup.select_one("main") or soup.select_one("#content") or soup
    pdf_link = main.select_one('a[href$=".pdf"]') or soup.select_one('a[href$=".pdf"]')
    pdf_url = urljoin(r.url, pdf_link["href"]) if pdf_link else None
    text = html_to_text(main)
    if pdf_url:
        try:
            pr = get_with_retry(session, pdf_url, timeout=60)
            if looks_like_pdf(pr):
                pdf_text = extract_pdf_text(pr.content)
                if pdf_text:
                    text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]
