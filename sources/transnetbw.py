"""TransnetBW (German TSO, Baden-Württemberg) — newsroom of transnetbw.de.

The monitor reads the four German TSOs' joint platforms (netztransparenz.de
and regelleistung.net, adapter `german_tsos`) but not their own sites. This
adapter reads TransnetBW's own newsroom, which carries what the joint
platforms do not: the TSO's own tenders (black-start capability by procurement
region), its comments on federal market-design proposals ("Zumeldung"), its
studies and position papers, flexibility pilots, and its edition of the joint
releases on the grid-connection procedure (Reifegradverfahren) with the
figures for its own zone.

Route: https://www.transnetbw.de/de/newsroom/news is an empty grid filled by
script from one JSON file, https://www.transnetbw.de/de/api/press-releases,
whose address the page itself gives in `data-articledata`. The file is the
whole newsroom since 2009 (571 items on 25 December 2026) with, for each
item, title, publication day, media type and the article's address; it is
read once per run. robots.txt forbids only /neos/ (the editing area) and
sets no crawl delay; requests are spaced by a second all the same. The text
is the article page's own body.

The date is the `date` field of the JSON file, which is the day printed at
the head of the article (checked: "26. Februar 2026" on the black-start
tender), not a modification time.

Filter. Most of the newsroom is line construction (SuedLink, ULTRANET,
Netzbooster), the StromGedacht app, appointments and reports. An item is kept
when its title names a market-design subject (grid-connection procedure,
redispatch and congestion, balancing and system services, reserves, capacity
market, storage, network charges, flexibility, bidding zones, consultations),
or when it is filed as a "Zumeldung", "Studie" or "Positionspapier" and its
title is not about construction. Only items of the last 400 days are returned;
the freshness gate in core.py decides what is new.

Left out, and why:
  * Network development plan and scenario framework releases: grid planning,
    not market rules (the BNetzA adapter has the decisions).
  * The topic pages under /de/strommarkt/ and /de/netzzugang-entgelt/
    (redispatch, Kapazitätsreserve, Netzreserve, Reifegradverfahren, non-
    frequency system services). They hold the standing rules and tender
    documents but are undated pages rewritten in place, with no listing of
    announcements; a change there would have to be detected by comparing page
    text, which this collector does not do. Dated announcements about them
    come through the newsroom as "Aktuelles" and are read here.
  * The English edition (/en/), a translation of the same items.
"""
from __future__ import annotations

import re
import time
from datetime import date, timedelta

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable,
                  get_with_retry, html_to_text, MAX_CONTENT_CHARS)

INSTITUTION = "TransnetBW"
DOCUMENT_TYPE = "TSO"

NEWSROOM = "https://www.transnetbw.de/de/newsroom/news"
API = "https://www.transnetbw.de/de/api/press-releases"
WINDOW_DAYS = 400
PAUSE = 1.0

# Subjects that are market design whatever else the title says.
_STRONG = re.compile(
    r"reifegrad|netzanschluss(verfahren|antr|anfrag|begehr|kapazit|paket)|anschlussanfrag|"
    r"redispatch|engpassmanagement|countertrading|regelenergie|regelleistung|regelreserve|"
    r"systemdienstleistung|momentanreserve|blindleistung|schwarzstart|kapazitätsreserve|"
    r"netzreserve|kapazitätsm(arkt|echanism)|strommarkt|marktdesign|systemmarkt|gebotszone|"
    r"preiszone|netzentgelt|marktgestützt|nutzen statt abregeln|bilanzkreis|ausgleichsenergie|"
    r"abschaltbare lasten|zuschaltbare lasten|reservestärkung|kraftwerksstrategie|"
    r"versorgungssicherheit|systemstabilität|bidding zone|capacity market",
    re.I)
# Subjects that are market design unless the item is plainly a project notice.
_WEAK = re.compile(
    r"netzanschl[uü]ss|großverbrauch|rechenzentr|batterie|speicher|flex|kapazitäten|"
    r"ausschreibung|marktabfrage|interessenbekundung|umlage|reserve|studie|gutachten|"
    r"positionspapier|konsultation|stromsystem|intraday|day-ahead|kapazitätsberechnung|lastmanagement",
    re.I)
_NOT_MARKET = re.compile(
    r"suedlink|ultranet|netzbooster|netzverstärkung|leitungsbau|freileitung|erdkabel|trasse|"
    r"baustell|baustart|baubeginn|spatenstich|richtfest|inbetriebnahme|meilenstein|"
    r"planfeststell|teilbeschluss|umspannwerk|konverter|offshore|infomarkt|bürger|"
    r"netzentwicklungsplan|szenariorahmen|nachhaltigkeitsbericht|geschäftsbericht|"
    r"geschäftsführ|aufsichtsrat|anleihe|rating|stromgedacht|trassenmanagement|sponsor|"
    r"ausbildung|wasserstoff-?kernnetz", re.I)
_OPINION_TYPES = {"Zumeldung", "Studie", "Positionspapier"}


def _keep(title: str, types: list[str]) -> bool:
    if _STRONG.search(title):
        return True
    if _NOT_MARKET.search(title):
        return False
    return bool(_WEAK.search(title)) or bool(_OPINION_TYPES.intersection(types))


def _newsroom(session, start: str, end: str | None) -> tuple[int, list[Candidate]]:
    """Filter-passing items dated from `start` (to `end`, when given), and how many were read."""
    r = get_with_retry(session, API, timeout=60)
    try:
        items = r.json()
    except ValueError:
        raise UpstreamUnavailable(f"TransnetBW newsroom file is not JSON: {API}")
    if not isinstance(items, list) or not items or not all(
            isinstance(i, dict) and i.get("url") and i.get("title") for i in items[:5]):
        raise CollectorError(f"TransnetBW newsroom file has changed shape: {API}")

    found: dict[str, Candidate] = {}
    read = 0
    for item in items:
        day = str(item.get("date") or "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            day = ""
        if end is None:
            if day and day < start:        # live: an undated item is still offered
                continue
        elif not (day and start <= day <= end):
            continue
        url = str(item.get("url") or "")
        slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
        title = " ".join(str(item.get("title") or "").replace("\u00ad", "").split())
        if not slug or not title or "/newsroom/" not in url:
            continue
        read += 1
        types = [str(t) for t in (item.get("type") or [])]
        if not _keep(title, types):
            continue
        sid = f"transnetbw-{slug[:110]}"
        found.setdefault(sid, Candidate(sid, title, day or None, url))
    return read, list(found.values())


def discover(session):
    oldest = (date.today() - timedelta(days=WINDOW_DAYS)).isoformat()
    recent, found = _newsroom(session, oldest, None)
    if not recent:
        raise CollectorError("TransnetBW newsroom file lists no item of the last "
                             f"{WINDOW_DAYS} days: {API}")
    if not found:
        raise QuietRun(f"No market-design title among {recent} TransnetBW newsroom items",
                       seen=recent)
    return NEWSROOM, found


def discover_archive(session, start: str, end: str):
    """Backfill: the same file holds the whole newsroom since 2009, so the
    window is cut from it directly. Same filter and source_ids as discover()."""
    _, found = _newsroom(session, start, end)
    return NEWSROOM, found


def fetch_content(session, candidate: Candidate) -> str:
    time.sleep(PAUSE)
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.select_one("main")
    body = main.select_one("div.neos-contentcollection") if main else None
    if not body or not body.get_text(strip=True):
        raise CollectorError(f"TransnetBW article page yielded no text: {candidate.url}")
    lead = main.select_one(".header__copy")
    parts = [candidate.title]
    if lead and lead.get_text(strip=True):
        parts.append(html_to_text(lead))
    parts.append(html_to_text(body))
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]
