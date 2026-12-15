"""Previously scouted sites remain useful until the bot sees an empty location."""
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

from fakes import FakeBot, FakeUnit, FakeUnits


def test_workers_avoid_last_seen_enemy_site_until_rechecked():
    bot = FakeBot()
    site = Point2((60, 40))
    bot.expansion_locations_list = [site]
    bot.mineral_field = FakeUnits(FakeUnit(T.MINERALFIELD, (x, 42)) for x in range(60, 65))
    bot.scouted_sites[site] = T.BUNKER
    bot.is_visible = lambda pos: False
    bot.observe_opponent()
    assert not bot.expansion_candidates()
    assert not bot.far_minerals(site)
    bot.is_visible = lambda pos: pos == site
    bot.observe_opponent()
    assert bot.expansion_candidates() == [site]
    assert len(bot.far_minerals(site)) == 5


def test_denial_uses_distinct_scouted_bases_and_checks_vision_before_disbanding():
    bot = FakeBot()
    bot.cfg.update(deny=True, multiprong=False, harass_size=4)
    bot.harass_always = False
    army = FakeUnits(FakeUnit(T.MARINE, (50, 50)) for _ in range(12))
    front, flank = Point2((70, 70)), Point2((150, 150))
    bot.attack_target = lambda center: front
    bot.is_visible = lambda pos: pos == front
    bot.enemy_structures = FakeUnits([FakeUnit(T.NEXUS, front)])
    bot.scouted_sites = {front: T.NEXUS, flank: T.NEXUS}
    assert len(bot.run_harass(army)) == 12  # visible front must not count twice
    bot.scouted_sites[Point2((100, 100))] = T.NEXUS
    assert len(bot.run_harass(army)) == 8
    assert bot.harass_target == flank
    squad = army.tags_in(bot.harass_tags)
    for u in squad:
        u.position = Point2((141, 150))
    assert len(bot.run_harass(army)) == 8  # within 10 but no high ground vision
    assert all(u.orders[-1] == ("attack", flank) for u in squad)
    bot.is_visible = lambda pos: True
    assert len(bot.run_harass(army)) == 12
    assert bot.harass_target is None
