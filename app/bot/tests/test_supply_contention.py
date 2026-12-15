"""Production facilities and workers draw from one same-step supply budget."""
import asyncio

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T

from fakes import FakeUnits
from test_terran_relocation import Production, setup_game


@pytest.mark.parametrize("race", [Race.Terran, Race.Protoss])
@pytest.mark.parametrize("slots", [1, 2, 3, 5])
@pytest.mark.parametrize("minerals", [50, 150, 500])
def test_shared_slots(race, slots, minerals):
    terran = race == Race.Terran
    worker = T.SCV if terran else T.PROBE
    unit = T.MARINE if terran else T.STALKER
    producer = T.BARRACKS if terran else T.GATEWAY
    buildings = [Production(producer, j) for j in (11, 12)]
    for b in buildings:
        b.has_add_on = b.has_reactor = terran
    bot = setup_game(*buildings, Production(T.CYBERNETICSCORE, 13))
    bot.race = race
    bot.minerals, bot.vespene, bot.supply_left = minerals, 300, slots
    bot.opener_active = bot.gas_banked = bot.army_short = lambda: False
    bot.worker_target = lambda: bot.supply_workers + 1
    hall = Production(bot.townhall_type, 10)
    bot.townhalls = FakeUnits([hall])
    cost = {worker: 50, unit: 50 if terran else 125}
    supply = {worker: 1, unit: 1 if terran else 2}
    bot.calculate_supply_cost = supply.__getitem__
    bot.can_afford = lambda u: u in cost and bot.minerals >= cost[u] and bot.supply_left >= supply[u]
    sent = []

    # Unit.train deducts minerals immediately, unlike warp_in it doesn't deduct supply.
    def train(u, queue=False):
        sent.append(u)
        bot.minerals -= cost[u]
        return True

    for b in [hall, *buildings]:
        b.train = train
    bot.make_workers(worker)
    if terran:
        bot.terran_units()
    else:
        asyncio.run(bot.protoss_units())
    army_count = min(4 if terran else 2, (minerals - 50) // cost[unit], (slots - 1) // supply[unit])
    assert sent == [worker] + [unit] * army_count


@pytest.mark.parametrize("accepted, library_reserves", [(False, False), (True, True), (True, False)])
def test_reserve_once(accepted, library_reserves):
    barracks = Production(T.BARRACKS, 21)
    bot = setup_game(barracks)
    bot.supply_used = 18
    bot.supply_left = 2
    bot.calculate_supply_cost = lambda u: 1

    def train(u):
        if library_reserves:
            bot.supply_used += 1
            bot.supply_left -= 1
        return accepted

    barracks.train = train
    bot.train_at(barracks, T.MARINE)
    assert (bot.supply_used, bot.supply_left) == (18 + accepted, 2 - accepted)
