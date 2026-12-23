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


# ---- saving for the next base (SAVE_FOR_BASE; passes 2-3: 4800 bots stuck on two bases) ----
import random                                                            # noqa: E402

import pytest                                                            # noqa: E402
from sc2.data import Race                                                # noqa: E402


def saving_bot(mmr=4800, t=400.0, third=360.0, minerals=0):
    b = map_bot()
    b.cfg["mmr"] = mmr
    b._t = t
    b.race = Race.Protoss
    b.base_times = (third, third + 240, third + 420)
    b.minerals = minerals
    b.supply_workers = 30                               # (not saturated: the fourth waits for its time)
    b.orders = []

    async def build(building, near, **kw):
        if b.minerals < kb.TOWNHALL_COST[b.race]:
            return False
        b.minerals -= kb.TOWNHALL_COST[b.race]          # as the library's subtract_cost does
        b.orders.append((building, near))
        return True
    b.build = build
    b.can_afford = lambda item: b.minerals >= kb.TOWNHALL_COST[b.race]
    return b


def test_holds_the_town_halls_cost_once_the_third_is_due():
    b = saving_bot(minerals=250, t=300.0)
    assert b.hold_minerals() == 0 and b.minerals == 250          # not due yet: spends freely
    b.release_minerals(0)
    b._t = 361.0
    assert b.hold_minerals() == 250 and b.minerals == 0          # due: army and buildings see nothing
    assert any("saving for base 3" in ln for ln in b.lines)
    asyncio.run(b.expand())
    assert not b.orders and b.minerals == 0                      # 250 is not a nexus yet
    b.release_minerals(250)
    assert b.minerals == 250
    b.minerals = 420
    held = b.hold_minerals()
    assert held == 400 and b.minerals == 20                      # only what is past the cost can be spent
    asyncio.run(b.expand())
    assert b.orders and b.orders[0][1] == Point2((60, 40))       # the held money placed the third
    b.release_minerals(held)
    assert b.minerals == 20                                      # (the order took the 400)


def test_keeps_the_cost_while_the_builder_walks_and_lets_go_when_the_hall_is_down():
    b = saving_bot(minerals=450, t=400.0)
    held = b.hold_minerals()
    asyncio.run(b.expand())
    b.release_minerals(held)
    assert b.exp_order and b.exp_ordered
    b.minerals = 430                                             # next step: the game has not taken it yet
    b._t += 5
    assert b.hold_minerals() == 400 and b.minerals == 30
    b.release_minerals(400)
    b.townhalls = FakeUnits(list(b.townhalls) + [FakeUnit(T.NEXUS, (60, 41))])   # placed
    b.minerals = 30
    b._t += 5
    assert b.hold_minerals() == 0 and b.exp_order is None


def test_an_army_that_spends_everything_still_gets_its_third_on_time():
    """Pass 2/3's failure: every mineral into army from 6:00. Income 1,000 a minute (two bases), a macro
    look every 0.5 s that spends whatever it is allowed to on 100-mineral units."""
    def third_at(save):
        random.seed(3)
        b = saving_bot(minerals=0, t=300.0, third=330.0)
        old = kb.SAVE_FOR_BASE
        kb.SAVE_FOR_BASE = old if save else [(0, 0.0)]
        try:
            while b._t < 600 and not b.orders:
                b._t += 0.5
                b.minerals += 1000 / 120
                held = b.hold_minerals()
                asyncio.run(b.expand())
                b.minerals -= (b.minerals // 100) * 100          # the army takes the rest
                b.release_minerals(held)
        finally:
            kb.SAVE_FOR_BASE = old
        return b._t if b.orders else None
    assert third_at(save=False) is None                         # never: the old behaviour
    t = third_at(save=True)
    assert t is not None and t <= 330 + 400 / (1000 / 60) + 2     # as soon as 400 can be saved


def test_does_not_save_while_its_bases_are_attacked_or_without_a_free_spot():
    b = saving_bot(minerals=200, t=400.0)
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22), value=400)])
    assert b.base_reserve() == 0
    b.threats = FakeUnits()
    b.enemy_structures = FakeUnits(list(b.enemy_structures) + [FakeUnit(T.PYLON, (61, 41)), FakeUnit(T.PYLON, (81, 61))])
    assert b.base_reserve() == 0                                 # nowhere to put it
    b.enemy_structures = FakeUnits([FakeUnit(T.NEXUS, (150, 150))])
    assert b.base_reserve() == 400


def test_saving_gives_up_for_a_while_then_tries_again():
    b = saving_bot(minerals=0, t=400.0)
    assert b.saving_for_base()
    b._t += kb.SAVE_MAX_S + 1
    assert not b.saving_for_base()
    b._t += kb.SAVE_PAUSE_S - 2
    assert not b.saving_for_base()
    b._t += 3
    assert b.saving_for_base()


@pytest.mark.parametrize("mmr", [1500, 2920, 4800])
def test_low_ranks_forget_to_save_more_often(mmr):
    random.seed(9)
    waits = []
    for _ in range(300):
        b = saving_bot(mmr=mmr, minerals=0, t=360.0, third=360.0)
        while not b.saving_for_base() and b._t < 1000:
            b._t += 1.0
        waits.append(b._t - 360)
    mean = sum(waits) / len(waits)
    p = kb.knob(kb.SAVE_FOR_BASE, mmr)
    assert mean == pytest.approx(kb.SAVE_RELOOK_S * (1 - p) / p, abs=6)
    if mmr >= 4600:
        assert max(waits) <= 1.0                                 # Master+: on time, every game


def test_no_saving_for_the_natural_all_ins_or_at_the_most_bases():
    b = saving_bot(minerals=0, t=400.0)
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS, (20, 20))])
    assert not b.saving_for_base()                               # the opening natural is the build's business
    b = saving_bot(minerals=0, t=400.0)
    b.cfg["max_bases"] = 2
    assert not b.saving_for_base()
    b = saving_bot(minerals=0, t=400.0)
    b.cheese = "proxy_gates"
    assert b.base_reserve() == 0


def test_worker_target_counts_the_base_being_built_and_not_the_mined_out_ones():
    b = saving_bot(t=420.0)
    b.macro_u = 1.0
    b.cfg["max_workers"] = 99
    two = b.mineral_slots()
    assert two == 32
    b.townhalls = FakeUnits(list(b.townhalls) + [FakeUnit(T.NEXUS, (60, 40))])     # third building
    assert b.mineral_slots() == 48
    b.mineral_field = FakeUnits(m for m in b.mineral_field if m.distance_to(Point2((20, 20))) > 12)   # main mined out
    assert b.mineral_slots() == 32


# ---- pass 5: base cap by level, fourth base on real saturation, no saving with idle production ----

def test_town_halls_capped_by_level_mined_out_ones_included():
    b = saving_bot(t=900.0)
    b.cfg["max_bases"] = 3
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS, p) for p in ((20, 20), (40, 30))])
    assert b.hall_room()
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS, p) for p in ((20, 20), (40, 30), (60, 40))])
    assert not b.hall_room()                                     # three live bases: the level's most
    b.mineral_field = FakeUnits(m for m in b.mineral_field if m.distance_to(Point2((20, 20))) > 12)
    assert b.live_bases() == 2 and b.hall_room()                 # the main mined out: one more allowed
    b.townhalls = FakeUnits(list(b.townhalls) + [FakeUnit(T.NEXUS, (80, 60))])
    assert not b.hall_room()                                     # 4 town halls = 3 + MAX_HALLS_EXTRA
    b.supply_used, b.minerals = 198, 5000
    assert not b.hall_room()                                     # no extra base on a maxed bank any more


def test_fourth_base_early_only_when_minerals_and_gas_are_full():
    b = saving_bot(t=420.0, third=300.0)                         # fourth drawn at 540
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS, p) for p in ((20, 20), (40, 30), (60, 40))])
    b.gas_buildings = FakeUnits(FakeUnit(T.ASSIMILATOR) for _ in range(6))
    b.supply_workers = 50                                        # 48 + 18 = 66 to be full
    assert not b.want_next_base()
    b.supply_workers = 66
    assert b.want_next_base()
    b.supply_workers = 50
    b._t = 541
    assert b.want_next_base()


def test_no_saving_while_production_idles_and_the_army_is_short(monkeypatch):
    """Pass 4, 3000 PvAI: three gateways idle 4:00-6:20 and 5 army units at 5:00 while it saved."""
    b = saving_bot(mmr=3050, minerals=100, t=400.0)
    b.supply_used, b.supply_workers = 46, 42
    gate = FakeUnit(T.GATEWAY, (25, 25))
    gate.is_idle = True
    b.structures = FakeUnits([gate])
    assert b.army_short() and b.idle_production()
    assert b.base_reserve() == 0
    b.supply_used = 46 + 40                                      # army where its level should be
    assert not b.army_short()
    assert b.base_reserve() == 400
    gate.is_idle = False
    b.supply_used = 46
    assert not b.idle_production() and b.base_reserve() == 400   # busy production: it can save


def test_a_new_spot_is_not_failed_before_a_worker_was_sent():
    """Real game, 22 Dec 2026: 6 of 13 "did not go down" spots never had a town hall order."""
    b = map_bot()
    b.minerals = 1000
    b.can_afford = lambda _: True
    b.want_next_base = lambda: True
    b.order_times[b.townhall_type] = b.time - 4         # the previous spot's last try
    asyncio.run(b.expand())
    assert getattr(b, "exp_order", None) is None        # no clock running yet


def test_a_base_behind_a_shut_gate_waits_until_there_is_a_way():
    """TorchesLE, 22 Dec 2026: 63 of 63 refused town halls were CouldntReachTarget, most before the gates open."""
    b = map_bot()
    b.workers = FakeUnits([FakeUnit(T.PROBE, (22, 20))])
    shut = {Point2((60, 40))}

    async def path(a, spot):
        return None if spot in shut else a.distance_to(spot)
    b.client.query_pathing = path
    assert asyncio.run(b.pick_expansion()) == Point2((80, 60))      # the next one it can walk to
    shut.add(Point2((80, 60)))
    b.exp_path.clear()
    assert asyncio.run(b.pick_expansion()) is None
    assert b.expansion_candidates() == []                           # so it does not save up for one either
    shut.clear()
    b._t += kb.EXPAND_PATH_RECHECK_S
    assert asyncio.run(b.pick_expansion()) == Point2((60, 40))
