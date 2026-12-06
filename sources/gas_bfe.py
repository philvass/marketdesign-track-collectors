"""Swiss Federal Office of Energy (BFE/SFOE), gas — the gas counterpart of
sources/bfe.py.

Switzerland has no gas market law yet and no gas regulator: ElCom is the
electricity commission only, so there is no gas counterpart of
sources/elcom.py. The rules come from the Federal Council and the Federal
Office of Energy: the Gas Supply Act (Gasversorgungsgesetz) now in
preparation, the ordinance on securing gas supply, the winter savings
targets, the prevention and emergency plans, the solidarity agreement with
Germany and Italy, storage and reserve measures.

Discovery: the same federal news service feed sources/bfe.py reads
(organisation 808, German edition), with a gas test on the title in place of
the electricity one. Gas-fired reserve power plants are an
electricity subject and stay with sources/bfe.py. A few items a year pass,
so a quiet run is the normal state.

Teaser-only, for the same reason as sources/bfe.py: the article pages on
admin.ch refuse automated requests, so the record carries the title and the
official lead from the feed, with the article linked. The feed is fetched
once per run.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import names_gas_local, is_local_noise

INSTITUTION = "Swiss Federal Office of Energy (BFE)"
DOCUMENT_TYPE = "REGULATOR"          # as sources/bfe.py

FEED = "https://www.newsd.admin.ch/newsd/feeds/rss?lang=de&org-nr=808"
MAX_ITEMS = 15

_AUTHORS = re.compile(
    r"Bundesamt für Energie|UVEK|Umwelt, Verkehr, Energie und Kommunikation|Bundesrat", re.I)
_META: dict[str, dict] = {}


def _date(raw: str | None) -> str | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)      # the feed uses ISO dates, not RFC 822
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return None


def discover(session):
    r = get_with_retry(session, FEED, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable("Swiss federal news feed returned an empty response")
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise CollectorError(f"Swiss federal news feed did not parse: {exc}")
    items = root.findall(".//item")
    if not items:
        raise CollectorError("Swiss federal news feed carried no items: format changed")

    found: dict[str, Candidate] = {}
    for item in items:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        author = " ".join((item.findtext("author") or "").split())
        lead = " ".join(BeautifulSoup(item.findtext("description") or "", "html.parser")
                        .get_text(" ", strip=True).split())
        if not title or not link:
            continue
        if author and not _AUTHORS.search(author):
            continue
        if is_local_noise(title):
            continue
        if not names_gas_local(title):
            continue
        sid = f"gas-bfe-{slugify(link.rstrip('/').split('/')[-1])}"
        _META[sid] = {"author": author, "lead": lead}
        found.setdefault(sid, Candidate(sid, title, _date(item.findtext("pubDate")), link))
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun("No gas item in the Swiss federal energy feed this run", seen=len(items))
    return FEED, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    meta = _META.get(candidate.source_id) or {}
    parts = [candidate.title]
    if meta.get("author"):
        parts.append(f"Herausgeber: {meta['author']}")
    if meta.get("lead"):
        parts.append(meta["lead"])
    parts.append("Hinweis: Die Artikelseiten von admin.ch sind nur für Browser abrufbar; dieser Eintrag "
                 "enthält den offiziellen Lead der Medienmitteilung. Volltext unter der Quell-URL. "
                 "(Note: admin.ch article pages are served only to browsers; this record carries the "
                 "official lead of the release. Full text at the source URL.)")
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]
