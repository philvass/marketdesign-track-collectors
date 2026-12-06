"""Shared vocabulary for the natural-gas adapters (sources/gas_*.py).

The gas monitor carries rule changes for gas markets: decisions,
consultations, network-code and tariff-methodology changes, capacity
allocation and balancing rules, storage obligations, hub and exchange rules,
price caps and security-of-supply rules. LNG is gas; hydrogen and biomethane
count only where they arrive bundled with gas rules.

Two title tests, used according to what the source is:

  names_gas(title)      for sources that also publish on other subjects
                        (EUR-Lex, the Federal Register): the title must name
                        gas at all.
  is_rule_title(title)  for sources that only publish on gas (ENTSOG, a gas
                        ruling chamber): the title must name a rule subject
                        or a rule-making step.

NOISE drops corporate and operational announcements whatever else the title
says. Everything is matched on titles before anything is fetched, the same
idea as sources/us_common.py; TRACK's own gate reads the document afterwards.

Every gas adapter sets REGION = "GAS" and prefixes its source ids with
"gas-", so an id can never collide with the electricity adapter that reads
the same institution.
"""
from __future__ import annotations

import re

REGION = "GAS"

# The title names gas (English, German, French). "greenhouse gas" and
# "fluorinated gas" are climate subjects and are removed before the test.
_NOT_GAS = re.compile(
    r"greenhouse gas(es)?|fluorinated (greenhouse )?gas(es)?|gaz à effet de serre|"
    r"treibhausgas\w*|exhaust gas(es)?|flue gas(es)?|gas oil|gasoline|landfill gas", re.I)
GAS = re.compile(
    r"\b(natural gas|gas(es)?\b|lng\b|liquefied|regasification|biomethane|"
    r"erdgas\w*|gas\w*|lng-\w+|biogas\w*|"
    r"gaz\b|gnl\b|biométhane|méthanier\w*|"
    r"interstate pipeline|pipelines?\b|"
    r"unc\b|uniform network code|"
    r"grtgaz|teréga|terega|grdf|storengy|elengy|trading hub europe)", re.I)

# The title names a rule subject or a step in making a rule.
RULE = re.compile(
    r"\b(network codes?|nc\b|guidelines?|framework guideline|"
    r"capacity allocation|cam\b|capacity auction|auction calendar|capacity booking|"
    r"incremental capacity|congestion management|cmp\b|balancing|bal nc|imbalance|"
    r"tariffs?|tar nc|reference price|charging|charges?\b|"
    r"interoperability|data exchange|gas quality|transparency|"
    r"security of (gas )?supply|storage|filling (target|trajector)\w*|solidarity|"
    r"market correction|price cap|price limit|joint purchas\w*|demand aggregation|"
    r"methodolog\w+|regulation|directive|implementing|delegated|"
    r"decision|opinion|recommendation|consultation|feedback|position paper|"
    r"response to|proposal|amendment|revision|revising|modification|"
    r"certification|unbundling|third.party access|exemption|derogation|"
    r"functionality|virtual trading point|hub\b|market area|market merger|"
    r"rule|rules|rulemaking|order no\.|policy statement|notice of inquiry|"
    r"authori[sz]ation|export|import|"
    # German
    r"festlegung\w*|beschluss\w*|konsultation\w*|verfahren\w*|genehmigung\w*|"
    r"entgelt\w*|bilanzierung\w*|kapazit\w*|konvertierung\w*|netzzugang\w*|"
    r"zertifizierung\w*|missbrauchs\w*|umlage\w*|"
    # French
    r"délibération|deliberation|consultation publique|tarif\w*|atrt\w*|atrd\w*|ats\w*|"
    r"équilibrage|capacités?|règles?|méthodolog\w+|obligations? de stockage|"
    r"approbation|décision|avis|proposition)\b", re.I)

# Corporate and operational announcements that are never a rule change.
NOISE = re.compile(
    r"\b(appoint\w*|reappoint\w*|elects?|elected|new (president|general director|chair)|"
    r"welcomes? (new|its)|joins|retire\w*|vacanc\w*|careers?|recruit\w*|internship|"
    r"annual report|annual work programme|work programme|budget|"
    r"conference|workshop|webinar|save the date|registration|event\b|"
    r"video|podcast|newsletter|award|anniversary|celebrat\w*|"
    r"maps?\b|dashboard|project promoters?|call for projects?|"
    r"sunshine act|information collection|filing fees|combined notice of filings|"
    r"scoping period|environmental (assessment|impact statement|issues)|"
    r"change in control|extension of time|intervention deadline|"
    r"hydroelectric|hydropower|oil pipeline|electric quarterly|"
    r"stellenangebot\w*|pressekonferenz|"
    r"recrutement|nomination|rapport d'activité)\b", re.I)


def names_gas(title: str) -> bool:
    """The title is about gas (not greenhouse gases) and is not noise."""
    cleaned = _NOT_GAS.sub(" ", title or "")
    return bool(GAS.search(cleaned)) and not NOISE.search(title or "")


def is_rule_title(title: str) -> bool:
    """For gas-only sources: the title names a rule subject and is not noise."""
    return bool(RULE.search(title or "")) and not NOISE.search(title or "")


def is_noise(title: str) -> bool:
    return bool(NOISE.search(title or ""))
