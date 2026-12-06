"""US Federal Register — FERC natural-gas rules and DOE LNG export notices.

Discovery: the Federal Register API (federalregister.gov/api/v1), plain JSON
with no protection. Three queries:

  1. FERC final and proposed rules whose text names natural gas: pipeline
     business-practice standards (NAESB), certificate and blanket-certificate
     rules, LNG plant authorisations, Natural Gas Act procedure.
  2. FERC notices that announce a policy statement or a notice of inquiry on
     natural gas, which is how FERC changes gas policy without a rule.
  3. Department of Energy notices on natural gas exports: applications and
     orders for LNG export authorisation, and DOE's own export policy.

sources/ferc.py reads the same API for electricity and drops gas by title
(us_common.NOISE lists "pipeline", "natural gas" and "lng"); this adapter
keeps what that one drops. A document is in scope when its title or abstract
names gas and the title is not one of the recurring procedural notices
(scoping periods, environmental reviews, information collections, changes in
control). The text is the abstract followed by the full text from govinfo.gov.

It files under the US gas monitor (REGION "GASUS", from gas_us_common), with
that module's US noise list on top of the European one. Its ids keep the
"gas-fedreg-" prefix from before the monitors were split, so its state
carries over. PHMSA's pipeline-safety rules come through the same API in
sources/gas_us_phmsa.py; the agencies differ, so the two never overlap.
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_us_common import REGION, NOISE, names_gas  # noqa: F401

INSTITUTION = "US Federal Register (FERC and DOE, natural gas)"
DOCUMENT_TYPE = "REGULATOR"

API = "https://www.federalregister.gov/api/v1/documents"
_FIELDS = ("&fields[]=title&fields[]=publication_date&fields[]=type&fields[]=html_url"
           "&fields[]=abstract&fields[]=document_number&fields[]=agency_names")
_FERC = "conditions[agencies][]=federal-energy-regulatory-commission"
QUERIES = [
    ("ferc-rules", f"{API}.json?{_FERC}&conditions[term]=%22natural+gas%22"
                   "&conditions[type][]=RULE&conditions[type][]=PRORULE&order=newest&per_page=20" + _FIELDS),
    ("ferc-policy", f"{API}.json?{_FERC}&conditions[term]=%22natural+gas%22+%22policy+statement%22"
                    "&conditions[type][]=NOTICE&order=newest&per_page=20" + _FIELDS),
    ("doe-exports", f"{API}.json?conditions[agencies][]=energy-department"
                    "&conditions[term]=%22natural+gas%22+export"
                    "&conditions[type][]=NOTICE&conditions[type][]=RULE&conditions[type][]=PRORULE"
                    "&order=newest&per_page=40" + _FIELDS),
]
_KIND = {"Rule": "Final rule", "Proposed Rule": "Proposed rule", "Notice": "Notice"}


def _in_scope(stream: str, item: dict) -> bool:
    title = " ".join(str(item.get("title") or "").split())
    abstract = str(item.get("abstract") or "")
    agencies = item.get("agency_names") or []
    if NOISE.search(title):
        return False
    if stream == "ferc-rules":
        return names_gas(title) or names_gas(abstract)
    if stream == "ferc-policy":
        low = title.lower()
        return ("policy statement" in low or "notice of inquiry" in low) and (
            names_gas(title) or names_gas(abstract))
    # DOE's own notices only: FERC documents also carry the department's name.
    if any("Federal Energy Regulatory" in a for a in agencies):
        return False
    low = title.lower()
    return names_gas(title) and ("export" in low or "import" in low or "policy" in low)


def discover(session):
    found: dict[str, Candidate] = {}
    errors, seen = [], 0
    for stream, url in QUERIES:
        try:
            r = get_with_retry(session, url, timeout=60)
            items = r.json().get("results") or []
        except (CollectorError, ValueError) as exc:
            errors.append(f"{stream}: {exc}")
            continue
        for item in items:
            seen += 1
            title = " ".join(str(item.get("title") or "").split())
            number = item.get("document_number")
            page = item.get("html_url")
            if not title or not number or not page or not _in_scope(stream, item):
                continue
            agency = "DOE" if stream == "doe-exports" else "FERC"
            kind = _KIND.get(item.get("type") or "", "Notice")
            sid = f"gas-fedreg-{slugify(number)}"
            found.setdefault(sid, Candidate(sid, f"{agency} {kind.lower()}: {title}",
                                            item.get("publication_date"), page))
    if not seen:
        raise UpstreamUnavailable("Federal Register API returned no documents: " + "; ".join(errors))
    if not found:
        raise QuietRun("No natural-gas rule or export notice among the newest Federal Register documents", seen=seen)
    return f"{API}.json (FERC natural gas rules and policy statements; DOE gas export notices)", list(found.values())


def _full_text(session, item: dict) -> str:
    """The document's text from govinfo.gov, the Government Publishing Office.

    The API's own full-text links (body_html_url, raw_text_url) answer an
    automated client with HTTP 200 and a "Request Access" page, so they are
    not used. Each record also names the govinfo PDF, and govinfo serves the
    same document as plain HTML beside it; the PDF is the fallback.
    """
    pdf_url = item.get("pdf_url") or ""
    if "govinfo.gov" not in pdf_url:
        return ""
    html_url = pdf_url.replace("/pdf/", "/html/").removesuffix(".pdf") + ".htm"
    try:
        r = get_with_retry(session, html_url, timeout=90)
        if not looks_like_pdf(r):
            text = html_to_text(BeautifulSoup(r.text, "html.parser"))
            if len(text) > 500 and "Request Access" not in text[:300]:
                return text
    except CollectorError:
        pass
    try:
        r = get_with_retry(session, pdf_url, timeout=90)
        if looks_like_pdf(r):
            return extract_pdf_text(r.content)
    except CollectorError:
        pass
    return ""


def fetch_content(session, candidate: Candidate) -> str:
    number = candidate.source_id.removeprefix("gas-fedreg-")
    r = get_with_retry(session, f"{API}/{number}.json", timeout=60)
    try:
        item = r.json()
    except ValueError as exc:
        raise CollectorError(f"Federal Register returned invalid JSON for {number}: {exc}")
    parts = [candidate.title, item.get("abstract") or ""]
    dockets = ", ".join(item.get("docket_ids") or [])
    if dockets:
        parts.append(dockets)
    body = _full_text(session, item)
    if body:
        parts.append(body)
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"Federal Register document yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
