"""Opening production when a natural cannot be placed."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T

from kurobot import KuroBot, OPENER_RESERVE_S, OPENERS


@pytest.mark.parametrize("race,letter,hall", [
    (Race.Terran, "T", T.COMMANDCENTER),
    (Race.Protoss, "P", T.NEXUS),
])
def test_blocked_natural_releases_army_and_keeps_retrying(race, letter, hall):
    bot = SimpleNamespace(
        race=race, opener_steps=lambda: OPENERS[letter], opener_i=3,
        opener_ready=None, opener_tried=0, opener_count=lambda _: 1,
        opener_tech_ready=lambda _: True, opener_order=AsyncMock(return_value=False),
        townhall_type=hall, supply_used=20, supply_left=3, supply_workers=20,
        already_pending=lambda _: 0, townhalls=SimpleNamespace(
            ready=SimpleNamespace(amount=1, idle=[])),
        cfg={"mmr": 2500}, can_afford=lambda _: True, time_formatted="", log=lambda _: None,
    )
    for elapsed, hold in [(0, True), (6, True), (OPENER_RESERVE_S, False)]:
        bot.time = 100 + elapsed
        asyncio.run(KuroBot.run_opener(bot))
        assert bot.opener_hold is hold
    assert bot.opener_order.await_count == 2
    bot.opener_order.assert_awaited_with("hall")
    assert bot.opener_i == 3
