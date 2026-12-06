"""Shared vocabulary and helpers for the gas operator, platform and exchange
adapters (sources/gas_<key>.py added after the first seven).

A transmission operator's newsroom is mostly operations: maintenance windows,
auction calendars and results, tenders for balancing gas, shipper meetings,
slots on sale. gas_common.RULE was written for bodies that publish only rule
texts and is too generous here ("storage", "capacity" or "export" alone would
keep most of an operator's commercial news). So this module carries a
narrower test for these sources:

  is_tso_rule(text)   the text names a rule-making step or a rule subject
                      (consultation, tariff, network code, terms and
                      conditions, balancing or conversion charges, a new
                      product or contract specification, a rule amendment)
                      and is neither gas_common noise nor operator noise.

It is matched on the title, and where a listing carries a category or a
teaser, on those as well. TRACK's own gate reads the document afterwards.

The helpers are the three things every one of these adapters needs: a date
parser for the formats the sites print, an RSS reader, and a reader that
returns the text of an article or of the PDF it turns out to be.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (CollectorError, UpstreamUnavailable, get_with_retry, extract_pdf_text,
                  html_to_text, looks_like_pdf, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

# A step in making a rule, or a subject that is a rule in itself.
TSO_RULE = re.compile(
    r"\b("
    # steps
    r"consultations?|consulting on|market consultation|call for (evidence|input)|"
    r"request for (shipper )?input|"
    r"amend\w*|rule amendment|modif\w+ (to|of) the|changes? (to|in|of) the (rules|terms|code|"
    r"contract|regulations|conditions|tariff\w*|method\w*|product\w*)|"
    r"approv\w+|decision|enters? into force|entry into force|implementation of|implements|"
    r"withdraws?|"
    # subjects
    r"tariffs?|tariff methodolog\w+|reference price|nc tar|tar nc|charging|"
    r"network codes?|access code|access rules|transmission programme|code of conduct|"
    r"terms and conditions|general terms|gtc\b|standard contract|"
    r"market rules|gas market rules|rulebook|rules\b|regulations\b|methodolog\w+|method for|"
    r"neutrality (charge|fee)|balancing (charge|fee|regime|rules|model|neutrality)|"
    r"imbalance (price|charge|fee)\w*|conversion (fee|charge|levy)|storage levy|"
    r"levy|levies|vtp fee|"
    r"capacity products?|new products?|product specifications?|contract specifications?|"
    r"introduction of|launch(es)? of (trading|new)|listing of|delisting|new contracts?|"
    r"incremental capacity|cam nc|nc cam|capacity allocation|prioriti[sz]ed capacity|"
    r"pro rata principle|filling (requirements?|obligations?|targets?)|"
    r"market area|market merger|virtual trading point|"
    # German
    r"konsultation\w*|marktkonsultation\w*|entgelt\w*|umlage\w*|bilanzierungsumlage\w*|"
    r"konvertierungs\w+|speicherumlage\w*|geschäftsbedingungen|kooperationsvereinbarung\w*|"
    r"festlegung\w*|genehmigung\w*|netzkodex\w*|"
    # French
    r"consultation publique|concertation|tarifs?|tarifaire\w*|atrt\w*|code de réseau|"
    r"règles?|conditions générales|contrat d'acheminement|équilibrage|"
    r"offre (de transport|d'acheminement|commerciale)|évolutions? (de l'offre|des règles|tarifaire\w*)|"
    r"délibération|"
    # Dutch
    r"consultatie\w*|tarieven|tariefvoorstel\w*|transportcode\w*|voorwaarden|"
    # Italian, Spanish
    r"consultazion\w+|codice di rete|tariff\w+|aggiornamento del codice|"
    r"proposta di aggiornamento|corrispettiv\w+|delibera\w*|decreto(-legge)?|ai sensi dell\w*|"
    r"nuovo servizio|servizio (di )?(controflusso|liquidità|default|peak shaving)|"
    r"consultas? públicas?|peajes|normas de gestión técnica|ngts\b|protocolos? de detalle"
    r")\b", re.I)

# Operations, commerce and corporate life: never a rule change, whatever else
# the title says. Auction and tender results, maintenance, events, sales of
# slots and capacity, holidays, IT notices, finance.
TSO_NOISE = re.compile(
    r"\b("
    r"maintenance|unavailab\w+|outage|shutdown|redundancy|interruption|force majeure|"
    r"test(ing)? on|platform unavailability|trading hours|clock change|summer time|"
    r"holiday\w*|christmas|new year|"
    r"results? of|auction results?|tender results?|results\b|awarded|"
    r"tenders?\b|call for tenders?|inviting bids|ausschreibung\w*|appel d'offres|"
    r"forum|meeting|presentations?( now available)?|invitation|save the date|"
    r"satisfaction|survey|feedback on (our|the) (website|service)|help us improve|"
    r"reminder|slots?\b|subscription window|capacity offer\w*|on sale|"
    r"first committed first served|auctions? (for )?(january|february|march|april|may|june|"
    r"july|august|september|october|november|december)|"
    r"extranet|module available|it release|release notes|"
    r"fee schedule|membership documentation|position reporting|commitment of traders|"
    r"half[- ]year|annual results|financial results|shareholder\w*|general meeting|"
    r"bond\b|dividend|rating|cfo\b|ceo\b|chief executive|steps down|"
    r"sustainab\w+|esg\b|csr\b|biodiversit\w+|safety day|dso day|"
    r"memorandum of understanding|mou\b|partnership|cooperation agreement|"
    r"e-world|trade fair|salon\b|baromètre|"
    r"wartung\w*|instandhaltung\w*|marktforum|veranstaltung\w*|"
    r"onderhoud|bijeenkomst|"
    r"manutenzion\w+|tavolo tematico|presentazione|tempistiche|go live|valori percentuali|"
    r"mantenimiento"
    r")\b", re.I)


def is_tso_rule(*texts: str) -> bool:
    """A rule step or subject is named and nothing marks the item as
    operations or corporate news. Pass the title, and a category or teaser
    where the listing has one."""
    text = " ".join(" ".join((t or "").split()) for t in texts if t)
    return bool(TSO_RULE.search(text)) and not TSO_NOISE.search(text) and not is_noise(text)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_MONTHS: dict[str, int] = {}
for _n, _names in enumerate((
        "january jan januar janvier janv januari gennaio gen enero ene",
        "february feb februar février févr fevrier februari febbraio febrero",
        "march mar märz maerz mars maart marzo",
        "april apr avril avr aprile abril abr",
        "may mai mei maggio mag mayo",
        "june jun juni juin giugno giu junio",
        "july jul juli juillet juil luglio lug julio",
        "august aug août aout augustus agosto ago",
        "september sep sept septembre settembre set septiembre",
        "october oct okt oktober octobre ottobre ott octubre",
        "november nov novembre noviembre",
        "december dec dez dezember décembre déc decembre dicembre dic diciembre"), start=1):
    for _name in _names.split():
        _MONTHS[_name] = _n

_NUMERIC = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-]\s*(20\d{2})\b")
_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})")
_WORDED = re.compile(r"\b(\d{1,2})(?:er|\.)?\s+([A-Za-zäéûô]{3,10})\.?,?\s+(20\d{2})\b")


def parse_date(raw: str) -> str | None:
    """ISO date from '2026-12-02', '27/11/2026', '15.10.2026', '04.11. 2026',
    '20. November 2026', '23 nov 2026', '30 OTT 2026' or an RFC 822 feed date."""
    raw = " ".join((raw or "").split())
    if not raw:
        return None
    try:
        m = _ISO.search(raw)
        if m:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
        m = _NUMERIC.search(raw)
        if m:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
        m = _WORDED.search(raw)
        if m and m.group(2).lower() in _MONTHS:
            return datetime(int(m.group(3)), _MONTHS[m.group(2).lower()],
                            int(m.group(1))).date().isoformat()
    except ValueError:
        return None
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return None


# ---------------------------------------------------------------------------
# Feeds and documents
# ---------------------------------------------------------------------------

_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


def rss_items(session, url: str, timeout: int = 45) -> list[dict]:
    """Items of an RSS 2.0 feed in feed order: title, link, date (ISO),
    html (content:encoded, else description)."""
    r = get_with_retry(session, url, timeout=timeout)
    try:
        root = ET.fromstring(r.content.strip())
    except ET.ParseError as exc:
        raise UpstreamUnavailable(f"feed did not parse as XML ({exc}): {url}")
    items = []
    for it in root.iter("item"):
        title = " ".join((it.findtext("title") or "").split())
        link = (it.findtext("link") or "").strip()
        if not title or not link:
            continue
        items.append({
            "title": title, "link": link,
            "date": parse_date(it.findtext("pubDate") or ""),
            "html": (it.findtext(_CONTENT) or it.findtext("description") or "").strip(),
        })
    return items


def page_text(html: str, selectors: tuple[str, ...] = ()) -> str:
    """Text of the first selector that holds a real body, else of <main>."""
    soup = BeautifulSoup(html, "html.parser")
    for sel in selectors:
        node = soup.select_one(sel)
        if node and len(node.get_text(strip=True)) >= 150:
            return html_to_text(node)
    return html_to_text(soup.find("main") or soup.find("article") or soup.body or soup)


def read_document(session, url: str, selectors: tuple[str, ...] = (),
                  timeout: int = 60, follow_pdf: str | None = None,
                  thin: int = 2500) -> str:
    """The text of a PDF or of an article page, routed on what comes back.

    When `follow_pdf` (a CSS selector) is given and the article is short, the
    first document it links to is read as well: operators announce a
    consultation in three lines and put the substance in the attached paper.
    """
    r = get_with_retry(session, url, timeout=timeout)
    if looks_like_pdf(r):
        return extract_pdf_text(r.content)
    text = page_text(r.text, selectors)
    if follow_pdf and len(text) < thin:
        soup = BeautifulSoup(r.text, "html.parser")
        scope = soup
        for sel in selectors:
            node = soup.select_one(sel)
            if node:
                scope = node
                break
        link = scope.select_one(follow_pdf)
        if link and link.get("href"):
            try:
                pr = get_with_retry(session, urljoin(r.url, link["href"].strip()), timeout=90)
                if looks_like_pdf(pr):
                    attached = extract_pdf_text(pr.content)
                    if attached:
                        text = f"{text}\n\n--- Attached document ---\n{attached}"
            except CollectorError:
                pass
    return text[:MAX_CONTENT_CHARS]
