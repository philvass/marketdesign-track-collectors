"""Agencija za energijo, gas — the Slovenian regulator, the gas counterpart of
sources/agen_rs.py.

Discovery: the three server-rendered lists sources/agen_rs.py reads.

1. Javna obravnava aktov, the public hearings on the agency's general acts:
   the methodology for the regulatory framework of the gas system operators,
   the network-charge methodology for the gas transmission system, the
   mandatory content of the distribution system operating instructions, the
   emergency plan for gas supply.
2. Javna posvetovanja, its consultations: the discounts, multipliers and
   seasonal factors of the transmission tariff (TAR NC), the ten-year
   development plan of the gas transmission network.
3. Novice, the agency's news, kept when the title or lead names gas.

The two consultation lists carry the agency's own subject labels; an entry is
kept when it is labelled "Zemeljski plin". An entry labelled both gas and
electricity is read by both adapters under different ids.

Not read: the Odločbe pages, which are individual decisions on named parties,
and the site's RSS feed, whose links lead back to the news list.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "Agencija za energijo (Slovenia)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.agen-rs.si"
NEWS = f"{BASE}/novice"
CONSULTATIONS = (("Javna obravnava akta", f"{BASE}/javna-obravnava-aktov"),
                 ("Javno posvetovanje", f"{BASE}/posvetovanja"))
PER_LIST = 8

_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(20\d{2})")
_GAS_LABEL = "zemeljski plin"


def _date(raw: str) -> str | None:
    m = _DATE.search(raw or "")
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None


def _slug(href: str) -> str:
    return slugify(href.split("?")[0].rstrip("/").split("/")[-1])


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    blocks = 0

    for kind, url in CONSULTATIONS:
        try:
            soup = BeautifulSoup(get_with_retry(session, url, timeout=45).text, "html.parser")
        except CollectorError as exc:
            errors.append(f"{kind}: {exc}")
            continue
        n = 0
        for item in soup.select(".consultation"):
            blocks += 1
            a = item.select_one("h4 a[href]")
            if not a or n >= PER_LIST:
                continue
            labels = {s.get_text(" ", strip=True).lower() for s in item.select("span.label")}
            if _GAS_LABEL not in labels:
                continue
            title = " ".join(a.get_text(" ", strip=True).split())
            when = item.select_one(".date")
            href = a["href"].split("?")[0]
            sid = f"gas-agen-rs-{slugify(kind.split()[1])}-{_slug(href)}"
            if not title or sid in found:
                continue
            found[sid] = Candidate(sid, f"{kind}: {title}",
                                   _date(when.get_text() if when else ""), urljoin(BASE, href))
            n += 1

    try:
        soup = BeautifulSoup(get_with_retry(session, NEWS, timeout=45).text, "html.parser")
        n = 0
        for item in soup.select(".news_item"):
            blocks += 1
            a = item.select_one("h4 a[href]")
            if not a or n >= PER_LIST:
                continue
            title = " ".join(a.get_text(" ", strip=True).split())
            lead = " ".join(p.get_text(" ", strip=True) for p in item.find_all("p"))
            if not title or not names_gas("sl", f"{title} {lead}") or is_routine("sl", title):
                continue
            when = item.select_one(".date")
            sid = f"gas-agen-rs-novice-{_slug(a['href'])}"
            if sid in found:
                continue
            found[sid] = Candidate(sid, title, _date(when.get_text() if when else ""),
                                   urljoin(BASE, a["href"]))
            n += 1
    except CollectorError as exc:
        errors.append(f"novice: {exc}")

    if not blocks:
        raise UpstreamUnavailable("Agencija za energijo lists yielded no entries. "
                                  + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas entry on the Agencija za energijo lists", seen=blocks)
    items = sorted(found.values(), key=lambda c: c.publication_date or "", reverse=True)
    return " + ".join([u for _, u in CONSULTATIONS] + [NEWS]), items


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    body = (soup.select_one(".asset-full-content") or soup.select_one(".journal-content-article")
            or soup.select_one("#main-content"))
    if body is None:
        raise CollectorError(f"Agencija za energijo page has no article body: {candidate.url}")
    text = html_to_text(body)
    if len(text) < 200:
        raise CollectorError(f"Agencija za energijo page yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
