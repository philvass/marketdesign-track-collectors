"""BLE — Bundesanstalt für Landwirtschaft und Ernährung (Germany).

Discovery: the agency's press-release listing on ble.de, one server-rendered
page carrying the year's releases with date, title and lead. The site
publishes no robots.txt.

The BLE is Germany's market-organisation and intervention agency: it issues
import and export licences and administers tariff quotas, runs public
intervention and private storage, certifies biofuel sustainability (Nabisy,
the basis of the greenhouse-gas quota), supervises fertiliser trade and is
the German competent authority for the EU deforestation regulation.

Most of its press output is consumer information from the Federal
Information Centre for Agriculture (BZL), consumption statistics, research
funding and trade-fair notices. A release is kept only when title and lead
together name an in-scope commodity and an instrument, or the title names a
farm-only instrument such as the deforestation regulation. Quiet most weeks.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, get_with_retry, html_to_text, slugify,
                  MAX_CONTENT_CHARS)
from sources.agri_common import REGION  # noqa: F401
from sources.agri_common_eu import rule_in_scope

INSTITUTION = "BLE (Bundesanstalt für Landwirtschaft und Ernährung)"
DOCUMENT_TYPE = "REGULATOR"

LISTING = "https://www.ble.de/DE/BLE/Pressestelle/Pressemitteilungen/pressemitteilungen_node.html"
_DATE = re.compile(r"(\d{2})\.(\d{2})\.(20\d{2})")
# The BZL's consumer and practice information, and consumption figures.
_SKIP = re.compile(r"\b(bzl|pro-kopf|verbrauch\w*|verzehr\w*|versorgungsbilanz\w*|selbstversorgungsgrad\w*|"
                   r"forschung\w*|projekt\w*|innovation\w*|eurotier|agritechnica)\b", re.I)

_LEADS: dict[str, str] = {}


def _keep(title: str, lead: str) -> bool:
    return not _SKIP.search(title) and rule_in_scope(title, lead, "de")


def discover(session):
    r = get_with_retry(session, LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    rows = 0
    for h in soup.select("h2 a[href*='SharedDocs/Pressemitteilungen']"):
        when = h.select_one("span.date")
        d = _DATE.search(when.get_text(strip=True)) if when else None
        for span in h.select("span"):
            span.decompose()
        title = " ".join(h.get_text(" ", strip=True).split())
        if not title:
            continue
        rows += 1
        block = h.find_parent("div")
        p = block.find("p") if block else None
        if p:
            for more in p.select("span.more"):
                more.decompose()
        lead = " ".join(p.get_text(" ", strip=True).split()) if p else ""
        if not _keep(title, lead):
            continue
        url = h["href"].split(";jsessionid")[0].split("?")[0]
        sid = f"agri-ble-{slugify(url.rstrip('/').split('/')[-1].removesuffix('.html'))}"
        _LEADS[sid] = lead
        found.setdefault(sid, Candidate(
            sid, title, f"{d.group(3)}-{d.group(2)}-{d.group(1)}" if d else None, url))
    if not rows:
        raise CollectorError("BLE press listing carried no releases: markup changed")
    if not found:
        raise QuietRun("No market-rule item among the BLE press releases", seen=rows)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _keep(candidate.title, _LEADS.get(candidate.source_id, ""))


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = soup.select_one("#content") or soup.select_one("main") or soup
    text = html_to_text(body).strip()
    if len(text) < 300:
        raise CollectorError(f"BLE release page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
