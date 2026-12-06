"""Konkurentsiamet, gas — the Estonian Competition Authority, which is also
the energy regulator; the gas counterpart of sources/konkurentsiamet.py.

Discovery: the same RSS feed of news the electricity adapter reads, in
Estonian. The electricity adapter drops the items whose title names gas
alone; this one keeps the items whose title names gas. The feed holds the
newest hundred items of every kind the authority publishes, about two years.

What arrives here: the public consultations on Elering's gas transmission
tariffs and their reference price methodology, the standard terms of the gas
network contract, and changes to the entry and exit points of the system.

Content: the news item is a short notice, so the feed's lead is put in front
of it, and when the item points to the authority's consultations page the
consultation document of the same opening date is appended (first PDF of the
table row that names gas).

Not read: the monthly and yearly market overviews and price reports, which
are statistics, and heat-price items that mention gas as a fuel.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.parse import urljoin
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import names_gas_local, is_local_noise

INSTITUTION = "Konkurentsiamet (Estonian Competition Authority)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.konkurentsiamet.ee"
FEED = f"{BASE}/rss-feeds/rss.xml"
CONSULTATIONS = f"{BASE}/elekter-gaas-soojus-ja-vesi/konsultatsioonid"
MAX_ITEMS = 15

_LEADS: dict[str, str] = {}


def _date(raw: str | None) -> str | None:
    try:
        return parsedate_to_datetime((raw or "").strip()).date().isoformat()
    except (TypeError, ValueError):
        return None


def discover(session):
    r = get_with_retry(session, FEED, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable("Konkurentsiamet feed returned an empty response")
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise CollectorError(f"Konkurentsiamet feed did not parse: {exc}")
    items = root.findall(".//item")
    if not items:
        raise CollectorError("Konkurentsiamet feed carried no items: format changed")

    found: dict[str, Candidate] = {}
    for item in items:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        if not names_gas_local(title) or is_local_noise(title) or "soojus" in title.lower():
            continue
        sid = f"gas-konkurentsiamet-{slugify(link.rstrip('/').split('/')[-1])}"
        _LEADS[sid] = " ".join(BeautifulSoup(item.findtext("description") or "", "html.parser")
                               .get_text(" ", strip=True).split())
        found.setdefault(sid, Candidate(sid, title, _date(item.findtext("pubDate")), link))
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun("No gas item in the Konkurentsiamet feed this run", seen=len(items))
    return FEED, list(found.values())


def _consultation_document(session, opened: str | None) -> str:
    """Text of the gas consultation document opened on the given day, if listed."""
    if not opened:
        return ""
    y, m, d = opened.split("-")
    r = get_with_retry(session, CONSULTATIONS, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for row in (soup.select_one("main") or soup).select("tr"):
        text = row.get_text(" ", strip=True)
        if f"{d}.{m}.{y}" not in text or not names_gas_local(text):
            continue
        link = row.select_one('a[href$=".pdf"]')
        if not link:
            return ""
        pr = get_with_retry(session, urljoin(BASE, link["href"]), timeout=90)
        return extract_pdf_text(pr.content) if looks_like_pdf(pr) else ""
    return ""


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    for modal in soup.select(".modal"):
        modal.decompose()
    body = soup.select_one("article") or soup.select_one("main") or soup
    points_to_consultations = bool(soup.select_one('a[href*="konsultatsioonid"]'))
    text = html_to_text(body)
    parts = [candidate.title, _LEADS.get(candidate.source_id) or "", text]
    if points_to_consultations:
        try:
            parts.append(_consultation_document(session, candidate.publication_date))
        except CollectorError:
            pass
    text = "\n\n".join(p for p in parts if p.strip())
    if len(text.strip()) < 200:
        raise CollectorError(f"Konkurentsiamet page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
