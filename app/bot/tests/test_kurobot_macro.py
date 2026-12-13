"""Macro targets drawn inside the league's real range, the one bank rule, workers, production.
No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import asyncio
import json
import os
import random
import statistics

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.ids.upgrade_id import UpgradeId as U

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits

HERE = os.path.dirname(__file__)
REPLAY = json.load(open(os.path.join(HERE, "data", "replay_3050_terran.json")))
EXTRACT = json.load(open(os.path.join(HERE, "data", "sc2_data_extract.json")))
ANCHORS = dict(kb.LEAGUE_ANCHORS)


def test_league_data_block_matches_the_data_lane_numbers():
    """The block in kurobot.py is exactly what tools/league_tables.py makes from the lane's extract."""
    import subprocess
    import sys
    tool = os.path.join(HERE, "..", "tools", "league_tables.py")
    made = subprocess.run([sys.executable, tool, os.path.join(HERE, "data", "sc2_data_extract.json")],
                          capture_output=True, text=True, check=True).stdout.strip()
    src = open(kb.__file__).read()
    a = src.index("# --- BEGIN LEAGUE DATA")
    b = src.index("# --- END LEAGUE DATA ---") + len("# --- END LEAGUE DATA ---")
    assert src[a:b] == made
    # and a few numbers straight from the lane's report
    assert kb.LEAGUE_MACRO["Platinum"]["T"][10][:2] == (84, 132)                 # Platinum Terran supply 10:00
    assert EXTRACT["Platinum"]["macro_by_race"]["T"]["10"]["supply_med"] == 112
    assert kb.LEAGUE_CLOSING["Diamond"][:2] == (0.566, 0.748)
    assert kb.LEAGUE_UPGRADES["Bronze"][0] == 0.223


def test_league_weights():
    assert kb.league_weights(1000) == [("Bronze", 1.0)]
    assert kb.league_weights(9000) == [("Pro", 1.0)]
    w = dict(kb.league_weights(3300))
    assert set(w) == {"Platinum", "Diamond"} and abs(sum(w.values()) - 1) < 1e-9
    assert dict(kb.league_weights(ANCHORS["Gold"]))["Gold"] == pytest.approx(1.0)


@pytest.mark.parametrize("league", [name for name, _ in kb.LEAGUE_ANCHORS])
@pytest.mark.parametrize("race", "TPZ")
def test_targets_span_the_leagues_p25_to_p75(league, race):
    mmr = ANCHORS[league]
    for minute in (6, 10, 15):
        s25, s75, w25, w75, pm = kb.macro_row(league, race, minute * 60)
        lo, hi = kb.macro_targets(mmr, race, minute * 60, 0.0), kb.macro_targets(mmr, race, minute * 60, 1.0)
        assert lo[0] == pytest.approx(s25) and hi[0] == pytest.approx(s75)
        assert lo[1] == pytest.approx(w25) and hi[1] == pytest.approx(w75)
        assert lo[2] == pytest.approx(pm - kb.PROD_SPREAD / 2) and hi[2] == pytest.approx(pm + kb.PROD_SPREAD / 2)
        # the raw (non-monotone) rows bound them
        raw = kb.LEAGUE_MACRO[league][race][minute]
        assert s25 >= raw[0] and s75 >= raw[1]
    # never shrinks over a game
    seq = [kb.macro_targets(mmr, race, t, 0.5) for t in range(180, 1500, 30)]
    for col in range(3):
        assert [x[col] for x in seq] == sorted(x[col] for x in seq)


def test_platinum_terran_middle_draw_is_near_the_real_median():
    sup, wrk, prod = kb.macro_targets(ANCHORS["Platinum"], "T", 600, 0.5)
    assert 100 <= sup <= 115                      # real median 112 (the old curve: 91 at 3050)
    assert 55 <= wrk <= 62                        # real median 58 SCVs trained
    assert 6.5 <= prod <= 8                       # real mean 7.2


def test_macro_draw():
    rng = random.Random(1)
    us = [kb.draw_macro_u("standard", rng) for _ in range(4000)]
    assert min(us) >= 0 and max(us) <= 1
    assert statistics.mean(us) == pytest.approx(0.5, abs=0.02)
    assert sum(1 for x in us if x < 0.25) / len(us) == pytest.approx(0.25, abs=0.03)    # the whole range, evenly
    assert statistics.mean(kb.draw_macro_u("macro", rng) for _ in range(2000)) == pytest.approx(0.68, abs=0.03)
    assert statistics.mean(kb.draw_macro_u("allin", rng) for _ in range(2000)) == pytest.approx(0.32, abs=0.03)
    b1, b2 = FakeBot(3050), FakeBot(3050)
    assert 0 <= b1.macro_u <= 1 and (b1.macro_u != b2.macro_u)     # drawn per game


def test_worker_goal():
    assert kb.worker_goal(300, 40, 86, 80) == 40                 # no losses counted yet
    assert kb.worker_goal(720, 70, 86, 80) == int(70 * 0.88)     # 12% dead by 12:00 (E)
    assert kb.worker_goal(720, 70, 38, 80) == 38                 # not more than two bases hold
    assert kb.worker_goal(720, 99, 120, 68) == 68                # league cap
    assert kb.worker_goal(720, 90, 120, 90, consumed=14) == int(90 * 0.88 - 14)   # zerg drones in buildings


def test_bank_rule():
    trig = [kb.bank_trigger(ANCHORS[lg]) for lg, _ in kb.LEAGUE_ANCHORS]
    assert [x[0] for x in trig] == sorted((x[0] for x in trig), reverse=True)     # lower leagues float more
    assert trig[0] == (1200, 60) and trig[3] == (650, 30) and trig[-1] == (250, 5)
    since, banked = kb.bank_state(None, 600, 700, 650, 30)
    assert since == 600 and not banked
    since, banked = kb.bank_state(since, 629, 900, 650, 30)
    assert not banked
    since, banked = kb.bank_state(since, 631, 900, 650, 30)
    assert banked
    assert kb.bank_state(since, 640, 600, 650, 30) == (None, False)              # spent it: starts over
    for mmr in (1500, 3050, 6500):
        assert kb.float_ceiling(mmr, 720) == pytest.approx(1.5 * kb.curve_at(kb.FLOAT_CURVES, mmr, 720, grow=150))


# ---- through the bot's own methods, with the game faked

def bot_on_four_bases(mmr, minerals, t=720.0, race=Race.Terran, u=0.5):
    b = FakeBot(mmr, t=t)
    b.race = race
    b.macro_u = u
    th = {Race.Terran: T.COMMANDCENTER, Race.Zerg: T.HATCHERY, Race.Protoss: T.NEXUS}[race]
    b.townhalls = FakeUnits(FakeUnit(th) for _ in range(4))
    b.gas_buildings = FakeUnits(FakeUnit(T.REFINERY) for _ in range(6))
    b.minerals = minerals
    return b


def test_worker_target_method():
    terran = bot_on_four_bases(3050, 300)
    assert 57 <= terran.worker_target() <= 62               # Organost had 49 at 12:00
    assert bot_on_four_bases(3050, 300, u=1.0).worker_target() >= 62
    assert bot_on_four_bases(3050, 300, u=0.0).worker_target() <= 50
    zerg = bot_on_four_bases(3050, 300, race=Race.Zerg)
    plain = zerg.worker_target()
    zerg.structures = FakeUnits([FakeUnit(T.HATCHERY)] + [FakeUnit(T.EXTRACTOR) for _ in range(6)]
                                + [FakeUnit(T.SPAWNINGPOOL), FakeUnit(T.CREEPTUMORBURROWED)])
    assert zerg.worker_target() == plain - 7                 # 6 extractors + pool; not the tumor or the first hatch
    allin = FakeBot(3050, style="allin")
    allin.race = Race.Terran
    allin.townhalls = FakeUnits(FakeUnit(T.COMMANDCENTER) for _ in range(2))
    allin._t = 720
    assert allin.worker_target() <= 40


def test_league_worker_cap_set_from_the_data():
    assert FakeBot(1350).cfg["max_workers"] == 58
    assert FakeBot(2920).cfg["max_workers"] == 68
    assert FakeBot(6500).cfg["max_workers"] == 84
    assert FakeBot(2920, style="macro").cfg["max_workers"] == 74


def test_supply_target_slows_production_instead_of_stopping_it(monkeypatch):
    b = bot_on_four_bases(3050, 0)
    b.supply_used = 160                                     # far above this game's target
    b.minerals, b.vespene = 400, 300
    monkeypatch.setattr(kb.random, "random", lambda: 0.9)
    assert not b.wants_army()
    monkeypatch.setattr(kb.random, "random", lambda: kb.ABOVE_TARGET_KEEP - 0.01)
    assert b.wants_army()                                   # still produces now and then
    monkeypatch.setattr(kb.random, "random", lambda: 0.9)
    b.minerals, b.vespene = 1500, 600                       # over 1.5 x the real median unspent
    assert b.wants_army()
    b.minerals, b.vespene = 400, 300
    b.attacking = b.closing = True
    assert b.wants_army()                                   # closing out: never holds back


def test_bank_state_through_the_bot_and_production_room():
    b = bot_on_four_bases(3050, 300)
    b.structures = FakeUnits(FakeUnit(T.BARRACKS) for _ in range(9))       # this game's target at 12:00
    b.update_bank()
    assert not b.banked and not b.prod_room(T.BARRACKS)
    b.minerals = 1000
    b.update_bank()
    assert not b.banked                                     # not for long enough yet
    b._t += 29
    b.update_bank()
    assert b.banked and not b.banked_big
    assert b.prod_room(T.BARRACKS)                          # up to two more
    b.structures = FakeUnits(FakeUnit(T.BARRACKS) for _ in range(11))
    assert not b.prod_room(T.BARRACKS)
    b.minerals = 1400
    b.update_bank()
    assert b.banked_big
    b.minerals = 100
    b.update_bank()
    assert not b.banked and not b.banked_big
    early = bot_on_four_bases(3050, 5000, t=200)
    early.update_bank()
    early._t = 239
    early.update_bank()
    assert not early.banked                                 # the opener is left alone


def test_replay_bot_would_not_have_floated_like_that():
    """The numbers the 3050 bot actually had, fed to the new rules (middle draw)."""
    trig, delay = kb.bank_trigger(3050)
    since, banked_at = None, []
    for s in REPLAY["bot"]:
        since, banked = kb.bank_state(since, s["t"], s["min"], trig, delay)
        if banked:
            banked_at.append(s["t"])
    assert banked_at and banked_at[0] < 660                 # banked from before 11:00 ...
    assert all(t in banked_at for t in [s["t"] for s in REPLAY["bot"] if 700 <= s["t"] <= 1000])   # ... and all the way
    sup, wrk, prod = kb.macro_targets(3050, "T", 600, 0.5)
    at10 = next(s for s in REPLAY["bot"] if s["t"] >= 600)
    assert sup - at10["sup"] >= 15                          # it was 91 at 10:00
    assert kb.worker_goal(720, kb.macro_targets(3050, "T", 720, 0.5)[1], 86, 68) >= 58   # it had 49
    assert kb.macro_targets(3050, "T", 720, 0.5)[2] + kb.BANK_EXTRA_PROD >= 10           # it had 8 production buildings
# ---- upgrades on the league's measured timeline

PLAN_KEYS = ("first", "pair1", "lvl2", "pair2", "lvl3")


def plans_for(league, n=6000, seed=3):
    rng = random.Random(seed)
    m = ANCHORS[league]
    return [kb.draw_upgrade_plan(m, kb.draw_macro_u("standard", rng), rng) for _ in range(n)]


def test_quantile_time():
    q4 = (0.9, 300, 400, 500)
    assert kb.quantile_time(q4, 0.25) == 300 and kb.quantile_time(q4, 0.5) == 400 and kb.quantile_time(q4, 0.75) == 500
    assert kb.quantile_time(q4, 0.0) == 200 and kb.quantile_time(q4, 1.0) == 600
    assert kb.quantile_time(q4, -3) == 200 and kb.quantile_time(q4, 0.6) == pytest.approx(440)


@pytest.mark.parametrize("league", [name for name, _ in kb.LEAGUE_ANCHORS])
def test_upgrade_plans_match_the_league(league):
    plans = plans_for(league)
    none10, none14, first, pair1, lvl2, pair2, lvl3 = kb.LEAGUE_UPGRADES[league]
    share = lambda pred: sum(1 for p in plans if pred(p)) / len(plans)          # noqa: E731
    assert share(lambda p: p["first"] > 600) == pytest.approx(none10, abs=0.025)
    assert share(lambda p: p["first"] > 840) == pytest.approx(none14, abs=0.025)
    early = sorted(p["first"] for p in plans if p["first"] <= 600)
    assert abs(early[len(early) // 2] - first[2]) <= 30                         # median first start
    for key, q4 in (("pair1", pair1), ("lvl2", lvl2), ("pair2", pair2), ("lvl3", lvl3)):
        got = [p[key] for p in plans if p[key] is not None]
        assert len(got) / len(plans) == pytest.approx(q4[0], abs=0.03), key   # share of games that get it
        assert 0 <= sorted(got)[len(got) // 2] - q4[2] <= 90, key               # median start, at most 90 s late
    for p in plans:                                                            # never out of order
        assert p["pair1"] is None or p["pair1"] >= p["first"]
        assert p["lvl2"] is None or p["lvl2"] >= p["first"] + kb.UPGRADE_GAPS[0]
        assert p["lvl3"] is None or (p["lvl2"] is not None and p["lvl3"] >= p["lvl2"] + kb.UPGRADE_GAPS[1])
        assert p["pair2"] is None or (p["lvl2"] is not None and p["pair1"] is not None and p["pair2"] >= p["lvl2"])
        seq = [kb.plan_levels(p, t) for t in range(0, 1800, 20)]
        assert seq == sorted(seq)


def test_nobody_is_on_one_upgrade_in_seventeen_minutes_at_platinum():
    plans = plans_for("Platinum")
    one = sum(1 for p in plans if sum(kb.plan_levels(p, 17 * 60 + 40)) <= 1) / len(plans)
    assert one < 0.25                         # the replay bot's 1 upgrade: a minority outcome, not the rule
    assert sum(1 for p in plans if kb.plan_levels(p, 1060) == (1, 0)) / len(plans) < 0.15


def test_plan_levels():
    p = dict(first=380, pair1=500, lvl2=620, pair2=700, lvl3=800)
    assert kb.plan_levels(p, 379) == (0, 0) and kb.plan_levels(p, 380) == (1, 0)
    assert kb.plan_levels(p, 500) == (1, 1) and kb.plan_levels(p, 620) == (2, 1)
    assert kb.plan_levels(p, 700) == (2, 2) and kb.plan_levels(p, 800) == (3, 2) and kb.plan_levels(p, 880) == (3, 3)
    assert kb.plan_levels(dict(first=380, pair1=None, lvl2=None, pair2=None, lvl3=None), 5000) == (1, 0)


def test_upgrade_tiers_follow_the_plan_one_step_at_a_time():
    b = FakeBot(3050, t=300)
    b.upgrade_plan = dict(first=380, pair1=500, lvl2=620, pair2=700, lvl3=None)
    w1, a1 = U.TERRANINFANTRYWEAPONSLEVEL1, U.TERRANINFANTRYARMORSLEVEL1
    assert b.upgrade_tiers(w1, a1) == ([], []) and b.upgrade_buildings() == 0
    b._t = 345
    assert b.upgrade_buildings() == 1                               # the bay goes down 40 s early
    b._t = 390
    assert b.upgrade_tiers(w1, a1) == ([w1], [])
    b._t = 510
    assert b.upgrade_tiers(w1, a1) == ([w1], [a1]) and b.upgrade_buildings() == 2
    b._t = 650
    assert b.upgrade_tiers(w1, a1) == ([w1], [a1])                  # +2 not asked for before +1 is done
    b.pending_upgrades = {w1: 1, a1: 0.4}
    assert b.upgrade_tiers(w1, a1) == ([U.TERRANINFANTRYWEAPONSLEVEL2], [a1])
    b.pending_upgrades = {w1: 1, a1: 1, U.TERRANINFANTRYWEAPONSLEVEL2: 1, U.TERRANINFANTRYARMORSLEVEL2: 1}
    b._t = 5000
    assert b.upgrade_tiers(w1, a1) == ([], [])                      # no level 3 in this game's plan
    # a big bank pulls the plan forward
    c = FakeBot(3050, t=290)
    c.upgrade_plan = dict(first=380, pair1=500, lvl2=None, pair2=None, lvl3=None)
    assert c.up_levels() == (0, 0)
    c.banked_big = True
    assert c.up_levels() == (1, 0)
    for first in (U.ZERGMISSILEWEAPONSLEVEL1, U.ZERGGROUNDARMORSLEVEL1, U.PROTOSSGROUNDWEAPONSLEVEL1,
                  U.PROTOSSGROUNDARMORSLEVEL1, w1, a1):
        assert U(first.value + 1).name == first.name[:-1] + "2" and U(first.value + 2).name == first.name[:-1] + "3"


def test_every_bot_gets_its_own_plan():
    plans = [FakeBot(3050).upgrade_plan for _ in range(50)]
    assert len({p["first"] for p in plans}) > 40


def test_league_for_uses_season_69_bounds():
    lf = kb.league_for
    assert [lf(m) for m in (1679, 1680, 2319, 2320, 2719, 2720, 3119, 3120, 4239, 4240, 4953, 4954)] == [
        "Bronze", "Silver", "Silver", "Gold", "Gold", "Platinum", "Platinum", "Diamond", "Diamond", "Masters",
        "Masters", "Grandmaster"]
    assert lf(3050) == "Platinum" and lf(2800) == "Platinum" and lf(3200) == "Diamond"   # old bounds said Gold / Platinum
    # the league anchors sit inside their leagues
    for league, mmr in kb.LEAGUE_ANCHORS[:6]:
        assert lf(mmr).startswith(league[:6])
    assert FakeBot(3050).level_name == "3050 MMR (Platinum)"


def test_no_research_while_its_bases_are_overrun(monkeypatch):
    """3000 PvAI, pass 3: charge and thermal lance at 6:08-6:43 while the natural died. Units come first."""
    b = bot_on_four_bases(3050, 1000, race=Race.Protoss)
    started = []
    monkeypatch.setattr(b, "can_afford", lambda up: True)
    monkeypatch.setattr(b, "research", lambda up: started.append(up) or True)
    b.army(4, value=100)
    b.threats = FakeUnits([FakeUnit(T.ROACH, (22, 22), value=150) for _ in range(6)])     # 900 vs 400
    b.research_list([U.CHARGE])
    assert not started
    b.army(10, value=100)                                         # 1,400 at home now: not overrun
    b.research_list([U.CHARGE])
    assert started == [U.CHARGE]
    b.threats = FakeUnits()
    b.research_list([U.EXTENDEDTHERMALLANCE])
    assert started[-1] == U.EXTENDEDTHERMALLANCE


def test_gas_banked_prefers_gas_heavy_units_and_pulls_gas_workers_earlier():
    b = bot_on_four_bases(3050, 100, race=Race.Protoss)
    b.vespene = 1389                                              # pass 4, 3000 PvAI
    assert b.gas_banked()
    b.minerals = 800
    assert not b.gas_banked()
    assert kb.GAS_GLUT_AT + 0.25 * kb.GAS_GLUT_SLACK < 700 + 0.25 * 2500


def test_research_waits_while_its_economy_is_hit_by_a_bigger_army(monkeypatch):
    """Pass 4, 3000 PvAI: charge at 7:54 with no attacker near a town hall at that moment."""
    b = bot_on_four_bases(3050, 1000, race=Race.Protoss)
    b.army(2, value=100)
    assert not b.hard_pressed()
    b.enemy(10, (60, 60), value=150)
    b.track_enemy()                                               # it has seen 1,500 of army
    b.enemy_units = FakeUnits()
    asyncio.run(b.on_unit_took_damage(FakeUnit(T.PROBE, (22, 22)), 10))
    assert b.hard_pressed()
    b._t += kb.PRESSED_HIT_S + 1
    assert not b.hard_pressed()
    b.samples = [dict(t=b._t - 60, wrk=44)]                       # it had 44 workers a minute ago
    b.supply_workers = 44 - kb.PRESSED_WORKERS
    assert b.hard_pressed()


# ---- pass 6: 3000 Protoss problem game (gateways idle 4:20-6:40, research as the natural died) ----

def test_research_waits_for_half_a_minute_after_a_town_hall_dies(monkeypatch):
    b = bot_on_four_bases(3050, 1000, race=Race.Protoss)
    started = []
    monkeypatch.setattr(b, "can_afford", lambda up: True)
    monkeypatch.setattr(b, "research", lambda up: started.append(up) or True)
    b.army(10, value=100)
    b.note_town_halls()
    b.townhalls = FakeUnits(list(b.townhalls)[1:])                # the natural died
    b.note_town_halls()
    b.research_list([U.EXTENDEDTHERMALLANCE])
    assert not started
    b._t += kb.HALL_LOST_HOLD_S + 1
    b.research_list([U.EXTENDEDTHERMALLANCE])
    assert started == [U.EXTENDEDTHERMALLANCE]


def test_short_of_army_it_buys_units_first_and_ignores_the_supply_target_slowdown(monkeypatch):
    b = bot_on_four_bases(3050, 400, t=300.0, race=Race.Protoss)
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS), FakeUnit(T.NEXUS)])
    b.gas_buildings = FakeUnits()
    goal = b.supply_goal()
    b.supply_workers = b.worker_target() + 4                     # workers over, army under
    b.supply_used = int(goal) + 1
    assert b.army_short() and b.army_first()
    monkeypatch.setattr(kb.random, "random", lambda: 0.99)       # (not a "forgot to produce" roll)
    assert b.wants_army()                                         # no above-target slowdown while short
    b.supply_workers = 10                                         # plenty of army
    assert not b.army_short() and not b.army_first()
    assert not b.wants_army()                                     # the slowdown is back
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22))])
    assert b.army_first()                                         # attacked: units first too


def test_protoss_macro_calls_units_before_its_tech_when_short(monkeypatch):
    import inspect
    src = inspect.getsource(kb.KuroBot.protoss_macro)
    assert src.index("army_first()") < src.index("ROBOTICSBAY") and src.index("army_first()") < src.index("U.CHARGE")
    src = inspect.getsource(kb.KuroBot.terran_macro)
    assert src.index("army_first()") < src.index("ENGINEERINGBAY")
