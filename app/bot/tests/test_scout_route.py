from unittest.mock import Mock
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2
from fakes import FakeBot, FakeUnit, FakeUnits

NAT = Point2((150, 150))
LEFT = Point2((120, 165))
RIGHT = Point2((166, 115))


def fixture():
    b = FakeBot(t=330)
    b.next_scout = 1
    b.scout_targets = [LEFT, RIGHT, b.enemy_start, NAT]
    b.is_visible = lambda p: False
    u = FakeUnit(T.MARINE)
    u.health_percentage, u.is_attacking = 1, False
    u.move = Mock()
    b.units = FakeUnits([u])
    return b, u


def test_map_rotation_does_not_change_natural():
    b, u = fixture()
    b.do_scouting()
    assert [c.args[0] for c in u.move.call_args_list] == [NAT, b.enemy_start, LEFT, b.start_location]
    assert [c.kwargs["queue"] for c in u.move.call_args_list] == [False, True, True, True]


def test_known_defenses_change_route_until_forgotten():
    b, u = fixture()
    b.scouted_sites[NAT] = T.BUNKER
    b.do_scouting()
    assert [c.args[0] for c in u.move.call_args_list] == [LEFT, b.start_location]
    assert b.scout_route() == [RIGHT]
    b.is_visible = lambda p: p == RIGHT
    assert b.scout_route() == [LEFT]
    b.scouted_sites.clear()
    assert b.scout_route()[0] == NAT


def test_confirmed_expansion_and_no_fresh_flank():
    b, _ = fixture()
    b.scouted_sites[NAT] = T.HATCHERY
    assert b.scout_route() == [LEFT]
    b.scouted_sites[LEFT] = T.SPINECRAWLER
    assert b.scout_route() == [RIGHT]
    b.is_visible = lambda p: True
    assert b.scout_route() == []


def test_defense_first_and_retry():
    b, u = fixture()
    b.threats = FakeUnits([FakeUnit(T.ZERGLING)])
    b.do_scouting()
    u.move.assert_not_called()
    b.threats.clear()
    b._t += 5
    b.do_scouting()
    assert u.move.called and b.next_scout == 2


def test_no_late_worker_sacrifice_or_endless_retry():
    b, u = fixture()
    b.units.clear()
    b.workers = FakeUnits([u])
    for dt in (0, 5, 25):
        b._t += dt
        b.do_scouting()
    u.move.assert_not_called()
    assert b.next_scout == 2


def test_no_builder_or_same_frame_conflict():
    b, u = fixture()
    b.next_scout, b._t = 0, 200
    b.scout_times[0] = 170
    u.is_idle = u.is_gathering = u.is_carrying_resource = False
    b.workers = FakeUnits([u])
    b.do_scouting()
    u.is_gathering = True
    b.unit_tags_received_action = {u.tag}
    b._t += 5
    b.do_scouting()
    u.move.assert_not_called()
    b.unit_tags_received_action.clear()
    b._t += 5
    b.do_scouting()
    assert u.move.called
