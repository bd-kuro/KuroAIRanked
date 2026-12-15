"""Pressure changes macro focus, but cannot delay emergency defense."""
import asyncio
import random

import pytest
from sc2.ids.unit_typeid import UnitTypeId as T

from fakes import FakeBot, FakeUnit


def hit(bot, u):
    asyncio.run(bot.on_unit_took_damage(u, 5))


def lapse(bot, duration):
    bot.lapses = [(bot.time, duration)]
    bot.lapse_total = duration
    bot.lapse_until = bot.time + duration


@pytest.mark.parametrize("kind", [T.SCV, T.PROBE, T.DRONE, T.NEXUS])
def test_home_hit_wakes_once_without_enemy_information(monkeypatch, kind):
    b = FakeBot(t=600)
    lapse(b, 30)
    b.base_attention = 0.6
    u = FakeUnit(kind)
    u.is_structure = kind == T.NEXUS
    b._t += 10
    draws = []
    monkeypatch.setattr(random, "uniform", lambda a, z: draws.append((a, z)) or 1.0)
    hit(b, u)
    assert b.lapsing() and b.lapse_until == 612
    b._t += 1
    hit(b, u)
    assert len(draws) == 1 and b.lapse_until == 612
    assert b.lapses == [(600, 12)] and b.lapse_total == 12
    b._t += 1
    assert not b.update_lapse() and not b.quiet_moment()


def test_alert_never_extends_lapse_and_resets_for_next_lapse():
    b = FakeBot(t=600)
    lapse(b, 5)
    b._t += 4.9
    hit(b, FakeUnit(T.DRONE))
    assert b.lapse_until == 605 and b.lapse_total == 5
    b._t = b.next_lapse_at = 650
    assert b.update_lapse() and not b.lapse_alerted
    hit(b, FakeUnit(T.SCV))
    assert b.lapse_alerted and b.lapse_until < 654


def test_army_hit_distracts_temporarily_without_free_global_alert():
    b = FakeBot(t=600)
    b.base_attention = 0.6
    lapse(b, 20)
    hit(b, FakeUnit(T.MARINE))
    assert b.lapse_until == 620
    b.update_mood()
    assert b.cfg["attention"] == pytest.approx(0.54)
    b._t += 2.5
    b.update_mood()
    assert b.cfg["attention"] == pytest.approx(0.57)
    b._t += 2.5
    b.update_mood()
    assert b.cfg["attention"] == pytest.approx(0.6)


def test_noticed_raid_does_not_double_count_distraction():
    b = FakeBot(t=600)
    b.base_attention = 0.6
    b.incident = dict(noticed=True)
    hit(b, FakeUnit(T.DRONE))
    b.update_mood()
    assert b.cfg["attention"] == pytest.approx(0.6 * (0.55 + 0.45 * 0.6))
