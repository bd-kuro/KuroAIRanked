"""Attention lapses (LAPSES): stretches with no orders at the measured rates (2017 ladder pack,
sc2-data section 11). No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import asyncio
import random
from types import SimpleNamespace

import pytest
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as T

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits

ANCHORS = dict(kb.LEAGUE_ANCHORS)
# measured: (10 s+ stretches per 10 min, 20 s+ per 10 min, share of games with a 10 s+ stretch,
# median longest stretch in a game, s)
MEASURED = {"Silver": (3.23, 0.37, 0.819, 15.5), "Gold": (1.85, 0.17, 0.685, 12.3),
            "Platinum": (1.11, 0.09, 0.554, 10.5), "Diamond": (0.36, 0.03, 0.245, 7.4),
            "Master": (0.14, 0.02, 0.103, 5.3), "Grandmaster": (0.07, 0.002, 0.058, 4.2)}


def play(mmr, seconds=600.0, n=800, seed=1):
    """n quiet games of `seconds`, each with its own hands draw: the lapses each one had."""
    random.seed(seed)
    games = []
    for _ in range(n):
        b = FakeBot(mmr, t=0.0)
        b.hands_u = kb.draw_macro_u("standard")
        b.hands_u = max(0.0, min(1.0, b.hands_u + random.uniform(-0.15, 0.15)))    # as in KuroBot
        rate, _ = b.lapse_rate()
        b.next_lapse_at = random.expovariate(rate)
        while b._t < seconds:
            b._t += 0.5
            b.update_lapse()
        games.append([d for _, d in b.lapses])
    return games


@pytest.mark.parametrize("league", list(MEASURED))
def test_lapse_rates_and_lengths_are_the_measured_ones(league):
    r10, r20, share10, longest = MEASURED[league]
    games = play(ANCHORS[league], seed=1 + list(MEASURED).index(league))
    n = len(games)
    got10 = sum(d >= 10 for g in games for d in g) / n
    got20 = sum(d >= 20 for g in games for d in g) / n
    assert got10 == pytest.approx(r10, rel=0.2, abs=0.02), got10
    assert got20 == pytest.approx(r20, rel=0.6, abs=0.01), got20
    # the shape across games: how many games have a 10 s+ stretch
    assert sum(any(d >= 10 for d in g) for g in games) / n == pytest.approx(share10, abs=0.08)
    # and the longest stretch per game (real players also pause 2-4 s without lapsing: the bot does not
    # model those, so only where lapses decide it)
    if longest >= 10:
        mx = sorted(max(g, default=0) for g in games)
        assert mx[n // 2] == pytest.approx(longest, abs=2.0)


def test_lapses_are_10_to_20_s_mostly_and_never_past_the_cap():
    games = play(ANCHORS["Silver"], n=300)
    ds = [d for g in games for d in g]
    long = [d for d in ds if d >= 10]
    assert 0.8 <= sum(d < 20 for d in long) / len(long) <= 0.95
    assert min(ds) >= kb.LAPSE_MIN_S and max(ds) <= kb.LAPSE_MAX_S


def test_every_league_lapses_sometimes_and_the_spread_comes_from_the_hands():
    assert kb.lapse_mult(1.0) == kb.LAPSE_MULT_MIN > 0          # never perfect
    assert kb.lapse_mult(0.0) == kb.LAPSE_MULT_MAX
    random.seed(2)
    xs = [kb.lapse_mult(random.random()) for _ in range(20000)]
    assert sum(xs) / len(xs) == pytest.approx(1.0, abs=0.05)    # the league mean holds over games
    for lg in ("Grandmaster", "Pro"):
        b = FakeBot(ANCHORS[lg])
        b.hands_u = 1.0
        assert b.lapse_rate()[0] > 0


def test_a_due_lapse_waits_for_a_quiet_moment():
    b = FakeBot(2000, t=600.0)
    b.next_lapse_at = 600.0
    b.army(5, pos=(100, 100))
    b.enemy(5, (105, 100))                                       # a fight
    for _ in range(20):
        b._t += 0.5
        assert not b.update_lapse()
    b.enemy_units = FakeUnits()
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22))])        # its base under attack
    b._t += 1.0
    assert not b.update_lapse()
    b.threats = FakeUnits()
    b._t += 1.0
    assert b.update_lapse() and b.lapsing()
    assert b.lapse_until - b._t >= kb.LAPSE_MIN_S


def test_nothing_goes_out_during_a_lapse_and_threats_wait_for_its_end():
    b = FakeBot(2000, t=600.0)
    b.next_lapse_at = 600.0
    b._t += 0.5
    assert b.update_lapse()
    rax = SimpleNamespace(tag=1, type_id=T.BARRACKS, is_structure=True, orders=[])
    acts = [SimpleNamespace(unit=rax, ability=A.BARRACKSTRAIN_MARINE, target=None, queue=False)]
    assert b.human_filter(acts) == [] and b.lapse_dropped == 1
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22))])
    assert not kb.KuroBot.noticed_threats(b)
    b.cfg["decide"] = 1.0
    end = b.lapse_until
    while b._t < end:
        b._t += 0.25
        assert b._t >= end or not kb.KuroBot.noticed_threats(b)
    while not kb.KuroBot.noticed_threats(b):
        b._t += 0.25
    assert b._t - end <= 1.4 + 0.5
    assert b.human_filter(acts) == acts


def test_the_step_gives_no_orders_during_a_lapse():
    """_step during a lapse runs only bookkeeping, the camera and the invisible hands."""
    def ran(lapse):
        b = FakeBot(2000, t=600.0)
        b.townhalls = FakeUnits([FakeUnit(T.HATCHERY, (20, 20))])
        b.next_lapse_at = 600.0 if lapse else None
        b.last_macro = b.last_army = b.last_distribute = -99.0
        names = []

        async def safe(name, fn):
            names.append(name)

        async def no_gg():
            return False
        b._safe, b.maybe_gg, b.take_sample = safe, no_gg, lambda: None
        b.cfg["scout"] = True
        asyncio.run(b._step(0))
        return set(names)
    quiet, busy = ran(lapse=True), ran(lapse=False)
    orders = {"harassment", "distribute", "scout", "zerg_macro", "injects", "creep", "army"}
    assert orders <= busy
    assert not (orders & quiet)
    assert {"track", "bank", "camera", "hands", "chat"} <= quiet


def test_lapse_lines_in_the_log_for_long_ones_only():
    random.seed(4)
    b = FakeBot(1350, t=0.0)
    rate, _ = b.lapse_rate()
    b.next_lapse_at = 1.0
    while b._t < 3600:
        b._t += 0.5
        b.update_lapse()
    longs = [d for _, d in b.lapses if d >= 10]
    assert len([ln for ln in b.lines if "attention lapse" in ln]) == len(longs) > 0


def test_switch_off():
    old = kb.LAPSES_ON
    try:
        kb.LAPSES_ON = False
        b = kb.KuroBot("2000", profile=dict(style="standard", log_dir="/nonexistent"))
        assert b.next_lapse_at is None
    finally:
        kb.LAPSES_ON = old


def test_summary_line_for_the_pc_runs():
    random.seed(5)
    b = FakeBot(2000, t=0.0)
    b.next_lapse_at = 1.0
    while b._t < 1200:
        b._t += 0.5
        b.update_lapse()
    line = b.attention_summary()
    assert line.startswith(f"attention: {len(b.lapses)} lapses") and "pokes 0" in line


# ---- no lapse while defending (LAPSE_CALM_S; pass 3: 10-21 s lapses right after pulling the army home) ----

def due_bot(mmr=3050):
    b = FakeBot(mmr, t=600.0)
    b.next_lapse_at = 600.0
    return b


def test_no_lapse_for_a_while_after_pulling_the_army_home_to_defend():
    b = due_bot()
    b.army(10, pos=(100, 100))
    b.attacking = True
    b.wave_tags = set(b.units.tags)
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22), value=800)])
    b.army_control()
    assert any("pulling the army home" in ln for ln in b.lines)
    b.threats = FakeUnits()                                     # the raiders walk off
    while b._t < 600 + kb.LAPSE_CALM_S - 1:
        b._t += 1.0
        assert not b.update_lapse()
    b._t += 2.0
    assert b.update_lapse() and b.lapsing()


def test_damage_and_raids_keep_it_alert():
    b = due_bot()
    asyncio.run(b.on_unit_took_damage(FakeUnit(T.PROBE, (22, 22)), 5.0))   # the game's under-attack alert
    b._t += kb.LAPSE_CALM_S - 1
    assert not b.update_lapse()
    b._t += 2
    assert b.update_lapse()
    b = due_bot()
    b.incident = dict(noticed=True)                              # a raid it is handling
    b._t += 60
    assert not b.update_lapse()


def test_attackers_at_a_base_whose_town_hall_died_still_count():
    """3000 PvAI, pass 3: a 16 s lapse while its natural was being killed (the nexus was already gone)."""
    b = due_bot()
    b.structures = FakeUnits([FakeUnit(T.PYLON, (60, 60)), FakeUnit(T.GATEWAY, (62, 60))])
    b.enemy(4, (64, 61))
    b._t += 60
    assert not b.update_lapse()
    b.enemy_units = FakeUnits()
    b._t += 1
    assert b.update_lapse()


def test_home_army_sent_at_attackers_is_defending():
    b = due_bot()
    b.army(6, pos=(30, 30))
    b.threats = FakeUnits([FakeUnit(T.ZEALOT, (25, 25), value=100)])
    b.army_control()
    assert b.last_alarm == b._t


# ---- queued before looking away (LAPSE_QUEUE; pass 3: 3000 Protoss with 9 army units at 5:00) ----

def test_the_step_a_lapse_starts_queues_production_and_nothing_else():
    b = due_bot(2000)
    b._t += 0.5
    assert b.update_lapse() and b.lapse_queue_due
    gate = SimpleNamespace(tag=1, type_id=T.GATEWAY, is_structure=True, orders=[])
    larva = SimpleNamespace(tag=2, type_id=T.LARVA, is_structure=False, orders=[])
    stalker = SimpleNamespace(tag=3, type_id=T.STALKER, is_structure=False, orders=[])
    acts = [SimpleNamespace(unit=gate, ability=A.GATEWAYTRAIN_STALKER, target=None, queue=False),
            SimpleNamespace(unit=larva, ability=A.LARVATRAIN_DRONE, target=None, queue=False),
            SimpleNamespace(unit=stalker, ability=A.ATTACK, target=None, queue=False)]
    b.lapse_queueing = True                                      # (set by queue_before_lapse)
    out = b.human_filter(acts)
    assert [a.unit.tag for a in out] == [1, 2] and b.lapse_dropped == 1
    assert b.human_filter(acts) == []                            # only that one step


def test_the_step_runs_the_queue_once_when_a_lapse_starts():
    b = FakeBot(2000, t=600.0)
    b.townhalls = FakeUnits([FakeUnit(T.HATCHERY, (20, 20))])
    b.next_lapse_at = 600.0
    b.last_macro = b.last_army = b.last_distribute = -99.0
    names = []

    async def safe(name, fn):
        names.append(name)
        if name == "queue":
            b.lapse_queue_due = False

    async def no_gg():
        return False
    b._safe, b.maybe_gg, b.take_sample = safe, no_gg, lambda: None
    asyncio.run(b._step(0))
    assert "queue" in names
    names.clear()
    b._t += 1.0
    asyncio.run(b._step(1))
    assert "queue" not in names and "army" not in names


def test_queue_trains_on_idle_buildings_with_the_races_pick(monkeypatch):
    from sc2.data import Race
    b = due_bot(3050)
    b.race = Race.Protoss
    b.townhalls = FakeUnits([FakeUnit(T.NEXUS, (20, 20))])
    called = []
    monkeypatch.setattr(b, "make_workers", lambda t: called.append(("workers", t, b.distracted)))

    async def units():
        called.append(("army", None, b.distracted))
    monkeypatch.setattr(b, "protoss_units", units)
    monkeypatch.setattr(b, "wants_army", lambda: True)
    b.distracted = True                                          # a distracted macro look is not a queue
    b.lapse_queue_due = True
    asyncio.run(b.queue_before_lapse())
    assert called == [("workers", T.PROBE, False), ("army", None, False)]
    assert b.lapse_queueing and not b.lapse_queue_due and b.distracted


# ---- pass 5: lapses owed during fights come afterwards; a decisive fight is calm-breaking ----

@pytest.mark.parametrize("league", ["Silver", "Platinum"])
def test_lapse_rate_holds_with_a_fight_every_two_and_a_half_minutes(league):
    """Pass 4: 0.54 per 10 min at 3000 (measured Platinum 1.11) once lapses waited for quiet moments."""
    r10 = MEASURED[league][0]
    random.seed(31)
    n, long = 300, 0
    for _ in range(n):
        b = FakeBot(ANCHORS[league], t=0.0)
        b.hands_u = max(0.0, min(1.0, kb.draw_macro_u("standard") + random.uniform(-0.15, 0.15)))
        rate, _ = b.lapse_rate()
        b.next_lapse_at = random.expovariate(rate)
        while b._t < 600:
            b._t += 0.5
            if int(b._t) % 150 < 30:                             # 30 s of fighting every 2:30
                b.note_alarm()
            b.update_lapse()
        long += sum(d >= 10 for _, d in b.lapses)
    assert long / n == pytest.approx(r10, rel=0.25)


def test_no_lapse_right_after_a_decisive_fight():
    b = due_bot()
    b.fight_log = [(b._t - 10, 0, 0)]
    b.fight_t = -99
    b.score.killed_minerals_army += 3000
    b.note_fights()
    assert any("decisive fight won" in ln for ln in b.lines)
    b._t += kb.LAPSE_CALM_S - 1
    assert not b.update_lapse()
    b._t += 2
    assert b.update_lapse()
