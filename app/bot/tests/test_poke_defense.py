"""Ground poke decisions using current vision only."""
import pytest
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

from fakes import FakeBot, FakeUnit, FakeUnits, ENEMY_NATURAL, ENEMY_MAIN


def approach():
    b = FakeBot(3700, t=400)
    b.scout_targets = [Point2(ENEMY_MAIN), Point2(ENEMY_NATURAL), Point2((120, 160))]
    b.army(8, ENEMY_NATURAL)
    b.poke_tags = set(u.tag for u in b.units[:3])
    b.poke_target = Point2(ENEMY_NATURAL)
    b.poke_start, b.poke_until = 3, 435
    return b


def test_disengages_and_prefers_another_base_temporarily(monkeypatch):
    b = approach()
    b.enemy_structures = FakeUnits([FakeUnit(T.PLANETARYFORTRESS, ENEMY_NATURAL)])
    assert b.run_poke(b.units).amount == 8
    assert not b.poke_tags and not b.units[0].orders
    b.enemy_structures.clear()
    monkeypatch.setattr("random.choice", lambda xs: xs[0])
    b.next_poke_at = b._t = 425
    b.run_poke(b.units)
    assert b.poke_target == b.scout_targets[2]
    b.poke_tags.clear()
    b.next_poke_at = b._t = 600
    b.run_poke(b.units)
    assert b.poke_target == b.scout_targets[1]


@pytest.mark.parametrize("case", ["unfinished", "battery", "air", "far", "snapshot", "unpowered", "weak"])
def test_does_not_flee_inert_or_weak_defenses(case):
    b = approach()
    d = FakeUnit(T.PLANETARYFORTRESS, ENEMY_NATURAL)
    if case == "unfinished":
        d.is_ready = False
    elif case == "battery":
        d.type_id = T.SHIELDBATTERY
    elif case == "air":
        for u in b.units:
            u.is_flying = True
    elif case == "far":
        d.position = Point2(ENEMY_MAIN)
    elif case == "snapshot":
        d.is_snapshot = True
    else:
        d.type_id = T.PHOTONCANNON
        d.is_powered = case != "unpowered"
    b.enemy_structures = FakeUnits([d] * (4 if case in ("battery","unpowered") else 1))
    assert b.run_poke(b.units).amount == 5
    assert b.poke_tags


def test_marginal_fight_with_armed_defenses():
    b = approach()
    b.enemy(4, ENEMY_NATURAL)
    b.enemy_structures = FakeUnits([FakeUnit(T.SPINECRAWLER, ENEMY_NATURAL)])
    assert b.run_poke(b.units).amount == 8
