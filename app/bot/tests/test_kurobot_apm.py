"""The APM limiter (human_filter): the army can never be locked out by economy orders, and the
level's APM budget still means something. No StarCraft II needed:  python3 -m pytest -q app/bot/tests

Background: in 75 headless games (2026-12-12) economy orders drove the token balance to about
-2,600 and every army order was dropped for the rest of the game."""
from types import SimpleNamespace

import pytest
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

import kurobot as kb
from fakes import FakeBot

LEVELS = [1500, 2000, 2400, 3000, 3600, 4200, 4800, 5400, 6000, 6500]
STEP = 4 / 22.4                    # one bot step at game_step 4, in game seconds
ECON = [A.BARRACKSTRAIN_MARINE, A.COMMANDCENTERTRAIN_SCV, A.CALLDOWNMULE_CALLDOWNMULE, A.EFFECT_STIM_MARINE,
        A.HARVEST_GATHER, A.WARPGATETRAIN_ZEALOT, A.BUILD_CREEPTUMOR_TUMOR, A.EFFECT_CORROSIVEBILE,
        A.MORPH_SUPPLYDEPOT_LOWER, A.EFFECT_INJECTLARVA]
_tag = [10 ** 6]


def unit(type_id=T.MARINE, structure=False):
    _tag[0] += 1
    return SimpleNamespace(tag=_tag[0], type_id=type_id, is_structure=structure, orders=[])


def order(u, ability, target=None, queue=False):
    return SimpleNamespace(unit=u, ability=ability, target=target, queue=queue)


def econ_orders(n):
    """n separate economy order groups (each costs a selection and a command)."""
    b = unit(T.BARRACKS, structure=True)
    return [order(b, ECON[i % len(ECON)], Point2((i, 0))) for i in range(n)]


def run(mmr, seconds, econ_per_s, army="wave", start=600.0):
    """Feed the limiter for `seconds`. Returns the bot, the times an army order went out, and the
    number of actions (2 per group) that passed for economy and for the army."""
    b = FakeBot(mmr, t=start)
    wave = [unit() for _ in range(30)]
    passed_at, econ_acts, army_acts, owed_econ, lowest = [], 0, 0, 0.0, 0.0
    steps = int(seconds / STEP)
    for i in range(steps):
        b._t = start + i * STEP
        owed_econ += econ_per_s * STEP
        n = int(owed_econ)
        owed_econ -= n
        acts = econ_orders(n)
        if army == "wave":          # the whole wave is told to attack a point; the point moves, as targets do
            acts += [order(u, A.ATTACK, Point2((50 + i % 7 * 5, 50))) for u in wave]
        elif army == "flood":       # far more separate army orders than any hands could give
            acts += [order(unit(), A.ATTACK, Point2((j, i))) for j in range(12)]
        out = b.human_filter(acts)
        e = len({(a.ability, a.target) for a in out if a.unit.is_structure})
        m = len({(a.ability, a.target) for a in out if not a.unit.is_structure})
        econ_acts += 2 * e
        army_acts += 2 * m
        if m:
            passed_at.append(b._t)
        lowest = min(lowest, b.apm_tokens)
    return b, passed_at, econ_acts, army_acts, lowest


def longest_gap(times, start, end):
    pts = [start] + times + [end]
    return max(b - a for a, b in zip(pts, pts[1:]))


@pytest.mark.parametrize("mmr", LEVELS)
def test_army_is_never_starved_by_economy_orders(mmr):
    b = FakeBot(mmr)
    rate = b.order_apm() / 60
    wait = kb.knob(kb.ARMY_WAIT, mmr)
    # economy orders at three times the level's whole APM, for ten minutes (the lock-out case)
    b, passed_at, econ_acts, army_acts, lowest = run(mmr, 600, econ_per_s=3 * rate / 2)
    gap = longest_gap(passed_at, 600.0, 1200.0)
    assert gap <= wait + 2 * STEP, (mmr, gap)
    assert gap <= 4.5                                   # "a few seconds" at every level
    assert lowest >= -rate * kb.APM_DEBT_S - 1e-6       # the debt is bounded (it reached -2,600 before)
    # and the army did not get a free pass: one order group per ARMY_WAIT, no more
    assert army_acts <= 2 * (600 / wait + 2)
    # (at the low ranks' small order budgets the owed rule alone can be most of it: that is the point)
    assert army_acts * 60 / 600 <= max(0.5 * b.order_apm(), 2 * 60 / wait) + 1


@pytest.mark.parametrize("mmr", LEVELS)
def test_army_orders_alone_stay_inside_the_levels_apm(mmr):
    b, passed_at, econ_acts, army_acts, lowest = run(mmr, 600, econ_per_s=0, army="flood")
    budget = b.order_apm() / 60 * (600 + 8)            # ten minutes plus the 8 second burst it may save up
    assert army_acts <= budget + 2, (mmr, army_acts, budget)
    assert army_acts >= 0.9 * b.order_apm() / 60 * 600  # and it does get to use its hands


@pytest.mark.parametrize("mmr", LEVELS)
def test_total_stays_inside_the_apm_when_economy_is_in_budget(mmr):
    rate = FakeBot(mmr).order_apm() / 60
    b, passed_at, econ_acts, army_acts, lowest = run(mmr, 600, econ_per_s=0.5 * rate / 2, army="flood")
    # the order budget, plus at most the owed-army guarantee (one group per ARMY_WAIT), which at the small
    # low-rank budgets (Silver: 20 commands a minute) can go past what the economy leaves
    owed = 2 * 600 / kb.knob(kb.ARMY_WAIT, mmr)
    assert econ_acts + army_acts <= rate * (600 + 8) + owed + 2, (mmr, econ_acts, army_acts)
    assert army_acts >= 0.4 * rate * 600                # the army gets what the economy leaves


@pytest.mark.parametrize("mmr", [3000, 4800, 6000])
def test_recovers_at_once_after_an_economy_burst(mmr):
    """The traced game: ~70 warp-in orders every 5 seconds for a minute, then quiet."""
    b = FakeBot(mmr, t=600.0)
    rate = b.order_apm() / 60
    for i in range(int(60 / STEP)):
        b._t = 600 + i * STEP
        b.human_filter(econ_orders(3))
    assert b.apm_tokens >= -rate * kb.APM_DEBT_S - 1e-6
    wave = [unit() for _ in range(30)]
    t0 = b._t
    for i in range(1, 200):
        b._t = t0 + i * STEP
        if b.human_filter([order(u, A.ATTACK, Point2((80, 80))) for u in wave]):
            break
    assert b._t - t0 <= min(kb.knob(kb.ARMY_WAIT, mmr), kb.APM_DEBT_S + 2 / rate) + 2 * STEP


def test_economy_orders_always_pass_and_wait_gets_shorter_up_the_ladder():
    b = FakeBot(3000, t=600.0)
    acts = econ_orders(40)
    assert b.human_filter(acts) == acts
    waits = [kb.knob(kb.ARMY_WAIT, m) for m in LEVELS]
    assert waits == sorted(waits, reverse=True) and waits[-1] >= 1.0


def test_biggest_group_goes_first_when_the_army_is_owed_an_order():
    b = FakeBot(3000, t=600.0)
    b.human_filter(econ_orders(200))                    # deep in debt
    b._t += kb.knob(kb.ARMY_WAIT, 3000) + 1
    wave = [order(unit(), A.ATTACK, Point2((90, 90))) for _ in range(25)]
    stray = [order(unit(), A.MOVE, Point2((30, 30))) for _ in range(2)]
    b.human_filter(stray + wave + econ_orders(50))      # first drop starts the clock
    b._t += kb.knob(kb.ARMY_WAIT, 3000) + STEP
    out = b.human_filter(stray + wave + econ_orders(50))
    army_out = [a for a in out if not a.unit.is_structure]
    assert len(army_out) == 25 and all(a.ability == A.ATTACK for a in army_out)


# ---- pass 6: Blizzard's APM figure (pass 5 replays: 4800 PvP 356-510, TvT 740-970 against ~237) ----

def test_hands_work_in_real_minutes_at_blizzards_figure_over_the_scale():
    b = FakeBot(4800)
    assert b.apm_real() == pytest.approx(b.apm_target() / kb.BLIZZARD_APM_SCALE)
    assert kb.BLIZZARD_APM_SCALE == pytest.approx(1.4)


@pytest.mark.parametrize("mmr", LEVELS)
def test_one_army_unit_is_reordered_at_most_every_unit_reorder_s(mmr):
    b = FakeBot(mmr, t=600.0)
    b.human_filter([])                                  # (sets the limiter up)
    u = unit()
    passed = []
    for i in range(int(60 / STEP)):
        b._t = 600 + i * STEP
        b.apm_tokens = 1e9                              # hands to spare: only the re-order pace limits
        if b.human_filter([order(u, A.ATTACK, Point2((50 + i, 50)))]):
            passed.append(b._t)
    gaps = [y - x for x, y in zip(passed, passed[1:])]
    want = min(max(60 / b.apm_real() * 2.2, kb.knob(kb.UNIT_REORDER_S, mmr)), 0.75 * kb.knob(kb.ARMY_WAIT, mmr))
    assert min(gaps) >= want - 1e-6
    assert len(passed) <= 60 / want + 1


def test_army_unit_abilities_count_against_the_army_budget():
    """Siege/unsiege, stim, blink and bile were economy orders (unlimited): pass 5 TvT 970 Blizzard APM."""
    b = FakeBot(4800, t=600.0)
    b.human_filter(econ_orders(400))                    # deep in debt
    tanks = [unit(T.SIEGETANK) for _ in range(10)]
    out = b.human_filter([order(t, A.SIEGEMODE_SIEGEMODE) for t in tanks])
    assert out == []                                    # waits like an army order
    b._t += kb.knob(kb.ARMY_WAIT, 4800) + STEP
    b.human_filter([order(t, A.SIEGEMODE_SIEGEMODE) for t in tanks])
    b._t += kb.knob(kb.ARMY_WAIT, 4800) + STEP
    assert len(b.human_filter([order(t, A.SIEGEMODE_SIEGEMODE) for t in tanks])) == 10   # owed: one group
    queen = unit(T.QUEEN)
    larva = unit(T.LARVA)
    econ = [order(queen, A.EFFECT_INJECTLARVA), order(larva, A.LARVATRAIN_DRONE)]
    assert b.human_filter(econ) == econ                 # macro units stay economy


def test_a_nearby_new_target_point_is_not_a_new_order():
    b = FakeBot(4800, t=600.0)
    u = unit()
    u.orders = [SimpleNamespace(ability=SimpleNamespace(id=A.ATTACK, exact_id=A.ATTACK), target=Point2((50, 50)))]
    near = kb.knob(kb.RETARGET_DIST, 4800)
    assert b.human_filter([order(u, A.ATTACK, Point2((50 + near - 0.5, 50)))]) == []
    b._t += 5
    assert len(b.human_filter([order(u, A.ATTACK, Point2((50 + near + 0.5, 50)))])) == 1
