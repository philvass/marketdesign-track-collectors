"""DESNZ, gas — the UK Department for Energy Security and Net Zero, the gas
counterpart of sources/desnz.py.

Discovery: the same GOV.UK search API, filtered to the department and to the
document types in which policy is made, with a gas test in place of the
electricity one. The department sets the framework Ofgem and the Uniform
Network Code then work within: security of gas supply (the national risk
assessment, the preventive action and emergency plans), gas storage and LNG
policy, the future of the gas network and how its costs are recovered, gas
shipper and transporter licensing, hydrogen blending into the gas grid.

Kept: items whose title names gas, or whose official summary names the gas
network, gas supply or gas storage. Dropped: upstream oil and gas (offshore
licensing, field consents, decommissioning, the offshore environmental
regulator), pipeline consents for one company, the Green Gas Support Scheme
and other subsidy administration, household items, statistics.

Content: as sources/desnz.py — the Content API record for the page, followed
by the text of the first PDF attachment.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401

INSTITUTION = "Department for Energy Security and Net Zero (DESNZ)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = "https://www.gov.uk"
_TYPES = ("open_consultation", "closed_consultation", "consultation_outcome",
          "open_call_for_evidence", "closed_call_for_evidence", "call_for_evidence_outcome",
          "policy_paper", "statutory_guidance", "guidance", "notice", "regulation",
          "written_statement", "press_release", "news_story", "impact_assessment",
          "research")            # the security-of-supply risk assessment is filed as research
SEARCH = (f"{BASE}/api/search.json?filter_organisations=department-for-energy-security-and-net-zero"
          + "".join(f"&filter_content_store_document_type={t}" for t in _TYPES)
          + "&order=-public_timestamp&count=150"
            "&fields=title,link,public_timestamp,description,content_store_document_type")
MAX_ITEMS = 20

# "Pipeline" is not tested: at this department it is as often a project
# pipeline as a gas one.
_GAS_TITLE = re.compile(r"\b(gas|LNG|biomethane)\b", re.I)
_NOT_GAS = re.compile(r"greenhouse gas(es)?|fluorinated gas(es)?|oil and gas|green gas", re.I)
_GAS_LEAD = re.compile(
    r"gas (network|grid|system|suppl|storage|shipper|transporter|market|security|act\b)|"
    r"security of gas|natural gas|\bLNG\b", re.I)
_NOISE = re.compile(
    r"oil and gas|offshore|\bOPRED\b|gas field|\bfield\b|decommission|pipeline diversion|"
    r"environmental (determination|statement)|development consent|"
    r"green gas support|\bGGSS\b|gas safe|boiler|heat pump|warm home|standing charge|energy bills|"
    r"hydrogen supply|innovation (challenge|competition)|successful projects|privacy notice|statistics|energy trends|"
    r"carbon capture|\bCCUS\b|methane emissions|landfill|anaerobic|\bETS\b", re.I)

_META: dict[str, dict] = {}


def discover(session, url=None, limit=MAX_ITEMS, rows_out=None):
    r = get_with_retry(session, url or SEARCH, timeout=45)
    try:
        results = r.json().get("results")
    except ValueError:
        raise UpstreamUnavailable("GOV.UK search API did not return JSON")
    if not results:
        raise CollectorError("GOV.UK search API returned no DESNZ results: query or format changed")
    if rows_out is not None:
        rows_out.extend(results)

    found: dict[str, Candidate] = {}
    for item in results:
        title = " ".join((item.get("title") or "").split())
        link = item.get("link") or ""
        lead = " ".join((item.get("description") or "").split())
        if not title or not link.startswith("/"):
            continue
        if _NOISE.search(title) or not (_GAS_TITLE.search(_NOT_GAS.sub(" ", title)) or _GAS_LEAD.search(lead)):
            continue
        sid = f"gas-desnz-{slugify(link.rstrip('/').split('/')[-1])}"
        _META[sid] = {"path": link, "kind": item.get("content_store_document_type") or ""}
        found.setdefault(sid, Candidate(sid, title, (item.get("public_timestamp") or "")[:10] or None,
                                        BASE + link))
        if len(found) >= limit:
            break
    if not found:
        raise QuietRun("No gas item among the latest 150 DESNZ publications", seen=len(results))
    return url or SEARCH, list(found.values())


def _text(html: str | None) -> str:
    return html_to_text(BeautifulSoup(html or "", "html.parser")).strip()


def fetch_content(session, candidate: Candidate) -> str:
    meta = _META.get(candidate.source_id) or {}
    path = meta.get("path") or candidate.url.removeprefix(BASE)
    doc = get_with_retry(session, f"{BASE}/api/content{path}", timeout=45).json()
    details = doc.get("details") or {}

    parts = [candidate.title]
    kind = (doc.get("document_type") or meta.get("kind") or "").replace("_", " ")
    if kind:
        parts.append(f"Document type: {kind}")
    for label, key in (("Opened", "opening_date"), ("Closes", "closing_date")):
        if details.get(key):
            parts.append(f"{label}: {str(details[key])[:10]}")
    if doc.get("description"):
        parts.append(doc["description"].strip())
    for key in ("final_outcome_detail", "public_feedback_detail", "body"):
        text = _text(details.get(key)) if isinstance(details.get(key), str) else ""
        if text:
            parts.append(text)

    attachments = [a for a in details.get("attachments") or [] if a.get("title")]
    if attachments:
        parts.append("Attachments:\n" + "\n".join(f"- {a['title']}" for a in attachments))
    pdf = next((a for a in attachments
                if (a.get("content_type") == "application/pdf" or str(a.get("url", "")).lower().endswith(".pdf"))
                and str(a.get("url", "")).startswith("https://assets.publishing.service.gov.uk/")), None)
    if pdf:
        try:
            body = extract_pdf_text(get_with_retry(session, pdf["url"], timeout=90).content).strip()
        except Exception:        # the page record stands on its own if the attachment does not open
            body = ""
        if body:
            parts.append(f"--- {pdf['title']} ---\n{body}")
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the same search with a public_timestamp window, 100 a page
    (as sources/desnz.py).

    public_timestamp moves when a page is substantively updated, so an item
    first published in the window but updated after it is not found here.
    """
    found: dict[str, Candidate] = {}
    window = SEARCH.replace("count=150", "count=100") + f"&filter_public_timestamp=from:{start},to:{end}"
    for page in range(20):
        url = window if page == 0 else f"{window}&start={page * 100}"
        rows: list = []
        try:
            _, batch = discover(session, url=url, limit=100000, rows_out=rows)
        except QuietRun:
            batch = []
        except CollectorError:
            break               # past the last result GOV.UK returns an empty list
        for c in batch:
            found.setdefault(c.source_id, c)
        if len(rows) < 100:
            break
    return f"{window} (paged, gas filter)", list(found.values())
