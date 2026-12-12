"""Scouting, first attack and attack waves by league (2017 ladder pack).
No StarCraft II needed:  python3 -m pytest -q app/bot/tests"""
import random

import pytest

import kurobot as kb
from fakes import FakeBot

ANCHORS = dict(kb.LEAGUE_ANCHORS)


@pytest.mark.parametrize("league", ["Silver", "Gold", "Platinum", "Diamond", "Master", "Grandmaster"])
def test_scouting_share_by_league(league):
    random.seed(7)
    bots = [FakeBot(ANCHORS[league]) for _ in range(3000)]
    share = sum(b.cfg["scout"] for b in bots) / len(bots)
    assert share == pytest.approx(kb.SCOUT_CHANCE[league], abs=0.035)
    for b in bots[:200]:
        assert kb.SCOUT_WINDOW[0] <= b.scout_times[0] <= kb.SCOUT_WINDOW[1]


def test_no_cliff_at_4200():
    random.seed(8)
    share = lambda m: sum(FakeBot(m).cfg["scout"] for _ in range(1500)) / 1500     # noqa: E731
    assert 0.25 < share(2400) < share(3300) < share(4100) < share(4300) < 0.95
    assert share(4300) - share(4100) < 0.1


# ---- first attack and attack waves (FIRST_ATTACK, WAVES_PER_10) ----
from types import SimpleNamespace                                        # noqa: E402

from sc2.ids.ability_id import AbilityId as A                            # noqa: E402
from sc2.ids.unit_typeid import UnitTypeId as T                          # noqa: E402
from sc2.position import Point2                                          # noqa: E402

from fakes import FakeUnit, FakeUnits, ENEMY_MAIN, ENEMY_NATURAL        # noqa: E402

THIRD = (120, 160)
MEASURED = {"Silver": (0.572, 416), "Gold": (0.654, 388), "Platinum": (0.795, 346), "Diamond": (0.91, 240),
            "Master": (0.973, 202), "Grandmaster": (0.981, 194)}     # sc2-data section 11, median 6:56 ... 3:14


def real_bot(mmr):
    return kb.KuroBot(str(mmr), profile=dict(style="standard", log_dir="/nonexistent"))


@pytest.mark.parametrize("league", list(MEASURED))
def test_first_attack_share_and_time_by_league(league):
    random.seed(11)
    bots = [real_bot(ANCHORS[league]) for _ in range(3000)]
    times = sorted(b.next_poke_at for b in bots if b.next_poke_at is not None)
    share, med = MEASURED[league]
    assert len(times) / len(bots) == pytest.approx(share, abs=0.03)
    assert times[len(times) // 2] == pytest.approx(med, abs=15)
    assert times[0] >= 150                                   # "after 2:30", as measured


def test_first_attack_gets_earlier_up_the_ladder():
    random.seed(12)
    med = []
    for lg in MEASURED:
        ts = sorted(t for t in (real_bot(ANCHORS[lg]).next_poke_at for _ in range(1500)) if t is not None)
        med.append(ts[len(ts) // 2])
    assert med == sorted(med, reverse=True)


def poke_bot(mmr, t=0.0, n=10):
    b = FakeBot(mmr, t=t)
    b.scout_targets = [Point2(ENEMY_MAIN), Point2(ENEMY_NATURAL), Point2(THIRD)]
    b.army(n)
    return b


def test_poke_goes_out_when_due_with_a_small_squad_at_the_natural_or_third():
    random.seed(13)
    b = poke_bot(2920, t=400.0)
    b.next_poke_at = 399.0
    rest = b.run_poke(b.army_units())
    squad = b.army_units().tags_in(b.poke_tags)
    assert squad.amount == int(kb.knob(kb.POKE_SIZE, 2920)) and rest.amount == 10 - squad.amount
    assert b.poke_target in (Point2(ENEMY_NATURAL), Point2(THIRD))
    assert all(u.orders[-1] == ("attack", b.poke_target) for u in squad)
    # the next wave is one wave gap away (x 0.6-1.4)
    gap = 600 / kb.WAVES_PER_10["Platinum"]
    assert 400 + 0.6 * gap - 1 <= b.next_poke_at <= 400 + 1.4 * gap + 1
    assert any("poke with" in ln for ln in b.lines)


def test_poke_ends_after_its_time_when_half_is_lost_or_at_a_bigger_army():
    for case in ("time", "losses", "bigger", "closing"):
        random.seed(14)
        b = poke_bot(2920, t=400.0)
        b.next_poke_at = 399.0
        b.run_poke(b.army_units())
        squad = list(b.army_units().tags_in(b.poke_tags))
        if case == "time":
            b._t += kb.POKE_S + 1
        elif case == "losses":
            b.units = FakeUnits([u for u in b.units if u not in squad[: len(squad) // 2 + 1]])
        elif case == "bigger":
            b.enemy(8, tuple(squad[0].position))
        else:
            b.attacking = b.closing = True
        b._t += 1
        rest = b.run_poke(b.army_units())
        assert not b.poke_tags, case
        assert rest.amount == b.army_units().amount, case
        assert any("poke over" in ln for ln in b.lines), case


def test_no_poke_while_attacking_under_attack_or_cheesing_and_none_without_units():
    for case in ("attacking", "threat", "cheese", "no units"):
        b = poke_bot(2920, t=400.0, n=0 if case == "no units" else 10)
        b.next_poke_at = 399.0
        if case == "attacking":
            b.attacking = True
        elif case == "threat":
            b.threats = FakeUnits([FakeUnit(T.ZEALOT, (22, 22))])
        elif case == "cheese":
            b.cheese = "pool12"
        b.run_poke(b.army_units())
        assert not b.poke_tags, case
    assert b.next_poke_at == 400.0 + 15                  # not enough units: looks again shortly


def test_a_main_attack_counts_as_a_wave():
    random.seed(15)
    b = poke_bot(4600, t=500.0)
    b.next_poke_at = 520.0
    b.note_wave()                                         # e.g. "moving out" in army_control
    assert b.next_poke_at >= 500 + 0.6 * 600 / kb.WAVES_PER_10["Master"] - 1


@pytest.mark.parametrize("league", ["Silver", "Gold", "Platinum", "Diamond", "Master", "Grandmaster"])
def test_waves_per_ten_minutes_when_the_main_army_never_attacks(league):
    """Pokes alone, after the first wave: the measured attack-wave rate (a floor: main attacks add to it
    when they come more often than the measured rate)."""
    random.seed(16)
    mmr = ANCHORS[league]
    waves, minutes = 0, 0.0
    for _ in range(20):
        b = poke_bot(mmr, t=300.0)
        b.note_wave()
        while b._t < 300 + 7200:            # long runs: the wave that starts the run is not counted
            b._t += 2.0
            b.run_poke(b.army_units())
        waves += b.pokes
        minutes += 120
    rate = waves / minutes * 10
    assert rate == pytest.approx(kb.WAVES_PER_10[league], rel=0.2), rate


@pytest.mark.parametrize("mmr", [1350, 2000])
def test_poke_orders_get_through_the_limiter_at_low_rank_budgets(mmr):
    """The army-owed rule (one order group per ARMY_WAIT) still frees a poke squad when economy orders
    use up a Bronze/Silver budget (15-20 commands a minute)."""
    b = FakeBot(mmr, t=600.0)
    step = 4 / 22.4
    barracks = SimpleNamespace(tag=1, type_id=T.BARRACKS, is_structure=True, orders=[])
    econ = lambda n: [SimpleNamespace(unit=barracks, ability=A.BARRACKSTRAIN_MARINE, target=Point2((i, 0)),  # noqa: E731
                                      queue=False) for i in range(n)]
    b.human_filter(econ(100))                             # deep in debt
    squad = [SimpleNamespace(tag=9000 + i, type_id=T.ZERGLING, is_structure=False, orders=[]) for i in range(4)]
    t0 = b._t
    while True:
        b._t += step
        out = b.human_filter(econ(3) + [SimpleNamespace(unit=u, ability=A.ATTACK, target=Point2((150, 150)),
                                                        queue=False) for u in squad])
        if any(not a.unit.is_structure for a in out):
            break
        assert b._t - t0 < 10
    assert b._t - t0 <= kb.knob(kb.ARMY_WAIT, mmr) + 2 * step


def test_poke_through_army_control_comes_home_and_leaves_the_main_army_alone():
    random.seed(17)
    b = poke_bot(2920, t=400.0)
    b.next_poke_at = 399.0
    for _ in range(60):
        b.tick(1.0)
    assert [ln for ln in b.lines if "poke" in ln][:2] == [ln for ln in b.lines if "poke" in ln]
    assert "poke with" in b.lines[0] and "poke over" in b.lines[1]
    assert not b.attacking and not b.poke_tags          # the legacy poke_end never ended anything
