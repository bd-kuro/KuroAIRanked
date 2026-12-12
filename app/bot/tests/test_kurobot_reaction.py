"""Reaction delays: the measured 2.7x spread from Bronze to Pro, plus attention lapses (LAPSES) at the
measured rates.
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


def lags(mmr, n=2000, seed=5, lapses=True, hands=None):
    """Seconds from a threat appearing at home to the bot acting on it, for n separate threats that
    come at random moments of a game with this league's attention lapses running (LAPSES)."""
    random.seed(seed)
    b = FakeBot(mmr, t=300.0)
    b.cfg["decide"] = cfg(mmr)["decide"]
    if hands is not None:
        b.hands_u = hands
    rate, _ = b.lapse_rate()
    b.next_lapse_at = b._t + random.expovariate(rate) if lapses else None
    threat = FakeUnits([FakeUnit(T.ZEALOT, (22, 22))])
    out = []
    for _ in range(n):
        b.threats = FakeUnits()
        quiet_until = b._t + random.uniform(20, 80)       # a quiet stretch of game, lapses come and go
        while b._t < quiet_until:
            b._t += 0.25
            b.update_lapse()
        b.threats = threat
        start = b._t
        while True:
            b.update_lapse()
            if kb.KuroBot.noticed_threats(b):
                break
            b._t += 0.25
        out.append(b._t - start)
    return out


def test_pro_reacts_fast_and_is_still_not_perfect():
    xs = lags(6500, n=3000)
    quick = [x for x in xs if x <= kb.DECIDE_PRO_S * 1.4 + 0.25]
    assert len(quick) / len(xs) >= 0.98
    assert sum(xs) / len(xs) <= 0.75
    assert max(lags(6500, n=3000, hands=0.0)) > 2.0     # a slow-handed pro game can be caught in a lapse


def test_without_a_lapse_every_league_acts_within_its_decide_time():
    for mmr in (1350, 2920, 6500):
        xs = lags(mmr, n=300, lapses=False)
        assert max(xs) <= cfg(mmr)["decide"] * 1.4 + 0.25


def test_low_ranks_are_slow_because_of_lapses_not_slow_hands():
    b = cfg(2000)
    xs = lags(2000)
    quick = [x for x in xs if x <= b["decide"] * 1.4 + 0.25]
    # Silver spends about 17% of its time in a lapse (sc2-data section 11): most threats get the quick
    # look-to-act time, the rest wait for the lapse to end (up to LAPSE_MAX_S)
    assert 0.75 <= len(quick) / len(xs) <= 0.92
    assert max(xs) <= kb.LAPSE_MAX_S + b["decide"] * 1.4 + 0.5
    assert max(xs) >= 10
    mean = sum(xs) / len(xs)
    assert b["decide"] < mean <= 4.0


def test_reaction_gets_faster_up_the_ladder():
    means = [sum(lags(m, n=1500)) / 1500 for m in (1350, 2000, 2920, 3680, 4600, 6500)]
    assert means == sorted(means, reverse=True)
