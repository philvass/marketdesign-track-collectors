"""The White House — presidential actions on farm commodities.

Discovery: the presidential-actions RSS feed (whitehouse.gov/presidential-
actions/feed/); robots.txt leaves the site open and the feed carries the full
text of each action. Proclamations that change duties and quotas on beef,
dairy, sugar, grains and fertiliser, and orders on farm programmes and
biofuels, are published here on the day they are signed; the Federal Register
prints them several days later.

No Federal Register adapter yields presidential documents: this adapter and
its metals and oil siblings are the one route for them. Each action is filed
under a single monitor by commodities_common_us.sector_of (the sector the
title names or, when the title names none, the one the text is mostly about),
so the three adapters never yield the same action. Ceremonial proclamations
and nominations are dropped, and so are actions only about wine, spirits,
fruit, fish or tobacco.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.commodities_common_us import WH_FEED, whitehouse_actions, whitehouse_text
from sources.agri_common import REGION  # noqa: F401

INSTITUTION = "The White House (presidential actions, agriculture)"
DOCUMENT_TYPE = "GOVERNMENT"


def discover(session):
    found, seen = whitehouse_actions(session, REGION, "agri-wh")
    if not found:
        raise QuietRun("No farm-commodity action among the newest presidential actions", seen=seen)
    return WH_FEED, found


def fetch_content(session, candidate: Candidate) -> str:
    return whitehouse_text(session, candidate)
