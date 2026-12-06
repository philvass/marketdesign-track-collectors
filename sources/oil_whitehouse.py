"""The White House — presidential actions on oil and fuels.

Discovery: the presidential-actions RSS feed (whitehouse.gov/presidential-
actions/feed/); robots.txt leaves the site open and the feed carries the full
text of each action. Orders on sanctions against oil exporters, tariffs on
crude and refined products, the Strategic Petroleum Reserve, fuel taxes and
federal leasing are published here on the day they are signed; the Federal
Register prints them several days later.

No Federal Register adapter yields presidential documents: this adapter and
its metals and agriculture siblings are the one route for them. Each action
is filed under a single monitor by commodities_common_us.sector_of (the
sector the title names or, when the title names none, the one the text is
mostly about), so the three adapters never yield the same action. Ceremonial
proclamations and nominations are dropped.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.commodities_common_us import WH_FEED, whitehouse_actions, whitehouse_text
from sources.oil_common import REGION  # noqa: F401

INSTITUTION = "The White House (presidential actions, oil)"
DOCUMENT_TYPE = "GOVERNMENT"


def discover(session):
    found, seen = whitehouse_actions(session, REGION, "oil-wh")
    if not found:
        raise QuietRun("No oil action among the newest presidential actions", seen=seen)
    return WH_FEED, found


def fetch_content(session, candidate: Candidate) -> str:
    return whitehouse_text(session, candidate)
