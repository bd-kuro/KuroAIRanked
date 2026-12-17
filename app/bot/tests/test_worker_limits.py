"""Bounds at the extremes of worker replacement and accepted orders."""
import itertools

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T

from fakes import FakeBot, FakeUnit, FakeUnits
from kurobot import worker_goal


def test_exhaustion_cannot_create_negative_worker_demand():
    for training, cap, t in itertools.product([20, 50, 82, 160], [30, 80], [180, 540, 1800]):
        values = [worker_goal(t, training, 80, cap, consumed) for consumed in range(201)]
        assert all(0 <= v <= cap for v in values)
        assert values == sorted(values, reverse=True) and values[-1] == 0


def test_rejected_orders_leave_budget_for_other_idle_halls():
    for race, worker in [(Race.Terran, T.SCV), (Race.Protoss, T.PROBE)]:
        for accepts in itertools.product((False, True), repeat=3):
            for slots, deficit in itertools.product(range(1, 4), repeat=2):
                b = FakeBot()
                b.race = race
                b.supply_workers, b.supply_left = 30, slots
                b.opener_active = lambda: False
                b.can_afford = lambda _: True
                b.worker_target = lambda: 30+deficit
                b.calculate_supply_cost = lambda _: 1
                b.townhalls = FakeUnits(FakeUnit(b.townhall_type) for _ in accepts)
                for hall, ok in zip(b.townhalls, accepts):
                    hall.train = lambda _, accept=ok: accept
                b.make_workers(worker)
                assert b.supply_left == slots - min(sum(accepts), deficit, slots)
