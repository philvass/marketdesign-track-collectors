"""Fluxys — Belgian gas transmission, storage and LNG terminal operator, with
its affiliates (Interconnector, Fluxys TENP, Fluxys Deutschland, FluxSwiss,
Dunkerque LNG, Fluxys hydrogen).

Discovery: the JSON search endpoint behind fluxys.com/en/news
(/en/sxa/search/results/, the request the page makes for its own list),
sorted by publication date, newest first. Each result is an HTML teaser with
title, date (dd/mm/yyyy) and a short description.

Fluxys runs its regulated market consultations here: transmission tariffs,
the access code and transmission programme, the terminalling and storage
access rules, the hydrogen code of conduct. The same list carries the
commercial calendar (LNG slots on sale, subscription windows, FluxSwiss
auctions, fuel-gas tenders) and group news, dropped by the operator filter on
title and teaser (gas_common_tso.is_tso_rule).

The text is the article, followed by the consultation document it links to
when the article itself is short.
"""
from __future__ import annotations

from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date, read_document

INSTITUTION = "Fluxys"
DOCUMENT_TYPE = "TSO"

BASE = "https://www.fluxys.com"
LISTING = f"{BASE}/en/news"
SEARCH = f"{BASE}/en/sxa/search/results/"
# The ids of the news page's own search component (scope, variant, page).
PARAMS = {
    "v": "{DA02921C-B5FF-440D-92BD-D28BA1344E88}",
    "s": "{D6014642-FCCF-46B1-9308-E4781A124307}",
    "itemid": "{67C56D6E-B1AF-48F0-A6F5-B5830FC79F05}",
    "l": "en", "p": "40", "e": "0", "o": "PublishDate,Descending", "sig": "news",
}

_KEPT: set[str] = set()


def discover(session):
    r = get_with_retry(session, SEARCH, timeout=45, params=PARAMS,
                       headers={"Accept": "application/json", "Referer": LISTING})
    try:
        results = (r.json() or {}).get("Results") or []
    except ValueError:
        raise UpstreamUnavailable("Fluxys news search did not return JSON")
    if not results:
        raise UpstreamUnavailable("Fluxys news search returned no results (component ids may have changed)")
    found: dict[str, Candidate] = {}
    for row in results:
        teaser = BeautifulSoup(row.get("Html") or "", "html.parser")
        a = teaser.select_one(".news-teaser__title a[href]") or teaser.find("a", href=True)
        if not a:
            continue
        title = " ".join(a.get_text(" ", strip=True).split())
        url = urljoin(BASE, a["href"])
        date_el = teaser.select_one(".news-teaser__publish-date")
        descr_el = teaser.select_one(".news-teaser__descr")
        descr = " ".join(descr_el.get_text(" ", strip=True).split()) if descr_el else ""
        if len(title) < 10 or not is_tso_rule(title, descr[:300]):
            continue
        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        sid = f"gas-fluxys-{slugify(slug, 70)}"
        _KEPT.add(sid)
        found.setdefault(sid, Candidate(
            sid, title, parse_date(date_el.get_text() if date_el else ""), url))
    if not found:
        raise QuietRun(f"no consultation or rule item among the {len(results)} newest Fluxys news items",
                       seen=len(results))
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    # Discovery already judged title and teaser together.
    return candidate.source_id not in _KEPT and not is_tso_rule(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    text = read_document(session, candidate.url, ("main",),
                         follow_pdf='a[href*="/-/media/"], a[href$=".pdf"]')
    if len(text) < 200:
        raise CollectorError(f"Fluxys news item yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
