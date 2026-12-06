"""Shared vocabulary for the metals adapters.

The metals monitor carries the rules and decisions that shape metal markets:
tariffs, safeguards and anti-dumping duties, export controls, the EU carbon
border adjustment as it applies to steel and aluminium, critical raw
materials law and responsible-sourcing rules. It does not carry prices,
statistics or the corporate news of the bodies it reads.

A bare "minerals" is deliberately not enough (it is mostly oil, gas and
land leasing), and neither is a bare "Section 232" (it also covers coal,
vehicles and timber): the title has to name a metal or a metals instrument.

Same idea as us_common.py: a title must name a metals subject and must not be
one of the recurring items that are never a decision. Sources that publish
for many sectors (DG TRADE, the Federal Register, the Official Journal) are
narrowed to metals by the first regex; the second drops personnel, events,
statistics and funding calls whatever else the title says.
"""
from __future__ import annotations

import re

REGION = "METALS"

METALS = re.compile(
    r"\b(steel|stainless|iron ore|pig iron|ferro[- ]?\w+|flat[- ]rolled|hot[- ]rolled|cold[- ]rolled|"
    r"alumini?um|bauxite|alumina|copper|nickel|zinc|tin mill|tinplate|cobalt|lithium|graphite|"
    r"manganese|tungsten|magnesium|silicon metal|silicon|titanium|gallium|germanium|antimony|"
    r"vanadium|molybdenum|niobium|tantalum|chromium|rare[- ]earths?|permanent magnets?|"
    r"critical (?:raw )?(?:materials?|minerals?)|strategic (?:raw materials?|minerals?|projects?)|"
    r"seabed mining|seabed minerals?|mineral security|"
    r"raw materials?|battery (?:raw )?materials?|processed minerals?|"
    r"gold|silver|platinum|palladium|precious metals?|bullion|"
    r"conflict minerals?|responsible sourcing|"
    r"metals?|metallurg\w*|mining|smelt\w*|scrap|"
    r"cbam|carbon border)\b", re.I)

# Never a rule or a decision, whatever else the title says.
NOISE = re.compile(
    r"\b(appoint\w*|reappoint\w*|nominat\w*|elects?|elected|welcomes? new|retire\w*|vacanc\w*|"
    r"careers?|recruit\w*|annual report|activity report|newsletter|speech|keynote|"
    r"conference|webinar|workshop|seminar|forum|summit|info(?:rmation)? day|register now|"
    r"registration|save the date|event|exhibition|award\w*|prize|anniversary|celebrat\w*|"
    r"call for (?:proposals?|applications?|tenders?|experts?|projects?)|funding call|grants?|"
    r"statistics|statistical|eurostat|survey|factsheet|fact sheet|video|podcast|"
    r"information collection|paperwork reduction|foreign[- ]trade zone|"
    r"biocidal|plant protection|active substances?|feed additives?|food additives?|"
    r"environmental impact statement|self-regulatory organi[sz]ations?|"
    r"gold star|metal halide|heavy metals?|mineral water|mineral oil)\b", re.I)


def title_in_scope(title: str) -> bool:
    return bool(METALS.search(title)) and not NOISE.search(title)
