"""Scouting, first attack and attack waves by league (2017 ladder pack).
No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import random

import pytest

import kurobot as kb
from fakes import FakeBot

ANCHORS = dict(kb.LEAGUE_ANCHORS)


@pytest.mark.parametrize("league", ["Silver", "Gold", "Platinum", "Diamond", "Master", "Grandmaster"])
def test_scouting_share_by_league(league):
    random.seed(7)
    bots = [FakeBot(ANCHORS[league]) for _ in range(1500)]
    share = sum(b.cfg["scout"] for b in bots) / len(bots)
    assert share == pytest.approx(kb.SCOUT_CHANCE[league], abs=0.035)
    for b in bots[:200]:
        assert kb.SCOUT_WINDOW[0] <= b.scout_times[0] <= kb.SCOUT_WINDOW[1]


def test_no_cliff_at_4200():
    random.seed(8)
    share = lambda m: sum(FakeBot(m).cfg["scout"] for _ in range(1500)) / 1500     # noqa: E731
    assert 0.25 < share(2400) < share(3300) < share(4100) < share(4300) < 0.95
    assert share(4300) - share(4100) < 0.1
