"""Terran relocation decisions with asynchronous commands and synthetic SC2 observations."""
import asyncio
from types import SimpleNamespace

import pytest
from sc2.data import Race
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

from fakes import FakeBot, FakeUnit, FakeUnits
from kurobot import LIFTABLE


HOME = Point2((20.5, 20.5))
LAND = Point2((30.5, 30.5))


class Production(FakeUnit):
    def __init__(self, kind, tag, pos=HOME):
        super().__init__(kind, pos, tag=tag)
        self.has_add_on = self.has_reactor = self.has_techlab = False
        self.health_percentage = 1
        self.commands = []

    @property
    def add_on_position(self):
        return self.position.offset((2.5, -0.5))

    def __call__(self, ability, target=None):
        self.commands.append((ability, target))
        return True

    def build(self, addon):
        return self("build", addon)

    def train(self, unit, queue=False):
        return self("train", unit)


def setup_game(*buildings):
    bot = FakeBot(t=141)
    bot.race = bot.enemy_race = Race.Terran
    bot.cfg["micro"] = 0
    bot.supply_left = 20
    bot.structures = FakeUnits(buildings)
    bot.can_afford = lambda _: True
    bot.blocked = set()
    bot.pad_checks = []
    bot.game_data = SimpleNamespace(units={
        T.BARRACKS.value: SimpleNamespace(creation_ability=SimpleNamespace(id=A.TERRANBUILD_BARRACKS))
    })

    async def placement(ability, positions):
        if ability == A.TERRANBUILD_SUPPLYDEPOT:
            bot.pad_checks.extend(positions)
            return [p not in bot.blocked for p in positions]
        assert ability == A.TERRANBUILD_BARRACKS
        return [True] * len(positions)

    bot.client._query_building_placement_fast = placement
    return bot


async def simulate(bot, b, *, obstruct_after_landing=False):
    """Commands are queued now, observed next tick. No add-on ever attaches."""
    lifts, lands = [], []
    for bot._t in range(141, 481, 4):
        b.commands.clear()
        await bot.terran_lift_manager(LAND)
        bot.terran_addons()
        for ability, target in b.commands:
            if ability == A.LIFT_BARRACKS:
                lifts.append((bot.time, b.tag))
                b.type_id = T.BARRACKSFLYING
                bot.blocked.clear()
            elif ability == A.LAND_BARRACKS:
                lands.append(target)
                b.type_id, b.position = T.BARRACKS, target
                if obstruct_after_landing:
                    bot.blocked.add(b.add_on_position)
    return lifts, lands


def test_rejected_builds_with_clear_pad_do_not_trigger_lift():
    b = Production(T.BARRACKS, 77)
    bot = setup_game(b)
    lifts, lands = asyncio.run(simulate(bot, b))
    assert not lifts and not lands
    assert b.add_on_position in bot.pad_checks
    bot.terran_units()
    assert ("train", T.MARINE) in b.commands


def test_recheck_on_landing_and_stop_if_pad_is_clear():
    b = Production(T.BARRACKS, 77)
    bot = setup_game(b)
    bot.blocked.add(b.add_on_position)
    lifts, lands = asyncio.run(simulate(bot, b))
    assert lifts == [(153, 77)]
    assert lands == [LAND]
    # One query for landing, another before considering a second lift.
    assert bot.pad_checks.count(b.add_on_position) >= 2


def test_reoccupied_pad_eventually_falls_back_to_marines():
    b = Production(T.BARRACKS, 77)
    bot = setup_game(b)
    bot.blocked.add(b.add_on_position)
    lifts, lands = asyncio.run(simulate(bot, b, obstruct_after_landing=True))
    assert 1 <= len(lifts) == len(lands) < 5
    bot.terran_units()
    assert ("train", T.MARINE) in b.commands


@pytest.mark.parametrize("kind", [T.BARRACKS, T.FACTORY, T.STARPORT])
def test_only_obstructed_tag_lifts_and_no_competing_build(kind):
    blocked = Production(kind, 10)
    clear = Production(kind, 11, LAND)
    bot = setup_game(blocked, clear)
    bot.blocked.add(blocked.add_on_position)
    bot.addon_tries = {10: 2, 11: 2}
    asyncio.run(bot.terran_lift_manager(LAND))
    bot.terran_addons()
    assert blocked.commands == [(LIFTABLE[kind][1], None)]
    assert [a for a, _ in clear.commands] == ["build"]
    assert any("tag=10" in line for line in bot.lines)


def test_do_not_lift_attached_or_busy_or_single_try():
    a, b, c = [Production(T.BARRACKS, i) for i in range(3, 6)]
    a.has_add_on = True
    b.orders = ["training"]
    bot = setup_game(a, b, c)
    bot.addon_tries = {3: 2, 4: 2, 5: 1}
    bot.blocked.add(a.add_on_position)
    asyncio.run(bot.terran_lift_manager(LAND))
    assert not bot.pad_checks
    assert not any(u.commands for u in (a, b, c))


def test_no_repeated_lift_without_new_attempts():
    b = Production(T.BARRACKS, 77)
    bot = setup_game(b)
    bot.blocked.add(b.add_on_position)
    bot.addon_tries[b.tag] = 2
    bot.vespene = 0
    asyncio.run(bot.terran_lift_manager(LAND))
    bot.terran_units()
    assert b.commands == [(A.LIFT_BARRACKS, None)]
    bot._t += 10
    asyncio.run(bot.terran_lift_manager(LAND))
    assert len(b.commands) == len(bot.pad_checks) == 1


def test_attachment_clears_relocation_history():
    b = Production(T.BARRACKS, 77)
    bot = setup_game(b)
    bot.addon_tries[b.tag] = 2
    asyncio.run(bot.terran_lift_manager(LAND))
    b.has_add_on = True
    bot._t += 10
    asyncio.run(bot.terran_lift_manager(LAND))
    assert not bot.addon_tries.get(b.tag, 0)
    b.has_add_on = False
    bot.blocked.add(b.add_on_position)
    bot._t += 10
    bot.addon_tries[b.tag] = 2
    asyncio.run(bot.terran_lift_manager(LAND))
    assert b.commands == [(A.LIFT_BARRACKS, None)]


def test_escape_takes_priority_over_relocation():
    b = Production(T.BARRACKS, 77)
    bot = setup_game(b)
    b.health_percentage = 0.2
    bot.cfg["micro"] = 1
    enemy = FakeUnit(T.ZERGLING, HOME)
    enemy.can_attack_air = False
    bot.enemy_units = FakeUnits([enemy])
    bot.addon_tries[b.tag] = 2
    bot.blocked.add(b.add_on_position)
    asyncio.run(bot.terran_lift_manager(LAND))
    bot.terran_addons()
    assert b.commands == [(A.LIFT_BARRACKS, None)]
    assert bot.lift_reason[b.tag] == "escape"
    assert not bot.pad_checks


def test_lifted_buildings_keep_their_own_landing_spot():
    """Real game, 22 Dec 2026: two barracks were re-sent to new random spots every 5 s for 71 s."""
    a, c = Production(T.BARRACKSFLYING, 1), Production(T.BARRACKSFLYING, 2, (24.5, 20.5))
    bot = setup_game(a, c)
    for bot._t in range(141, 161, 2):
        asyncio.run(bot.terran_lift_manager(LAND))
        for b in (a, c):
            b.orders = [b.commands[-1]]             # still flying there
    assert len(a.commands) == len(c.commands) == 1
    (_, p), (_, q) = a.commands[0], c.commands[0]
    assert abs(p.x - q.x) >= 5.5 or abs(p.y - q.y) >= 3
    a.orders = []                                   # refused on arrival: tries somewhere else
    asyncio.run(bot.terran_lift_manager(LAND))
    assert len(a.commands) == 2 and a.commands[1][1] != p
