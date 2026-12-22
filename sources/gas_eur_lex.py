"""EUR-Lex, gas — EU legislation on gas markets, counterpart of sources/eur_lex.py.

Discovery: the Publications Office SPARQL endpoint (CELLAR), as in
sources/eur_lex.py. That adapter selects acts by the energy directory code
and by electricity words in the title. This one selects secondary
legislation (CELEX beginning with 3) whose English title names gas: the gas
network codes and their amendments, the gas storage and security-of-supply
regulations, the market correction mechanism, the hydrogen and decarbonised
gas package, and the phase-out of Russian gas imports. "Greenhouse gas" and
"fluorinated gas" acts are climate law and are dropped, as are anti-dumping
and customs acts that merely mention a gas product.

An energy act that names gas is also collected by sources/eur_lex.py under
its own id ("eurlex-<celex>"); here the id is "gas-eurlex-<celex>" and the
document goes to the gas monitor.

CELLAR indexes the Official Journal days after publication, so the freshness
window is 7 days, the same exception sources/eur_lex.py declares.
"""
from __future__ import annotations

import re
import urllib.parse
from datetime import date, timedelta

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, names_gas  # noqa: F401

INSTITUTION = "EUR-Lex"
DOCUMENT_TYPE = "REGULATOR"
MAX_AGE_DAYS = 7

SPARQL = "http://publications.europa.eu/webapi/rdf/sparql"
BASE = "https://eur-lex.europa.eu"
CELLAR_DOC = "https://publications.europa.eu/resource/celex/{celex}"
WINDOW_DAYS = 180
LIMIT = 60

QUERY = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex ?date ?title WHERE {
  ?work cdm:resource_legal_id_celex ?celex ;
        cdm:work_date_document ?date .
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
        cdm:expression_title ?title .
  FILTER(STRSTARTS(STR(?celex), "3"))
  FILTER(?date >= "%s"^^xsd:date)%s
  FILTER(CONTAINS(LCASE(STR(?title)), "natural gas")
      || CONTAINS(LCASE(STR(?title)), "gas storage")
      || CONTAINS(LCASE(STR(?title)), "gas supply")
      || CONTAINS(LCASE(STR(?title)), "gas market")
      || CONTAINS(LCASE(STR(?title)), "gas transmission")
      || CONTAINS(LCASE(STR(?title)), "gas network")
      || CONTAINS(LCASE(STR(?title)), "gas price")
      || CONTAINS(LCASE(STR(?title)), "gas import")
      || CONTAINS(LCASE(STR(?title)), "renewable gas")
      || CONTAINS(LCASE(STR(?title)), "gas and hydrogen")
      || CONTAINS(LCASE(STR(?title)), "market correction mechanism"))
} ORDER BY DESC(?date) LIMIT %d"""

# Trade-defence, customs and state-aid acts name a gas product without touching market rules.
_OFF_TOPIC = re.compile(
    r"anti-dumping|countervailing|tariff quota|combined nomenclature|customs|"
    r"restrictive measures|gas cylinders?|gas appliances|burning gaseous", re.I)
_CELEX = re.compile(r"CELEX(?::|=|%3A)([0-9A-Z()]+)", re.I)


def discover(session, since=None, until=None, limit=LIMIT):
    since = since or (date.today() - timedelta(days=WINDOW_DAYS)).isoformat()
    upper = f'\n  FILTER(?date <= "{until}"^^xsd:date)' if until else ""
    u = f"{SPARQL}?" + urllib.parse.urlencode({
        "query": QUERY % (since, upper, limit), "format": "application/sparql-results+json"})
    r = get_with_retry(session, u, timeout=120)
    if not r.content.strip():
        raise UpstreamUnavailable("CELLAR SPARQL endpoint returned an empty response")
    try:
        rows = r.json()["results"]["bindings"]
    except (ValueError, KeyError) as exc:
        raise UpstreamUnavailable(f"CELLAR SPARQL returned no usable result set: {exc}")

    found: dict[str, Candidate] = {}
    for b in rows:
        celex = (b.get("celex") or {}).get("value") or ""
        title = " ".join(((b.get("title") or {}).get("value") or "").split())
        published = ((b.get("date") or {}).get("value") or "")[:10] or None
        if not celex or not title or _OFF_TOPIC.search(title) or not names_gas(title):
            continue
        sid = f"gas-eurlex-{celex}"
        found.setdefault(sid, Candidate(sid, title, published, f"{BASE}/legal-content/EN/TXT/?uri=CELEX:{celex}"))
    if not found and until:
        return f"{SPARQL} (gas words in the title, {since}..{until})", []
    if not found:
        raise QuietRun(f"no gas acts indexed in CELLAR since {since}", seen=len(rows))
    window = f"{since}..{until}" if until else f"since {since}"
    return f"{SPARQL} (gas words in the title, {window})", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    """The act's text from CELLAR by CELEX number; eur-lex.europa.eu itself
    answers an automated request with an empty HTTP 202 (see sources/eur_lex.py)."""
    m = _CELEX.search(candidate.url)
    if not m:
        raise CollectorError(f"No CELEX number in {candidate.url}")
    url = CELLAR_DOC.format(celex=m.group(1))
    last = ""
    for accept in ("application/xhtml+xml", "text/html"):
        try:
            r = session.get(url, timeout=90, allow_redirects=True,
                            headers={"Accept": accept, "Accept-Language": "eng"})
        except Exception as exc:  # network errors are reported, not raised raw
            last = str(exc)[:120]
            continue
        if r.status_code != 200 or not r.content:
            last = f"HTTP {r.status_code}"
            continue
        soup = BeautifulSoup(r.content, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = html_to_text(soup)
        if len(text.strip()) >= 400:
            return text[:MAX_CONTENT_CHARS]
        last = "too little text"
    raise CollectorError(
        f"The Publications Office returned no text for CELEX {m.group(1)} ({last}): {candidate.url}")


def discover_archive(session, start: str, end: str):
    """Backfill: the same SPARQL query bounded to the window, without the live cap."""
    return discover(session, since=start, until=end, limit=2000)
