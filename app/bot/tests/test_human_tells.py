"""Things a watching player would call a bot: each failed on main before its fix (no game, fakes only)."""
import asyncio
import random
from types import SimpleNamespace as NS

import pytest
from sc2.data import Race
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as T

import kurobot
from fakes import ENEMY_MAIN, HOME, RALLY, FakeBot, FakeUnit, FakeUnits


class Worker(FakeUnit):
    @property
    def is_attacking(self):
        return bool(self.orders) and self.orders[-1][0] == "attack"

    def gather(self, target):
        self.orders.append(("gather", target))


class Units(FakeUnits):
    def find_by_tag(self, tag):
        return next((u for u in self if u.tag == tag), None)

    def of_type(self, types):
        return Units(super().of_type(types))


def enemy(kind, pos, seen=True):
    e = FakeUnit(kind, pos)
    e.is_visible, e.can_be_attacked, e.is_burrowed, e.is_revealed = True, seen, False, seen
    return e


def last(u):
    return u.orders[-1] if u.orders else None


@pytest.mark.parametrize("kind,wake", [(T.SIEGETANKSIEGED, A.UNSIEGE_UNSIEGE), (T.WIDOWMINEBURROWED, A.BURROWUP_WIDOWMINE)])
def test_dug_in_units_get_up_to_come_home(kind, wake):
    b = FakeBot()
    b.units = FakeUnits([FakeUnit(kind, (120, 120))])
    b.army_control()
    assert last(b.units[0]) == ("ability", (wake,))


def test_dug_in_units_at_the_rally_stay_put():
    b = FakeBot()
    b.units = FakeUnits([FakeUnit(T.SIEGETANKSIEGED, RALLY)])
    b.army_control()
    assert not b.units[0].orders


def scouted(t=60.0):
    b = FakeBot(t=t)
    b.workers = Units([Worker(T.DRONE, (20 + i, 20)) for i in range(8)])
    b.mineral_field = Units([FakeUnit(T.MINERALFIELD, (16, 16))])
    b.townhalls = Units([FakeUnit(T.HATCHERY, HOME)])
    return b


def test_one_worker_chases_a_scout_and_goes_back_to_mining():
    b = scouted()
    for x in (28, 25, 22, 20):              # the scout runs along the mineral line
        b.enemy_units = Units([enemy(T.PROBE, (x, 20))])
        b.army_control()
    chasers = [w for w in b.workers if w.is_attacking]
    assert len(chasers) == 1
    b.enemy_units = Units([enemy(T.PROBE, (60, 60))])       # it left: no chase across the map
    b.army_control()
    assert not any(w.is_attacking for w in b.workers)
    assert last(chasers[0])[0] == "gather"


def hit(b, times=2, kind=T.MARINE, amount=45, pos=(60, 60), stimmed=False):
    u = FakeUnit(kind, pos)
    u.has_buff = lambda _: stimmed
    u.is_structure = False
    for _ in range(times):
        asyncio.run(b.on_unit_took_damage(u, amount))


def terran(energy=60):
    b = FakeBot()
    b.race = Race.Terran
    orbital = FakeUnit(T.ORBITALCOMMAND, HOME)
    orbital.energy = energy
    b.townhalls = Units([orbital])
    return b, orbital


def test_terran_scans_what_it_cannot_see():
    b, orbital = terran()
    hit(b)
    b.scan_hidden()
    assert last(orbital) == ("ability", (A.SCANNERSWEEP_SCAN, (60, 60)))
    assert b.cloak_threat                   # and it builds detection from now on
    hit(b)
    b.scan_hidden()
    assert len(orbital.orders) == 1         # one scan at a time


def test_small_hits_count_without_stim():
    b, _ = terran()
    hit(b, 2, T.MARAUDER, 12)
    assert b.cloak_threat


def test_the_undetected_unit_itself_tells_it_nothing():
    b, orbital = terran()
    b.enemy_units = Units([enemy(T.DARKTEMPLAR, (60, 60), seen=False)])
    b.scan_hidden()
    assert not orbital.orders and not b.cloak_threat
    hit(b)
    assert b.cloak_threat


@pytest.mark.parametrize("why", ["enemy in view", "stim", "one hit", "siege tank about"])
def test_ordinary_damage_is_not_a_cloaked_attacker(why):
    b, orbital = terran()
    if why == "enemy in view":
        b.enemy_units = Units([enemy(T.ZERGLING, (62, 60))])
        hit(b)
    elif why == "stim":
        hit(b, 4, T.MARINE, 10, stimmed=True)
        hit(b, 4, T.MARAUDER, 20, stimmed=True)
    elif why == "siege tank about":
        b.seen_enemy_types.add(T.SIEGETANKSIEGED)
        hit(b, 4)
    else:
        hit(b, 1)
    b.scan_hidden()
    assert not orbital.orders and not b.cloak_threat


def test_answering_enemy_tech_has_no_cliff():
    random.seed(4)
    share = {m: sum(kurobot.KuroBot(str(m)).cfg["react"] for _ in range(300)) / 300 for m in (1500, 2900, 3600, 4300)}
    assert 0.1 < share[1500] < share[2900] < share[3600] < share[4300] == 1


def test_an_order_from_a_newer_patch_does_not_stop_production():
    """KeyError 4449 / 4438 in 4 of 5 full Protoss games of 10-13 Dec 2026."""
    from s2clientprotocol import raw_pb2 as raw
    from sc2.game_data import GameData
    from sc2.unit import UnitOrder
    b = kurobot.KuroBot("3050")
    b.game_data = GameData(NS(abilities=[], units=[], upgrades=[]))
    b.townhalls = Units()
    asyncio.run(b.on_before_start())
    order = UnitOrder.from_proto(raw.UnitOrder(ability_id=4449, target_unit_tag=7), b)
    assert order.target == 7 and order.ability.id == order.ability.exact_id == A.NULL_NULL


@pytest.mark.parametrize("raid", [350, 900, 2500, 6000])
@pytest.mark.parametrize("bank", [400, 6000])
def test_army_does_not_flip_between_attack_and_defence(raid, bank):
    """A 3084 Zerg went out and back once a second at 14:19 on 11 Dec 2026, with raiders at its base."""
    random.seed(1)
    b = FakeBot(mmr=3084, t=840)
    b.supply_used, b.minerals = 195, bank
    b.units = FakeUnits([FakeUnit(T.ROACH, (60, 60), value=100) for _ in range(45)])
    b.enemy_units = b.threats = Units([enemy(T.MARINE, (22, 22))])
    b.threats[0].value = raid
    turns, was = 0, b.attacking
    for _ in range(60):
        b._t += 0.5
        b.army_control()
        turns, was = turns + (b.attacking != was), b.attacking
    assert turns <= 3


def test_a_maxed_army_that_pulls_back_does_not_turn_straight_round():
    """Terran 3600, real game of 22 Dec 2026: "trading: back out" and "losing fight, retreating" every 1.5 s."""
    random.seed(2)
    b = FakeBot(mmr=3600, t=1176)
    b.supply_used, b.minerals = 195, 6000
    b.units = FakeUnits([FakeUnit(T.MARINE, (60, 60), value=100) for _ in range(50)])
    b.enemy_units = Units([enemy(T.MARINE, (64, 60))])
    b.enemy_units[0].value = 20000
    for _ in range(80):
        b._t += 0.75
        b.army_control()
    retreats = sum("losing fight" in line for line in b.lines)
    assert 1 <= retreats <= 8


def test_a_forced_opener_is_only_for_its_own_race(monkeypatch):
    """Real game, 23 Dec 2026: a Terran forced into "dt" built nothing all game."""
    monkeypatch.setenv("KUROBOT_FORCE_CHEESE", "dt")
    b = FakeBot()
    b.race = Race.Terran
    b.pick_cheese()
    assert b.cheese is None
