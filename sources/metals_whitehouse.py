"""The White House — presidential actions on metals and critical minerals.

Discovery: the presidential-actions RSS feed (whitehouse.gov/presidential-
actions/feed/); robots.txt leaves the site open and the feed carries the full
text of each action. The Section 232 proclamations on steel, aluminium and
copper, the orders on critical minerals and processed minerals, and the
tariff orders that change metal duties are published here on the day they are
signed; the Federal Register prints them several days later.

Because of that, the Federal Register adapters no longer yield presidential
documents: this adapter and its oil and agriculture siblings are the one
route for them. Each action is filed under a single monitor by
commodities_common_us.sector_of (the sector the title names or, when the
title names none, the one the text is mostly about), so the three adapters
never yield the same action. Ceremonial proclamations and nominations are
dropped.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.commodities_common_us import WH_FEED, whitehouse_actions, whitehouse_text
from sources.metals_common import REGION  # noqa: F401

INSTITUTION = "The White House (presidential actions, metals)"
DOCUMENT_TYPE = "GOVERNMENT"


def discover(session):
    found, seen = whitehouse_actions(session, REGION, "metals-wh")
    if not found:
        raise QuietRun("No metals action among the newest presidential actions", seen=seen)
    return WH_FEED, found


def fetch_content(session, candidate: Candidate) -> str:
    return whitehouse_text(session, candidate)
