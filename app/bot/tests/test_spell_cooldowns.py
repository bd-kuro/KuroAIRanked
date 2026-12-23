"""Ravagers and blink stalkers must not stand idle while their ability is on cooldown, and a rage quit
decided just before 5:00 must still happen."""
import asyncio
from types import SimpleNamespace as NS

from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.ids.upgrade_id import UpgradeId as U

import kurobot
from fakes import FakeBot, FakeUnit, FakeUnits


def unit(type_id, pos, **kw):
    u = FakeUnit(type_id, pos)
    u.health_percentage, u.shield, u.ground_range, u.weapon_cooldown = 1.0, 50, 6, 0
    u.health = 100
    u.has_buff = lambda b: False
    u.target_in_range = lambda e: u.distance_to(e) <= u.ground_range
    for k, v in kw.items():
        setattr(u, k, v)
    return u


def micro(b, u, target=(50, 50)):
    return kurobot.KuroBot.micro_unit(b, u, target)


def test_ravager_attacks_while_bile_is_on_cooldown():
    b = FakeBot(mmr=4500)
    b.cfg["micro"] = 2
    rav = unit(T.RAVAGER, (10, 10))
    b.enemy_units = FakeUnits([unit(T.STALKER, (14, 10))])
    assert micro(b, rav)
    assert rav.orders[-1][0] == "ability" and rav.orders[-1][1][0] == A.EFFECT_CORROSIVEBILE
    micro(b, rav)                               # the cast was dropped by the APM limit: it tries again
    assert rav.orders[-1][1][0] == A.EFFECT_CORROSIVEBILE
    b.note_casts([NS(unit=rav, ability=A.EFFECT_CORROSIVEBILE)])
    b._t += 2                                   # bile on cooldown: no second (refused) cast
    n = len(rav.orders)
    micro(b, rav)
    assert all(o[0] != "ability" or o[1][0] != A.EFFECT_CORROSIVEBILE for o in rav.orders[n:])
    b._t += kurobot.BILE_COOLDOWN_S             # ready again
    micro(b, rav)
    assert rav.orders[-1][1][0] == A.EFFECT_CORROSIVEBILE


def test_blink_on_cooldown_walks_back_instead_of_standing():
    b = FakeBot(mmr=5000)
    b.cfg["micro"] = 3
    b.pending_upgrades[U.BLINKTECH] = 1
    s = unit(T.STALKER, (10, 10), shield=0, health_percentage=0.3)
    b.enemy_units = FakeUnits([unit(T.MARINE, (13, 10))])
    assert micro(b, s)
    assert s.orders[-1][1][0] == A.EFFECT_BLINK_STALKER
    b.note_casts([NS(unit=s, ability=A.EFFECT_BLINK_STALKER)])
    b._t += 1
    assert micro(b, s)
    assert s.orders[-1][0] == "move"


def test_rage_quit_decided_before_five_minutes_still_leaves():
    b = FakeBot(t=299.0)
    left = []

    async def leave():
        left.append(True)

    async def chat(text):
        pass

    b.client.leave = leave
    b.chat_send = chat
    b.take_sample_final = lambda: None
    b.rq = dict(chance=1.0, seen={"workers"}, leave_at=303.0, line=None, peak_workers=30,
                oops=False, oops_at=99, why="lost a pile of workers early")
    assert not asyncio.run(b.maybe_gg())
    b._t = 304.0
    assert asyncio.run(b.maybe_gg())
    assert left and b.ragequit
