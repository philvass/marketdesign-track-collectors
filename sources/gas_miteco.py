"""MITECO, gas — the Spanish Ministry for the Ecological Transition, the gas
counterpart of sources/miteco.py.

Discovery: the energy section's public-participation page that
sources/miteco.py reads: prior consultations and public hearings on draft
royal decrees, orders and resolutions. sources/miteco.py skips the entries
that are about gas; this adapter keeps them. That is where the Spanish gas
rules made by the ministry first appear as a text: the yearly filling
targets for the basic underground storages, the reporting duties of the
subjects of the gas sector, the guarantees-of-origin system for renewable
gases, changes to the hydrocarbons act and its regulations. (Tolls, charges
and balancing on the gas system are CNMC's, not the ministry's.)

The page shows the ten entries currently open or just opened, of every
energy subject, so most runs are quiet. The press room is not read here: its
gas items are announcements of aid programmes.

Dropped by title: aid programmes and their calls, and procedures about one
concession or permit.

robots.txt forbids URLs with a query string and asks for a 10-second crawl
delay; only plain .html paths are requested and the delay is kept. The
annexed PDFs are not downloaded: the detail page states what is proposed and
links them.
"""
from __future__ import annotations

import re
import time

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import names_gas_local, is_local_noise

INSTITUTION = "MITECO (Spanish Ministry for the Ecological Transition)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = "https://www.miteco.gob.es"
CONSULTATIONS = f"{BASE}/es/energia/participacion.html"
CRAWL_DELAY = 10.0

_CONSULT = re.compile(r"/energia/participacion/\d{4}/detalle-participacion-publica-k-(\d+)\.html")
_MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
           "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11,
           "diciembre": 12}
_DATE_WORDS = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(20\d{2})", re.I)
# One concession, permit or installation is a licence, not a rule; liquid
# fuels and mining share the word "hidrocarburos".
_SINGLE_CASE = re.compile(
    r"concesi[óo]n de explotaci[óo]n|permiso de investigaci[óo]n|solicitud de|pr[óo]rroga de la concesi[óo]n|"
    r"autorizaci[óo]n administrativa|carburantes|gasolineras?|estaciones de servicio|productos petrol[ií]feros",
    re.I)

_last_request = 0.0


def _get(session, url):
    """One request, never sooner than the crawl delay after the previous one."""
    global _last_request
    wait = CRAWL_DELAY - (time.monotonic() - _last_request)
    if _last_request and wait > 0:
        time.sleep(wait)
    try:
        return get_with_retry(session, url, timeout=60)
    finally:
        _last_request = time.monotonic()


def _words_date(raw: str) -> str | None:
    m = _DATE_WORDS.search(raw or "")
    month = _MONTHS.get(m.group(2).lower()) if m else None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}" if month else None


def wanted(title: str) -> bool:
    return (names_gas_local(title) and not is_local_noise(title)
            and not _SINGLE_CASE.search(title))


def discover(session):
    soup = BeautifulSoup(_get(session, CONSULTATIONS).text, "html.parser")
    links = soup.select('a[href*="detalle-participacion-publica"]')
    if not links:
        raise CollectorError("MITECO participation page listed no entries: markup changed")
    found: dict[str, Candidate] = {}
    for a in links:
        m = _CONSULT.search(a["href"])
        title = " ".join(a.get_text(" ", strip=True).split())
        if not m or not title or not wanted(title):
            continue
        row = a.find_parent("li")
        when = row.select_one(".public-participation-search__date") if row else None
        sid = f"gas-miteco-participacion-{m.group(1)}"
        found.setdefault(sid, Candidate(
            sid, title, _words_date(when.get_text(" ", strip=True)) if when else None, a["href"]))
    if not found:
        raise QuietRun(f"No gas text among the {len(links)} entries on the MITECO participation page",
                       seen=len(links))
    return CONSULTATIONS, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    soup = BeautifulSoup(_get(session, candidate.url).text, "html.parser")
    head = soup.find("h1")
    body = head.find_parent("div", class_="cmp-container") if head else None
    text = html_to_text(body or soup.select_one("main") or soup)
    if len(text) < 200:
        raise CollectorError(f"MITECO page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
