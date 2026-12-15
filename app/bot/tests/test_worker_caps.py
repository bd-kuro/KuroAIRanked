"""Bound same-frame workers by outstanding demand, supply, and available producers."""
import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T

from fakes import FakeBot, FakeUnits, FakeUnit
from kurobot import OPENER_WORKERS


@pytest.mark.parametrize("race", [Race.Protoss, Race.Terran])
@pytest.mark.parametrize("gap", [0, 1, 2, 3])
def test_opening_halls_share_target(race, gap):
    b = FakeBot()
    b.race = race
    b.townhalls = FakeUnits(FakeUnit(b.townhall_type) for _ in range(3))
    for h in b.townhalls:
        h.train = Mock(return_value=True)
    b.opener_steps = lambda: [(90, T.PYLON)]
    b.opener_i = 0
    b.opener_count = lambda step: 0
    b.supply_used, b.supply_left = 72, 10
    b.supply_workers = OPENER_WORKERS + 32 - 1 - gap
    b.already_pending = lambda unit: 1
    b.calculate_supply_cost = lambda unit: 1
    b.can_afford = lambda unit: True
    asyncio.run(b.run_opener())
    assert sum(h.train.call_count for h in b.townhalls) == gap


class Structures(FakeUnits):
    def __or__(self, other):
        return list(self) + list(other)


@pytest.mark.parametrize("gap,slots,used,cash,expected", [
    (1, 8, 45, 400, 1), (3, 1, 45, 400, 1), (4, 8, 59, 400, 3),
    (4, 8, 60, 400, 2), (4, 8, 55, 50, 1), (0, 5, 55, 400, 0)])
def test_drone_batch_uses_actual_library_train(gap, slots, used, cash, expected):
    b = FakeBot()
    b.structures = Structures()
    b.larva = FakeUnits(FakeUnit(T.LARVA, tag=i) for i in range(1, 5))
    b.unit_tags_received_action = {1}  # an overlord was already ordered
    b.reactor_tags = set()
    b.tech_requirement_progress = lambda unit: 1
    b.unit_command_uses_self_do = False
    sent = []

    def order(tag, unit):
        assert unit == T.DRONE
        b.unit_tags_received_action.add(tag)
        b.minerals -= 50
        sent.append(tag)
        return True

    for larva in b.larva:
        larva.build_progress = 1
        larva.add_on_tag = 0
        larva.train = lambda unit, tag=larva.tag: order(tag, unit)
    b.supply_used, b.supply_left, b.minerals = used, slots, cash
    b.can_afford = lambda unit: unit == T.DRONE and b.minerals >= 50 and b.supply_left > 0
    b.build_supply = AsyncMock()
    b.already_pending = lambda unit: int(unit == T.DRONE)
    b.worker_target = lambda: b.supply_workers + 1 + gap
    b.want_next_base = b.wants_army = lambda: False
    b.offbuild = False
    b.upgrade_buildings = lambda: 0
    asyncio.run(b.zerg_macro())
    assert sent == list(range(2, 2 + expected))
    assert (b.supply_used, b.supply_left) == (used + expected, slots - expected)
