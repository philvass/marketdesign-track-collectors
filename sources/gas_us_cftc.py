"""CFTC industry filings, natural gas — the gas contracts and gas rules that
US exchanges file with the Commodity Futures Trading Commission.

Henry Hub is priced on NYMEX and ICE; the basis, index and LNG contracts sit
on the same exchanges and on Nodal. None of them can list a contract or
change a rule without filing it with the CFTC, which publishes every
submission. sources/cmdty_cftc_filings.py reads those tables for oil, metals
and agriculture and leaves gas out on purpose (commodities_common.NOT_OURS
lists natural gas, LNG and Henry Hub as another monitor's). This adapter is
that other monitor: the same two public tables, the same reader, the
opposite filter.

Kept: rule filings that name natural gas, LNG or Henry Hub (position limits,
settlement and delivery terms, price limits, block thresholds), and new or
amended contracts the CFTC classes as natural gas. Dropped: the incentive,
market-maker and fee programmes that make up most gas rule filings, and the
natural-gas liquids (propane, butane, ethane, natural gasoline) that the
CFTC files under the same heading. The source is quiet most weeks.

The CFTC's own rules reach the commodities monitor through
sources/cmdty_fedreg.py; they are almost never specific to gas and are not
read again here. cftc.gov's robots.txt allows a general client.
"""
from __future__ import annotations

import re

from core import QuietRun, Candidate, CollectorError, UpstreamUnavailable
from sources import cmdty_cftc_filings as _filings
from sources.cmdty_cftc_filings import PRODUCTS, RULES, _day, _rows, _same_filing
from sources.gas_us_common import REGION, NOT_GAS_PRODUCT, is_us_noise  # noqa: F401

INSTITUTION = "CFTC industry filings, natural gas (NYMEX, ICE Futures U.S., Nodal)"
DOCUMENT_TYPE = "REGULATOR"

ORGANIZATIONS = ("NYMEX", "ICE US", "NODAL")
PREFIX = "gas-us-cftc"

_GAS = re.compile(r"natural gas|\bgas\b|\blng\b|liquefied natural|henry hub|\bhenry\b|"
                  r"\bttf\b|\bnbp\b|\bjkm\b|waha|socal|basis", re.I)
_GAS_NAME = re.compile(r"natural gas|\blng\b|liquefied natural|henry hub|\bhenry\b|"
                       r"\bttf\b|\bnbp\b|\bjkm\b", re.I)
_PROGRAM = re.compile(r"\bprograms?\b|see filing", re.I)


def _rule_in_scope(description: str) -> bool:
    return (bool(_GAS_NAME.search(description)) and not _PROGRAM.search(description)
            and not NOT_GAS_PRODUCT.search(description) and not is_us_noise(description))


def _product_in_scope(name: str, category: str, sub: str) -> bool:
    if NOT_GAS_PRODUCT.search(name) or re.search(r"event|binary", f"{category} {sub}", re.I):
        return False
    return bool(_GAS_NAME.search(name)) or (
        bool(re.search(r"natural gas", sub, re.I)) and bool(_GAS.search(name)))


def discover(session):
    seen = 0
    errors: list[str] = []
    rules: dict[tuple, dict] = {}
    products: dict[tuple, dict] = {}
    for org in ORGANIZATIONS:
        try:
            for cells, url in _rows(session, RULES, org):
                seen += 1
                description = cells[1]
                if not _rule_in_scope(description):
                    continue
                g = rules.setdefault((_day(cells[2]), _same_filing(description)),
                                     {"orgs": [], "ids": {}, "description": description})
                g["orgs"].append(cells[0])
                g["ids"][int(url.rsplit("/", 1)[-1])] = url
            for cells, url in _rows(session, PRODUCTS, org):
                seen += 1
                if len(cells) < 7 or not _day(cells[4]):
                    continue
                if not _product_in_scope(cells[1], cells[5], cells[6]):
                    continue
                # One submission lists a family of contracts, a row each: one
                # candidate per exchange and day.
                g = products.setdefault((cells[0], _day(cells[4])), {"names": [], "ids": {}})
                g["names"].append(cells[1])
                g["ids"][int(url.rsplit("/", 1)[-1])] = url
        except CollectorError as exc:
            errors.append(f"{org}: {exc}")
    if not seen:
        raise UpstreamUnavailable(
            f"CFTC industry filings tables unreadable ({'; '.join(errors)[:300] or 'no rows'})")

    found: dict[str, Candidate] = {}
    for (day, _), g in rules.items():
        first = min(g["ids"])
        sid = f"{PREFIX}-rule-{first}"
        orgs = "/".join(dict.fromkeys(g["orgs"]))
        found[sid] = Candidate(sid, f"{orgs}: {g['description']}"[:300], day, g["ids"][first])
    for (org, day), g in products.items():
        sid = f"{PREFIX}-products-{org.lower().replace(' ', '')}-{day}"
        names = list(dict.fromkeys(g["names"]))
        more = f" and {len(names) - 4} more" if len(names) > 4 else ""
        title = f"{org} gas product filing, {len(names)} contract(s): {'; '.join(names[:4])}{more}"
        found[sid] = Candidate(sid, title[:300], day, g["ids"][min(g["ids"])])
        # The shared reader looks the record pages of a group up by source id.
        _filings._GROUP_PAGES[sid] = [g["ids"][i] for i in sorted(g["ids"])]
    if not found:
        raise QuietRun(f"no natural-gas rule or product filing among {seen} CFTC filings", seen=seen)
    return f"{RULES} + {PRODUCTS} (by organization)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return _filings.fetch_content(session, candidate)
