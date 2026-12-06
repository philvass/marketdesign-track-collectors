"""Energinet, gas — the Danish gas transmission operator; the gas counterpart
of sources/energinet.py.

Discovery: the same Umbraco FacetedEnerListApi JSON search endpoint the
electricity adapter reads, polled for the gas news node (the list behind
en.energinet.dk/gas/gas-news, node 60322), sorted newest first. This is the
shipper-facing list: market consultations on the General Terms and Conditions
for Gas Transport, the tariff methodology under NC TAR and other method
applications to the Danish regulator, capacity rules at the Danish border
points and on Baltic Pipe, and the storage filling requirements. Shippers'
Forum invitations and slides, tenders and plant redundancy notices share the
list and are dropped by the operator filter (gas_common_tso.is_tso_rule).

Article bodies are embedded server-side as HTML-escaped JSON in a data-model
attribute, as on the electricity side; a linked PDF is appended when the
article is short.
"""
from __future__ import annotations

import html as html_mod
import json
import time
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date

INSTITUTION = "Energinet (gas)"
DOCUMENT_TYPE = "TSO"

BASE = "https://en.energinet.dk"
LISTING = f"{BASE}/gas/gas-news/"
API = f"{BASE}/umbraco/api/FacetedEnerListApi/Search"
NODE = 60322                                   # gas news


def _search(session, attempts: int = 3) -> list[dict]:
    last: Exception | None = None
    for n in range(attempts):
        try:
            r = session.post(API, timeout=45, json={
                "RootNodeId": NODE, "FacetFilters": [], "SortOrder": 3,
                "PageSize": 30, "PageNumber": 1})
            r.raise_for_status()
            return (r.json() or {}).get("searchResults") or []
        except Exception as exc:               # requests errors and invalid JSON alike
            last = exc
            if n + 1 < attempts:
                time.sleep(1.5 * (n + 1))
    raise UpstreamUnavailable(f"Energinet gas news search failed: {last}")


def discover(session):
    results = _search(session)
    if not results:
        raise UpstreamUnavailable("Energinet gas news search returned no results")
    found: dict[str, Candidate] = {}
    for item in results:
        link = (item.get("link") or {}).get("url") or ""
        title = " ".join(str(item.get("headline") or (item.get("link") or {}).get("name") or "").split())
        if not link or len(title) < 10 or not is_tso_rule(title):
            continue
        url = urljoin(BASE, link)
        # Slugs repeat across days ("tender"), so the dated path is the id.
        path = urlparse(url).path.strip("/").removeprefix("gas/gas-news/")
        sid = f"gas-energinet-{slugify(path, 80)}"
        found.setdefault(sid, Candidate(sid, title, parse_date(str(item.get("date") or "")), url))
    if not found:
        raise QuietRun(f"no rule-related item among the {len(results)} newest Energinet gas news items",
                       seen=len(results))
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not is_tso_rule(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    text = ""
    model_el = soup.select_one("div.js-news-page[data-model]")
    if model_el:
        try:
            model = json.loads(html_mod.unescape(model_el["data-model"]))
            headline = str(model.get("Headline") or "")
            teaser = BeautifulSoup(str(model.get("TeaserText") or ""), "html.parser").get_text(" ", strip=True)
            body = BeautifulSoup(str(model.get("BodyContent") or ""), "html.parser").get_text("\n", strip=True)
            text = "\n\n".join(x for x in (headline, teaser, body) if x.strip())
        except (ValueError, KeyError):
            pass
    if not text:
        text = html_to_text(soup.find("main") or soup)

    pdf_link = soup.select_one('a[href*="/media/"][href$=".pdf"]')
    if not pdf_link and model_el:
        inner = BeautifulSoup(html_mod.unescape(model_el["data-model"]), "html.parser")
        pdf_link = inner.select_one('a[href*="/media/"]')
    if pdf_link and len(text) < 4000:
        try:
            pr = get_with_retry(session, urljoin(BASE, pdf_link["href"].strip('\\"')), timeout=90)
            if looks_like_pdf(pr):
                pdf_text = extract_pdf_text(pr.content)
                if pdf_text:
                    text = f"{text}\n\n--- Attached document ---\n{pdf_text}"
        except CollectorError:
            pass
    if len(text) < 200:
        raise CollectorError(f"Energinet gas news item yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
