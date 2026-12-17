"""Strength is independent of ladder rating and other players' personality draws."""
import asyncio
import random
from types import SimpleNamespace

import pytest
from sc2.data import Race

from kurobot import KuroBot, NAMED_MMR, UPGRADE_GAPS


@pytest.fixture(autouse=True)
def preserve_rng():
    previous = random.getstate()
    yield
    random.setstate(previous)


@pytest.mark.parametrize("race", [Race.Terran, Race.Protoss, Race.Zerg])
def test_strength_and_macro_invariants(race):
    for rating in range(1000, 8200, 113):
        random.seed(rating)
        profile = dict(morningstar=True, style="cheese", gg="ragequit", panic=1.)
        bot = KuroBot(rating, profile)
        bot.race = race
        bot.state = SimpleNamespace(game_loop=45)
        assert profile["style"] == "cheese"
        assert bot.cfg["mmr"] == NAMED_MMR["pro"]
        assert bot.macro_u == bot.hands_u == 1.
        assert all(bot.cfg[k] for k in ("scout", "regroup", "multiprong", "deny", "react"))
        assert bot.scout_times[0] < bot.next_poke_at < bot.scout_times[1]
        bot.tilt = 1.
        bot.update_mood()
        assert bot.tilt == 0 and bot.cfg["attention"] == 1.
        assert not bot.update_lapse()
        bot.pick_cheese()
        assert bot.cheese_picked and not bot.cheese and not bot.offbuild
        plan = bot.upgrade_plan
        assert plan["lvl2"] >= plan["first"] + UPGRADE_GAPS[0]
        assert plan["pair2"] >= plan["pair1"] + UPGRADE_GAPS[0]
        assert plan["lvl3"] >= plan["lvl2"] + UPGRADE_GAPS[1]
        bot.opener_hold = True
        bot.opener_active = lambda: True
        assert not bot.wants_army()
        bot.opener_hold = False
        assert bot.wants_army()


@pytest.mark.parametrize("value", [False, None, 1, "true", "False", {}, []])
def test_strict_activation_and_no_shared_mutation(value):
    random.seed(42)
    original = KuroBot("pro")
    KuroBot("pro", {"morningstar": True})
    random.seed(42)
    ordinary = KuroBot("pro", {"morningstar": value})
    assert original.cfg == ordinary.cfg
    assert original.upgrade_plan == ordinary.upgrade_plan
    assert original.macro_u == ordinary.macro_u
    assert "morningstar" not in ordinary.cfg


def test_no_filler_actions():
    bot = KuroBot(1900, {"morningstar": True})
    asyncio.run(bot.invisible_actions())
    assert not hasattr(bot, "hands_t")
