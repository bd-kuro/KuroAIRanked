"""Generated regressions against real decision methods. Each docstring identifies the fix."""
import asyncio
import itertools
import random
from bisect import bisect_right
from math import isclose

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

import kurobot as kb
from fakes import FakeBot, FakeUnit, FakeUnits
import test_fair_observation as fog
import test_terran_relocation as move
from test_resume_site import setup_case
from test_poke_defense import approach
from test_pressure_focus import lapse
from test_counterloss import just_won


@pytest.fixture(autouse=True)
def seeded():
    state, tag = random.getstate(), FakeUnit._next
    try:
        random.seed(0x16DEC)
        yield
    finally:
        random.setstate(state)
        FakeUnit._next = tag


def test_league_boundaries():
    """d285b3f: exact integer season 69 assignment including each side of transitions."""
    cuts = (1680, 2320, 2720, 3120, 4240, 4954)
    names = 'Bronze Silver Gold Platinum Diamond Masters Grandmaster'.split()
    for mmr in range(10001):
        assert kb.league_for(mmr) == names[bisect_right(cuts, mmr)]


@pytest.mark.parametrize("race", "TPZ")
def test_time_plans(race):
    """b61387b, 7f353bc, c53d258: all deadlines respected, research stays causal."""
    rng = random.Random(47)
    for _ in range(512):
        mmr, u = rng.randrange(1000, 7501), rng.random()
        times = kb.draw_base_times(mmr, race, u, rng)
        assert len(times) == 3
        assert all(t - prev >= 60 - 1e-9 and t <= cap
                   for prev, t, cap in zip((0, *times), times, kb.base_latest(mmr, race)))
        p = kb.draw_upgrade_plan(mmr, u, rng)
        for first, after, gap in [('first', 'pair1', 0), ('first', 'lvl2', kb.UPGRADE_GAPS[0]),
                                  ('lvl2', 'pair2', 0), ('pair1', 'pair2', kb.UPGRADE_GAPS[0]),
                                  ('lvl2', 'lvl3', kb.UPGRADE_GAPS[1])]:
            if p[after] is not None:
                assert p[first] is not None and p[after] >= p[first] + gap
        prev_w = prev_a = 0
        for t in sorted({v + d for v in p.values() if v is not None for d in (-.01, 0, .01)} | {3600}):
            w, a = kb.plan_levels(p, t)
            assert prev_w <= w <= 3 and prev_a <= a <= w
            prev_w, prev_a = w, a


def test_macro_bounds():
    """ae1a13b: more training cannot cut worker demand, consumption cannot raise it."""
    rng = random.Random(78)
    for _ in range(2048):
        t, cap, saturation = rng.randrange(180, 3601), rng.randrange(20, 101), rng.randrange(128)
        trained, eaten = rng.randrange(40, 200), rng.randrange(15)
        def goal(count, lost):
            return kb.worker_goal(t, count, saturation, cap, lost)
        x = goal(trained, eaten)
        assert goal(trained, eaten+1) <= x <= goal(trained+1, eaten)
        assert x <= min(cap, max(22, saturation))


def test_wave_budget_and_hands():
    """469d610, 7df96b9, bfe5273: tempo and command limits for all skill bands."""
    for row in kb.FIRST_ATTACK.values():
        times = [kb.first_poke_time(row, i/100) for i in range(101)]
        assert times == sorted(times) and times[0] >= kb.FIRST_POKE_MIN
    for mmr in range(1100, 7001, 101):
        b = FakeBot(mmr)
        previous = 0
        for i in range(21):
            b.hands_u = i/20
            assert previous <= b.order_apm() <= min(b.apm_target(), b.orders_target()*2)
            assert isclose(b.apm_real()*kb.BLIZZARD_APM_SCALE, b.apm_target())
            previous = b.order_apm()
        b.last_kill_push_t = b.last_wave_t = b.time
        b.next_poke_at = b.time + 1000
        for trade, urgent, dt in itertools.product((False, True), (False, True),
                                                  (0, kb.KILL_PUSH_COOLDOWN_S-.1, kb.KILL_PUSH_COOLDOWN_S)):
            b.trading = lambda: trade
            b._t = b.last_wave_t + dt
            assert b.wave_clock_ok(urgent) == (trade or (urgent and dt >= kb.KILL_PUSH_COOLDOWN_S))


def test_bank_requires_continuous_surplus():
    """aff218b, 662298c: a bank must not inherit elapsed time after dipping below threshold."""
    rng = random.Random(11)
    for mmr in range(1200, 6201, 107):
        trigger, delay = kb.bank_trigger(mmr)
        since, start = None, None
        for now in range(250):
            amount = trigger + rng.choice([-1, 0, 1, 999]) if now % 60 < 10 else trigger+1
            if amount <= trigger:
                start = None
            elif start is None:
                start = now
            since, banked = kb.bank_state(since, now, amount, trigger, delay)
            assert since == start and banked == (start is not None and now >= start + delay)


def test_building_and_mineral_safety():
    """407d8ac, b61387b, f4e161e, 18c1f0a: own, depleted, remembered and hostile sites."""
    rng = random.Random(100)
    spots = [Point2((i*30+10, 60)) for i in range(6)]
    for _ in range(128):
        b = FakeBot()
        b.expansion_locations_list = spots[:]
        rng.shuffle(b.expansion_locations_list)
        live = 0
        allowed, safe = set(), set()
        for p in spots:
            count = rng.randrange(9)
            army = rng.choice([0, kb.EXPAND_ARMY_VALUE, kb.EXPAND_ARMY_VALUE+1])
            kind = rng.choice(('ours', 'seen', 'remembered', 'free'))
            fields = [FakeUnit(T.MINERALFIELD, p) for _ in range(count)]
            b.mineral_field.extend(fields)
            if kind == 'ours':
                b.townhalls.append(FakeUnit(T.HATCHERY, p))
                live += int(count >= 3)
            elif kind == 'seen':
                b.enemy_structures.append(FakeUnit(T.NEXUS, p))
            elif kind == 'remembered':
                b.scouted_sites[p] = T.NEXUS
            elif count >= 3 and army <= kb.EXPAND_ARMY_VALUE:
                allowed.add(p)
            if kind in ('ours', 'free'):
                safe.update(f.tag for f in fields)
            if army:
                b.enemy(1, p, value=army)
        assert b.live_bases() == live
        assert b.hall_room() == (live < b.max_bases_now() and
                                 len(b.townhalls) < b.max_bases_now() + kb.MAX_HALLS_EXTRA)
        assert set(b.expansion_candidates()) == allowed
        assert b.far_minerals(b.start_location).tags == safe


def test_orders_conserve_supply():
    """18c1f0a: no same-frame double charge across mixed engine callbacks."""
    rng = random.Random(18)
    for _ in range(128):
        b = FakeBot()
        b.supply_used, b.supply_left = 60, 140
        cost = 0
        producer = FakeUnit(T.BARRACKS)
        for _ in range(24):
            spent = rng.randrange(1, 5)
            accept, auto = rng.choice([(False, False), (True, False), (True, True)])
            def order(_):
                if auto:
                    b.supply_used += spent
                    b.supply_left -= spent
                return accept
            producer.train = order
            b.calculate_supply_cost = lambda _: spent
            b.train_at(producer, T.MARINE)
            cost += spent * accept
            assert (b.supply_used, b.supply_left) == (60+cost, 140-cost)


def test_worker_budget():
    """902e706, 18c1f0a: pending, busy and scarce supply all bind in one frame."""
    rng = random.Random(91)
    for _ in range(512):
        b = FakeBot(t=rng.randrange(150, 900))
        b.race, unit = rng.choice([(Race.Terran, T.SCV), (Race.Protoss, T.PROBE)])
        n, pending, slots = rng.randrange(1, 8), rng.randrange(8), rng.randrange(8)
        b.townhalls = FakeUnits(FakeUnit(b.townhall_type) for _ in range(n))
        ready = 0
        for hall in b.townhalls:
            if rng.random() < .25:
                hall.orders.append("busy")
            else:
                ready += 1
            hall.train = lambda u, h=hall: h.orders.append(u) or True
        b.supply_workers = rng.randrange(15, 56)
        target = b.supply_workers + rng.randrange(-3, 16)
        b.worker_target = lambda: target
        b.already_pending = lambda _: pending
        b.calculate_supply_cost = lambda _: 1
        b.can_afford = lambda _: True
        b.opener_active = lambda: False
        b.supply_left = slots
        b.make_workers(unit)
        expected = max(0, min(ready, slots, target-b.supply_workers-pending))
        assert sum(h.orders == [unit] for h in b.townhalls) == expected
        assert b.supply_left == slots-expected and all(len(h.orders) <= 1 for h in b.townhalls)


def test_hidden_contacts_noninterference():
    """18c1f0a: permute invisible distractions, keep the same fair state on both builds."""
    rng = random.Random(8)
    for build, show in itertools.product((81000, 90000), (False, True)):
        b = fog.game(build=build)
        for turn in range(20):
            objects = [fog.unit(17, T.ZERGLING)] if show else []
            for tag in range(18, 40):
                pos = rng.choice([fog.FIRST, fog.SECOND, fog.THIRD])
                display = rng.choice([fog.D.Hidden, fog.D.Snapshot, fog.D.Visible])
                cloak = rng.choice([fog.C.Cloaked, fog.C.CloakedUnknown])
                objects.append(fog.unit(tag, display=display, cloak=cloak, pos=pos))
            rng.shuffle(objects)
            fog.observe(b, *objects, vision=[fog.FIRST, fog.SECOND])
            expected = {17} if show else set()
            assert b.enemy_units.tags == expected and set(b.enemy_army_seen) == expected
            assert not b.cloak_threat and T.DARKTEMPLAR not in b.seen_enemy_types
            assert b.enemy_race == (Race.Zerg if show else Race.Random)


def test_site_memory_requires_sight_to_forget():
    """18c1f0a: remembered positions survive arbitrary fog intervals, not cleared terrain."""
    for frames in range(1, 9):
        b = fog.game()
        fog.observe(b, fog.unit(7, T.NEXUS, pos=fog.THIRD), vision=[fog.THIRD])
        for _ in range(frames):
            fog.observe(b, fog.unit(7, T.NEXUS, fog.D.Snapshot, pos=fog.THIRD))
            assert not b.enemy_structures and b.attack_target(fog.HOME) == fog.THIRD
        fog.observe(b, vision=[fog.THIRD])
        assert fog.THIRD not in b.known_enemy_sites()
        assert b.attack_target(fog.HOME) == fog.FIRST


def test_scout_route_permutation():
    """18c1f0a: map rotation and sight never send scouts back into a fortified front."""
    b = FakeBot()
    nat, left, right = Point2((150, 150)), Point2((120, 165)), Point2((166, 115))
    for sites in itertools.permutations([nat, b.enemy_start, left, right]):
        b.scout_targets = list(sites)
        for defense, a, z in itertools.product((T.BUNKER, T.PHOTONCANNON, T.SPINECRAWLER),
                                               (False, True), (False, True)):
            visible = [p for p, seen in ((left, a), (right, z)) if seen]
            b.is_visible = lambda pos: pos in visible
            b.scouted_sites = {nat: defense}
            assert b.scout_route() == [p for p in (left, right) if p not in visible][:1]


def test_raid_reaction_truth_table():
    """18c1f0a: disengage only when the fortress can threaten this squad."""
    for ground, ready, nearby, seen in itertools.product((False, True), repeat=4):
        b = approach()
        f = FakeUnit(T.PLANETARYFORTRESS, b.poke_target if nearby else b.start_location)
        f.is_ready, f.is_snapshot = ready, not seen
        for unit in b.units:
            unit.is_flying = not ground
        b.enemy_structures = FakeUnits([f])
        b.run_poke(b.units)
        assert (not b.poke_tags) == (ground and ready and nearby and seen)


def test_alarm_is_idempotent():
    """0515e1e, 807fc03, 18c1f0a: no extensions or repeated rolls during a lapse."""
    async def run():
        rng = random.Random(10)
        for _ in range(128):
            b = FakeBot(t=500)
            b.threats = FakeUnits([FakeUnit(T.ZERGLING)])
            b.next_lapse_at = b.time
            assert not b.update_lapse()
            b.base_attention = rng.random()
            duration = rng.uniform(5, 25)
            lapse(b, duration)
            b._t += rng.uniform(0, duration-1)
            await b.on_unit_took_damage(FakeUnit(T.MARINE), 1)
            assert b.lapse_until == 500 + duration
            deadline = None
            for _ in range(5):
                await b.on_unit_took_damage(FakeUnit(rng.choice([T.SCV, T.PROBE, T.DRONE])), 1)
                assert b.time <= b.lapse_until <= 500 + duration
                assert isclose(b.lapse_total, b.lapse_until-500)
                if deadline is not None:
                    assert deadline == b.lapse_until
                deadline = b.lapse_until
    asyncio.run(run())


def test_recovery_worker_matching():
    """18c1f0a: each eligible worker and abandoned site occurs at most once."""
    states = ['free', 'busy', 'cargo', 'builder', 'queued', 'moving']
    for roles in itertools.product(states, repeat=2):
        b = setup_case()
        for w, role in zip(b.workers, roles):
            if role == 'busy':
                b.unit_tags_received_action.add(w.tag)
            w.is_carrying_resource = role == 'cargo'
            w.is_constructing_scv = role == 'builder'
            w.is_gathering = role != 'moving'
            if role == 'queued':
                w.orders = ['mine', 'build']
        b.resume_abandoned_buildings()
        orders = [[x for x in w.orders if isinstance(x, int)] for w in b.workers]
        assert [len(x) for x in orders] == [int(r == 'free') for r in roles]
        assert len({x[0] for x in orders if x}) == roles.count('free')


def test_lift_requires_a_confirmed_obstruction():
    """18c1f0a: no lift on a clear pad, busy building, attached building or first try."""
    async def run():
        for kind in (T.BARRACKS, T.FACTORY, T.STARPORT):
            for blocked, busy, attached, tried in itertools.product((False, True), repeat=4):
                facility = move.Production(kind, 99)
                facility.has_add_on = attached
                if busy:
                    facility.orders = ['training']
                b = move.setup_game(facility)
                b.addon_tries = {99: 2 if tried else 1}
                if blocked:
                    b.blocked.add(facility.add_on_position)
                await b.terran_lift_manager(move.LAND)
                lifts = [x for x in facility.commands if x[0] == kb.LIFTABLE[kind][1]]
                assert len(lifts) == int(blocked and tried and not busy and not attached)
    asyncio.run(run())


def test_post_win_counterloss_partition(monkeypatch):
    """000580e, 18c1f0a: stale wins cannot resurrect after a decisive counterattack."""
    rng = random.Random(9)
    for _ in range(64):
        b = just_won(monkeypatch)
        total = rng.randint(int(kb.DECISIVE_KILLED), 3000)
        cut = rng.randrange(total)
        for loss in (cut, total-cut):
            b._t += 6
            gas = rng.randint(0, loss)
            b.score.lost_minerals_army += loss-gas
            b.score.lost_vespene_army += gas
            b.note_fights()
        assert b.close_at is None and b.lead_reason(2500, 40) is None
        b._t += 6
        b.note_fights()
        assert b.lead_reason(2500, 40) is None
