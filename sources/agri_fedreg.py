"""US Federal Register — USDA commodity, marketing and insurance rules, and
the biofuel mandate.

Discovery: the Federal Register API (federalregister.gov/api/v1, stable JSON,
no key; robots.txt restricts only the site's search pages, not the API).
Three reads, deduplicated on document number:

  1. rules, proposed rules and notices of the Agricultural Marketing Service
     (federal milk marketing orders, marketing orders), the Farm Service
     Agency and the Commodity Credit Corporation (commodity programmes, loan
     rates, the sugar programme and its marketing allotments), the Risk
     Management Agency and the Federal Crop Insurance Corporation (crop
     insurance provisions) and the Foreign Agricultural Service (tariff-rate
     quotas, import licensing, safeguard trigger levels);
  2. Environmental Protection Agency rules on the Renewable Fuel Standard,
     which sets the demand for corn ethanol and soybean-oil biodiesel;
  3. US Trade Representative notices on tariff-rate quotas (sugar
     allocations).

The shared agriculture title filter keeps the items that name a traded
commodity or a market instrument. That drops most fruit, vegetable and nut
marketing-order housekeeping (assessment rates, referenda, reporting forms)
and the information-collection notices, which are the bulk of the volume.
"""
from __future__ import annotations

from core import Candidate, CollectorError, QuietRun
from sources.agri_common import REGION, title_in_scope  # noqa: F401
from sources.metals_agri_common import fedreg_candidate, fedreg_search, fedreg_text

INSTITUTION = "US Federal Register (agriculture: USDA AMS, FSA, CCC, RMA, FAS)"
DOCUMENT_TYPE = "REGULATOR"

LISTING = "https://www.federalregister.gov/api/v1/documents.json"
READS = (
    {"agencies": ["agricultural-marketing-service", "farm-service-agency",
                  "commodity-credit-corporation", "risk-management-agency",
                  "federal-crop-insurance-corporation", "foreign-agricultural-service"],
     "type": ["RULE", "PRORULE", "NOTICE"]},
    # The EPA Renewable Fuel Standard rules are read once, by oil_epa_rfs; the
    # commodity gate files a biofuel-volume rule under the sector it is about.
    {"agencies": ["trade-representative-office-of-united-states"], "term": '"tariff-rate quota"'},
)


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for n, conditions in enumerate(READS):
        try:
            results = fedreg_search(session, **conditions)
        except CollectorError:
            if n == 0:
                raise
            continue
        seen += len(results)
        for item in results:
            c = fedreg_candidate("agri-fr", item)
            if c and not is_out_of_scope(c):
                found.setdefault(c.source_id, c)
    if not found:
        raise QuietRun("No commodity-market document among the newest Federal Register items read",
                       seen=seen)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return fedreg_text(session, candidate)
