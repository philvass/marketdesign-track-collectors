"""Shared vocabulary for the US natural-gas adapters (sources/gas_us_*.py).

The US gas monitor is separate from the European one. It carries the rules
of the US gas market: FERC pipeline and LNG rules, DOE export authorisations
and export policy, PHMSA pipeline-safety rules, NAESB wholesale gas
standards, the gas contracts and rules US exchanges file with the CFTC, and
the statewide gas rulemakings of the largest state commissions. Canada's
federal regulator is read too, for the cross-border pipelines and tolls.

Every adapter here sets REGION = "GASUS" and prefixes its source ids with
"gas-us-" (sources/gas_fedreg.py, which predates the split, keeps its
"gas-fedreg-" ids so its state carries over).

The gas vocabulary is the European one (gas_common.GAS). What differs is the
noise. A US docket is mostly case work: one pipeline's certificate, one small
utility's rate filing, an information-collection renewal, a scoping notice, a
change in control. None of that is a rule, and US_NOISE drops it on the title
before anything is fetched, the same idea as sources/us_common.py.

  names_gas(title)      the title is about gas and is neither kind of noise.
  is_us_noise(title)    the title is case work or housekeeping.
  is_rule_title(title)  for gas-only sources: a rule subject or rule-making
                        step is named, and the title is not noise.

Access rule for this monitor: only sources that permit automated reading. A
site that answers with a bot challenge, a 403, a login, or a robots.txt
disallow is left alone and listed in the README as not covered. None of
these adapters uses the rendered browser.
"""
from __future__ import annotations

import re
from datetime import datetime

from sources import gas_common
from sources.gas_common import GAS, RULE, _NOT_GAS  # noqa: F401

REGION = "GASUS"

# Case work and housekeeping that fills US dockets and is never a rule.
US_NOISE = re.compile(
    r"\b("
    # recurring procedural notices
    r"information collections?( activities)?|comment request|paperwork reduction|"
    r"omb (review|control)|agency information|"
    r"scoping (period|meetings?|session)|notice of (public )?scoping|"
    r"environmental (assessment|impact statement|issues|review document)|"
    r"onsite environmental review|notice of schedule|notice of availability of the|"
    r"sunshine act|combined notice of filings|filing fees|"
    r"extension of time|intervention( and protest)? deadline|"
    r"request under blanket authorization|notice of application|"
    r"advisory committees?|public meetings?|meetings? of the|workshop series|"
    r"notice of (public )?hearings?|public statement hearings?|"
    # individual authorisations and their housekeeping
    r"changes? in control|transfer of control|corporate name change|name change|"
    r"blanket authori[sz]ation|blanet authori[sz]ation|"
    r"request to vacate|notice of expiration|administrative notice|"
    r"special permits?|waiver request|petition for (declaratory order|waiver)|"
    r"abandonment|certificate of public convenience|"
    # one utility's rates, as opposed to a rate policy
    r"general rate case|rate case|rate (plan|freeze|increase|decrease|request|filing|hike)|"
    r"delivery rates?|purchased gas adjustment|gas cost recovery|cost of gas|"
    r"interim rates?|rate settlement|"
    # enforcement against one company, and operations
    r"monetary penalt\w+|civil penalt\w+|fines?|enforcement action|notice of probable violation|"
    r"incident|explosion|outage|leak\b|evacuat\w+|"
    r"winter (readiness|preparedness|outlook)|prepared to meet|save gas|"
    # statistics and market commentary
    r"statistics|market snapshot|monthly report|quarterly report|energy outlook|"
    r"imports and exports monthly|lng monthly|"
    # people and programmes
    r"careers?|career opportunit\w+|job\b|incentive programs?|liquidity provider|"
    r"market maker|fee (waiver|schedule)|broker program|volume incentive|"
    r"hazardous materials"
    r")\b", re.I)

# Products that sit under "natural gas" in exchange and agency taxonomies but
# are not the gas market: natural-gas liquids and petrochemicals.
NOT_GAS_PRODUCT = re.compile(
    r"\b(propane|butane|isobutane|ethane|ethylene|propylene|natural gasoline|"
    r"mont belvieu|conway|ngls?|lpg|liquefied petroleum|naphtha|gasoline|rbob|"
    r"crude|heating oil|diesel)\b", re.I)

_MONTHS = ("January|February|March|April|May|June|July|August|September|October|"
           "November|December")
LONG_DATE = re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}}),\s+(20\d{{2}})\b", re.I)


def is_us_noise(title: str) -> bool:
    """Case work, housekeeping or a corporate announcement."""
    t = title or ""
    return bool(US_NOISE.search(t) or gas_common.NOISE.search(t))


def names_gas(title: str) -> bool:
    """The title is about gas (not greenhouse gases) and is not noise."""
    return gas_common.names_gas(title) and not US_NOISE.search(title or "")


def is_rule_title(title: str) -> bool:
    """For gas-only sources: a rule subject is named and the title is not noise."""
    return bool(RULE.search(title or "")) and not is_us_noise(title)


class _Noise:
    """gas_common.NOISE and US_NOISE as one object with a .search, so an
    adapter written against the European NOISE needs no other change."""

    @staticmethod
    def search(title: str):
        return gas_common.NOISE.search(title or "") or US_NOISE.search(title or "")


NOISE = _Noise()


def long_date(text: str) -> str | None:
    """'December 1, 2026' anywhere in the text, as an ISO date."""
    m = LONG_DATE.search(text or "")
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}",
                                 "%B %d %Y").date().isoformat()
    except ValueError:
        return None


def us_date(text: str) -> str | None:
    """'12/01/2026' as an ISO date."""
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", text or "")
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date().isoformat()
    except ValueError:
        return None
