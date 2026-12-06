"""EUR-Lex — EU acts on oil, as published in the Official Journal.

Discovery: the Publications Office SPARQL endpoint (CELLAR), the same machine
interface sources/eur_lex.py uses for electricity. Acts are selected by words
in their English title: crude oil and petroleum products (which is how the
sanctions and price-cap acts and the stockholding directive are titled), oil
stocks, the price cap, fuel quality and renewable or aviation fuels, and every
amendment of Regulation (EU) No 833/2014, the Russia sanctions regulation that
carries the oil import ban, the price cap and the maritime services ban.
CELEX numbers beginning with 3 are secondary legislation; consolidated texts
are versions of acts already published and are excluded.

CELLAR's CONTAINS is a substring match, so the result is checked again here
against whole words. Text comes from CELLAR by CELEX number, because
eur-lex.europa.eu answers automated requests with an empty HTTP 202.

CELLAR indexes days after publication, hence the 7-day window, the one
exception the fleet already makes for EUR-Lex. The query takes about half a
minute.
"""
from __future__ import annotations

import re
import urllib.parse
from datetime import date, timedelta

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.oil_common import REGION  # noqa: F401

INSTITUTION = "EUR-Lex"
DOCUMENT_TYPE = "REGULATOR"
MAX_AGE_DAYS = 7

SPARQL = "http://publications.europa.eu/webapi/rdf/sparql"
BASE = "https://eur-lex.europa.eu"
CELLAR_DOC = "https://publications.europa.eu/resource/celex/{celex}"
WINDOW_DAYS = 180
LIMIT = 60

KEYWORDS = ("crude oil", "petroleum", "oil stocks", "price cap", "fuel quality",
            "petrol and diesel", "renewable fuels", "aviation fuel", "no 833/2014")

_WHOLE = re.compile(
    r"\b(crude oil|petroleum|oil stocks|price cap|fuel quality|petrol and diesel|"
    r"renewable fuels?|aviation fuels?|no 833/2014)\b", re.I)
# Acts that use the words without changing a rule of the oil market:
# recognitions of individual certification schemes, registry bookkeeping.
_SKIP = re.compile(
    r"animal by-products|olive oil|vegetable oil|voluntary scheme|"
    r"allocation tables|union registry", re.I)

QUERY = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex ?date ?title WHERE {
  ?work cdm:resource_legal_id_celex ?celex ;
        cdm:work_date_document ?date .
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
        cdm:expression_title ?title .
  FILTER(STRSTARTS(STR(?celex), "3"))
  FILTER(?date >= "%s"^^xsd:date)
  FILTER(%s)
} ORDER BY DESC(?date) LIMIT %d"""


def discover(session):
    since = (date.today() - timedelta(days=WINDOW_DAYS)).isoformat()
    clause = " || ".join(f'CONTAINS(LCASE(STR(?title)), "{k}")' for k in KEYWORDS)
    url = f"{SPARQL}?" + urllib.parse.urlencode({
        "query": QUERY % (since, clause, LIMIT),
        "format": "application/sparql-results+json"})
    r = get_with_retry(session, url, timeout=150)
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
        if not celex or not title or not _WHOLE.search(title) or _SKIP.search(title):
            continue
        if re.search(r"R\(\d+\)$", celex):
            # Corrigenda: often to one language version only, and CELLAR
            # frequently has no English text for them (HTTP 404).
            continue
        sid = f"oil-eurlex-{celex}"
        found.setdefault(sid, Candidate(
            sid, title, published, f"{BASE}/legal-content/EN/TXT/?uri=CELEX:{celex}"))
    if not found:
        raise QuietRun(f"no oil acts indexed in CELLAR since {since}", seen=len(rows))
    return f"{SPARQL} (oil title words, since {since})", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    celex = candidate.source_id[len("oil-eurlex-"):]
    url = CELLAR_DOC.format(celex=celex)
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
        text = html_to_text(soup)
        if len(text.strip()) >= 400:
            return text[:MAX_CONTENT_CHARS]
        last = "too little text"
    raise CollectorError(
        f"The Publications Office returned no text for CELEX {celex} ({last}): {candidate.url}")
