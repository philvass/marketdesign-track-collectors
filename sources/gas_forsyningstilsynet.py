"""Forsyningstilsynet, gas — the Danish Utility Regulator, the gas counterpart
of sources/forsyningstilsynet.py.

Discovery: the same sitemap.xml the electricity adapter reads, which lists
every news item (/nyheder/<year>/<month>/<slug>) and every consultation
(/vejledning-og-indberetning/hoeringer/<year>/<month>/<slug>). The electricity
adapter drops the addresses that name gas; this one keeps exactly those. That
covers Energinet's tariff methodology for the gas transmission system, the
storage discount, Evida's distribution tariff methods, the revenue-cap and
regulatory-accounts orders for the gas companies, and the yearly price
supplement for the supplier-of-last-resort product.

The listing gives no title and no date: the title is the slug until the page
is read, and the publication date is printed at the top of the page, which is
why DATE_REFINED_ON_FETCH is set and the number of items is kept small. A
page is short and links the draft decision or order as a PDF, which is
appended.

Not read: hydrogen-only items (the capacity rules for the future hydrogen
network), the quarterly price statistics, and the decisions database, which
is built in the browser.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import is_local_noise

INSTITUTION = "Forsyningstilsynet"
DOCUMENT_TYPE = "REGULATOR"
DATE_REFINED_ON_FETCH = True

BASE = "https://forsyningstilsynet.dk"
SITEMAP = f"{BASE}/sitemap.xml"
MAX_ITEMS = 8

_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "jun": 6, "jul": 7, "aug": 8,
           "sep": 9, "okt": 10, "nov": 11, "dec": 12}
_ITEM = re.compile(r"^https://forsyningstilsynet\.dk/(nyheder|vejledning-og-indberetning/hoeringer)/"
                   r"(20\d{2})/([a-z]{3})/([^/?#]+)$")
# Slugs are transliterated Danish. A word of the slug must start with the gas
# stem ("gas", "gaslager", "gastransmissionssystem", "bionaturgas"), or name
# the gas distribution company.
_GAS_SLUG = re.compile(r"(^|-)(natur|bionatur|bio)?gas|(^|-)evidas?(-|$)")
_PAGE_DATE = re.compile(r"\b(\d{2})-(\d{2})-(20\d{2})\b")
_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def discover(session):
    r = get_with_retry(session, SITEMAP, timeout=60)
    if not r.content.strip():
        raise UpstreamUnavailable("Forsyningstilsynet sitemap returned an empty response")
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise CollectorError(f"Forsyningstilsynet sitemap did not parse: {exc}")

    rows = []
    listed = 0
    for node in root.iter(f"{_NS}url"):
        loc = (node.findtext(f"{_NS}loc") or "").strip()
        m = _ITEM.match(loc)
        month = _MONTHS.get(m.group(3)) if m else None
        if not month:
            continue
        listed += 1
        slug = m.group(4)
        if not _GAS_SLUG.search(slug) or is_local_noise(slug.replace("-", " ")):
            continue
        kind = "Høring" if "hoeringer" in m.group(1) else "Nyhed"
        rows.append((int(m.group(2)), month, node.findtext(f"{_NS}lastmod") or "", kind, slug, loc))
    if not listed:
        raise CollectorError("Forsyningstilsynet sitemap listed no news or consultations: structure changed")
    if not rows:
        raise QuietRun("No gas item in the Forsyningstilsynet sitemap", seen=listed)

    rows.sort(reverse=True)
    found = []
    for _year, _month, _mod, kind, slug, loc in rows[:MAX_ITEMS]:
        # The listing gives no title; the slug stands in until the page is read.
        title = f"{kind}: {slug.replace('-', ' ')}"
        found.append(Candidate(f"gas-forsyningstilsynet-{slugify(slug, max_len=140)}", title, None, loc))
    return SITEMAP, found


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    head = soup.find("h1")
    if head and head.get_text(strip=True):
        kind = candidate.title.split(":")[0]
        candidate.title = f"{kind}: {' '.join(head.get_text(' ', strip=True).split())}"
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    body = soup.select_one('[role="main"]') or soup.select_one("main") or soup
    pdf_link = body.select_one('a[href$=".pdf"]')
    text = html_to_text(body).split("\nKontakt\nForsyningstilsynet\n")[0]
    m = _PAGE_DATE.search(text[:600])
    if m:
        candidate.publication_date = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    if len(text.strip()) < 200:
        raise CollectorError(f"Forsyningstilsynet page yielded too little text: {candidate.url}")
    # The page is a notice; the draft decision or order is the linked PDF.
    if pdf_link and len(text) < 6000:
        try:
            pr = get_with_retry(session, urljoin(BASE, pdf_link["href"]), timeout=90)
            if looks_like_pdf(pr):
                pdf_text = extract_pdf_text(pr.content)
                if pdf_text:
                    text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: every sitemap news item and consultation whose /<year>/<month>/
    address falls in the window, without the live cap (as
    sources/forsyningstilsynet.py); dated on fetch, as live. Same gas filter
    and source ids."""
    r = get_with_retry(session, SITEMAP, timeout=60)
    if not r.content.strip():
        raise UpstreamUnavailable("Forsyningstilsynet sitemap returned an empty response")
    found: dict[str, Candidate] = {}
    for node in ET.fromstring(r.content).iter(f"{_NS}url"):
        loc = (node.findtext(f"{_NS}loc") or "").strip()
        m = _ITEM.match(loc)
        month = _MONTHS.get(m.group(3)) if m else None
        if not month or not (start[:7] <= f"{m.group(2)}-{month:02d}" <= end[:7]):
            continue
        slug = m.group(4)
        if not _GAS_SLUG.search(slug) or is_local_noise(slug.replace("-", " ")):
            continue
        kind = "Høring" if "hoeringer" in m.group(1) else "Nyhed"
        sid = f"gas-forsyningstilsynet-{slugify(slug, max_len=140)}"
        found.setdefault(sid, Candidate(sid, f"{kind}: {slug.replace('-', ' ')}", None, loc))
    return f"{SITEMAP} (by address month, gas filter)", list(found.values())
