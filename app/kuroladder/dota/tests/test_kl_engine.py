"""The new engine (bots/kl) in the physical arena (tests/lua/kl_sim.lua): one test per core rule.

  python3 -m pytest -q app/kuroladder/dota/tests/test_kl_engine.py
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lua"))
import kl_harness as kh  # noqa: E402


@pytest.fixture(params=kh.RUNTIMES)
def kind(request):
    return request.param


LANE = r"""
-- a mid lane scene: one engine hero (Radiant) at the wave. opts: melee, hp of the creep to take, etc.
local o = ...
S.W.time = o.time or 100
S.W.front[LANE_MID] = Vector(0, 0, 0)
local def = { name = o.name or "npc_dota_hero_sniper", team = TEAM_RADIANT, pid = 0, loc = o.loc or { -350, -350 }, hp = 600, dmg = o.dmg or 50,
	range = o.range or 550, ap = o.ap or 0.17, spa = 1.7, projSpeed = o.proj or 3000, pos = 2, level = 3, facing = 45, abilities = o.abilities }
if o.melee then def.range, def.projSpeed, def.ap, def.loc = 150, 0, o.ap or 0.4, o.loc or { -130, -130 } end
hero = S.hero(def)
"""


def lane(kind, mmr=8000, knobs=None, perfect=True, **o):
    a = kh.Arena(kind, mmr=mmr, knobs=knobs, perfect=perfect)
    a.run(LANE, a.table(o))
    return a


def test_engine_loads_and_switch(kind):
    """The switch: no lineup skill = never; knob engine 0 = never; a hero with a module = default on; a hero without
    one = off unless the lineup says kl or knob engine = 2."""
    def active(name, engine=None, knobs=None, skill=True):
        a = kh.Arena(kind, engine=engine, knobs=knobs)
        if not skill:
            a.run("Customize.KuroSkill = nil")
        return a.run("local n = ... local h = S.hero({ name = n, team = TEAM_RADIANT, pid = 0, loc = {0, 0}, pos = 1 }) return S.as(h, E.Active, h)", name)
    assert active("npc_dota_hero_sniper") is True
    assert active("npc_dota_hero_lina") is False
    assert active("npc_dota_hero_lina", engine="kl") is True
    assert active("npc_dota_hero_lina", knobs={"engine": 2}) is True
    assert active("npc_dota_hero_sniper", engine="base") is False
    assert active("npc_dota_hero_sniper", knobs={"engine": 0}) is False
    assert active("npc_dota_hero_sniper", skill=False) is False
    assert active("npc_dota_hero_lina", engine={"npc_dota_hero_lina": "kl"}) is True
    assert active("npc_dota_hero_sniper", engine={"radiant": "base"}) is False


# ------------------------------------------------------------------------------------------------ last hits
@pytest.mark.parametrize("melee", [False, True])
def test_last_hit_is_timed_to_the_creeps_health(kind, melee):
    """A creep at 260 being hit by two of ours: the bot waits, swings once, and its hit is the one that kills
    (attack point, turn and projectile flight counted). It never swings early and never cancels."""
    a = lane(kind, melee=melee)
    lh, swings, cancels, alive = a.run("""
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 260, still = true })
        S.creep({ team = TEAM_RADIANT, loc = {-90, -60}, target = c, still = true })
        S.creep({ team = TEAM_RADIANT, loc = {-60, -90}, target = c, still = true })
        S.run(14, brain_think, 1/30, function() return not c._alive end)
        return hero._lastHits or 0, hero._swings or 0, hero._swingCancels or 0, c._alive""")
    assert (lh, swings, cancels, alive) == (1, 1, 0, False)


def test_last_hit_counts_projectiles_in_flight(kind):
    """Two ranged creeps of ours shoot the creep from 480 away (their shots are in the air for half a second).
    The bot's own hit has to be timed with those shots counted: it still takes the last hit with one swing."""
    a = lane(kind)
    lh, swings = a.run("""
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 200, still = true })
        S.creep({ team = TEAM_RADIANT, loc = {-340, -340}, target = c, still = true, ranged = true })
        S.creep({ team = TEAM_RADIANT, loc = {-300, -370}, target = c, still = true, ranged = true })
        S.run(14, brain_think, 1/30, function() return not c._alive end)
        return hero._lastHits or 0, hero._swings or 0""")
    assert (lh, swings) == (1, 1)


def test_deny(kind):
    """Our creep under half health with theirs on it: the bot denies it, timed the same way."""
    a = lane(kind)
    dn, swings = a.run("""
        local c = S.creep({ team = TEAM_RADIANT, loc = {-100, -100}, hp = 240, still = true })
        S.creep({ team = TEAM_DIRE, loc = {0, -20}, target = c, still = true })
        S.creep({ team = TEAM_DIRE, loc = {-20, 0}, target = c, still = true })
        S.run(14, brain_think, 1/30, function() return not c._alive end)
        return hero._denies or 0, hero._swings or 0""")
    assert (dn, swings) == (1, 1)
    # a support's plan (lastHit 0) leaves the enemy creep to its core but still denies
    a = lane(kind)
    lh, dn = a.run("""
        hero.assignedRole = 5
        S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 1, loc = {-200, -300}, pos = 1, script = function() end })
        local e = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 150, still = true })
        local c = S.creep({ team = TEAM_RADIANT, loc = {-100, -100}, hp = 240, still = true })
        e._atk = { target = c }
        S.creep({ team = TEAM_RADIANT, loc = {-60, -30}, target = e, still = true })
        S.creep({ team = TEAM_DIRE, loc = {-20, -10}, target = c, still = true })
        S.run(14, brain_think, 1/30, function() return not c._alive and not e._alive end)
        return hero._lastHits or 0, hero._denies or 0""")
    assert (lh, dn) == (0, 1)


def test_a_swing_is_never_cancelled(kind):
    """SM3's bug: the pick changed during the attack point and the new order cancelled the swing. Here the creep the
    bot is swinging at stops looking killable mid-swing (it is healed) and another becomes killable: the bot issues
    no order at all until its attack point has passed."""
    a = lane(kind, melee=True)
    res = a.run("""
        local c1 = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 30, still = true })
        local c2 = S.creep({ team = TEAM_DIRE, loc = {-20, -260}, hp = 500, still = true })
        local out = {}
        -- run until the swing's animation has begun
        S.run(3, brain_think, 1/30, function() return hero._atk ~= nil and hero._atk.swingAt ~= nil end)
        out.started = hero._atk ~= nil and hero._atk.target == c1
        local orders = hero._orders
        c1._hp, c2._hp = 500, 30                       -- the picture flips mid-swing
        S.run(0.6, brain_think, 1/30, function() return (hero._swings or 0) > 0 end)
        out.orders_during = hero._orders - orders
        out.swings, out.cancels = hero._swings or 0, hero._swingCancels or 0
        out.hit = c1._hp < 500
        S.run(3, brain_think, 1/30, function() return not c2._alive end)
        out.then_took = not c2._alive and hero._lastHits == 1
        return out""")
    assert dict(res) == dict(started=True, orders_during=0, swings=1, cancels=0, hit=True, then_took=True)


def test_no_swing_is_cancelled_in_four_minutes_of_lane(kind):
    for melee in (False, True):
        a = lane(kind, melee=melee, mmr=4000, perfect=False, loc=[-900, -900])
        a.run(kh.WAVES)
        cancels, swings, casts, viol = a.run("lane_minutes(4) return hero._swingCancels or 0, hero._swings or 0, hero._castCancels or 0, #S.W.violations")
        assert cancels == 0 and casts == 0 and viol == 0 and swings > 10


def test_melee_reach_is_edge_to_edge(kind):
    """Attack range runs hull to hull: a melee hero (range 150, hull 24) reaches a creep (hull 16) from 188 centre to
    centre and swings without taking a step; from 230 it has to walk first."""
    def scene(d):
        a = lane(kind, melee=True, loc=[-d, 0])
        return a.run("""
            hero._facing = 0
            local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 20, still = true })
            S.run(3, brain_think, 1/30, function() return not c._alive end)
            return hero._lastHits or 0, math.floor(hero._walked or 0)""")
    assert scene(188) == (1, 0)
    lh, walked = scene(230)
    assert lh == 1 and 30 <= walked <= 80


def test_prime_hit_under_the_tower(kind):
    """Under our tower a ranged creep (300) dies to three tower shots; the bot's 50 damage never finds it at 50 or
    under by waiting (300 -> 200 -> 100 -> dead). One hit first makes the window (250 -> 150 -> 50): it takes it."""
    a = lane(kind, loc=[-400, -300])
    lh, swings = a.run("""
        local t = S.tower({ team = TEAM_RADIANT, loc = {-500, 0} })
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 300, still = true, ranged = true })
        S.run(8, brain_think, 1/30, function() return not c._alive end)
        return hero._lastHits or 0, hero._swings or 0""")
    assert (lh, swings) == (1, 2)


def test_last_hits_scale_with_rating(kind):
    """Four minutes alone in a lane, three seeds each: the share of creeps taken and the denies fall with the rating,
    and the top is far above the bottom. (Arena numbers, not the real-game benchmark: see core-report.md.)"""
    def run(mmr, perfect=False):
        lh = dn = died = 0
        for seed in range(3):
            a = lane(kind, mmr=mmr, perfect=perfect, loc=[-900, -900])
            a.run("Customize.KuroLineupId = 'seed%d'" % seed)
            a.run(kh.WAVES)
            r = a.run("local died = lane_minutes(4) return hero._lastHits or 0, hero._denies or 0, died")
            lh, dn, died = lh + r[0], dn + r[1], died + r[2]
        return lh / died, dn / 3.0
    top, mid, low = run(8000), run(4000), run(500)
    best = run(8000, perfect=True)
    assert best[0] >= 0.6 and top[0] >= 0.55, (best, top)
    assert top[0] > mid[0] + 0.05 > low[0] + 0.05, (top, mid, low)
    assert top[1] > mid[1] > low[1] and low[1] < 4, (top, mid, low)


def test_rating_profile_is_monotonic_and_never_perfect(kind):
    """Every hand, information and judgment number gets worse as the rating falls; even at the top nothing is zero."""
    a = kh.Arena(kind)
    rows = a.run("""
        local out = {}
        for i, mmr in ipairs({ 300, 2000, 4000, 6000, 7000, 8000 }) do
            Customize.KuroSkill = { radiant = mmr, dire = mmr }
            Customize.KuroKnobs.persona = 0
            local h = S.hero({ name = "npc_dota_hero_sniper", team = TEAM_RADIANT, pid = i, loc = {0, 0}, pos = 1 })
            local P = S.as(h, Rating.Profile, h)
            out[i] = { P.react, P.lhErr, P.lhLapse, P.aimErr, P.comboGap, P.glance, P.glanceMiss, P.readSd, P.posErr, P.lapse, P.s, P.denyRate, P.memHalf, P.leadQ }
        end
        return out""")
    rows = [list(r.values()) for r in rows.values()]
    for lo, hi in zip(rows, rows[1:]):
        assert all(x > y for x, y in zip(lo[:10], hi[:10])), (lo, hi)         # errors shrink
        assert all(x < y for x, y in zip(lo[10:], hi[10:])), (lo, hi)         # quality grows
    top = rows[-1]
    assert top[0] >= 0.15 and top[1] > 0 and top[7] > 0 and top[6] > 0      # the best still react, mistime and misread
    assert abs(rows[3][10] - 0.75) < 1e-6 and rows[4][10] == 0.875          # 6000 and 7000 (tier 2) on the 8000 scale
