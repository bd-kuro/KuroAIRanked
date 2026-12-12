"""Expansion spots and long-distance mining (headless runs: bots stuck on one or two bases, one on a
mined-out base for 8 minutes). No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import asyncio

from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits


def minerals_at(spot, n=8):
    return [FakeUnit(T.MINERALFIELD, (spot[0] + i % 4, spot[1] + i // 4)) for i in range(n)]


def map_bot():
    b = FakeBot(4800, t=400)
    spots = [(20, 20), (40, 30), (60, 40), (80, 60), (150, 150)]   # main, natural, third, fourth, enemy main
    b.expansion_locations_list = [Point2(p) for p in spots]
    b.mineral_field = FakeUnits(sum((minerals_at(p) for p in spots), []))
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS, (20, 20)), FakeUnit(T.NEXUS, (40, 30))])
    b.enemy_structures = FakeUnits([FakeUnit(T.NEXUS, (150, 150))])
    return b


def test_candidates_skip_own_enemy_and_mined_out_bases():
    b = map_bot()
    assert b.expansion_candidates() == [Point2((60, 40)), Point2((80, 60))]
    b.enemy_structures = FakeUnits(list(b.enemy_structures) + [FakeUnit(T.PYLON, (62, 42))])   # the enemy holds our third
    assert b.expansion_candidates() == [Point2((80, 60))]
    b.mineral_field = FakeUnits(m for m in b.mineral_field if m.distance_to(Point2((80, 60))) > 12)  # fourth mined out
    assert b.expansion_candidates() == []


def test_pick_expansion_closest_by_ground_and_asks_the_path_once():
    b = map_bot()
    assert asyncio.run(b.pick_expansion()) == Point2((60, 40))
    calls = b.path_calls
    asyncio.run(b.pick_expansion())
    assert b.path_calls == calls                 # cached


def test_a_failed_spot_is_skipped_for_a_while():
    b = map_bot()
    b.exp_order = (Point2((60, 40)), b.time)
    b._t += kb.EXPAND_FAIL_S - 1
    b.check_expansion_order()
    assert b.exp_order is not None
    b._t += 2
    b.check_expansion_order()
    assert b.exp_order is None and any("did not go down" in line for line in b.lines)
    assert asyncio.run(b.pick_expansion()) == Point2((80, 60))
    b._t += kb.EXPAND_RETRY_S
    assert asyncio.run(b.pick_expansion()) == Point2((60, 40))


def test_a_town_hall_that_went_down_clears_the_order():
    b = map_bot()
    b.exp_order = (Point2((60, 40)), b.time)
    b.townhalls = FakeUnits(list(b.townhalls) + [FakeUnit(T.NEXUS, (60, 41))])
    b._t += 60
    b.check_expansion_order()
    assert b.exp_order is None and not getattr(b, "exp_failed", {})


def test_far_minerals_avoid_known_enemy_buildings():
    b = map_bot()
    far = b.far_minerals(Point2((140, 140)))
    assert far.first.distance_to(Point2((150, 150))) > kb.EXPAND_ENEMY_CLEAR   # not the enemy's main line
    assert far.first.distance_to(Point2((80, 60))) < 6
