"""Closing out a won game: noticing the lead, pushing, turning around, and staying honest about
what the bot knows. No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import asyncio
import json
import os

import pytest
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

import kurobot as kb
from fakes import ENEMY_MAIN, ENEMY_NATURAL, RALLY, FakeBot, FakeUnit, FakeUnits

REPLAY = json.load(open(os.path.join(os.path.dirname(__file__), "data", "replay_3050_terran.json")))
MID = (90, 90)
REAL_NOTICE = list(kb.CLOSE_NOTICE)


@pytest.fixture(autouse=True)
def always_notice(monkeypatch):
    """Most tests are about the rules, so the bot always acts on a lead it has. test_missing_* undo this."""
    monkeypatch.setattr(kb, "CLOSE_NOTICE", [(0, 1.0)])


def win_fight(bot, killed=3000, lost=800):
    if not bot.fight_log:
        bot.tick(6)                       # the score before the fight is on its books, as in a real game
    bot.score.killed_minerals_army += killed
    bot.score.lost_minerals_army += lost


# ---- the pure rules

def test_fight_won_needs_a_real_fight_and_a_clear_result():
    assert kb.fight_won(4750, 1500, 3050)                 # the 12:01-12:37 fight in the replay
    assert not kb.fight_won(600, 0, 3050)                 # a skirmish
    assert not kb.fight_won(3000, 2500, 3050)             # a trade
    assert not kb.fight_won(1500, 4750, 3050)             # a loss
    assert kb.fight_won(900, 0, 1500) and not kb.fight_won(900, 0, 6500)    # "real fight" grows with level


def test_clearly_ahead():
    ahead = kb.clearly_ahead
    assert ahead(4000, 1800, True, 1.6, 40, 24) == "won a fight"
    assert ahead(4000, 3000, True, 1.6, 40, 24) is None           # won, but what is left of them is too close
    assert ahead(4000, 0, False, 1.6, 40, 24) is None             # seen nothing, won nothing: no reason to think so
    assert ahead(4000, 600, False, 1.6, 40, 24) is None           # saw a few units, not an army
    assert ahead(4000, 1800, False, 1.6, 40, 24) == "much bigger army"   # 2.2x an army it has seen
    assert ahead(4000, 2000, False, 1.6, 40, 24) is None
    assert ahead(4000, 0, True, 1.6, 10, 24) is None              # too few units to end anything


def test_should_fall_back():
    back = kb.should_fall_back
    assert back(2000, 0, 4000, 1000, 1.6) is None
    assert back(2000, 3000, 4000, 3000, 1.6) is None              # a fight it can take
    assert back(2000, 3300, 4000, 3300, 1.6).startswith("met a bigger army")
    assert back(2000, 0, 4000, 4700, 1.6).startswith("enemy army bigger")


def test_lead_needed_grows_down_the_ladder_and_by_style():
    leads = [kb.knob(kb.CLOSE_LEAD, m) for m in (1500, 2400, 2900, 3600, 4800, 6500)]
    assert leads == sorted(leads, reverse=True) and leads[-1] > 1.0
    notice = [kb.knob(REAL_NOTICE, m) for m in (1500, 2400, 2900, 3600, 4800)]
    assert notice == sorted(notice) and notice[0] >= 0.5 and notice[-1] < 1.0     # nobody below the top is perfect
    standard, turtle, timing = FakeBot(3050), FakeBot(3050, style="turtle"), FakeBot(3050, style="timing")
    for b in (standard, turtle, timing):
        b.won_fight_at = b.time
        b.enemy_army_seen = {1: (2500, b.time)}
    # 4,000 vs 2,500 seen is 1.6x: enough for a timing player (1.42 needed), not for standard (1.58 x the read) or a turtle
    assert timing.lead_reason(4000, 40) and standard.lead_reason(3900, 40) is None and turtle.lead_reason(4000, 40) is None
    assert turtle.lead_reason(5000, 40) == "won a fight"


def test_replay_fight_reads_as_won_and_ahead():
    bot, player = REPLAY["bot"], REPLAY["player"]
    a = next(s for s in bot if s["t"] >= 721)
    z = next(s for s in bot if s["t"] >= 757)
    assert kb.fight_won(z["killed"] - a["killed"], z["lost"] - a["lost"], 3050)
    theirs = next(s for s in player if s["t"] >= 757)["army"]         # all of it, more than the bot can have seen
    assert kb.clearly_ahead(z["army"], theirs, True, kb.knob(kb.CLOSE_LEAD, 3050), (z["sup"] - z["wrk"]), 24) == "won a fight"


# ---- through army_control, with the game faked

def test_no_push_without_reason():
    b = FakeBot(3050)
    b.attack_threshold = 80
    b.army(20)                                    # 40 army supply, under its normal move-out size
    for _ in range(40):
        b.tick()
    assert not b.attacking and not b.closing


def test_won_defensive_fight_then_push_to_the_nearest_base(monkeypatch):
    b = FakeBot(3050)
    b.attack_threshold = 80                       # raised by earlier failed attacks, as in the replay
    b.retreat_until = b.time + 600                # and still "regrouping"
    mine = b.army(20, RALLY)                      # 2,000 value, 40 supply
    attackers = b.enemy(15, (36, 36))             # 1,500 seen at its natural
    b.tick()
    assert not b.attacking and b.enemy_seen_value() == 1500
    # the fight: 12 of the 15 die in front of it
    for e in attackers[:12]:
        asyncio.run(b.on_unit_destroyed(e.tag))
    b.enemy_units = FakeUnits(attackers[12:])
    win_fight(b, killed=1800, lost=300)
    b.tick(6)
    assert b.enemy_seen_value() == 300
    assert b.attacking and b.closing
    assert any("going for the kill (won a fight)" in line for line in b.lines)
    # the enemy leaves; it knows two bases and a pylon in the middle of the map
    b.enemy_units = FakeUnits()
    b.enemy_structures = FakeUnits([FakeUnit(T.PYLON, MID), FakeUnit(T.NEXUS, ENEMY_NATURAL), FakeUnit(T.NEXUS, ENEMY_MAIN)])
    b.tick()
    assert set(b.last_orders(mine)) == {("attack", Point2(ENEMY_NATURAL))}      # a base, not the nearest building
    b.supply_used = 190                           # far above the real-player supply curve for this level
    monkeypatch.setattr(kb.random, "random", lambda: 0.99)                      # (not a "forgot to produce" roll)
    assert b.wants_army()                                                       # and it keeps reinforcing


def test_attack_already_out_becomes_a_closing_push():
    b = FakeBot(3050)
    b.attack_threshold = 30
    b.army(30, MID)
    b.tick()
    assert b.attacking and not b.closing          # a normal move-out
    foes = b.enemy(20, (95, 95))
    b.tick()
    for e in foes:
        asyncio.run(b.on_unit_destroyed(e.tag))
    b.enemy_units = FakeUnits()
    win_fight(b, killed=2000, lost=500)
    b.tick(6)
    assert b.attacking and b.closing


def test_turns_around_from_a_bigger_army_and_does_not_bounce_back():
    b = FakeBot(3050)
    mine = b.army(20, MID)
    win_fight(b)
    b.tick(6)
    assert b.closing
    # it walks into 36 units it had not seen (3,600 vs its 2,000: more than 1.6x)
    b.enemy(36, (95, 95))
    b.tick()
    assert not b.attacking and not b.closing
    assert any("met a bigger army" in line for line in b.lines)
    assert set(b.last_orders(mine)) == {("move", Point2(RALLY))}
    go_again = b.retreat_until
    for _ in range(int(go_again - b.time) - 1):
        b.tick()
        assert not b.attacking                    # regroups, even though the won fight is under a minute old
    # and with that army remembered (not seen dying) it does not call itself ahead
    b.enemy_units = FakeUnits()
    assert b.lead_reason(b.unit_value(b.army_units()), 40) is None


def test_takes_an_even_fight_while_closing():
    b = FakeBot(3050)
    b.army(20, MID)
    win_fight(b)
    b.tick(6)
    b.enemy(15, (95, 95))                         # 1,500 in front of 2,000
    b.tick()
    assert b.attacking and b.closing


def test_static_defense_counts_on_a_closing_push():
    b = FakeBot(3050)
    b.army(20, MID)
    win_fight(b)
    b.tick(6)
    b.enemy(26, (95, 95))                         # 2,600 vs 2,000: under 1.6x, would stay
    b.enemy_structures = FakeUnits([FakeUnit(T.PHOTONCANNON, (96, 96)) for _ in range(6)])    # + 900
    b.tick()
    assert not b.attacking


def test_small_raid_at_home_does_not_turn_the_closing_army_around():
    b = FakeBot(3050)
    b.army(30, MID)                               # 3,000
    win_fight(b)
    b.tick(6)
    assert b.closing
    raid = [FakeUnit(T.ZEALOT, (22, 22)) for _ in range(4)]       # 400 in a mineral line
    b.threats = FakeUnits(raid)
    b.tick()
    assert b.attacking and b.closing
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22)) for _ in range(14)])    # 1,400: a real counter-attack
    b.tick()
    assert not b.attacking and not b.closing
    assert any("pulling the army home" in line for line in b.lines)


def test_normal_attack_still_comes_home_for_a_small_raid():
    b = FakeBot(3050)
    b.attack_threshold = 30
    b.army(30, MID)
    b.tick()
    assert b.attacking and not b.closing
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22)) for _ in range(4)])
    b.tick()
    assert not b.attacking                        # unchanged behaviour outside a closing push


def test_missing_the_opening_is_a_delay_not_a_throw(monkeypatch):
    monkeypatch.setattr(kb, "CLOSE_NOTICE", [(0, 0.5)])
    rolls = iter([0.9, 0.9, 0.1])                 # misses twice, then sees it
    monkeypatch.setattr(kb.random, "random", lambda: next(rolls))
    monkeypatch.setattr(kb.random, "uniform", lambda a, b: a)
    b = FakeBot(3050)
    b.attack_threshold = 80
    b.army(20)
    b.enemy(10, (36, 36))
    b.tick()
    b.enemy_units = FakeUnits()
    went = None
    for i in range(100):
        if i % 20 == 0:
            win_fight(b, 1500, 200)               # it keeps winning the skirmishes at its door
        b.tick()
        if b.closing:
            went = i
            break
    assert went is not None and 2 * kb.CLOSE_RELOOK <= went <= 2 * kb.CLOSE_RELOOK + 5


def test_closing_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(kb, "CLOSING", False)
    b = FakeBot(3050)
    b.attack_threshold = 80
    b.army(20)
    win_fight(b)
    for _ in range(30):
        b.tick()
    assert not b.attacking and not b.closing


def test_low_level_needs_a_bigger_lead():
    def after_fight(mmr):
        b = FakeBot(mmr)
        b.attack_threshold = 200
        b.army(20)                                # 2,000
        b.enemy(11, (36, 36))                     # 1,100 left standing in sight: 1.8x
        win_fight(b)
        b.tick(6)
        return b.closing
    assert after_fight(3600) and after_fight(3050)
    assert not after_fight(2400) and not after_fight(1500)


# ---- honesty: only what its units have seen

def test_enemy_memory_is_vision_only_and_fades():
    b = FakeBot(3050)
    b.army(5)
    seen = b.enemy(8, MID)
    b.tick()
    assert b.enemy_seen_value() == 800
    b.enemy_units = FakeUnits()                   # they walk out of sight: still remembered
    b.tick(60)
    assert b.enemy_seen_value() == 800
    asyncio.run(b.on_unit_destroyed(seen[0].tag))     # a death reported long after it last saw the unit: ignored
    assert b.enemy_seen_value() == 800
    b.tick(kb.ENEMY_MEMORY)
    assert b.enemy_seen_value() == 0              # forgotten, and forgetting alone is never a "lead":
    assert b.lead_reason(5000, 60) is None


def test_workers_snapshots_and_hallucinations_are_not_an_army():
    b = FakeBot(3050)
    ghost, snap = FakeUnit(T.STALKER, MID), FakeUnit(T.STALKER, MID)
    ghost.is_hallucination, snap.is_snapshot = True, True
    b.enemy_units = FakeUnits([FakeUnit(T.PROBE, MID), FakeUnit(T.OVERLORD, MID), ghost, snap, FakeUnit(T.STALKER, MID)])
    b.track_enemy()
    assert b.enemy_seen_value() == 100


def test_decision_code_never_reads_the_opponents_state():
    """The closing code may only use what the library exposes from the bot's own vision and score."""
    import inspect
    src = "".join(inspect.getsource(f) for f in (kb.KuroBot.note_enemy_army, kb.KuroBot.note_fights,
                                                 kb.KuroBot.lead_reason, kb.KuroBot.enemy_seen_value,
                                                 kb.KuroBot.static_defense_value, kb.KuroBot.on_unit_destroyed))
    for banned in ("all_units", "all_enemy_units", "debug", "show_map", "enemy_minerals", "client."):
        assert banned not in src
