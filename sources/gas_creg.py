"""CREG, gas — Belgian federal regulator, the gas counterpart of sources/creg.py.

Discovery: the same server-rendered faceted publications listing (French)
sources/creg.py reads, polled across the natural-gas themes instead of the
electricity ones: gas market functioning, LNG, gas interconnection, gas
tariff methodology, gas tariffs, gas storage, gas security of supply and gas
transmission. That covers the Fluxys Belgium, Fluxys LNG and Interconnector
tariff decisions and methodology, the access rules and standard contracts
for transmission, storage and the Zeebrugge terminal, and the balancing
tariffs of the integrated BeLux market area.

The supply and price themes (retail offers, price comparisons, the social
tariff) are not read. Annual and monitoring reports and studies of household
bills that are filed under the market-functioning theme are dropped on the
title. Full text lives in the PDF linked from each publication page.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "CREG"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.creg.be"
LISTING = f"{BASE}/fr/publications"
# thema facet ids: gas market functioning, LNG, gas interconnection, gas tariff
# methodology, gas tariffs, gas storage, gas security of supply, gas transmission
THEMES = ["221", "218", "249", "235", "237", "262", "244", "276"]
PER_THEME = 6

_DROP = re.compile(
    r"rapport commun|rapport annuel|rapport sur les mesures|composition des portefeuilles|"
    r"particuliers|clients? résidentiels?|pouvoir d'achat|coût du chauffage|tarif social|"
    r"indépendance de (monsieur|madame)|administrateur indépendant|aperçu des prix|"
    r"note de politique générale|budget|"
    # a transport permit for one pipeline or station
    r"autorisation de transport", re.I)


def _source_id(url: str) -> str:
    path = urlparse(url).path.strip("/")
    tail = path.split("publications/", 1)[-1] if "publications/" in path else path
    return f"gas-creg-{slugify(tail.replace('/', '-'), 70)}"


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    errors = []
    for theme in THEMES:
        try:
            r = get_with_retry(session, LISTING, params={"f[0]": f"thema:{theme}"}, timeout=45)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        for item in soup.select("article.search-result")[:PER_THEME]:
            link = item.select_one("header a[href]")
            if not link:
                continue
            seen += 1
            title = " ".join(link.get_text(" ", strip=True).split())
            if not title or is_noise(title) or _DROP.search(title):
                continue
            url = urljoin(BASE, link["href"])
            date = None
            time_el = item.select_one("time.datetime[datetime]") or item.find("time", attrs={"datetime": True})
            if time_el:
                try:
                    date = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00")).date().isoformat()
                except ValueError:
                    pass
            c = Candidate(_source_id(url), title[:300], date, url)
            found.setdefault(c.source_id, c)
    if not seen:
        raise UpstreamUnavailable(
            "CREG gas themes listed no publications" + (": " + "; ".join(errors)[:300] if errors else ""))
    if not found:
        raise QuietRun("No gas market-rule item among the newest CREG gas publications", seen=seen)
    return f"{LISTING} (natural gas themes)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title[:300]
    body = soup.select_one(".field--body") or soup.find("main") or soup
    text = html_to_text(body)
    pdf_link = (soup.find("main") or soup).select_one('a[href$=".pdf"]') or soup.select_one('a[href$=".pdf"]')
    if pdf_link:
        try:
            pr = get_with_retry(session, urljoin(BASE, pdf_link["href"]), timeout=90)
            pdf_text = extract_pdf_text(pr.content)
            if pdf_text:
                text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
