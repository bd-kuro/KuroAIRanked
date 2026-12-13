"""Closing out a won game: noticing the lead, pushing, turning around, and staying honest about
what the bot knows. No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import asyncio
import random
import json
import os

import pytest
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

import kurobot as kb
from fakes import ENEMY_MAIN, ENEMY_NATURAL, RALLY, FakeBot, FakeUnit, FakeUnits

REPLAY = json.load(open(os.path.join(os.path.dirname(__file__), "data", "replay_3050_terran.json")))
MID = (90, 90)
REAL_NOTICE = kb.close_notice
REAL_DELAY = kb.closing_delay


@pytest.fixture(autouse=True)
def always_notice(monkeypatch):
    """Most tests are about the rules: the bot always acts on a decisive win and moves out at once.
    The tests of the chance and the delay put the real ones back."""
    monkeypatch.setattr(kb, "close_notice", lambda mmr: 1.0)
    monkeypatch.setattr(kb, "closing_delay", lambda mmr, rng=None: 0.0)


def win_fight(bot, killed=3000, lost=800):
    if not bot.fight_log:
        bot.tick(6)                       # the score before the fight is on its books, as in a real game
    bot.score.killed_minerals_army += killed
    bot.score.lost_minerals_army += lost


# ---- the pure rules

def test_decisive_win_is_the_data_lanes_definition():
    assert kb.decisive_win(4750, 1500, 6000)                 # the 12:01-12:37 fight in the replay
    assert not kb.decisive_win(600, 0, 600)                  # a skirmish (under ~20 supply)
    assert not kb.decisive_win(3000, 2500, 4000)             # a trade: lost more than half of what it killed
    assert not kb.decisive_win(1500, 4750, 6000)             # a loss
    assert not kb.decisive_win(1200, 0, 8000)                # 15% of what it believed was there: not decisive
    assert kb.decisive_win(1200, 0, 4000)


def test_clearly_ahead():
    ahead = kb.clearly_ahead
    assert ahead(4000, 3000, True, 1.6, 40, 24) == "won a fight"       # 1.33x what is left: enough after a decisive win
    assert ahead(3500, 3000, True, 1.6, 40, 24) is None                # under 1.2x what it still sees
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


def test_closing_chance_and_delay_come_from_the_league_numbers():
    for league, mmr in kb.LEAGUE_ANCHORS:
        within2, within5, wins, lost, n = kb.LEAGUE_CLOSING[league]
        assert REAL_NOTICE(mmr) == pytest.approx(within5 / wins, abs=1e-9)
        assert 0.7 <= REAL_NOTICE(mmr) < 0.9                      # nobody acts on every won fight
        rng = random.Random(1)
        delays = [REAL_DELAY(mmr, rng) for _ in range(500)]
        move = kb.LEAGUE_MISC[league]["moveout"]
        assert min(delays) >= 0.5 * move and max(delays) <= 1.5 * move
    assert REAL_DELAY(1350, random.Random(1)) > REAL_DELAY(6500, random.Random(1))


def test_style_scales_what_it_needs_after_a_fight():
    standard, turtle, timing = FakeBot(3050), FakeBot(3050, style="turtle"), FakeBot(3050, style="timing")
    for b in (standard, turtle, timing):
        b.won_fight_at = b.time
        b.close_roll = True
        b.enemy_army_seen = {1: (2500, b.time)}
    # 3,000 vs 2,500 seen is 1.2x: enough for standard and timing, not for a turtle (1.5x)
    assert standard.lead_reason(3000, 40) == "won a fight" and timing.lead_reason(2800, 40) == "won a fight"
    assert turtle.lead_reason(3000, 40) is None and turtle.lead_reason(3800, 40) == "won a fight"


def test_replay_fight_reads_as_won_and_ahead():
    bot, player = REPLAY["bot"], REPLAY["player"]
    a = next(s for s in bot if s["t"] >= 721)
    z = next(s for s in bot if s["t"] >= 757)
    theirs = next(s for s in player if s["t"] >= 757)["army"]         # all of it, more than the bot can have seen
    killed = z["killed"] - a["killed"]
    assert kb.decisive_win(killed, z["lost"] - a["lost"], theirs + killed)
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


def test_a_missed_opening_is_gone_until_the_next_decisive_win(monkeypatch):
    b = FakeBot(3050)
    b.attack_threshold = 200
    b.army(20)
    rolls = iter([0.9, 0.1])                      # does not see the first one, sees the second
    monkeypatch.setattr(kb, "close_notice", lambda mmr: 0.5)
    monkeypatch.setattr(kb.random, "random", lambda: next(rolls, 0.99))
    monkeypatch.setattr(kb.random, "uniform", lambda a, c: a)
    win_fight(b, 1500, 200)
    b.tick(6)
    assert not b.closing and not b.close_roll
    for _ in range(50):                           # no second look at the same fight
        b.tick()
    assert not b.closing
    b.tick(60)                                    # the next decisive win
    win_fight(b, 1500, 200)
    b.tick(6)
    assert b.close_roll and b.closing
    assert sum("decisive fight won" in line for line in b.lines) == 2


def test_waits_the_leagues_move_out_delay(monkeypatch):
    monkeypatch.setattr(kb, "closing_delay", lambda mmr, rng=None: 30.0)
    b = FakeBot(3050)
    b.attack_threshold = 200
    b.army(20)
    win_fight(b)
    b.tick(6)
    for _ in range(28):
        b.tick()
        assert not b.attacking
    b.tick(3)
    assert b.closing


def test_much_bigger_army_without_a_fight_is_looked_at_now_and_then(monkeypatch):
    monkeypatch.setattr(kb, "close_notice", lambda mmr: 0.0)          # never acts on it
    b = FakeBot(3050)
    b.attack_threshold = 200
    b.army(40)                                    # 4,000 vs 1,500 seen: 2.7x
    b.enemy(15, MID)
    b.tick()
    b.enemy_units = FakeUnits()
    looks = [b.time]
    for _ in range(180):
        before = b.big_army_look
        b.tick()
        if b.big_army_look != before:
            looks.append(b.time)
    assert not b.closing
    # three looks a minute apart, then the sighting is older than ENEMY_MEMORY and there is nothing to compare
    assert len(looks) == 3 and all(y - x >= kb.LEAD_RELOOK - 1 for x, y in zip(looks, looks[1:]))


def test_lower_levels_need_a_bigger_lead_without_a_fight(monkeypatch):
    def goes(mmr):
        b = FakeBot(mmr)
        b.attack_threshold = 200
        b.army(40)                                # 4,000
        b.enemy(20, (36, 36))                     # 2,000 seen: 2.0x, no fight
        b.tick()
        b.enemy_units = FakeUnits()
        b.tick()
        return b.closing
    assert goes(4800) and goes(3600)              # need 1.8x and 1.95x
    assert not goes(2900) and not goes(1500)      # need 2.1x and 2.7x


def test_every_level_acts_on_a_decisive_win_it_sees():
    for mmr in (1500, 3050, 6500):
        b = FakeBot(mmr)
        b.attack_threshold = 200
        b.army(30)                                # 3,000, 60 supply (a pro wants 45+ supply out)
        b.enemy(12, (36, 36))                     # 1,200 still in sight
        win_fight(b)
        b.tick(6)
        assert b.closing, mmr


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


# ---- maxed on a bank: trade armies and remax

def maxed(b, bank=4000):
    b.supply_used = 196
    b.minerals, b.vespene = bank, 1000


def test_trading_needs_both_max_supply_and_a_bank():
    b = FakeBot(4800)
    assert not b.trading()
    maxed(b)
    assert b.trading() and b.fight_ratio() == pytest.approx(b.cfg["fight_ratio"] * kb.TRADE_RATIO)
    b.minerals, b.vespene = 800, 600
    assert not b.trading()                         # maxed but broke: no remax, no trade


def test_maxed_on_a_bank_moves_out_without_waiting_for_the_regroup_timer():
    b = FakeBot(4800)
    b.army(30, RALLY)
    b.attack_threshold = 150
    b.retreat_until = b.time + 300                 # just lost a wave
    b.tick()
    assert not b.attacking
    maxed(b)
    b.tick()
    b.tick()
    assert b.attacking


def test_trades_into_a_somewhat_bigger_army_when_it_can_remax():
    def stays(bank):
        b = FakeBot(4800)
        b.army(20, MID)                            # 2,000
        b.attack_threshold = 30
        b.tick()
        assert b.attacking
        maxed(b, bank)
        b.enemy(28, (95, 95))                      # 2,800 = 1.4x: over 1.25 x, under 1.25 x 1.4
        b.tick()
        return b.attacking
    assert stays(4000)
    assert not stays(500)


def test_remax_production_on_a_big_bank():
    b = FakeBot(4800)
    b.banked = b.banked_big = True
    assert b.extra_prod() == kb.BANK_EXTRA_PROD
    maxed(b)
    assert b.extra_prod() == kb.MAXED_EXTRA_PROD


# ---- a closing push that goes nowhere or bleeds ends

def closing_bot(n=30):
    b = FakeBot(4800)
    mine = b.army(n, MID)
    win_fight(b)
    b.tick(6)
    assert b.closing
    return b, mine


def test_closing_push_that_kills_nothing_ends():
    b, _ = closing_bot()
    for _ in range(kb.CLOSE_STALL_S - 2):
        b.tick()
        assert b.closing
    b.score.killed_minerals_army += 100            # it kills something: the clock starts again
    b.tick()
    for _ in range(kb.CLOSE_STALL_S - 2):
        b.tick()
    assert b.closing
    for _ in range(4):
        b.tick()
    assert not b.closing and not b.attacking
    assert any("stalled" in line for line in b.lines)


def test_closing_push_that_bleeds_pulls_back():
    b, mine = closing_bot(30)
    b.tick()
    for u in mine[:14]:                            # 3,000 -> 1,600: under 55% of its peak
        b.units.remove(u)
    b.tick()
    assert not b.closing and any("losing too much" in line for line in b.lines)


def test_bleeding_is_fine_when_trading_on_a_maxed_bank():
    b, mine = closing_bot(30)
    b.tick()
    maxed(b)
    for u in mine[:14]:
        b.units.remove(u)
    b.tick()
    assert b.closing


def test_regroup_is_timeboxed():
    b = FakeBot(4800)
    assert b.regroup_ok("wave", True)
    b._t += kb.REGROUP_MAX_S
    assert b.regroup_ok("wave", True)
    b._t += 1
    assert not b.regroup_ok("wave", True)          # gave up: attacks spread out
    b._t += kb.REGROUP_COOLDOWN_S - 1
    assert not b.regroup_ok("wave", True)
    b._t += 2
    assert b.regroup_ok("wave", True)
    assert not b.regroup_ok("wave", False)
    assert b.regroup_ok("home", True)              # separate clock per group


# ---- spending a maxed bank (MAXED_BANK; pass 3: 5,000-13,000 minerals at 200/200) ----

def test_maxed_bank_brings_the_whole_upgrade_plan_due():
    b = FakeBot(4800)
    b.upgrade_plan = dict(first=300, pair1=None, lvl2=None, pair2=None, lvl3=None)   # a one-upgrade game
    assert b.up_levels() == (1, 0)
    b.supply_used, b.minerals = 196, kb.MAXED_BANK
    assert b.up_levels() == (3, 3) and b.upgrade_buildings() == 2
    b.minerals = kb.MAXED_BANK - 1
    assert b.up_levels() == (1, 0)


def test_maxed_bank_adds_the_second_upgrade_line_one_level_at_a_time():
    from sc2.ids.upgrade_id import UpgradeId as U
    b = FakeBot(4800)
    assert b.maxed_upgrades() == []
    b.supply_used, b.minerals = 196, 3000
    assert b.maxed_upgrades() == [U.ZERGMELEEWEAPONSLEVEL1]
    b.pending_upgrades = {U.ZERGMELEEWEAPONSLEVEL1: 0.5}
    assert b.maxed_upgrades() == [U.ZERGMELEEWEAPONSLEVEL1]       # still researching: no level 2 yet
    b.pending_upgrades = {U.ZERGMELEEWEAPONSLEVEL1: 1}
    assert b.maxed_upgrades() == [U.ZERGMELEEWEAPONSLEVEL2]


def test_maxed_bank_builds_more_production_but_no_base_past_the_levels_most():
    """Pass 5 (pass 4 allowed one more base on a maxed bank: 4800 bots ended on 7-8 town halls)."""
    b = FakeBot(4800)
    assert not b.bank_builds() and b.extra_prod() == 0
    base = b.max_bases_now()
    b.supply_used, b.minerals, b.vespene = 196, 1600, 0         # not a trading bank, still a maxed bank
    assert b.bank_builds() and b.extra_prod() >= kb.MAXED_EXTRA_PROD
    assert b.max_bases_now() == base == b.cfg["max_bases"]


def test_trading_moves_out_past_a_small_raid_but_not_a_real_attack():
    def goes(raid_value):
        b = FakeBot(4800)
        b.army(40, RALLY)                                         # 4,000
        maxed(b)
        b.threats = FakeUnits([FakeUnit(T.ZERGLING, (22, 22), value=raid_value)])
        b.tick()
        b.tick()
        return b.attacking
    assert goes(400)                                              # 10% of the army
    assert not goes(2500)


def test_maxed_bank_and_trading_thresholds():
    b = FakeBot(4800)
    b.supply_used, b.minerals, b.vespene = 200, 200, 0
    assert not b.maxed_bank() and not b.trading()
    b.minerals = kb.MAXED_BANK
    assert b.maxed_bank() and not b.trading()                     # spends on upgrades, production, a base
    b.vespene = kb.REMAX_BANK - kb.MAXED_BANK
    assert b.trading()                                            # and with enough to remax, trades armies
    b.supply_used = kb.MAXED_SUPPLY - 1
    assert not b.maxed_bank() and not b.trading()                 # not maxed: it just makes units


def test_pass4_decision_code_only_reads_its_own_state_and_vision():
    """Saving for bases, the wave clock, the lapse alarm, units-before-research and the maxed bank use the
    bot's own units, buildings, score and what its units see; nothing about the opponent's real state."""
    import inspect
    fns = (kb.KuroBot.saving_for_base, kb.KuroBot.base_reserve, kb.KuroBot.hold_minerals, kb.KuroBot.expand,
           kb.KuroBot.mineral_slots, kb.KuroBot.wave_clock_ok, kb.KuroBot.main_attack_ready,
           kb.KuroBot.alarmed_now, kb.KuroBot.quiet_moment, kb.KuroBot.on_unit_took_damage,
           kb.KuroBot.queue_before_lapse, kb.KuroBot.hard_pressed, kb.KuroBot.maxed_bank,
           kb.KuroBot.maxed_upgrades, kb.KuroBot.max_bases_now)
    src = "".join(inspect.getsource(f) for f in fns)
    for banned in ("all_units", "all_enemy_units", "debug", "show_map", "enemy_minerals", "_game_info.player",
                   "raw_data", "observation"):
        assert banned not in src, banned
    # the only enemy reads are visible units (snapshots excluded where they would count as attackers)
    assert "enemy_units.filter" in inspect.getsource(kb.KuroBot.alarmed_now)
    assert "is_snapshot" in inspect.getsource(kb.KuroBot.alarmed_now)


# ---- pass 5: a wave going nowhere (pass 4: maxed armies in "attack" 245-490 s, nothing killed or lost) ----

def stuck_bot():
    b = FakeBot(4800)
    b.army(30, MID)
    b.attack_threshold = 30
    b.enemy_structures = FakeUnits([FakeUnit(T.NEXUS, (160, 160)), FakeUnit(T.NEXUS, (40, 160))])
    b.tick()
    assert b.attacking
    return b


def test_a_wave_that_hits_nothing_and_gets_no_closer_retargets_then_goes_home():
    b = stuck_bot()
    first = b.attack_target(b.army_units().center)
    for _ in range(kb.WAVE_STALL_S - 1):
        b.tick()
    assert b.attacking and not any("going nowhere" in ln for ln in b.lines)
    for _ in range(3):
        b.tick()
    assert b.attacking and any("trying another target" in ln for ln in b.lines)
    second = b.attack_target(b.army_units().center)
    assert second != first and b.written_off(first)
    for _ in range(kb.WAVE_STALL_S + 3):
        b.tick()
    assert not b.attacking and any("attack over (going nowhere, nothing hit)" in ln for ln in b.lines)


def test_damage_or_getting_closer_is_progress():
    b = stuck_bot()
    for i in range(3 * kb.WAVE_STALL_S):
        if i % 30 == 0:
            b.score.lost_minerals_army += 50              # it is fighting something
        b.tick()
    assert b.attacking and not any("going nowhere" in ln for ln in b.lines)
    b = stuck_bot()
    for i in range(3 * kb.WAVE_STALL_S):
        if i % 20 == 0:                                   # walking toward the target
            for u in b.army_units():
                u.position = u.position.towards(Point2((160, 160)), 8)
        b.tick()
    assert b.attacking and not any("going nowhere" in ln for ln in b.lines)


def test_written_off_spots_expire():
    b = FakeBot(4800)
    b.dead_spots = [(Point2((160, 160)), b.time + 10)]
    assert b.written_off(Point2((165, 160)))
    b._t += 11
    assert not b.written_off(Point2((165, 160)))


# ---- pass 5: kill pushes and maxed armies count against the wave clock ----

def test_a_kill_push_from_a_wave_already_out_is_not_a_new_wave():
    b = FakeBot(3050)
    b.attack_threshold = 30
    b.army(30, MID)
    b.tick()
    assert b.attacking and b.last_wave_t is not None
    t_wave = b.last_wave_t
    foes = b.enemy(20, (95, 95))
    b.tick()
    for e in foes:
        asyncio.run(b.on_unit_destroyed(e.tag))
    b.enemy_units = FakeUnits()
    win_fight(b, killed=2000, lost=500)
    b.tick(6)
    assert b.closing and b.last_wave_t == t_wave
    assert any("becomes a kill push" in ln for ln in b.lines)
    assert not any("going for the kill" in ln for ln in b.lines)


def test_a_kill_push_after_a_won_fight_does_not_wait_for_the_wave_clock(monkeypatch):
    """Pass 6 (pass 5 made it wait 0.9 x the gap: 2000 bots won fights at 10:00 and 13:50 and pushed at 17:20)."""
    monkeypatch.setattr(kb, "closing_delay", lambda mmr, rng=None: 0.0)
    b = FakeBot(2000)
    b.army(30, MID)
    b.attack_threshold = 999
    b.note_wave()                                         # a wave just went out (and came back)
    b.next_poke_at = None
    b.enemy(2, (95, 95), value=600)
    b.tick()
    win_fight(b, killed=3000, lost=300)
    b.close_roll = True
    for _ in range(8):
        b.tick()
    assert b.closing and any("going for the kill" in ln for ln in b.lines)
    assert b._t - b.last_wave_t < 10                      # counted as a wave, but not held by the clock


def test_kill_pushes_have_their_own_short_cooldown():
    b = FakeBot(2000)
    b.last_kill_push_t = b._t
    assert not b.wave_clock_ok(urgent=True)
    b._t += kb.KILL_PUSH_COOLDOWN_S + 1
    assert b.wave_clock_ok(urgent=True)


def test_a_trading_wave_stays_out_down_to_a_small_rest():
    def ends_at(n_left, bank):
        b = FakeBot(4800)
        mine = b.army(40, MID)
        b.attack_threshold = 30
        maxed(b, bank)
        b.tick()
        assert b.attacking
        for u in mine[n_left:]:
            b.units.remove(u)
        b.supply_used = 196
        b.tick()
        return not b.attacking
    assert ends_at(12, bank=500)                          # 30% left, not trading: home
    assert not ends_at(12, bank=4000)                     # trading: stays and gets the remax
    assert ends_at(4, bank=4000)                          # 10%: home


# ---- pass 5: workers sacrificed on a big maxed bank (4200+) ----

def worker_bot(mmr=4800, n=74, bank=6000):
    b = FakeBot(mmr)
    b.supply_used, b.minerals, b.vespene = 198, bank, 1000
    b.supply_workers = n
    b.workers = FakeUnits(FakeUnit(T.PROBE, (20 + i % 10, 20)) for i in range(n))
    return b


def test_sacrifices_a_few_extra_workers_when_maxed_on_a_big_bank():
    b = worker_bot()
    sent = b.sacrifice_workers(Point2((150, 150)))
    assert sent == min(kb.WORKER_SAC_MAX, 74 - kb.WORKER_SAC_KEEP)
    assert sum(1 for w in b.workers if w.orders and w.orders[-1][0] == "attack") == sent
    assert b.sacrifice_workers(Point2((150, 150))) == 0           # not again for a while
    b._t += kb.WORKER_SAC_EVERY_S + 1
    assert b.sacrifice_workers(Point2((150, 150))) > 0


def test_no_sacrifice_below_its_rank_bank_or_worker_count():
    assert worker_bot(mmr=3050).sacrifice_workers(Point2((150, 150))) == 0
    assert worker_bot(bank=2500).sacrifice_workers(Point2((150, 150))) == 0
    assert worker_bot(n=kb.WORKER_SAC_KEEP).sacrifice_workers(Point2((150, 150))) == 0


def test_bigger_bank_more_production_up_to_the_cap():
    b = FakeBot(4800)
    b.supply_used = 198
    b.minerals = 4000
    assert b.extra_prod() == kb.MAXED_EXTRA_PROD
    b.minerals = 8600
    assert b.extra_prod() == kb.MAXED_EXTRA_PROD + 2
    b.minerals = 40000
    assert b.extra_prod() == kb.MAXED_EXTRA_PROD_MAX


def test_pass5_decision_code_only_reads_its_own_state_and_vision():
    import inspect
    fns = (kb.KuroBot.wave_progress, kb.KuroBot.combat_total, kb.KuroBot.written_off, kb.KuroBot.attack_target,
           kb.KuroBot.sacrifice_workers, kb.KuroBot.hall_room, kb.KuroBot.army_short, kb.KuroBot.idle_production,
           kb.KuroBot.gas_banked, kb.KuroBot.hard_pressed, kb.KuroBot.wave_clock_ok)
    src = "".join(inspect.getsource(f) for f in fns)
    for banned in ("all_units", "all_enemy_units", "debug", "show_map", "enemy_minerals", "raw_data", "observation"):
        assert banned not in src, banned
