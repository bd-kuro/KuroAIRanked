"""Bases, openings and cheese by league as measured. No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import json
import os
import random

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits

EXTRACT = json.load(open(os.path.join(os.path.dirname(__file__), "data", "sc2_data_extract.json")))
ANCHORS = dict(kb.LEAGUE_ANCHORS)


def third_mix(league, race, n=5000, seed=2):
    rng = random.Random(seed)
    by6 = no8 = 0
    for _ in range(n):
        u = kb.draw_macro_u("standard", rng)
        q = max(0.02, min(0.98, 1 - u + rng.uniform(-kb.BASE_NOISE, kb.BASE_NOISE)))
        third, fourth, fifth = kb.draw_base_times(ANCHORS[league], race, q, rng)
        assert fourth >= third + 60 and fifth >= fourth + 60
        by6 += third <= 360
        no8 += third > 480
    return by6 / n, no8 / n


@pytest.mark.parametrize("league", ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Master"])
@pytest.mark.parametrize("race", "TP")
def test_third_base_mix_matches_the_league(league, race, monkeypatch):
    """Macro games (third by 6:00) and two-base games (no third by 8:00), Terran and Protoss."""
    # Compare the historical distribution before modern expansion deadlines.
    monkeypatch.setattr(kb, "base_latest", lambda *_: (float("inf"),) * 3)
    by6, no8 = third_mix(league, race)
    m = EXTRACT[league]["style"]["by_race"][race]
    assert by6 == pytest.approx(m["third_by_600"] / 100, abs=0.10)
    assert no8 == pytest.approx(m["no_third_800"] / 100, abs=0.11)


def test_zerg_and_the_top_take_thirds_early():
    for league in ("Bronze", "Platinum", "Master"):
        by6, no8 = third_mix(league, "Z")
        assert by6 >= 0.65 and no8 <= 0.15
    for race in "TP":
        by6, _ = third_mix("Grandmaster", race)
        assert by6 >= 0.6


def test_deadlines_preserve_early_thirds_and_limit_late_draws(monkeypatch):
    for league, mmr in ANCHORS.items():
        for race in "TPZ":
            cap = kb.base_latest(mmr, race)[0]
            def sample():
                rng = random.Random(17)
                return [kb.draw_base_times(mmr, race, rng.random(), rng)[0] for _ in range(500)]
            actual = sample()
            with monkeypatch.context() as patch:
                patch.setattr(kb, "base_latest", lambda *_: (float("inf"),) * 3)
                raw = sample()
            assert actual == [min(t, cap) for t in raw], (league, race)


def test_historical_terran_and_protoss_thirds_are_later_than_old_fixed_times(monkeypatch):
    monkeypatch.setattr(kb, "base_latest", lambda *_: (float("inf"),) * 3)
    # the old fixed times: gold T 360 / P 400, plat T 320 / P 360, diamond T 295 / P 320, masters T 280 / P 300
    old = {"Gold": (360, 400), "Platinum": (320, 360), "Diamond": (295, 320), "Master": (280, 300)}
    for league, (t_old, p_old) in old.items():
        for race, before in (("T", t_old), ("P", p_old)):
            rng = random.Random(4)
            times = sorted(kb.draw_base_times(ANCHORS[league], race, rng.random(), rng)[0] for _ in range(3000))
            assert times[len(times) // 2] > before, (league, race)


def test_max_bases_floor_and_styles():
    assert FakeBot(1350).cfg["max_bases"] == 4                  # was 2 at 1500: 87% of real Bronze games take a 4th
    assert FakeBot(3050).cfg["max_bases"] == 5
    assert FakeBot(6500).cfg["max_bases"] >= 6
    assert FakeBot(3050, style="allin").cfg["max_bases"] == 2
    assert FakeBot(3050, style="macro").cfg["max_bases"] == 6


def test_cheese_chance_by_race():
    for league, mmr in kb.LEAGUE_ANCHORS:
        cfg = kb.add_decision_tiers(kb.make_level(mmr), mmr)
        misc = kb.LEAGUE_MISC[league]
        split = misc["cheese"] / (misc["cheese"] + misc["passive"])
        assert cfg["cheese_chance"] == pytest.approx(misc["one_base"] * split, abs=1e-6)
        for i, race in enumerate("TPZ"):
            got = kb.cheese_chance_for(cfg["cheese_chance"], mmr, race, "standard")
            assert got == pytest.approx(misc["one_base_race"][i] * split, abs=1e-6)
        assert kb.cheese_chance_for(cfg["cheese_chance"], mmr, "Z", "standard") <= 0.03
    assert kb.cheese_chance_for(0.8, 3050, "Z", "cheese") == 0.8      # a cheeser stays a cheeser


@pytest.mark.parametrize("league", ["Bronze", "Platinum", "Grandmaster"])
@pytest.mark.parametrize("race", [Race.Terran, Race.Protoss, Race.Zerg])
def test_off_standard_openings_with_the_measured_share(league, race, monkeypatch):
    monkeypatch.setenv("KUROBOT_FORCE_CHEESE", "")          # never cheese: only the opening draw
    random.seed(11)
    n, off = 1500, 0
    for _ in range(n):
        b = FakeBot(ANCHORS[league])
        b.race = race
        b.pick_cheese()
        assert b.cheese is None
        off += b.offbuild
        if b.offbuild and race != Race.Zerg:
            assert b.upgrade_plan["first"] <= kb.OFFBUILD_FIRST_UPGRADE
    want = kb.LEAGUE_OFFBUILD[league]["TPZ"[[Race.Terran, Race.Protoss, Race.Zerg].index(race)]]
    assert off / n == pytest.approx(want, abs=0.035)


def test_base_plan_drives_expansions(monkeypatch):
    b = FakeBot(3050, t=200)
    b.race = Race.Terran
    b.base_times = (400.0, 560.0, 700.0)
    monkeypatch.setattr(b, "live_bases", lambda: 2)
    assert not b.want_next_base()
    b._t = 401
    assert b.want_next_base()
    monkeypatch.setattr(b, "live_bases", lambda: 3)
    b.supply_workers = 30
    assert not b.want_next_base()
    b._t = 561
    assert b.want_next_base()
    monkeypatch.setattr(b, "live_bases", lambda: 4)
    assert not b.want_next_base()
    b.supply_workers = 64                                    # saturated four bases: takes the next one early
    assert b.want_next_base()


def test_zerg_pool_first_waits_for_the_pool(monkeypatch):
    b = FakeBot(3050, t=40)
    b.race = Race.Zerg
    b.supply_used = 17
    monkeypatch.setattr(b, "live_bases", lambda: 1)
    assert b.want_next_base()
    b.offbuild = True
    assert not b.want_next_base()
    b.structures = FakeUnits([FakeUnit(T.SPAWNINGPOOL)])
    assert b.want_next_base()


def test_base_plan_is_drawn_once_per_game():
    b = FakeBot(3050)
    b.race = Race.Protoss
    first = b.base_plan()
    assert b.base_plan() is first and len(first) == 3
    assert len({FakeBot(3050).base_q for _ in range(30)}) > 25
