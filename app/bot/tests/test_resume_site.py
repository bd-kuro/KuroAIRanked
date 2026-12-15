"""Recover abandoned Terran structures without stealing active workers."""
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.data import Race
import pytest
from fakes import FakeBot, FakeUnit, FakeUnits


def setup_case():
    bot = FakeBot(t=100)
    bot.race = Race.Terran
    bot.cfg["attention"] = 1
    bot.unit_tags_received_action = set()
    bot.structures.not_ready = FakeUnits()
    for x in (5, 8):
        s = FakeUnit(T.FACTORY, (x, 5))
        s.build_progress = .32
        bot.structures.not_ready.append(s)
    for x in (3, 15):
        w = FakeUnit(T.SCV, (x, 5))
        w.is_idle = w.is_carrying_resource = w.is_constructing_scv = False
        w.is_gathering = True
        w.order_target = None
        def smart(s, worker=w):
            worker.orders.append(s.tag)
            return True
        w.smart = smart
        bot.workers.append(w)
    bot.resume_abandoned_buildings()
    bot._t += 5
    return bot


def test_do_not_order_one_worker_to_two_stalled_sites():
    b = setup_case()
    b.resume_abandoned_buildings()
    assert [w.orders for w in b.workers] == [[s.tag] for s in b.structures.not_ready]


@pytest.mark.parametrize("role", ["carrying", "moving", "constructing", "scout", "proxy", "busy", "queued"])
def test_protect_committed_worker(role):
    b = setup_case()
    w = b.workers[0]
    site = b.structures.not_ready.pop()
    if role == "carrying":
        w.is_carrying_resource = True
    elif role == "moving":
        w.is_gathering = False
    elif role == "constructing":
        w.is_constructing_scv = True
    elif role == "busy":
        b.unit_tags_received_action.add(w.tag)
    elif role == "proxy":
        b.cheese_worker = w.tag
    elif role == "queued":
        w.orders = ["mine", "build"]
    else:
        b.scout_tag, b.scout_until = w.tag, b.time + 20
    b.resume_abandoned_buildings()
    assert b.workers[1].orders == [b.structures.not_ready[0].tag]
    assert not any(isinstance(tag, int) for tag in w.orders)


def test_follow_progress_and_wait_for_inbound_builder():
    b = setup_case()
    site = b.structures.not_ready.pop()
    s = b.structures.not_ready[0]
    s.build_progress += .01
    b.resume_abandoned_buildings()
    assert not any(w.orders for w in b.workers)
    b._t += 5
    worker = b.workers[1]
    worker.order_target = s.tag
    worker.is_gathering = False
    b.resume_abandoned_buildings()
    assert not any(w.orders for w in b.workers)
    b.workers.remove(worker)
    b.resume_abandoned_buildings()
    assert b.workers.first.orders == [s.tag]


def test_danger_then_clear():
    b = setup_case()
    e = FakeUnit(T.MARINE, (8, 4))
    e.can_attack_ground = True
    b.enemy_units.append(e)
    b.resume_abandoned_buildings()
    assert not any(w.orders for w in b.workers)
    b.enemy_units.clear()
    b.resume_abandoned_buildings()
    assert all(w.orders for w in b.workers)


@pytest.mark.parametrize("kind", [T.BARRACKSREACTOR, T.FACTORYTECHLAB, T.ORBITALCOMMAND])
def test_ignore_non_scv_tasks(kind):
    b = setup_case()
    for s in b.structures.not_ready:
        s.type_id = kind
    b.resume_abandoned_buildings()
    assert not any(w.orders for w in b.workers)
