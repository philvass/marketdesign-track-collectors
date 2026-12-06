"""Ofgem, gas — GB regulator, the gas counterpart of sources/ofgem.py.

Discovery: the same Drupal JSON listing API behind /publications. The
"industry sector" facet sources/ofgem.py filters on has no gas value, so this
adapter filters on the topic facet instead: gas transmission, gas
distribution, gas interconnectors and gas shipping, for the same publication
types (consultation, decision, call for input, code modification), newest
first. "Gas supply" is the retail topic and is left out.

That covers UNC and IGT UNC modification decisions, the gas transmission
charging methodology, the RIIO price controls of National Gas and the gas
distribution networks, interconnector access rules and gas licence
modifications. A publication tagged with both a gas and an electricity topic
is read by both adapters under different ids. Items that are one company's
licence grant or the direction of one network's allowances are dropped on
the title.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401
from sources.gas_common_west import is_retail, is_single_licence

INSTITUTION = "Ofgem"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.ofgem.gov.uk"
API = f"{BASE}/api/listing/533"
# topic facet: gas interconnectors, gas shipping, gas transmission, gas distribution
TOPICS_GAS = ["6378", "6379", "6380", "6381"]
PUB_TYPES = ["1601", "1602", "2396", "6439"]  # consultation, decision, call for input, code modification
PAGES = 3
# A closed consultation shows "Last updated" in place of its publication date.
DATE_RE = re.compile(
    r"(?:Publication date|Last updated):\s*(\d{1,2})\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
    r"(20\d{2})", re.I)
# Electricity-only items that reach the gas topics through a shared price-control tag.
_ELECTRICITY_ONLY = re.compile(
    r"\b(electricity|OFTO|offshore transmission|interconnector cap and floor|"
    r"SP Transmission|SSEN|NGET|DNO|BritNed|Nemo Link|ElecLink|IFA2?|Viking Link)\b", re.I)
_GAS = re.compile(r"\bgas\b|UNC\b|NTS\b|GDN|Cadent|SGN|Wales & West|Northern Gas|pipeline|"
                  r"Bacton|interconnector \(UK\)|BBL", re.I)


def _source_id(url: str) -> str:
    parts = url.split("?", 1)[0].strip("/").split("/")
    return f"gas-ofgem-{slugify('-'.join(parts[-2:]), 80)}"


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(PAGES):
        r = get_with_retry(session, API, params={
            "page": str(page),
            "sort[field_published][path]": "field_published",
            "sort[field_published][direction]": "desc",
            "filter[topic][path]": "field_topic",
            "filter[topic][value][]": TOPICS_GAS,
            "filter[facet_case_publication_type][path]": "field_case_publication_type",
            "filter[facet_case_publication_type][value][]": PUB_TYPES,
        })
        try:
            items = r.json().get("items") or []
        except ValueError:
            raise UpstreamUnavailable("Ofgem listing API returned invalid JSON")
        if not items:
            break
        for item in items:
            soup = BeautifulSoup(item.get("markup") or "", "html.parser")
            link = soup.select_one("a[href]")
            h3 = soup.find("h3")
            if not link or not h3:
                continue
            seen += 1
            title = " ".join(h3.get_text(" ", strip=True).split())
            if is_noise(title) or is_single_licence(title) or is_retail(title):
                continue
            if _ELECTRICITY_ONLY.search(title) and not _GAS.search(title):
                continue
            url = urljoin(BASE, link["href"])
            date = None
            m = DATE_RE.search(soup.get_text(" ", strip=True))
            if m:
                date = datetime.strptime(" ".join(m.groups()), "%d %B %Y").date().isoformat()
            c = Candidate(_source_id(url), title, date, url)
            found.setdefault(c.source_id, c)
    if not seen:
        raise CollectorError("Ofgem gas topics listed no publications: facet ids may have changed")
    if not found:
        raise QuietRun("No gas market-rule item among the newest Ofgem gas publications", seen=seen)
    return f"{API} (topics: gas transmission, distribution, interconnectors, shipping)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title
    time_el = soup.find("time", attrs={"datetime": True})
    if time_el and not candidate.publication_date:
        try:
            candidate.publication_date = datetime.fromisoformat(
                time_el["datetime"].replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
    main = soup.find("main") or soup
    text = html_to_text(main)
    pdf_link = main.select_one('a[href^="/sites/default/files/"][href$=".pdf"]')
    if pdf_link:
        try:
            pr = get_with_retry(session, urljoin(BASE, pdf_link["href"]), timeout=60)
            pdf_text = extract_pdf_text(pr.content)
            if pdf_text:
                text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]
