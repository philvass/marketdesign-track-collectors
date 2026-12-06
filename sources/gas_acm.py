"""ACM, gas — Dutch regulator, the gas counterpart of sources/acm.py.

Discovery: the same server-rendered Drupal search sources/acm.py reads,
energy publications newest first, with the keyword "Gas" in place of
"Elektriciteit". The WAF intermittently 302s to a 403 page; a Referer header
plus one retry handles it, as in sources/acm.py.

The keyword is ACM's own tag and is broad, so titles are filtered:

- kept: method decisions and revenue calculations for GTS and the regional
  gas networks, code change proposals and decisions (Transportcode gas,
  Allocatiecode gas, Tarievencode gas), GTS tariff decisions, gas storage
  and LNG rulings, items covering gas and electricity together;
- dropped: supply licences granted, transferred or withdrawn for one company,
  consumer and retail items, freedom-of-information (Woo) decisions, items
  whose title names electricity only, and the yearly tariff decision,
  tariff proposal and revenue decision of each single regional network
  operator (six near-identical documents a round; the sector-wide
  calculation they follow from is kept).
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401
from sources.gas_common_west import names_gas_west, is_retail, is_single_licence

INSTITUTION = "ACM"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.acm.nl"
SEARCH = f"{BASE}/nl/zoeken"
PAGES = 4                                    # ten cards a page

_ELECTRICITY_ONLY = re.compile(
    r"elektriciteit|tennet|grid forming|hvdc|netcode|congestie|opslageenheden|wind op zee|zonne", re.I)
_PER_OPERATOR = re.compile(
    r"^(tarievenbesluit|tarievenvoorstel|inkomstenbesluit)\b.*\b"
    r"(coteq|enexis|liander|rendo|westland|stedin)\b", re.I)
_OTHER = re.compile(r"^woo-|\bwoo-besluit|kwaliteitsmonitor|mag elektriciteit en gas leveren|"
                    r"voldoet weer aan|bindende aanwijzing|boete|last onder dwangsom", re.I)


def _get(session, url, **kwargs):
    kwargs.setdefault("headers", {})["Referer"] = SEARCH
    r = get_with_retry(session, url, **kwargs)
    if "/system/403" in r.url:
        r = get_with_retry(session, url, **kwargs)
        if "/system/403" in r.url:
            raise CollectorError(f"ACM WAF blocked {url}")
    return r


def _wanted(title: str) -> bool:
    if is_noise(title) or is_single_licence(title) or is_retail(title):
        return False
    if _PER_OPERATOR.search(title) or _OTHER.search(title):
        return False
    return names_gas_west(title) or not _ELECTRICITY_ONLY.search(title)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(PAGES):
        params = {
            "search": "",
            "mixed_content_type[publication]": "publication",
            "field_subjects_name[Energie]": "Energie",
            "keyword": "Gas",
            "sort_by": "created",
        }
        if page:
            params["page"] = str(page)
        try:
            r = _get(session, SEARCH, params=params, timeout=45)
        except CollectorError:
            break
        soup = BeautifulSoup(r.text, "html.parser")
        for card in soup.select(".m-card"):
            link = card.select_one("h2.m-card__title a[href]")
            if not link:
                continue
            seen += 1
            title = " ".join(link.get_text(" ", strip=True).split())
            if not _wanted(title):
                continue
            url = urljoin(BASE, link["href"])
            date = None
            meta = card.select_one(".m-card__meta")
            m = re.search(r"(\d{2})-(\d{2})-(20\d{2})", meta.get_text(" ", strip=True)) if meta else None
            if m:
                try:
                    date = datetime.strptime(m.group(0), "%d-%m-%Y").date().isoformat()
                except ValueError:
                    pass
            slug = urlparse(url).path.strip("/").split("/")[-1]
            c = Candidate(f"gas-acm-{slugify(slug, 70)}", title, date, url)
            found.setdefault(c.source_id, c)
    if not seen:
        raise UpstreamUnavailable("ACM search returned no cards (WAF block or layout change)")
    if not found:
        raise QuietRun("No gas market-rule item among the newest ACM gas publications", seen=seen)
    return f"{SEARCH} (Energie/Gas publications)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = _get(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title
    # The card date is the day ACM published; the page's <time> is the date of
    # the document, often two weeks earlier, so it only fills a missing date.
    time_el = soup.find("time", attrs={"datetime": True})
    if time_el and not candidate.publication_date:
        try:
            candidate.publication_date = datetime.fromisoformat(
                time_el["datetime"].replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
    main = soup.find("main") or soup
    text = html_to_text(main)
    pdf_link = main.select_one('a[href^="/system/files/documents/"]')
    if pdf_link:
        try:
            pr = _get(session, urljoin(BASE, pdf_link["href"]), timeout=90)
            if "pdf" in (pr.headers.get("content-type") or "").lower() or pdf_link["href"].lower().endswith(".pdf"):
                pdf_text = extract_pdf_text(pr.content)
                if pdf_text:
                    text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]
