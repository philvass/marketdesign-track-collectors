"""CRU, gas — Irish regulator, the gas counterpart of sources/cru.py.

Discovery: the same content API sources/cru.py reads (api.cru.ie, the
read-only API cru.ie is built from), the newest hundred news pages, with a
gas filter on title and lead in place of the electricity one. CRU announces
here its gas decisions and consultations: the Gas Networks Ireland price
control (PC5, PC6) and network tariffs, the gas connections policy and
interruptible connections, biomethane injection, gas security of supply and
the emergency plan.

Dropped: prosecutions of unregistered gas installers and the rest of gas
safety, switching statistics, household protection measures and corporate
notices. Gas rule items are a handful a year, so a quiet run is the normal
result. As in sources/cru.py the publications library is not read: robots.txt
disallows its document pages.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "CRU (Commission for Regulation of Utilities)"
DOCUMENT_TYPE = "REGULATOR"

API = "https://api.cru.ie/api/pages/"
SITE_NEWS = "https://www.cru.ie/en-ie/about-us/news/"
FETCH = 100
MAX_ITEMS = 25

_GAS = re.compile(
    r"gas network|Gas Networks Ireland|\bGNI\b|natural gas|gas (transmission|distribution|"
    r"connection|tariff|market|shipper|storage|emergency|security|demand|price control|code)|"
    r"interruptible gas|biomethane|renewable gas|\bLNG\b|\bPC[56]\b|code of operations|"
    r"security of (gas )?supply", re.I)
_NAMES_GAS = re.compile(r"\bgas\b|biomethane|\bLNG\b|\bGNI\b", re.I)
_OFF_TOPIC = re.compile(
    r"convict|prosecut|illegal gas|registered gas installer|\bRGI\b|carbon monoxide|gas safety|"
    r"energy safety|safety annual report|petroleum|\bLPG\b|switched|switching|"
    r"customer protection|household|retail price|competition assessment|disconnection|uisce|water|gender pay|annual report", re.I)

_LEADS: dict[str, str] = {}


def discover(session):
    r = get_with_retry(session, API, timeout=45, params={
        "type": "newsapp.NewsContentPage", "order": "-first_published_at",
        "limit": FETCH, "fields": "lead_text,published_date"})
    if not r.content.strip():
        raise UpstreamUnavailable("CRU content API returned an empty response")
    try:
        items = r.json()["items"]
    except (ValueError, KeyError) as exc:
        raise CollectorError(f"CRU content API returned no item list: {exc!r}")
    if not items:
        raise CollectorError("CRU content API listed no news pages: page type changed")

    found: dict[str, Candidate] = {}
    for item in items:
        meta = item.get("meta") or {}
        title = " ".join((item.get("title") or "").split())
        slug = meta.get("slug") or ""
        lead = " ".join((item.get("lead_text") or meta.get("search_description") or "").split())
        if not title or not slug or not item.get("id"):
            continue
        both = f"{title} {lead}"
        if _OFF_TOPIC.search(title) or is_noise(title):
            continue
        if not (_GAS.search(both) and _NAMES_GAS.search(both)):
            continue
        day = (item.get("published_date") or meta.get("first_published_at") or "")[:10]
        sid = f"gas-cru-news-{item['id']}"
        _LEADS[sid] = lead
        found.setdefault(sid, Candidate(
            sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
            f"{SITE_NEWS}{slug}/"))
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun("No gas market-rule item among the newest CRU news pages", seen=len(items))
    return f"{API}?type=newsapp.NewsContentPage (gas filter)", list(found.values())


def _blocks(node, out: list[str]) -> None:
    """Collect the rich-text blocks of a page body in reading order."""
    if isinstance(node, dict):
        if node.get("type") == "html" and isinstance(node.get("value"), str):
            out.append(html_to_text(BeautifulSoup(node["value"], "html.parser")))
            return
        for value in node.values():
            _blocks(value, out)
    elif isinstance(node, list):
        for value in node:
            _blocks(value, out)
    elif isinstance(node, str) and "<p" in node:
        out.append(html_to_text(BeautifulSoup(node, "html.parser")))


def fetch_content(session, candidate: Candidate) -> str:
    page_id = candidate.source_id.rsplit("-", 1)[-1]
    r = get_with_retry(session, f"{API}{page_id}/", timeout=45)
    try:
        page = r.json()
    except ValueError as exc:
        raise CollectorError(f"CRU content API returned invalid JSON for page {page_id}: {exc}")
    parts = [candidate.title]
    lead = " ".join((page.get("lead_text") or _LEADS.get(candidate.source_id) or "").split())
    if lead:
        parts.append(lead)
    body: list[str] = []
    _blocks(page.get("body"), body)
    parts.extend(b for b in body if b and b != lead)
    text = "\n\n".join(parts)
    if len(text) < 200:
        raise CollectorError(f"CRU news page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
