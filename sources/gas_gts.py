"""Gasunie Transport Services (GTS) — the Dutch gas transmission operator.

Discovery: the news feed (gasunietransportservices.nl/en/news/rss), fifteen
newest items with the full article in content:encoded. GTS announces here its
market consultations, the yearly tariff decision and tariff proposals,
changes to the transmission conditions (TSC) and to balancing, next to
maintenance of the trading platform, shipper meetings and peak-supply
tenders, which the operator filter drops (gas_common_tso.is_tso_rule).

The text is taken from the feed. Where the feed body is short the article
page is read instead, with the paper it links to.
"""
from __future__ import annotations

from urllib.parse import urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, html_to_text,
                  slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, read_document, rss_items

INSTITUTION = "Gasunie Transport Services (GTS)"
DOCUMENT_TYPE = "TSO"

BASE = "https://www.gasunietransportservices.nl"
FEED = f"{BASE}/en/news/rss"

_BODIES: dict[str, str] = {}


def discover(session):
    items = rss_items(session, FEED)
    if not items:
        raise UpstreamUnavailable("GTS news feed carried no items")
    found: dict[str, Candidate] = {}
    for it in items:                               # feed order is newest first
        if not is_tso_rule(it["title"]):
            continue
        slug = urlparse(it["link"]).path.rstrip("/").split("/")[-1]
        sid = f"gas-gts-{slugify(slug, 70)}"
        if sid in found:
            continue
        found[sid] = Candidate(sid, it["title"], it["date"], it["link"])
        _BODIES[sid] = it["html"]
    if not found:
        raise QuietRun(f"no rule-related item among the {len(items)} newest GTS news items",
                       seen=len(items))
    return FEED, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not is_tso_rule(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    body = _BODIES.get(candidate.source_id) or ""
    text = html_to_text(BeautifulSoup(body, "html.parser")) if body else ""
    if len(text) < 600:
        try:
            page = read_document(session, candidate.url, (".page-middle-wrapper", "main"),
                                 follow_pdf='a[href$=".pdf"], a[href*="/uploads/"]')
            if len(page) > len(text):
                text = page
        except CollectorError:
            if not text:
                raise
    text = f"{candidate.title}\n\n{text}".strip()
    if len(text) < 200:
        raise CollectorError(f"GTS news item yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
