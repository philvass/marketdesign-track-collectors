"""Energy Community Secretariat, gas — the gas counterpart of
sources/energy_community.py.

Discovery: the JSON delivery endpoint that the Secretariat's own news page
calls to fill its list (/.rest/delivery/newsEntries), newest first, with the
title, date, lead and subject categories of each item; the same endpoint
sources/energy_community.py reads.

An item is kept when its title names gas, or when the Secretariat files it
under "Gas" and its lead names gas. That is where it reports the decisions that extend the EU gas
rules to the Contracting Parties (Western Balkans, Ukraine, Moldova,
Georgia): Ministerial Council and Permanent High Level Group decisions on the
gas network codes and their application at the borders with the EU, ECRB
positions, guidance on gas security-of-supply planning and storage, the
regional gas market reports and the Gas Forum conclusions. An item filed
under both Gas and Electricity is read by both adapters under different ids.

Dropped: fund-raising for the Ukraine Energy Support Fund, vacancies, awards,
contests, visits and event announcements.

The article page is fetched for the text. Not read: the legal-acts database
and the events calendar.
"""
from __future__ import annotations

import html
import re
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, names_gas, is_noise  # noqa: F401

INSTITUTION = "Energy Community Secretariat"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.energy-community.org"
API = f"{BASE}/.rest/delivery/newsEntries?" + urlencode({
    "orderBy": "date desc", "offset": 0, "limit": 40,
    "mgnl:template[eq]": "enc-module-templating:pages/batNews"})
LISTING = f"{BASE}/news/Energy-Community-News.html"
_PATH = re.compile(r"^/enc(/news/Energy-Community-News/(20\d{2})/(\d{1,2})/([0-9a-z]+))$", re.I)

_DROP = re.compile(
    r"Energy Support Fund|vacanc|award|contest|internship|summer school|traineeship|"
    r"call for tender|procurement|\bvisits?\b|upcoming event|photo", re.I)

_LEAD: dict[str, str] = {}


def _clean(raw) -> str:
    return " ".join(html.unescape(BeautifulSoup(str(raw or ""), "html.parser")
                                  .get_text(" ", strip=True)).split())


def discover(session, url=API, rows_out=None):
    r = get_with_retry(session, url, timeout=60, headers={"Accept": "application/json"})
    try:
        results = r.json().get("results")
    except ValueError:
        raise UpstreamUnavailable("Energy Community news endpoint did not return JSON")
    if not isinstance(results, list) or not results:
        raise CollectorError("Energy Community news endpoint returned no results: API changed")
    if rows_out is not None:
        rows_out.extend(results)

    found: dict[str, Candidate] = {}
    parsed = 0
    for row in results:
        m = _PATH.match(str(row.get("@path") or ""))
        title = _clean(row.get("title"))
        if not m or not title:
            continue
        parsed += 1
        cats = {str((c or {}).get("name") or "").strip().lower()
                for c in (row.get("newsCateg") or []) if isinstance(c, dict)}
        if _DROP.search(title) or is_noise(title):
            continue
        lead = _clean(row.get("startIntro"))
        # The "Gas" label is applied generously (a decision on electricity guarantees of
        # origin carries it), so a labelled item must also speak of gas in its lead.
        if not names_gas(title) and not ("gas" in cats and names_gas(lead)):
            continue
        day = str(row.get("date") or "")[:10]
        date = day if re.match(r"20\d{2}-\d{2}-\d{2}$", day) else None
        sid = f"gas-energy-community-{m.group(2)}-{int(m.group(3)):02d}-{slugify(m.group(4))}"
        _LEAD[sid] = lead
        found.setdefault(sid, Candidate(sid, title, date, f"{BASE}{m.group(1)}.html"))
    if not parsed:
        raise CollectorError("Energy Community news results had no usable path or title: API changed")
    if not found:
        raise QuietRun("No gas item among the latest Energy Community news", seen=parsed)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    body = soup.select_one(".news-article") or soup.select_one(".news-content")
    if body is None:
        raise CollectorError(f"Energy Community article has no body: {candidate.url}")
    parts = [candidate.title, _LEAD.get(candidate.source_id, ""), html_to_text(body)]
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"Energy Community article yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the same endpoint with offset paging, 100 a page, newest first
    (as sources/energy_community.py)."""
    found: dict[str, Candidate] = {}
    base = API.replace("limit=40", "limit=100")
    for page in range(10):
        url = base.replace("offset=0", f"offset={page * 100}")
        rows: list = []
        try:
            _, batch = discover(session, url=url, rows_out=rows)
        except QuietRun:
            batch = []
        except CollectorError:
            break                   # past the last item the endpoint returns no results
        days = [str(row.get("date") or "")[:10] for row in rows]
        for c in batch:
            found.setdefault(c.source_id, c)
        if len(rows) < 100 or not days or min(days) < start:
            break
    return f"{base} (offset paging, gas filter)", list(found.values())
