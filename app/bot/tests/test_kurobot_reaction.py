"""Reaction delays: the measured 2.7x spread from Bronze to Pro, plus looking elsewhere at low ranks.
No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import random

from sc2.ids.unit_typeid import UnitTypeId as T

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits

MMRS = [1350, 1800, 2400, 2920, 3300, 3680, 4600, 5500, 6500]


def cfg(mmr):
    return kb.add_decision_tiers(kb.make_level(mmr), mmr)


def test_decide_spread_is_the_measured_one():
    d = [cfg(m)["decide"] for m in MMRS]
    assert d == sorted(d, reverse=True)
    assert 2.5 <= d[0] / d[-1] <= 2.8                    # SkillCraft1: 95.4 ms / 35.4 ms = 2.7 (was 30x)
    assert d[-1] == kb.DECIDE_PRO_S


def lags(mmr, n=2000, seed=5):
    """Seconds from a threat appearing at home to the bot acting on it, for n separate threats."""
    random.seed(seed)
    b = FakeBot(mmr)
    b.cfg["decide"] = cfg(mmr)["decide"]
    b.cfg["attention"] = b.base_attention
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22))])
    out = []
    for _ in range(n):
        b._t += 60                                    # a new threat episode each time
        start = b._t
        while not kb.KuroBot.noticed_threats(b):
            b._t += 0.25
        out.append(b._t - start)
    return out


def test_pro_reacts_without_looking_away():
    xs = lags(6500)
    assert max(xs) <= kb.DECIDE_PRO_S * 1.4 + 0.25


def test_bronze_looks_elsewhere_about_half_the_time_but_reacts_fast_when_looking():
    b = cfg(1350)
    xs = lags(1350)
    quick = [x for x in xs if x <= b["decide"] * 1.4 + 0.25]
    assert 0.4 <= len(quick) / len(xs) <= 0.6           # attention 0.5
    assert max(xs) <= b["decide"] * 1.4 + kb.LOOK_AWAY_MAX_S + 0.25
    mean = sum(xs) / len(xs)
    assert 3.0 <= mean <= 6.0                            # was about 9 s at every threat


def test_platinum_in_between():
    xs = lags(2920)
    mean = sum(xs) / len(xs)
    assert sum(lags(6500)) / 2000 < mean < sum(lags(1350)) / 2000
