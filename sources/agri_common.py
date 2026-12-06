"""Shared vocabulary for the agriculture adapters.

The agriculture monitor carries the rules and decisions that shape markets
for grains, oilseeds, sugar, dairy, meat, coffee and cocoa: market measures
and intervention, import duties and tariff-rate quotas, safeguards, export
restrictions, marketing orders, crop insurance and commodity programmes,
biofuel mandates, and the EU deforestation regulation. It does not carry
market statistics, promotion campaigns, quality labels, plant and animal
health notices or the corporate news of the bodies it reads.

Same idea as us_common.py: a title must name a commodity or one of the
instruments, and must not be one of the recurring items that are never a
market decision. A bare "agriculture" is deliberately not enough: on DG AGRI
or USDA every title would pass.
"""
from __future__ import annotations

import re

REGION = "AGRI"

AGRI = re.compile(
    r"\b("
    # commodities
    r"cereals?|grains?(?!-oriented)|wheat|maize|corn|barley|sorghum|rice|oats|"
    r"oilseeds?|soy\w*|rapeseed|canola|sunflower|palm oil|vegetable oils?|olive oil|"
    r"sugar|isoglucose|molasses|ethanol|biofuels?|biodiesel|renewable fuel|biomass-based diesel|"
    r"milk|dairy|butter|cheese|milk powder|beef|veal|cattle|pig ?meat|pork|hogs?|swine|"
    r"poultry\w*|eggs?|sheep ?meat|lamb|livestock|meat|"
    r"coffee|cocoa|cotton|peanuts?|tobacco|wine|fertili[sz]ers?|"
    # instruments
    r"tariff(?:-rate| rate)? (?:import )?quotas?|\btrqs?|import dut(?:y|ies)|import licen[cs]\w*|"
    r"export (?:restrictions?|bans?|prohibitions?|licen[cs]\w*|refunds?|subsid\w+|competition)|"
    r"special safeguard|agricultural safeguard|safeguard (?:mechanism|trigger)|quantity-based safeguard|"
    r"domestic support|public stockholding|"
    r"public intervention|intervention (?:buying|price|stocks?)|private storage|"
    r"market (?:measures?|support|disturbance|withdrawals?)|exceptional (?:market )?(?:support )?measures|"
    r"agricultural reserve|crisis reserve|common market organi[sz]ation|\bcmo\b|"
    r"common agricultural policy|\bcap\b (?:reform|strategic plans?|simplification|regulation)|"
    r"marketing orders?|marketing agreements?|milk marketing|crop insurance|"
    r"price loss coverage|agriculture risk coverage|marketing assistance loans?|loan rates?|"
    r"price support|commodity (?:programs?|programmes?|credit|loans?)|farm bill|"
    r"payment rates?|(?:covered|title i) commodit\w+|"
    r"deforestation|eudr|unfair trading practices|"
    r"farm products?|agri-?food (?:trade|chain|imports?|exports?)|food security|"
    r"agricultur\w+ (?:polic\w+|markets?|trade|products?|negotiations?|subsid\w+|support|"
    r"tariffs?|imports?|exports?|commodit\w+|safeguards?)|committee on agriculture"
    r")\b", re.I)

# Never a market rule or decision, whatever else the title says.
NOISE = re.compile(
    r"\b(appoint\w*|reappoint\w*|nominat\w*|elects?|elected|retire\w*|vacanc\w*|careers?|"
    r"annual report|newsletter|speech|keynote|statement (?:after|by|following)|"
    r"mission to|visits?|conference|webinar|workshop|seminar|forum|symposium|summit|info(?:rmation)? day|"
    r"registration|save the date|event|exhibition|award\w*|prize|anniversary|celebrat\w*|"
    r"call for (?:proposals?|applications?|tenders?|experts?)|funding call|grants?|"
    r"campaigns?|promotion (?:policy|programmes?|programs?)|research and promotion|"
    r"statistics|statistical|eurostat|survey|factsheet|fact sheet|dashboard|"
    r"short-term outlook|medium-term outlook|outlook report|record high|new records?|surplus|"
    r"remains? (?:solid|robust|stable)|exports stable|"
    r"geographical indications?|protected designation|designation of origin|\bpdo\b|\bpgi\b|"
    r"traditional speciality|stories|video|podcast|"
    r"information collection|paperwork reduction|assessment rates?|referendum|"
    r"advisory committee|board meeting|technical assistance|contributes? (?:eur|chf|usd)|"
    r"feed additives?|residue levels?|active substances?|plant protection|biocidal|"
    r"avian influenza|swine fever|animal health|animal diseases?|disease control)\b", re.I)


def title_in_scope(title: str) -> bool:
    return bool(AGRI.search(title)) and not NOISE.search(title)
