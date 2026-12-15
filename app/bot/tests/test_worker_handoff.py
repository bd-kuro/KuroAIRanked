"""Transition from opening workers to the league curve, with and without a natural."""
import random
from unittest.mock import Mock

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T
from fakes import FakeUnits
from test_kurobot_expand import saving_bot


class Halls(FakeUnits):
    @property
    def ready(self):
        return FakeUnits(h for h in self if h.is_ready)


@pytest.fixture(params=[(Race.Terran, T.SCV), (Race.Protoss, T.PROBE)])
def position(request):
    state = random.getstate()
    try:
        random.seed(81)
        bot = saving_bot(t=150, minerals=900)
    finally:
        random.setstate(state)
    bot.race, worker = request.param
    bot.townhalls = Halls(bot.townhalls)
    bot.townhalls[1].is_ready = False
    for hall in bot.townhalls:
        hall.type_id = bot.townhall_type
        hall.train = Mock()
    bot.opener_over = True
    bot.early_rush = bot.distracted = False
    bot.supply_workers, bot.supply_left = 22, 10
    bot.calculate_supply_cost = lambda unit: 1 if unit == worker else 2
    bot.can_afford = lambda unit: bot.minerals >= 50
    bot.already_pending = lambda unit: int(unit == bot.townhall_type and not bot.townhalls[1].is_ready)
    bot.noticed_threats = lambda: []
    return bot, worker


@pytest.mark.parametrize("ready", [False, True])
def test_worker_order_across_handoff(position, ready):
    b, worker = position
    b.townhalls[1].is_ready = ready
    for t in (150, 165, 179, 180):
        b._t = t
        for h in b.townhalls:
            h.train.reset_mock()
        b.make_workers(worker)
        b.townhalls[0].train.assert_called_once_with(worker)
        if not ready or t == 150:
            b.townhalls[1].train.assert_not_called()


@pytest.mark.parametrize("block", [
    "early_rush", "cheese", "distracted", "busy", "pending_worker", "supply",
    "cash", "no_natural", "low_cap", "before_window", "threat", "active_opener",
])
def test_no_extra_order_when_constrained(position, block):
    b, worker = position
    if block == "busy":
        b.townhalls[0].orders = [object()]
    elif block == "pending_worker":
        b.already_pending = lambda unit: int(unit == worker)
    elif block == "supply":
        b.supply_left = 0
    elif block == "cash":
        b.minerals = 49
    elif block == "no_natural":
        b.townhalls.pop()
    elif block == "low_cap":
        b.cfg["max_workers"] = 22
    elif block == "before_window":
        b._t = 149
    elif block == "threat":
        b.noticed_threats = lambda: [object()]
    elif block == "active_opener":
        b.opener_active = lambda: True
    else:
        setattr(b, block, True)
    b.make_workers(worker)
    for h in b.townhalls:
        h.train.assert_not_called()


def test_no_overshoot_when_one_worker_short(position):
    b, worker = position
    b.townhalls[1].is_ready = True
    b._t = 180
    b.supply_workers = b.worker_target() - 1
    b.make_workers(worker)
    b.townhalls[0].train.assert_called_once_with(worker)
    b.townhalls[1].train.assert_not_called()


def test_low_draw_is_not_forced_to_23(position):
    b, worker = position
    b.cfg["mmr"], b.macro_u = 1500, 0.0
    b.make_workers(worker)
    b.townhalls[0].train.assert_not_called()


@pytest.mark.parametrize("slots", [1, 2])
def test_worker_handoff_shares_remaining_supply(position, slots):
    b, worker = position
    b.cfg["mmr"], b.macro_u = 4800, 0.5
    b._t = 174
    b.supply_left = slots
    b.townhalls[1].is_ready = True
    assert b.worker_target() >= b.supply_workers + 2
    b.make_workers(worker)
    assert sum(h.train.call_count for h in b.townhalls) == slots
