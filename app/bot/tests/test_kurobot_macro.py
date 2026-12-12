"""Spending a bank, worker saturation, production above the curve and the upgrade timeline.
No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import json
import os

import pytest
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.ids.upgrade_id import UpgradeId as U

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits

LEVELS = [1500, 2400, 2900, 3050, 3600, 4800, 6500]
REPLAY = json.load(open(os.path.join(os.path.dirname(__file__), "data", "replay_3050_terran.json")))


def level_cfg(mmr):
    return kb.add_decision_tiers(kb.make_level(mmr), mmr)


def test_knob_interpolates_and_is_flat_past_the_ends():
    table = [(1000, 1.0), (2000, 3.0)]
    assert kb.knob(table, 500) == 1.0 and kb.knob(table, 9000) == 3.0
    assert kb.knob(table, 1500) == pytest.approx(2.0)


def test_bank_line_falls_with_level_and_is_never_zero():
    for t in (360, 600, 840, 1200):
        lines = [kb.spend_threshold(m, t) for m in LEVELS]
        assert lines == sorted(lines, reverse=True), (t, lines)     # lower levels float more
        assert lines[-1] >= 300                                     # even a pro has some money unspent
    assert 1150 < kb.spend_threshold(3050, 600) < 1350
    assert kb.spend_threshold(1500, 600) > 2500


def test_extra_production_steps_with_the_bank():
    line = kb.spend_threshold(3050, 720)
    assert kb.extra_production(3050, 720, line - 1) == 0
    assert kb.extra_production(3050, 720, line + 1) == 1
    assert kb.extra_production(3050, 720, line + 401) == 2
    assert kb.extra_production(3050, 720, 50000) == 4               # capped for the level
    assert kb.extra_production(3050, 200, 50000) == 0               # the opener is left alone
    caps = [kb.extra_production(m, 900, 99999) for m in LEVELS]
    assert caps == sorted(caps) and caps[0] == 1 and caps[-1] == 6


def test_worker_goal_normal_play_is_unchanged():
    # not sitting on money: exactly the old rule, min(max, saturation, real players by this minute)
    for mmr in LEVELS:
        cfg = level_cfg(mmr)
        for t, by_time in ((400, 40), (720, 50), (900, 66)):
            for sat in (36, 52, 86):
                old = min(min(cfg["max_workers"], max(22, sat)), by_time)
                assert kb.worker_goal(mmr, t, sat, cfg["max_workers"], by_time, 0) == old


def test_worker_goal_on_a_bank():
    sat4 = 16 * 4 + 3 * 6 + 4                                       # four bases, six gases
    want = {1500: (36, 36), 2400: (44, 44), 2900: (66, 66), 3050: (66, 68), 3600: (70, 70), 4800: (75, 80), 6500: (80, 80)}
    for mmr, (lo, hi) in want.items():
        cfg = level_cfg(mmr)
        g = kb.worker_goal(mmr, 720, sat4, cfg["max_workers"], 49, 50000)
        assert lo <= g <= hi, (mmr, g)
    # never more than its bases hold: two bases, two gases
    assert kb.worker_goal(3600, 720, 16 * 2 + 6 + 4, 66, 49, 50000) == 42
    # and never before 5:00
    assert kb.worker_goal(3600, 280, sat4, 66, 30, 50000) == 30


def test_upgrade_plan_by_level():
    plan = lambda mmr, t: kb.upgrade_plan(mmr, level_cfg(mmr)["upgrade_level"], t)
    assert plan(1500, 600) == (0, 0) and plan(1500, 900) == (1, 1) and plan(1500, 3000) == (1, 1)
    assert plan(2400, 600) == (1, 0) and plan(2400, 700) == (1, 1) and plan(2400, 1100) == (2, 2)
    assert plan(3050, 300) == (1, 0)                                # what the replay bot had all game
    assert plan(3050, 460) == (1, 1) and plan(3050, 730) == (2, 2) and plan(3050, 1150) == (3, 3)
    assert plan(3600, 300) == (2, 2) and plan(3600, 850) == (3, 3)
    assert plan(4800, 0) == (3, 3) and plan(6500, 0) == (3, 3)
    for mmr in LEVELS:                                              # never goes down over a game
        seq = [plan(mmr, t) for t in range(0, 1500, 30)]
        assert seq == sorted(seq)


def test_replay_bot_would_not_have_sat_on_52_workers_and_8_buildings():
    """The numbers the 3050 bot actually had, fed to the new rules."""
    over = [s for s in REPLAY["bot"] if 640 <= s["t"] <= 960]
    assert len(over) > 30
    for s in over:
        # it had 49-54 workers on four command centers and 1,600-3,700 minerals at every sample
        assert s["min"] > kb.spend_threshold(3050, s["t"])
        assert kb.worker_goal(3050, s["t"], 16 * 4 + 3 * 6 + 4, 53, 52, s["min"]) >= 66
        assert kb.extra_production(3050, s["t"], s["min"]) >= 1
    assert max(kb.extra_production(3050, s["t"], s["min"]) for s in over) == 4
    assert kb.upgrade_plan(3050, 1, 1000) == (2, 2)


# ---- through the bot's own methods, with the game faked

def bot_on_four_bases(mmr, minerals, t=720.0):
    b = FakeBot(mmr, t=t)
    b.townhalls = FakeUnits(FakeUnit(T.HATCHERY) for _ in range(4))
    b.gas_buildings = FakeUnits(FakeUnit(T.EXTRACTOR) for _ in range(6))
    b.minerals = minerals
    return b


def test_worker_target_method():
    assert bot_on_four_bases(3050, 300).worker_target() <= 57       # as before (zerg x1.15 on the curve)
    assert 66 <= bot_on_four_bases(3050, 3000).worker_target() <= 68
    assert bot_on_four_bases(1500, 3000, t=600).worker_target() <= 36
    allin = FakeBot(3050, style="allin")
    allin.townhalls = FakeUnits(FakeUnit(T.HATCHERY) for _ in range(2))
    allin.minerals = 5000
    assert allin.worker_target() <= 40                              # an all-in keeps its cut economy
    cheeser = bot_on_four_bases(3050, 5000)
    cheeser.cheese = "pool12"
    assert cheeser.worker_target() <= 57


def test_prod_room_opens_with_the_bank_and_closes_again():
    b = bot_on_four_bases(3050, 300)
    b.structures = FakeUnits(FakeUnit(T.GATEWAY) for _ in range(8))     # the 8 the curve allows at 12:00
    assert not b.prod_room(T.GATEWAY)
    b.minerals = 3000
    assert b.prod_room(T.GATEWAY)
    b.structures = FakeUnits(FakeUnit(T.GATEWAY) for _ in range(12))    # curve + 4 is the most at this level
    assert not b.prod_room(T.GATEWAY)
    low = bot_on_four_bases(1500, 3000)
    low.structures = FakeUnits(FakeUnit(T.GATEWAY) for _ in range(6))
    assert not low.prod_room(T.GATEWAY)                                 # 3,000 is normal money for bronze at 12:00


def test_float_cap_above_the_supply_curve(monkeypatch):
    monkeypatch.setattr(kb.random, "random", lambda: 0.99)
    b = bot_on_four_bases(3050, 0)
    b.supply_used, b.supply_workers = 140, 50                       # above the 3050 supply curve at 12:00
    b.minerals, b.vespene = 900, 500                                # under the mineral "always spend" line
    assert not b.wants_army()                                       # still floats like a real player
    b.minerals, b.vespene = 800, 1500                               # 2,300: over 1.57 x 1,325, was 2.5 x
    assert b.wants_army()
    b.minerals, b.vespene = 900, 500
    b.attacking = b.closing = True
    assert b.wants_army()                                           # closing out: never holds back


def test_extra_workers_do_not_shrink_the_army_allowance(monkeypatch):
    monkeypatch.setattr(kb.random, "random", lambda: 0.99)
    b = bot_on_four_bases(3050, 600)
    b.vespene = 200
    assert kb.supply_target(3050, 720) == pytest.approx(102, abs=1)
    b.supply_used, b.supply_workers = 100, 49                       # just under the supply curve
    assert b.wants_army()
    b.supply_used, b.supply_workers = 100 + 18, 49 + 18             # same army, 18 more workers (saturating)
    assert b.wants_army()                                           # (the old rule stopped army here)
    b.supply_used = 100 + 18 + 6                                    # a bigger army than the curve: floats again
    assert not b.wants_army()


def test_upgrade_tiers_one_step_at_a_time():
    b = FakeBot(3050, t=300)
    w1, a1 = U.TERRANINFANTRYWEAPONSLEVEL1, U.TERRANINFANTRYARMORSLEVEL1
    assert b.upgrade_tiers(w1, a1) == ([w1], []) and b.upgrade_buildings() == 1
    b._t = 500
    assert b.upgrade_tiers(w1, a1) == ([w1], [a1]) and b.upgrade_buildings() == 2
    assert max(b.up_levels(ahead=60)) == 1
    b._t = 670
    assert max(b.up_levels(ahead=60)) == 2                          # armory goes down a minute early
    b._t = 800
    assert b.upgrade_tiers(w1, a1) == ([w1], [a1])                  # +2 not asked for before +1 is done
    b.pending_upgrades = {w1: 1, a1: 0.4}
    assert b.upgrade_tiers(w1, a1) == ([U.TERRANINFANTRYWEAPONSLEVEL2], [a1])
    b.pending_upgrades = {w1: 1, a1: 1, U.TERRANINFANTRYWEAPONSLEVEL2: 1, U.TERRANINFANTRYARMORSLEVEL2: 1}
    assert b.upgrade_tiers(w1, a1) == ([], [])                      # +3 only from 19:00 at this level
    for first in (U.ZERGMISSILEWEAPONSLEVEL1, U.ZERGGROUNDARMORSLEVEL1, U.PROTOSSGROUNDWEAPONSLEVEL1,
                  U.PROTOSSGROUNDARMORSLEVEL1, w1, a1):
        assert U(first.value + 1).name == first.name[:-1] + "2" and U(first.value + 2).name == first.name[:-1] + "3"
