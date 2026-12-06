"""CNMC, gas — Spanish regulator, the gas counterpart of sources/cnmc.py.

Discovery reads the two routes of sources/cnmc.py that carry titles, with a
gas filter in place of the electricity one:

1. The energy consultations listing (consultas públicas and trámites de
   audiencia): every proposed circular and resolution for the gas system goes
   out here, newest first. Gas items are the remuneration of the regulated
   gas activities and of the technical system manager (GTS), tolls and
   charges for the gas network and LNG plants, capacity allocation at gas
   installations, losses (mermas), the accumulated deficit of the gas system.
   The listing carries no dates, so the pages of the gas items are read
   during discovery to date them and reused by fetch_content.
2. The press notes on the energy sector page, which are dated.

The site RSS feed sources/cnmc.py also reads is left out: its titles are the
event type alone ("Resolución del Consejo"), which a gas title filter cannot
read. Retail items (the information circular on the retail gas market, the
last-resort tariff) and road fuels are dropped. A day with no gas item among
the newest consultations is a quiet run, not a failure.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_west import names_gas_west, is_retail

INSTITUTION = "CNMC"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.cnmc.es"
CONSULTATIONS = f"{BASE}/consultas-publicas/energia"
SECTOR = f"{BASE}/sectores-que-regulamos/energia"
MAX_CONSULTATIONS = 8                        # gas items dated per run

_MONTHS = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
           "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}
_ES_DATE = re.compile(r"\b(\d{1,2})\s+(?:de\s+)?([A-Za-zé]{3})[a-zé]*\.?\s+(?:del?\s+)?(20\d{2})\b")
_ELECTRIC = re.compile(r"el[ée]ctric", re.I)

_PAGE_CACHE: dict[str, str] = {}


def _wanted(title: str) -> bool:
    return names_gas_west(title) and not is_retail(title)


def _es_date(text: str) -> str | None:
    for m in _ES_DATE.finditer(text or ""):
        month = _MONTHS.get(m.group(2).lower()[:3])
        if not month:
            continue
        try:
            return datetime(int(m.group(3)), month, int(m.group(1))).date().isoformat()
        except ValueError:
            continue
    return None


def _main(html: str):
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside"]):
        tag.decompose()
    return soup, (soup.select_one("main") or soup.select_one(".region-content") or soup)


def _consultations(session) -> tuple[int, list[Candidate]]:
    r = get_with_retry(session, CONSULTATIONS, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    rows = soup.select('.views-field-title a[href*="/consultas-publicas/"]')
    if not rows:
        raise CollectorError("CNMC energy consultations listing has no rows: markup changed")
    out = []
    for a in rows:
        title = " ".join(a.get_text(" ", strip=True).split())
        if not title or not _wanted(title):
            continue
        url = urljoin(BASE, a["href"])
        sid = f"gas-cnmc-consulta-{slugify(url.rstrip('/').split('/')[-1], 70)}"
        published = None
        try:
            page = get_with_retry(session, url, timeout=45).text
            _PAGE_CACHE[url] = page
            published = _es_date(html_to_text(_main(page)[1])[:600])
        except CollectorError:
            pass
        out.append(Candidate(sid, f"Consulta pública: {title}"[:300], published, url))
        if len(out) >= MAX_CONSULTATIONS:
            break
    return len(rows), out


def _press(session) -> tuple[int, list[Candidate]]:
    r = get_with_retry(session, SECTOR, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    out, seen = [], 0
    for a in soup.select('a[href^="/prensa/"], a[href^="/node/"]'):
        t = a.select_one(".morenews-title")
        if not t:
            continue
        seen += 1
        title = " ".join(t.get_text(" ", strip=True).split())
        if not title or not _wanted(title):
            continue
        when = a.select_one("time[datetime]")
        day = None
        if when:
            try:
                day = datetime.fromisoformat(when["datetime"].replace("Z", "+00:00")).date().isoformat()
            except ValueError:
                pass
        url = urljoin(BASE, a["href"])
        out.append(Candidate(f"gas-cnmc-{slugify(url.rstrip('/').split('/')[-1], 70)}", title, day, url))
    return seen, out


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    seen = 0
    for name, route in (("consultations", _consultations), ("press", _press)):
        try:
            n, items = route(session)
            seen += n
            for c in items:
                found.setdefault(c.source_id, c)
        except CollectorError as exc:
            errors.append(f"{name}: {exc}")
    if not seen:
        raise UpstreamUnavailable("CNMC listings could not be read. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas item among the newest CNMC energy consultations and press notes", seen=seen)
    return f"{CONSULTATIONS} + energy press (gas filter)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    html = _PAGE_CACHE.get(candidate.url)
    if html is None:
        html = get_with_retry(session, candidate.url, timeout=45).text
    soup, body = _main(html)
    text = html_to_text(body)
    if not candidate.publication_date:
        candidate.publication_date = _es_date(text[:600])
    # CNMC pages are stubs: the proposal itself is the attached PDF.
    pdf = soup.select_one('a[href*="/sites/default/files/"][href$=".pdf"]')
    if pdf:
        try:
            pr = get_with_retry(session, urljoin(BASE, pdf["href"]), timeout=90)
            pdf_text = extract_pdf_text(pr.content)
            if len(pdf_text.strip()) > len(text.strip()):
                text = f"{candidate.title}\n\n{text.strip()[:3000]}\n\n{pdf_text}"
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]
