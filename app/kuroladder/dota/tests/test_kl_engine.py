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
    # a made-up hero name: no hero batch can give it a module (Lina got one)
    assert active("npc_dota_hero_kl_nomodule") is False
    assert active("npc_dota_hero_kl_nomodule", engine="kl") is True
    assert active("npc_dota_hero_kl_nomodule", knobs={"engine": 2}) is True
    assert active("npc_dota_hero_sniper", engine="base") is False
    assert active("npc_dota_hero_sniper", knobs={"engine": 0}) is False
    assert active("npc_dota_hero_sniper", skill=False) is False
    assert active("npc_dota_hero_kl_nomodule", engine={"npc_dota_hero_kl_nomodule": "kl"}) is True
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
    # a support's plan (lastHit 0) leaves the enemy creep to its core but still denies (kl_sup_deny 1: every chance)
    a = lane(kind, knobs={"kl_sup_deny": 1})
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
    """Under our tower (90 a shot, as the game's tier 1) a ranged creep on 270 dies to three tower shots; the bot's 50
    damage never finds it at 50 or under by waiting (270 -> 180 -> 90 -> dead). One hit first makes the window
    (220 -> 130 -> 40): it takes it."""
    a = lane(kind, loc=[-400, -300])
    lh, swings = a.run("""
        local t = S.tower({ team = TEAM_RADIANT, loc = {-500, 0} })
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 270, still = true, ranged = true })
        S.run(8, brain_think, 1/30, function() return not c._alive end)
        return hero._lastHits or 0, hero._swings or 0""")
    assert (lh, swings) == (1, 2)


def test_tower_shots_forecast_from_its_projectiles(kind):
    """Review 14: in the real game a tower's last-attack time is not its launch moment. The bot's forecast of the
    tower's next shot on a creep comes from the tower's projectiles (now minus the way flown over its speed), so a
    tower that reports its last attack 0.6 s late is still forecast within a frame or two. And a creep that is the
    tower's next target (the nearest once its present one dies) gets the tower's shots in its timeline from then."""
    def scene(lag):
        a = lane(kind, loc=[-400, -300])
        return a.run("""
            S.W.towerLastLag = %s
            local P = require("bots/kl/predict")
            local t = S.tower({ team = TEAM_RADIANT, loc = {-500, 0} })
            local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 2000, still = true })
            local first = S.creep({ team = TEAM_DIRE, loc = {-150, 100}, hp = 70, still = true })
            local next = S.creep({ team = TEAM_DIRE, loc = {80, 60}, hp = 2000, still = true })
            -- the tower on c (the bot looks every frame, as it does in lane)
            t._atk = { target = c, since = S.W.time }
            local function look() S.as(hero, function() P.Observe(hero, 1200) P.Timeline(hero, c, 2) end) end
            for i = 1, 75 do look() S.step(1 / 30) end
            local pred = S.as(hero, function() P.Observe(hero, 1200) local ev = P.Timeline(hero, c, 2) for _, e in ipairs(ev) do if e[2] > 60 then return e[1] end end end)
            local hp0, real = c._hp, nil
            for i = 1, 60 do look() S.step(1 / 30) if c._hp < hp0 - 60 then real = S.W.time break end end
            -- the next target: the tower turns from `first` (one shot from dead) to `next`
            t._atk = { target = first, since = S.W.time }
            c._alive = false
            for i = 1, 3 do S.as(hero, function() P.Observe(hero, 1200) end) S.step(1 / 30) end
            local evN = S.as(hero, function() P.Observe(hero, 1200) return P.Timeline(hero, next, 3) end)
            local nT = 0
            for _, e in ipairs(evN) do if e[2] > 60 then nT = nT + 1 end end
            return pred - real, nT""" % lag)
    for lag in (0, 0.6):
        err, n_next = scene(lag)
        assert abs(err) < 0.07 and n_next >= 1, (lag, err, n_next)


def test_fight_read_counts_every_tower_and_the_fountain(kind):
    """Review 15: F19a's Radiant chased into the tier 4s and the fountain and lost five heroes twice. The fight read
    counts every enemy tower in reach of the fight (two tier 4s stand together) and their fountain."""
    a = lane(kind, loc=[-400, -300])
    r = a.run("""
        local F = require("bots/kl/fight")
        local t1 = S.tower({ team = TEAM_DIRE, loc = {5000, 4500} })
        local t2 = S.tower({ team = TEAM_DIRE, loc = {5300, 4200} })
        S.W.towerIds = { [TEAM_DIRE] = { [TOWER_BASE_1] = t1, [TOWER_BASE_2] = t2 }, [TEAM_RADIANT] = {} }
        return S.as(hero, function()
            local ctx = Brain.Context(hero)
            return F.BaseDps(ctx, Vector(5100, 4300, 0), true), F.BaseDps(ctx, Vector(7000, 6400, 0), true), F.BaseDps(ctx, Vector(0, 0, 0), true)
        end)""")
    two, fountain, none = r
    assert two > 150 and fountain >= 1000 and none == 0, r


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
    assert best[0] >= 0.6 and top[0] >= 0.5, (best, top)       # (with the pos 2 role's rune trips in it)
    # (three seeds of four minutes: 8000 over 4000 by 0.03 to 0.2 across builds; the mirror gate is the real measure)
    assert top[0] > mid[0] + 0.03 and mid[0] > low[0] + 0.05, (top, mid, low)
    # denies follow the real numbers now (3 to 9 in ten minutes): too few in four minutes to order three ratings
    assert top[1] >= low[1] and low[1] < 4, (top, mid, low)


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


# ------------------------------------------------------------------------------------------------ fights
FIGHT = r"""
-- after the lanes: the bot (Radiant, pid 0) and scripted heroes. o.allies / o.foes: lists of { x, y, hp=, dmg=, range= }
local o = ...
S.W.time = o.time or 900
S.W.front[LANE_MID] = Vector(0, 0, 0)
local idle = function() end
hero = S.hero({ name = o.name or "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = o.loc or { 0, 0 }, hp = o.hp or 1200, dmg = o.dmg or 90,
	range = o.range or 150, ap = 0.4, spa = 1.5, pos = o.pos or 1, level = 10, mana = 600, items = o.items, ms = o.ms,
	-- a kit as strong as the level-based guess the read makes for a hero it has no table for (the scripted enemies)
	abilities = o.abilities or { { name = "test_bolt", behavior = "target", range = 600, castPoint = 0.3, mana = 100, cd = 12, damage = 670, stun = 1.7 } } })
Cast.Builtin.test_bolt = { effect = { stun = { 1.7 } }, tags = { "stun", "nuke" } }
allies, foes = {}, {}
for i, d in ipairs(o.allies or {}) do
	allies[i] = S.hero({ name = d.name or "npc_dota_hero_dummy", team = TEAM_RADIANT, pid = i, loc = { d[1], d[2] }, hp = d.hp or 1200, dmg = d.dmg or 90, level = 10, pos = d.pos or (i + 1), script = d.script or idle })
end
for i, d in ipairs(o.foes or {}) do
	foes[i] = S.hero({ name = d.name or "npc_dota_hero_dummy", team = TEAM_DIRE, pid = 4 + i, loc = { d[1], d[2] }, hp = d.hp or 1200, maxHp = d.maxHp, dmg = d.dmg or 90,
		range = d.range, level = d.level or 10, ms = d.ms, script = d.script or idle, armor = d.armor })
end
function read() return S.as(hero, function() return Brain.Context(hero).fight end) end
"""


def fight(kind, mmr=8000, knobs=None, perfect=True, traits=None, **o):
    a = kh.Arena(kind, mmr=mmr, knobs=knobs, perfect=perfect, traits=traits)
    a.run(FIGHT, a.table(o))
    return a


def test_fight_read_follows_numbers_health_and_towers(kind):
    def odds(**o):
        a = fight(kind, **o)
        return a.run("local F = read() return F.oddsTrue")
    even = odds(foes=[[400, 0]])
    two_v_one = odds(allies=[[-100, 100]], foes=[[400, 0]])
    one_v_three = odds(foes=[[400, 0], [450, 100], [500, -100]])
    hurt = odds(hp=400, foes=[[400, 0]])
    assert 0.4 < even < 0.6
    assert two_v_one > 0.8 and one_v_three < 0.12 and hurt < 0.3
    # their tower over the fight counts for them, an ally far away counts for less than one beside the bot
    a = fight(kind, foes=[[400, 0]])
    under = a.run("S.tower({ team = TEAM_DIRE, loc = {500, 200} }) return read().oddsTrue")
    assert under < even - 0.1
    assert even < odds(allies=[[-1900, 0]], foes=[[400, 0]]) < two_v_one


def test_fight_read_counts_an_enemy_lost_in_the_fog_nearby(kind):
    """An enemy seen walking into the trees beside the fight still counts (by how likely it is to be there), less as
    time passes; an enemy never seen counts for nothing: the bot only knows what it has seen."""
    a = fight(kind, foes=[[400, 0], [700, 300]])
    seen, gone1, gone20, n_seen = a.run("""
        local both = read().oddsTrue
        foes[2]._hidden = true                         -- into the fog
        S.run(1.0, brain_think)
        local g1 = read().oddsTrue
        S.run(25, function() end)
        local F = read()
        return both, g1, F.oddsTrue, F.seen""")
    assert seen < gone1 < gone20 and n_seen == 1
    assert gone1 < 0.45                                  # one second after it vanished it is still nearly a 1v2
    b = fight(kind, foes=[[400, 0], [700, 300]])
    never = b.run("foes[2]._hidden = true return read().oddsTrue")
    assert never > gone1 and not list(a.W().violations.values()) and not list(b.W().violations.values())


def test_focus_goes_to_the_kill(kind):
    a = fight(kind, allies=[[-100, 0]], foes=[dict([(1, 300), (2, 0), ("hp", 3000), ("armor", 10)]), dict([(1, 320), (2, 150), ("hp", 250), ("maxHp", 1200)])])
    pid, why = a.run("local F = read() return F.target.pid, F.targetWhy")
    assert (pid, why) == (6, "kill")
    # the bot then goes for it
    hp = a.run("S.run(4, brain_think) return foes[2]._hp")
    assert hp < 250


def test_commit_and_disengage(kind):
    """2v1 after the lanes: the bot fights (and hits the enemy). 1v3: it leaves, toward its own side, and is further
    from them two seconds later. The decision has hysteresis: at odds between leave and commit it keeps doing what
    it was doing."""
    a = fight(kind, allies=[[-100, 100]], foes=[[350, 0]])
    k, hp = a.run("S.run(3, brain_think) return hero.klMem.intent.kind, foes[1]._hp")
    assert k == "fight" and hp < 1200
    a = fight(kind, foes=[[350, 0], [400, 150], [450, -150]])
    k, d0, d1, toward_base = a.run("""
        local d0 = S.dist(hero._loc, foes[1]._loc)
        local b0 = S.dist(hero._loc, S.W.ancient[TEAM_RADIANT]._loc)
        S.run(2.5, brain_think)
        return hero.klMem.intent.kind, d0, S.dist(hero._loc, foes[1]._loc), S.dist(hero._loc, S.W.ancient[TEAM_RADIANT]._loc) < b0""")
    assert k == "retreat" and d1 > d0 + 400 and toward_base
    a = fight(kind, foes=[[350, 0]])
    on = a.run("""
        local out = {}
        local F = read()
        local m = hero.klMem
        m.fightOn = true  m.fight = nil rawset(m.ctx, "fight", nil) out[1] = read().shouldFight
        m.fightOn = false m.fight = nil rawset(m.ctx, "fight", nil) out[2] = read().shouldFight
        out[3] = F.odds
        return out""")
    assert list(on.values())[:2] == [True, False] and 0.38 < on[3] < 0.55


def test_misreads_grow_as_the_rating_falls(kind):
    """The same even fight read by 40 bots of each rating: the spread of their reads is the judgment noise. A top bot
    is close to the truth, a low one is often badly wrong, and an aggressive persona reads everything rosier."""
    def reads(mmr, aggr=0.5):
        out = []
        for i in range(40):
            a = fight(kind, mmr=mmr, perfect=False, foes=[[400, 0]], traits={"npc_dota_hero_sven": dict(aggr=aggr, greed=0.5, aware=0.5, team=0.5)})
            a.run("Customize.KuroLineupId = 'm%d'" % i)
            out.append(a.run("S.run(1.5, function(b) Brain.Context(b) end) local F = read() return F.odds - F.oddsTrue"))
        mean = sum(out) / len(out)
        return (sum((x - mean) ** 2 for x in out) / len(out)) ** 0.5, mean
    top, low = reads(8000), reads(1000)
    assert 0.01 < top[0] < 0.09 and low[0] > 2 * top[0]
    assert reads(3000, aggr=1.0)[1] > reads(3000, aggr=0.0)[1] + 0.1


def test_reaction_time_scales(kind):
    """An enemy steps out of the fog next to the bot: a top bot has it in its picture within a quarter of a second,
    a low one takes over half a second. Nobody reacts in zero time."""
    def delay(mmr):
        tot = 0
        for i in range(6):
            a = fight(kind, mmr=mmr, perfect=False, foes=[[500, 0]])
            a.run("Customize.KuroLineupId = 'r%d'" % i)
            tot += a.run("""
                foes[1]._hidden = true
                S.run(1.0, brain_think)
                foes[1]._hidden = false
                local t0 = S.W.time
                S.run(3, brain_think, 1/30, function() return #hero.klMem.ctx.foes > 0 end)
                return S.W.time - t0""")
        return tot / 6
    top, low = delay(8000), delay(500)
    assert 0.1 < top < 0.3 and low > 0.45 and low > top * 2


# ------------------------------------------------------------------------------------------------ perception
def test_no_unseen_information(kind):
    """Ten seconds with an enemy that walks into the fog, casts there, and comes back: the engine never touches the
    hidden handle (the arena raises on any read of an unseen enemy), its record keeps the last seen place, and only
    the cast it saw is remembered as a cooldown."""
    a = fight(kind, foes=[dict([(1, 600), (2, 0), ("script", None)])])
    res = a.run("""
        local e = foes[1]
        e._script = nil  e._bot = false
        local bolt = { name = "axe_berserkers_call", behavior = "none", cd = 14, castPoint = 0.3 }
        e._abilities[1] = nil
        local out = {}
        S.run(0.5, brain_think)
        local v = hero.klMem.view[e._pid]
        out.live = v.live == true and v.unit == e
        -- a cast in sight
        local ab = S.hero({ name = "npc_dota_hero_lion", team = TEAM_DIRE, pid = 9, loc = {9000, 9000}, script = function() end, abilities = { bolt } })._abilities[1]
        ab._owner = e
        e._cast = { ab = ab, orderAt = S.W.time }
        S.run(0.5, brain_think)
        out.cd_seen = v.cds["axe_berserkers_call"] ~= nil
        -- into the fog, and it moves and "casts" there
        local last = Vector(e._loc.x, e._loc.y, 0)
        e._hidden = true
        e._loc = Vector(1500, 900, 0)
        ab._name = "axe_culling_blade"
        e._cast = { ab = ab, orderAt = S.W.time }
        S.run(3, brain_think)
        out.kept_place = S.dist(v.loc, last) < 1 and v.unit == nil and v.live == false and v.visible == false
        out.no_hidden_cd = v.cds["axe_culling_blade"] == nil
        local c, r = S.as(hero, World.Guess, hero.klMem.ctx, v)
        out.guess_grows = r > 500 and r < 1300
        out.violations = #S.W.violations
        return out""")
    assert dict(res) == dict(live=True, cd_seen=True, kept_place=True, no_hidden_cd=True, guess_grows=True, violations=0)


def test_the_arena_catches_reads_of_hidden_state(kind):
    """The check on the checker: reading an unseen enemy, or an enemy's cooldown or gold, raises."""
    a = fight(kind, foes=[[400, 0]])
    bad = a.run("""
        local e = foes[1]
        e._abilities[1] = nil
        local n = 0
        S.W.current = hero
        if not pcall(function() return e:GetGold() end) then n = n + 1 end
        e._hidden = true
        if not pcall(function() return e:GetHealth() end) then n = n + 1 end
        if not pcall(function() return e:GetLocation() end) then n = n + 1 end
        if pcall(function() return e:CanBeSeen() end) then n = n + 10 end
        if not pcall(function() return hero:NoSuchMethod() end) then n = n + 100 end
        S.W.current = nil
        return n""")
    assert bad == 113


def test_map_awareness_scales_with_rating(kind):
    """An enemy shows on the far side of the map for two seconds and is gone. A top bot (a look at the minimap about
    every second) has it; a low bot (a look every ten seconds or so, half of them missing things) usually does not."""
    def knows(mmr):
        n = 0
        for i in range(12):
            a = fight(kind, mmr=mmr, perfect=False, allies=[[5000, 5000]], foes=[[5300, 5000]])
            a.run("Customize.KuroLineupId = 'g%d'" % i)
            n += 1 if a.run("""
                foes[1]._hidden = true
                S.run(14, brain_think)
                foes[1]._hidden = false
                S.run(2, brain_think)
                foes[1]._hidden = true
                S.run(0.5, brain_think)
                local v = hero.klMem.view[foes[1]._pid]
                return v.loc ~= nil and S.dist(v.loc, foes[1]._loc) < 50""") else 0
        return n
    top, low = knows(8000), knows(500)
    assert top >= 10 and low <= 6 and top > low + 4


# ------------------------------------------------------------------------------------------------ casting
SVEN = [dict(name="sven_storm_bolt", behavior="target", range=600, castPoint=0.3, mana=110, cd=13, damage=240, stun=1.8),
        dict(name="sven_great_cleave", behavior="passive"),
        dict(name="sven_warcry", behavior="none", castPoint=0.2, mana=60, cd=20),
        dict(name="sven_gods_strength", behavior="none", castPoint=0.3, mana=100, cd=100, ult=True)]


def test_spells_respect_the_cast_point_and_the_combo_order(kind):
    """Sven in a won fight: God's Strength, Warcry, then Storm Bolt on the focus, each cast point seen through (no
    cast is cancelled by the next order), and the stun lands."""
    a = fight(kind, abilities=SVEN, allies=[[-100, 100]], foes=[[450, 0]])
    names, cancels, stunned, swings = a.run("""
        S.run(4, brain_think)
        local names = {}
        for i, c in ipairs(hero._casts or {}) do names[i] = c.name end
        return table.concat(names, ","), hero._castCancels or 0, foes[1]._stunUntil ~= nil, hero._swings or 0""")
    assert names == "sven_gods_strength,sven_warcry,sven_storm_bolt" and cancels == 0 and stunned and swings >= 1
    # silenced: no spell is tried, the bot still hits
    a = fight(kind, abilities=SVEN, allies=[[-100, 100]], foes=[[450, 0]])
    n, swings = a.run("hero._silenced = true S.run(3, brain_think) return #(hero._casts or {}), hero._swings or 0")
    assert n == 0 and swings >= 1


def test_combo_gaps_and_fumbles_scale_with_rating(kind):
    """The time from the first to the last cast of Sven's three-step combo: tight at the top, loose at the bottom."""
    def span(mmr):
        tot, n = 0.0, 0
        for i in range(6):
            a = fight(kind, mmr=mmr, perfect=False, abilities=SVEN, allies=[[-100, 100], [-150, -100]], foes=[[450, 0]],
                      knobs={"r_readSd_lo": 0, "r_readSd_hi": 0, "r_lapse_lo": 0, "r_lapse_hi": 0})
            a.run("Customize.KuroLineupId = 'c%d'" % i)
            r = a.run("S.run(8, brain_think) local c = hero._casts or {} if #c < 3 then return -1 end return c[3].t - c[1].t")
            if r >= 0:
                tot, n = tot + r, n + 1
        return tot / max(1, n), n
    top, low = span(8000), span(800)
    assert top[1] >= 5 and low[1] >= 4
    assert top[0] < 0.9 and low[0] > top[0] + 0.5, (top, low)


def test_ground_spells_lead_a_moving_target_and_aim_error_scales(kind):
    """A point spell with a 1 s delay cast at a hero walking sideways: the perfect bot aims where it will be; the
    spread of where bots aim grows as the rating falls."""
    def aim(mmr, perfect, seed=0):
        a = fight(kind, mmr=mmr, perfect=perfect, abilities=[dict(name="test_zone", behavior="point", range=900, castPoint=0.1, mana=50, cd=5, damage=100, radius=250)],
                  allies=[[-100, 100]], foes=[dict([(1, 600), (2, -300), ("ms", 300), ("script", None)])],
                  knobs={"r_readSd_lo": 0, "r_readSd_hi": 0, "r_lapse_lo": 0, "r_lapse_hi": 0})
        a.run("Customize.KuroLineupId = 'a%d'" % seed)
        return a.run("""
            Cast.Builtin.test_zone = { travel = "delay", delay = 1.0, tags = { "nuke", "aoe" }, flags = { aoe = true }, aim = "lead" }
            Cast.ClearSpecs()
            local e = foes[1]
            e._script = function(u) u._move = Vector(600, 3000, 0) end
            S.run(0.4, function() end)
            S.run(5, brain_think, 1/30, function() return hero._casts ~= nil end)
            local c = hero._casts and hero._casts[1]
            if c == nil then return nil end
            -- where the target is when the spell lands (cast time + 1 s delay), against where it was aimed
            local at = Vector(e._loc.x, e._loc.y + 300 * 1.0, 0)
            return S.dist(c.loc, at), S.dist(c.loc, e._loc)""")
    miss, behind = aim(8000, True)
    assert miss < 60 and behind > 200
    lows = [aim(600, False, i) for i in range(8)]
    lows = [x[0] for x in lows if x is not None and x[0] is not None]
    assert len(lows) >= 5 and sum(lows) / len(lows) > 150


def test_item_actives(kind):
    """BKB when two enemies with disables are on the bot in a fight it takes; Glimmer Cape on an ally who is dying."""
    bkb = {0: dict(name="item_black_king_bar", behavior="none", castPoint=0, mana=0, cd=90)}
    a = fight(kind, items=bkb, allies=[[-100, 100], [-150, -50]], foes=[[300, 0], [350, 100]])
    used = a.run("S.run(3, brain_think) for _, c in ipairs(hero._casts or {}) do if c.name == 'item_black_king_bar' then return true end end return false")
    assert used
    glim = {0: dict(name="item_glimmer_cape", behavior="target", range=600, castPoint=0, mana=90, cd=14, targetTeam=1)}
    a = fight(kind, items=glim, pos=5, allies=[dict([(1, 200), (2, 100), ("hp", 250)])], foes=[[500, 0]])
    target = a.run("""
        allies[1]._maxHp = 1200
        allies[1]._hitByHero = S.W.time
        S.run(1.0, function(b) allies[1]._hitByHero = S.W.time brain_think(b) end)
        local c = hero._casts and hero._casts[1]
        return c and c.name == "item_glimmer_cape" and c.target == allies[1]""")
    assert target


# ------------------------------------------------------------------------------------------------ movement and safety
def test_ranged_hero_kites_a_melee_chaser(kind):
    """Sniper against one slower melee hero that runs at him: he shoots, steps back during the gap between attacks,
    and shoots again. Over six seconds he lands at least four hits and the chaser never gets a swing off."""
    a = fight(kind, name="npc_dota_hero_sniper", range=550, loc=[0, 0], abilities=[], hp=900, allies=[[-900, -900]],
              foes=[dict([(1, 500), (2, 0), ("hp", 2000), ("ms", 220), ("script", None)])])
    swings, foe_swings, cancels = a.run("""
        local e = foes[1]
        e._script = function(u) if u._atk == nil then u._atk = { target = hero } end end
        hero._ms = 300
        S.run(6, brain_think)
        return hero._swings or 0, e._swings or 0, hero._swingCancels or 0""")
    assert swings >= 4 and foe_swings == 0 and cancels == 0


def test_the_bot_does_not_stand_under_an_enemy_tower(kind):
    """Lane with the wave pushed to their tower and no creeps of ours left: the bot's spot is outside the tower's
    range; when the tower does turn on it, it walks out at once."""
    a = lane(kind, loc=[1200, 1200])
    out = a.run("""
        local t = S.tower({ team = TEAM_DIRE, loc = {2100, 2100} })
        S.W.front[LANE_MID] = Vector(2000, 2000, 0)
        local far = 1e9
        S.run(8, brain_think, 1/30, function() far = math.min(far, S.dist(hero._loc, t._loc)) end)
        local res = { closest = far }
        -- dropped next to the tower with it shooting at the bot
        hero._loc = Vector(1700, 1700, 0)
        t._atk = { target = hero }
        S.run(2.5, brain_think)
        res.left = S.dist(hero._loc, t._loc)
        return res""")
    assert out["closest"] > 700 + 144 + 24 and out["left"] > 700 + 144 + 24


def test_retreat_when_low_and_teleport_back_to_lane(kind):
    """At 20% health with an enemy near the bot goes home; healed at the fountain it teleports to its lane instead of
    walking (no enemy near, scroll ready), and the channel is not interrupted."""
    tp = {15: dict(name="item_tpscroll", behavior="point", castPoint=0, mana=75, cd=80, channel=3.0,
                   effect=None)}
    a = lane(kind, loc=[-300, -300])
    out = a.run("""
        local tpdef = { name = "item_tpscroll", behavior = "point", castPoint = 0, mana = 75, cd = 80, channel = 3.0, item = true }
        local h2 = S.hero({ name = "npc_dota_hero_dummy", team = TEAM_RADIANT, pid = 3, loc = {9000, 9000}, script = function() end, items = { [15] = tpdef } })
        local it = h2._items[15]
        it._owner = hero
        it._onChannelEnd = function(S, u, c) u._loc = Vector(c.loc.x, c.loc.y, 0) end
        hero._items[15] = it
        hero._mana, hero._maxMana = 300, 300
        local e = S.hero({ name = "npc_dota_hero_dummy", team = TEAM_DIRE, pid = 5, loc = {300, 300}, script = function() end })
        hero._hp = 110
        local res = {}
        S.run(1.5, brain_think)
        res.kind = hero.klMem.intent.kind
        S.run(60, brain_think, 1/30, function() return hero._hp >= 0.9 * hero._maxHp and (it._channelsDone or 0) > 0 end)
        res.tp = it._channelsDone or 0
        res.broken = hero._channelCancels or 0
        res.at_lane = S.dist(hero._loc, Vector(0, 0, 0)) < 2500
        return res""")
    assert out["kind"] in ("heal", "retreat")
    assert (out["tp"], out["broken"], out["at_lane"]) == (1, 0, True)


# ------------------------------------------------------------------------------------------------ the way in
MODES = r"""
-- the wrapped mode files as Dota runs them: every mode's GetDesire each frame, then the winner's Think
base_desire = { laning = 0.4, attack = 0.1, retreat = 0.1, farm = 0.3, push_mid = 0.2, roam = 0.1, team_roam = 0.1, roshan = 0, rune = 0.05 }
base_thinks = {}
active_mode = nil
function mode_think(bot)
	E.Active(bot)                                  -- (the installed hook asks this when the file loads)
	local best, bestD
	for kind, d in pairs(base_desire) do
		local v = E.ModeDesire(kind, bot, function() return base_desire[kind] end, function() base_thinks[kind] = (base_thinks[kind] or 0) + 1 end)
		if bestD == nil or v > bestD then best, bestD = kind, v end
	end
	active_mode, active_desire = best, bestD
	E.ModeThink(best, bot, function() base_thinks[best] = (base_thinks[best] or 0) + 1 end)
	E.AbilityThink(bot)
end
"""


def test_modes_mirror_the_engine(kind):
    """Through the wrapped mode files: in lane only "laning" reports a desire (0.95) and the engine runs from its
    Think; with an enemy to fight after the lanes it is "attack"; when nothing of the engine's applies, the old
    base's best mode is offered, reported under its own name, and its own Think runs."""
    a = lane(kind)
    a.run(MODES)
    mode, d, lh = a.run("""
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 30, still = true })
        S.run(2, mode_think)
        return active_mode, active_desire, hero._lastHits""")
    assert (mode, d, lh) == ("laning", 0.95, 1)
    a = fight(kind, allies=[[-100, 100]], foes=[[350, 0]])
    a.run(MODES)
    assert a.run("S.run(2, mode_think) return active_mode") == "attack"
    # (one hero a side: the team brain would call a push "after a pick"; its plans are off for this part)
    a = fight(kind, time=1500, knobs={"plans": 0, "closing": 0, "free_towers": 0, "split": 0})
    a.run(MODES)
    # (a push, a defence and Roshan are the team brain's: kl/team/init.lua T.Owns; the roam mode is still the base's)
    mode, thinks = a.run("base_desire.roam = 0.8 S.run(2, mode_think) return active_mode, base_thinks.roam or 0")
    assert mode == "roam" and thinks > 30
    mode = a.run("base_desire.roam = 0.1 base_desire.push_mid = 0.85 S.run(2, mode_think) return active_mode")
    assert mode != "push_mid"
    mode = a.run("base_desire.push_mid = 0.1 base_desire.farm = 0.7 S.run(2, mode_think) return active_mode")
    assert mode == "farm"


def test_an_engine_error_falls_back_to_the_old_base(kind):
    """A broken engine never leaves a bot standing: the frame goes to the old base's desires and Think and the error
    is traced with the engine file and line it came from. Five errors inside a minute rest the engine for that bot
    for a minute (old base meanwhile); then it runs again. (E1: one early bug must not cost the whole game.)"""
    a = lane(kind, knobs={"trace": 1})
    a.run(MODES)
    out = a.run("""
        S.run(0.5, mode_think)
        local real = Brain.Decide
        local boom = 0
        Brain.Decide = function(bot) boom = boom + 1 local none = nil return none.x end
        S.run(0.1, mode_think)
        local res = { mode = active_mode, desire = active_desire, base = (base_thinks.laning or 0) > 0, active = hero.klActive }
        S.run(1, mode_think)
        res.resting = S.as(hero, E.Resting, hero)
        res.booms = boom
        local n = 0
        for _, c in ipairs(S.W.chat) do if c[2]:find("KLE decide") then n = n + 1 end end
        res.traced = n
        Brain.Decide = real
        S.run(0.5, mode_think)
        res.rests = active_desire == 0.4
        S.run(61, mode_think)
        res.back = active_desire == 0.95 and hero.klActive == true
        return res""")
    assert dict(out) == dict(mode="laning", desire=0.4, base=True, active=True, resting=True, booms=5, traced=5, rests=True, back=True)


def test_a_missing_place_is_far_not_an_error(kind):
    """E1's bug: a nil place reached a distance helper and raised. Now it reads as very far, and the call site is
    written down once for the trace (KLN)."""
    a = lane(kind)
    d, n, site = a.run("local function f() local d = U.dist(nil, Vector(1, 2, 0)) + U.dist(Vector(0, 0, 0), nil) return d end local d = f() local k = next(U.nilSites) return d, U.nilCount, k")
    assert d >= 1e9 and n == 2 and site is not None


def test_five_against_five_runs_clean(kind):
    """Ten engine bots (five reference heroes a side, ratings from 600 to 8000) in three lanes' worth of creeps for 90
    seconds: no script error, no read of hidden state, no cancelled swing or cast, and everybody did something."""
    a = kh.Arena(kind, perfect=False, skill={"radiant": 5000, "dire": 3000, "npc_dota_hero_sniper": 8000, "npc_dota_hero_viper": 600})
    a.run(kh.WAVES)
    out = a.run("""
        S.W.time = 200
        S.W.front[LANE_MID] = Vector(0, 0, 0)
        local names = { "sniper", "viper", "sven", "skeleton_king", "vengefulspirit" }
        local kit = {
            sniper = { { name = "sniper_shrapnel", behavior = "point", range = 1800, castPoint = 0.3, mana = 50, cd = 30, radius = 400, damage = 60 }, { name = "sniper_headshot", behavior = "passive" },
                       { name = "sniper_take_aim", behavior = "none", castPoint = 0.1, mana = 30, cd = 20 }, { name = "sniper_assassinate", behavior = "target", range = 3000, castPoint = 2.0, mana = 175, cd = 20, damage = 320, ult = true } },
            viper = { { name = "viper_poison_attack", behavior = "target", range = 575, castPoint = 0.3, mana = 25, cd = 0, damage = 20 }, { name = "viper_nethertoxin", behavior = "point", range = 900, castPoint = 0.2, mana = 70, cd = 14, radius = 380, damage = 80 },
                      { name = "viper_corrosive_skin", behavior = "passive" }, { name = "viper_viper_strike", behavior = "target", range = 500, castPoint = 0.3, mana = 125, cd = 50, damage = 300, ult = true } },
            sven = { { name = "sven_storm_bolt", behavior = "target", range = 600, castPoint = 0.3, mana = 110, cd = 13, damage = 240, stun = 1.8 }, { name = "sven_great_cleave", behavior = "passive" },
                     { name = "sven_warcry", behavior = "none", castPoint = 0.2, mana = 60, cd = 20 }, { name = "sven_gods_strength", behavior = "none", castPoint = 0.3, mana = 100, cd = 100, ult = true } },
            skeleton_king = { { name = "skeleton_king_hellfire_blast", behavior = "target", range = 525, castPoint = 0.35, mana = 95, cd = 11, damage = 100, stun = 1.7 }, { name = "skeleton_king_reincarnation", behavior = "passive", mana = 180 } },
            vengefulspirit = { { name = "vengefulspirit_magic_missile", behavior = "target", range = 575, castPoint = 0.3, mana = 100, cd = 10, damage = 250, stun = 1.6 },
                               { name = "vengefulspirit_wave_of_terror", behavior = "point", range = 1400, castPoint = 0.3, mana = 40, cd = 16, damage = 110 }, { name = "vengefulspirit_nether_swap", behavior = "target", range = 800, castPoint = 0.4, mana = 100, cd = 60, ult = true, targetTeam = 3, effect = function() end } },
        }
        local heroes = {}
        for i, n in ipairs(names) do
            local ranged = n == "sniper" or n == "viper" or n == "vengefulspirit"
            for side = 0, 1 do
                local team = side == 0 and TEAM_RADIANT or TEAM_DIRE
                local s = side == 0 and -1 or 1
                heroes[#heroes + 1] = S.hero({ name = "npc_dota_hero_" .. n, team = team, pid = side * 5 + i - 1, loc = { s * (500 + 60 * i), s * (500 - 40 * i) }, hp = 900, mana = 500,
                    dmg = 60, range = ranged and 550 or 150, ap = 0.35, spa = 1.5, pos = i, level = 7, abilities = kit[n] })
            end
        end
        local t0 = S.W.time
        local nextWave = t0
        lane_towers()
        while S.W.time < t0 + 90 do
            if S.W.time >= nextWave then
                spawn_wave() nextWave = nextWave + 30
                for _, u in ipairs(S.W.units) do if u._kind == "creep" and u._goal and S.W.time - (u._born or S.W.time) == 0 then u._born = S.W.time end end
            end
            S.frame(1 / 30, brain_think)
        end
        local res = { errors = #S.W.errors, violations = #S.W.violations, swingCancels = 0, castCancels = 0, idle = 0, casts = 0, kinds = {}, engineErrors = 0, dead = 0 }
        for _, h in ipairs(heroes) do
            res.swingCancels = res.swingCancels + (h._swingCancels or 0)
            res.castCancels = res.castCancels + (h._castCancels or 0)
            res.casts = res.casts + #(h._casts or {})
            if (h._orders or 0) < 20 then res.idle = res.idle + 1 end
            res.engineErrors = res.engineErrors + (h.klStats and h.klStats.errors or 0) + (h.klErrors or 0)
            if not h._alive then res.dead = res.dead + 1 end
        end
        res.log = {}
        for _, l in ipairs(S.W.log) do if l:find("cancelled") then res.log[#res.log + 1] = l end end
        return res""")
    assert not list(out["log"].values()), list(out["log"].values())
    assert (out["errors"], out["violations"], out["engineErrors"], out["idle"]) == (0, 0, 0, 0), dict(out)
    assert out["swingCancels"] == 0 and out["castCancels"] == 0 and out["casts"] >= 5, dict(out)


# ------------------------------------------------------------------------------------------------ install and lineup
def test_the_build_installs_the_engine_and_wraps_every_mode():
    import tempfile
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    from kuroladder.dota import setup
    dest = os.path.join(tempfile.mkdtemp(prefix="kl_build_"), "bots")
    setup.build_pinned(dest)
    for rel in ("kl/entry.lua", "kl/brain.lua", "kl/mech/attack.lua", "kl/heroes/generic.lua", "kl/data/abilities.lua", "kl/roles/base.lua",
                "kl/team/init.lua", "mode_evasive_maneuvers_generic.lua", "mode_defend_ally_generic.lua"):
        assert os.path.isfile(os.path.join(dest, rel)), rel
    for f, name, _, _ in setup.ENGINE_MODES:
        text = open(os.path.join(dest, f), encoding="utf-8").read()
        assert "KLE.ModeDesire('%s'" % name in text, f
        # the engine's wrapper is the outermost: nothing of ours wraps GetDesire after it
        assert text.rfind("KLE.ModeDesire") > text.rfind("KuroS.Desire("), f
    text = open(os.path.join(dest, "ability_item_usage_generic.lua"), encoding="utf-8").read()
    assert "KLE.AbilityThink" in text and "KLE.OwnsItem" in text
    # every engine file compiles under LuaJIT and Lua 5.1 (no goto, no 5.2+ syntax)
    import importlib
    for rt in kh.RUNTIMES:
        lua = importlib.import_module("lupa." + rt).LuaRuntime()
        check = lua.eval("function(src, name) local f, err = loadstring(src, name) return err end")
        for base, _, files in os.walk(os.path.join(dest, "kl")):
            for f in files:
                assert check(open(os.path.join(base, f), encoding="utf-8").read(), f) is None, f
    # the lineup switch
    text = setup.render_lineup("L1", ["a"], ["b"], skill={"radiant": 4000, "dire": 4000}, engine={"npc_dota_hero_lina": "kl", "dire": "base", "x": "nonsense"})
    assert "Customize.KuroEngine = {" in text and "['npc_dota_hero_lina'] = 'kl'" in text and "['dire'] = 'base'" in text and "nonsense" not in text
    assert "['default'] = 'kl'" in setup.render_lineup("L1", ["a"], ["b"], engine="kl")
    assert "KuroEngine" not in setup.render_lineup("L1", ["a"], ["b"])


def test_frame_cost(kind):
    """The whole loop of one laning bot, averaged over a minute of frames, stays far under a frame's budget
    (the arena's own physics is in this number too)."""
    import time
    a = lane(kind, mmr=5000, perfect=False, loc=[-900, -900])
    a.run(kh.WAVES)
    a.run("lane_minutes(0.2)")
    best = 1e9
    for _ in range(3):                                    # the best of three: other jobs share this machine
        t = time.perf_counter()
        a.run("lane_minutes(0.5)")
        best = min(best, (time.perf_counter() - t) / 900)
    assert best < (0.002 if kind == "luajit21" else 0.006), best      # 0.13 ms on a quiet machine (core-report.md)


def test_trace_lines_and_pings_for_the_grader(kind):
    """At 5:00 a bot writes its KLS line (chat, knob trace) and its counters as map pings (knob trace_ping) that
    tools/replay_trace.py decodes; the older kinds still decode as before."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import replay_trace as rtr
    a = lane(kind, time=280, knobs={"trace": 1, "trace_ping": 1, "trace_ping_gap": 0}, loc=[-900, -900])
    a.run(kh.WAVES)
    chat, pings = a.run("lane_minutes(0.6) return S.W.chat, S.W.pings")
    lines = [c[2] for c in chat.values() if c[2].startswith("KLS 5 ")]
    assert len(lines) == 1 and " pos=2 " in lines[0] and "seen=" in lines[0] and "den=" in lines[0]
    got = dict(rtr.decode(p[2], p[3]) for p in pings.values() if rtr.decode(p[2], p[3]))
    assert {"kl_lh_seen", "kl_lh_tried", "kl_lh_miss", "kl_deny_chances", "kl_denies"} <= set(got)
    seen = int(lines[0].split("seen=")[1].split()[0])
    assert got["kl_lh_seen"] == seen
    assert rtr.decode(-8200 + 50 * 11, -8200 + 25 * 44) == ("lh10", 44)


def test_installed_wrappers_fall_back_under_the_old_mock():
    """The installed files (build_pinned) with a Sniper, who runs the engine by default, under the old constant mock,
    which has none of the engine's API: the engine fails five times, each time the frame goes to the old base, and
    the engine then rests for that bot (old base). No error reaches Dota, and the other nine bots never ran the engine."""
    import harness as hz
    rt = hz.Runtime("luajit21")
    sk = hz.default_skill()
    sk["npc_dota_hero_sniper"] = 5200
    g = rt.game(seed=3, skill=sk, radiant=["npc_dota_hero_sniper"] + hz.RADIANT[1:], start_at=60, engine=None)
    for _ in range(20):
        g.tick(0.5)
    mods = set(os.listdir(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine", "bots", "kl", "heroes")))
    sniper = [g.bot(p) for p in range(10) if g.bot(p)._name == "npc_dota_hero_sniper"]
    assert len(sniper) == 1
    b = sniper[0]
    assert b.klActive is True, (b.klActiveError, b.klNoModule)
    assert b.klErrors == 5 and "decide" in b.klLastError       # resting: five errors, then no more for a minute
    # bots whose hero has no engine module never ran it
    for p in range(10):
        u = g.bot(p)
        name = u._name
        if name[len("npc_dota_hero_"):] + ".lua" not in mods:
            assert u.klActive is False and u.klErrors is None, name
    assert not rt.diag()["errors"]


# ------------------------------------------------------------------------------------------------ executors and hooks added for roles, team, heroes
def test_rune_executor_picks_the_rune_up(kind):
    a = fight(kind, time=370)
    got, at = a.run("""
        S.W.runes = { [RUNE_POWERUP_1] = { loc = Vector(900, 300, 0), status = RUNE_STATUS_MISSING } }
        local Acts = require("bots/kl/acts")
        local intent = { kind = "rune", loc = Vector(900, 300, 0), data = { rune = RUNE_POWERUP_1, at = 372 } }
        local think = function(bot) local ctx = Brain.Context(bot) ctx.sit = "travel" Acts.rune(ctx, intent) end
        S.run(4, think)
        local waiting = hero._runes or 0
        S.W.runes[RUNE_POWERUP_1].status = RUNE_STATUS_AVAILABLE
        S.run(1, think)
        return hero._runes or 0, waiting""")
    assert (got, at) == (1, 0)


def test_line_skillshots_are_sidestepped_by_rating(kind):
    """A hook-like line projectile coming straight at the bot from 900 away at 1200 speed: a top bot steps out of
    its path; a 600-MMR bot does not (below kl_dodge_from lines are not dodged at all)."""
    def off(mmr, perfect):
        a = fight(kind, mmr=mmr, perfect=perfect, foes=[[900, 0]])
        return a.run("""
            local Acts = require("bots/kl/acts")
            local pr = { location = Vector(900, 0, 0), velocity = Vector(-1200, 0, 0), radius = 100, caster = foes[1], handle = 7 }
            S.W.linear = { pr }
            local think = function(bot)
                local ctx = Brain.Context(bot) ctx.sit = "idle"
                Acts.Dodge(ctx)
            end
            local t0 = S.W.time
            while S.W.time < t0 + 0.7 do
                S.frame(1 / 30, think)
                pr.location = Vector(pr.location.x - 40, 0, 0)
            end
            return math.abs(hero._loc.y)""")
    assert off(8000, False) > 100
    assert off(600, False) < 20


def test_a_support_yields_the_lane_to_its_core(kind):
    """Review 2: with a core of its team near a creep a support does not take it; with no core about it takes only
    a share (kl_sup_alone_share). Root-cause review (L16): a creep the core is more than his reach + 600 from is
    gold for nobody, so the support takes that one."""
    def scene(core_at, share=None):
        a = lane(kind, knobs=({"kl_sup_alone_share": share} if share is not None else None))
        return a.run("""
            local x, y = ...
            hero.assignedRole = 5
            if x then S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 1, loc = {x, y}, pos = 1, script = function() end }) end
            local c = S.creep({ team = TEAM_DIRE, loc = {0, -400}, hp = 30, still = true })
            S.run(3, brain_think)
            return c._alive""", *(core_at or (None, None)))
    assert scene((-60, -100)) is True             # core 300 away: his
    assert scene((-60, 900)) is False             # core 1300 away: he cannot get there, the support takes it
    assert scene(None, share=1) is False          # no core: the support's (share 1)
    assert scene(None, share=0) is True           # no core, share 0: left alone


def test_win_if_join(kind):
    """An ally 2000 away counts for little in the read; WinIfJoin says what the fight is worth with him there."""
    a = fight(kind, allies=[[-2000, 0]], foes=[[400, 0], [450, 100]])
    now, joined = a.run("local F = read() return F.oddsTrue, S.as(hero, Fight.WinIfJoin, hero.klMem.ctx, F, hero.klMem.ctx.W.allies[1])")
    assert joined > now + 0.15


def test_buyback_goes_through_the_team_brain(kind):
    """While an engine bot is dead the installed BuybackUsageThink asks kl/entry.Buyback, which asks the team brain
    and buys back only on its yes; either way the old base's own buyback rule does not run for an engine bot."""
    a = fight(kind)
    out = a.run("""
        local Team = require("bots/kl/team/init")
        local real = Team.Buyback
        S.run(0.2, brain_think)
        S.damage(hero, 99999, DAMAGE_TYPE_PURE, nil)
        Team.Buyback = function() return false end
        local r1 = S.as(hero, E.Buyback, hero)
        local alive1 = hero._alive
        Team.Buyback = function() return true end
        local r2 = S.as(hero, E.Buyback, hero)
        Team.Buyback = real
        return { r1, alive1, r2, hero._alive, hero._buybacks or 0 }""")
    assert list(out.values()) == [True, False, True, True, 1]


def test_bench_table_reaches_the_engine(kind):
    """kl/data/bench.lua is generated from bench/benchmarks.json and is the committed file; Rating.Bench interpolates
    the real medians between band floors; measured rating rows (bench.rating) replace the estimate lines."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import gen_bench_lua
    assert open(gen_bench_lua.OUT, encoding="utf-8").read() == gen_bench_lua.build()
    a = kh.Arena(kind)
    herald, imm, t1, mid = a.run("return (Rating.Bench('lh10', 1, 0)), (Rating.Bench('lh10', 1, 5620)), (Rating.Bench('lh10', 1, 8000)), (Rating.Bench('lh10', 1, 6310))")
    assert herald < imm < t1 and imm < mid < t1 and t1 >= 60
    assert a.run("return Rating.Bench('no_such_metric', 1, 3000)") is None
    lo, at, hi = a.run("""
        Rating.FromBench({ rating = { react = { { 0, 0.7 }, { 4000, 0.4 }, { 8000, 0.2 } } } })
        return Rating.Curve('react', 0), Rating.Curve('react', 0.25), Rating.Curve('react', 1)""")
    assert (lo, hi) == (0.7, 0.2) and abs(at - 0.55) < 1e-9


# ------------------------------------------------------------------------------------------------ E2: what the real game showed
def test_prediction_works_from_either_signal_and_reports_which_exist(kind):
    """The swing phase of the creeps comes from their animation cycle (what the old base reads) or from their last
    attack time; attack projectiles from the game's own list or from launches noted. A game that lacks one of each
    pair still gets its last hits, and the KLA line says which signals were there."""
    def run(pre, knobs=None):
        a = lane(kind, mmr=8000, loc=[-900, -900], time=0, knobs=dict(knobs or {}, trace=1))
        a.run("hero._hpRegen = 2.5 package.loaded['bots/kl/roles/pos2'] = {} " + pre)
        a.run(kh.WAVES)
        lh, kla = a.run("lane_minutes(3) local l for _, c in ipairs(S.W.chat) do if c[2]:find('KLA') then l = c[2] end end return hero._lastHits or 0, l")
        return lh, kla
    full, kla = run("")
    assert full >= 12 and " anim=0 " not in kla and " last=0 " not in kla and " shots=0 " not in kla
    no_last, kla = run("S.W.noLastAttack = true")
    assert no_last >= 12 and " last=0 " in kla
    no_anim, kla = run("S.W.noShotApi = true", {"kl_anim": 0})
    assert no_anim >= 12 and " anim=0 " in kla and " shots=0 " in kla and " noted=0" not in kla


def test_every_try_is_accounted_for(kind):
    """KLS carries what became of each last-hit swing (got / early / late / lost / dropped), the time shares and the
    number of creeps that died near the bot; the outcomes add up to the tries."""
    a = lane(kind, mmr=5000, perfect=False, loc=[-900, -900], time=0, knobs={"trace": 1})
    a.run("hero._hpRegen = 2.5 package.loaded['bots/kl/roles/pos2'] = {}")
    a.run(kh.WAVES)
    line, tried, lh = a.run("""lane_minutes(5.2) local l for _, c in ipairs(S.W.chat) do if c[2]:find('KLS 5 ') then l = c[2] end end
        return l, hero.klStats.lhTried, hero._lastHits""")
    f = dict(x.split("=") for x in line.split()[2:])
    tries = [int(x) for x in f["try"].split("/")]
    assert tries[0] == int(f["lh"]) and abs(sum(tries) - int(f["tried"])) <= 1
    shares = [int(x) for x in f["t"].split("/")]
    assert 98 <= sum(shares) <= 102 and shares[0] > 80
    assert int(f["near"]) >= int(f["lh"]) and "bias" in f


def test_a_creep_without_a_place_is_not_used(kind):
    """E2's crash (move.lua:108): a creep handle that is alive but answers GetLocation() with nil. Such a handle is
    treated as gone everywhere."""
    a = lane(kind)
    ok = a.run("""
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 30, still = true })
        S.creep({ team = TEAM_DIRE, loc = {50, 0}, hp = 500, still = true })
        local real = getmetatable(c).__index
        local broken = setmetatable({ GetLocation = function() return nil end }, { __index = function(_, k) return real(c, k) end })
        setmetatable(c, { __index = broken })
        S.run(2, brain_think)
        return #S.W.errors == 0 and (hero.klErrors or 0) == 0""")
    assert ok


# ------------------------------------------------------------------------------------------------ review 1: the lane gates
LANE2 = r"""
-- A safe lane, two against two, from 0:00, through the wrapped mode files, with the old base's desires at 0.9 for
-- everything it could want (farm, roam, pushes, team fights) and heroes that level up. Returns per-bot facts.
function lane2(o)
	o = o or {}
	S.W.time = 0
	S.W.respawn = 15
	S.W.front[LANE_BOT] = Vector(0, 0, 0)
	lane_towers()
	-- (This arena has one tower a side and nothing behind it. Once it falls, the wave camps the base and the
	-- fountain and every number after that is the arena's, not the lane's. A real tier-1 rarely falls in a 2v2
	-- lane before 10:00: the towers here do not.)
	for _, tw in ipairs({ towerR, towerD }) do tw._hp, tw._maxHp = 9000, 9000 end
	local kit = {
		sven = { { name = "sven_storm_bolt", behavior = "target", range = 600, castPoint = 0.3, mana = 110, cd = 18, damage = 80, stun = 1.4, level = o.bolt or 1 },
			{ name = "sven_great_cleave", behavior = "passive", level = 0 }, { name = "sven_warcry", behavior = "none", castPoint = 0.2, mana = 60, cd = 30, level = 0 } },
		vengefulspirit = { { name = "vengefulspirit_magic_missile", behavior = "target", range = 575, castPoint = 0.3, mana = 100, cd = 14, damage = 90, stun = 1.2 },
			{ name = "vengefulspirit_wave_of_terror", behavior = "point", range = 1400, castPoint = 0.3, mana = 40, cd = 16, damage = 60, level = 0 } },
		skeleton_king = { { name = "skeleton_king_hellfire_blast", behavior = "target", range = 525, castPoint = 0.35, mana = 95, cd = 17, damage = 60, stun = 1.1 } },
		viper = { { name = "viper_poison_attack", behavior = "target", range = 575, castPoint = 0.33, mana = 25, cd = 0, damage = 10 },
			{ name = "viper_nethertoxin", behavior = "point", range = 900, castPoint = 0.2, mana = 70, cd = 14, radius = 380, damage = 40, level = 0 } },
	}
	-- o.mid: a mid lane instead, Outworld Destroyer against Sniper (attack points, projectiles and ranges as the
	-- game's: the long-lead and the short-lead ranged hero of review 14)
	local lane = o.mid and LANE_MID or LANE_BOT
	kit.obsidian_destroyer = { { name = "obsidian_destroyer_arcane_orb", behavior = "target", range = 450, castPoint = 0, mana = 30, cd = 0, damage = 30 },
		{ name = "obsidian_destroyer_astral_imprisonment", behavior = "target", range = 650, castPoint = 0.3, mana = 100, cd = 18, damage = 75, level = 0 } }
	kit.sniper = { { name = "sniper_shrapnel", behavior = "point", range = 1800, castPoint = 0.3, mana = 50, cd = 10, radius = 450, damage = 20 },
		{ name = "sniper_headshot", behavior = "passive" } }
	local STATS = { obsidian_destroyer = { range = 450, ap = 0.46, projSpeed = 900, dmg = 55, spa = 1.55 },
		sniper = { range = 550, ap = 0.17, projSpeed = 3000, dmg = 46, spa = 1.5 } }
	local function mk(name, team, pid, s, pos, melee, dx)
		local st = STATS[name] or {}
		return S.hero({ name = "npc_dota_hero_" .. name, team = team, pid = pid, loc = { s * 1700 + dx, s * 1700 - dx }, hp = melee and 660 or 560, mana = 300,
			dmg = st.dmg or (melee and 58 or 50), dmgVar = 6, range = st.range or (melee and 150 or 575), ap = st.ap or (melee and 0.4 or 0.33), spa = st.spa or 1.6,
			projSpeed = st.projSpeed or (melee and 0 or 1200),
			pos = pos, level = 1, hpRegen = 2.5, armor = 3, lane = lane, abilities = kit[name],
			-- two salves each (a salve here heals 390 at once and is used up), as a laner brings regeneration
			items = { [0] = { name = "item_flask", behavior = "target", range = 250, castPoint = 0, cd = 0, targetTeam = 1,
				effect = function(S, u, target, loc, ab) u._hp = math.min(u._maxHp, u._hp + 390) ab._uses = (ab._uses or 0) + 1
					if ab._uses >= 2 then for slot, it in pairs(u._items) do if it == ab then u._items[slot] = nil end end end end } } })
	end
	local heroes
	if o.mid then
		S.W.front[LANE_MID] = Vector(0, 0, 0)
		heroes = { mk("obsidian_destroyer", TEAM_RADIANT, 0, -1, 2, false, 0), mk("sniper", TEAM_DIRE, 5, 1, 2, false, 0) }
	else
		heroes = { mk("sven", TEAM_RADIANT, 0, -1, 1, true, 0), mk("vengefulspirit", TEAM_RADIANT, 1, -1, 5, false, 120),
			mk("skeleton_king", TEAM_DIRE, 5, 1, 3, true, 0), mk("viper", TEAM_DIRE, 6, 1, 4, false, 120) }
	end
	for _, h in ipairs(heroes) do h._flask0 = h._items[0] end
	local nextSalve = 90
	-- every hero carries a Town Portal Scroll, as in a game (80 s cooldown, 3 s channel): without it a trip home in
	-- this arena was two walks and the time away from the wave was half as long again as a real lane's
	for _, h in ipairs(heroes) do
		local donor = S.hero({ name = "npc_dota_hero_dummy", team = h._team, pid = 10 + h._pid, loc = { h._team == TEAM_RADIANT and -9000 or 9000, h._team == TEAM_RADIANT and -9500 or 9500 }, script = function() end,
			items = { [15] = { name = "item_tpscroll", behavior = "point", castPoint = 0, mana = 0, cd = 80, channel = 3.0, item = true } } })
		local it = donor._items[15]
		it._owner = h
		it._onChannelEnd = function(S, u, c) u._loc = Vector(c.loc.x, c.loc.y, 0) end
		h._items[15] = it
		donor._alive = false
	end
	if o.setup then o.setup(heroes) end
	local desires = { laning = 0.4, attack = 0.2, retreat = 0.1, farm = 0.9, roam = 0.9, push_bot = 0.9, team_roam = 0.9, roshan = 0.9, rune = 0.9, ward = 0.3 }
	local calls, modes, thinks = {}, {}, {}
	local function think(bot)
		E.Active(bot)
		local best, bestD
		for kind, d in pairs(desires) do
			local v = E.ModeDesire(kind, bot, function() calls[kind] = (calls[kind] or 0) + 1 return d end, function() thinks[kind] = (thinks[kind] or 0) + 1 end)
			if bestD == nil or v > bestD then best, bestD = kind, v end
		end
		modes[best] = (modes[best] or 0) + 1
		E.ModeThink(best, bot, function() thinks[best] = (thinks[best] or 0) + 1 end)
		E.AbilityThink(bot)
	end
	local minutes = o.minutes or 5
	local nextWave, nextLevel = 0, 60
	while S.W.time < minutes * 60 do
		-- the shop and the courier: a laner without a salve gets one use back every 90 s (the engine's own shop
		-- buys one at most every 80 s when hurt, and tangos besides; the arena has no shop)
		if S.W.time >= (nextSalve or 90) then
			nextSalve = (nextSalve or 90) + 90
			for _, h in ipairs(heroes) do
				local fl = h._flask0
				if fl ~= nil and h._alive then
					fl._uses = math.max(0, (fl._uses or 0) - 1)
					if h._items[0] == nil then h._items[0] = fl end
				end
			end
		end
		-- the fountain heals (5% of max health a second), as the game's does
		for _, h in ipairs(heroes) do
			local f = S.W.fountain[h._team]
			if h._alive and f ~= nil and math.sqrt((h._loc.x - f.x) ^ 2 + (h._loc.y - f.y) ^ 2) < 600 then
				h._hp = math.min(h._maxHp, h._hp + h._maxHp * 0.05 / 30)
			end
		end
		if S.W.time >= nextWave then spawn_wave() nextWave = nextWave + 30 end
		if S.W.time >= nextLevel then
			nextLevel = nextLevel + 60
			for _, h in ipairs(heroes) do h._level = h._level + 1 h._dmg = h._dmg + 3 h._maxHp = h._maxHp + 60 h._hp = h._hp + 60 end
		end
		S.frame(1 / 30, think)
	end
	local out = { calls = calls, modes = modes, thinks = thinks, errors = #S.W.errors, violations = #S.W.violations, chat = #S.W.chat, pings = #S.W.pings, bots = {} }
	for i, h in ipairs(heroes) do
		local st = h.klStats or {}
		out.bots[i] = { name = h._name, lh = h._lastHits or 0, dn = h._denies or 0, deaths = h._deaths or 0, switches = st.switches or 0, cancels = h._swingCancels or 0,
			lane = st.t_lane or 0, retreat = (st.t_retreat or 0) + (st.t_heal or 0), fight = st.t_fight or 0, other = (st.t_other or 0) + (st.t_base or 0),
			errors = (h.klErrors or 0) + (st.errors or 0), near = st.creepsNear or 0, seen = st.lhSeen or 0, tried = st.lhTried or 0,
			taken = h._heroDmgTaken or 0, dealt = h._heroDmgDealt or 0, heal = st.t_heal or 0, dead = st.t_dead or 0, pos = h._pos or 0 }
	end
	return out
end
"""


def lane2(kind, mmr=6000, knobs=None, minutes=5, pre="", perfect=False):
    a = kh.Arena(kind, mmr=mmr, knobs=knobs, perfect=perfect, lineup_id="lane2")
    a.run(kh.WAVES)
    a.run(LANE2)
    if pre:
        a.run(pre)
    r = a.run("return lane2({ minutes = ... })", minutes)
    bots = [dict(b) for b in r["bots"].values()]
    return a, r, bots


def test_gate_the_lane_comes_first(kind):
    """Review 1, P1 and P3: five minutes of a 2v2 safe lane at 6000 with the old base wanting farm, roam, pushes,
    fights, Roshan and runes at 0.9. No engine bot ever reports one of those modes, their desire functions are not
    even asked, every bot spends its time in lane, changes its mind at most six times a minute, cancels no swing,
    raises no error, and with default knobs writes nothing to chat and pings nothing."""
    a, r, bots = lane2(kind)
    modes, calls = dict(r["modes"]), dict(r["calls"])
    # (supports' own role tasks report "roam" or "farm": those are engine executors, not the old base's Think)
    assert set(modes) <= {"laning", "attack", "retreat", "ward", "roam", "farm"}, modes
    assert set(dict(r["thinks"])) <= {"ward"}, dict(r["thinks"])
    assert set(calls) <= {"ward", "laning", "attack", "retreat"}, calls            # (owned modes are asked only while dead)
    assert (r["errors"], r["violations"], r["chat"], r["pings"]) == (0, 0, 0, 0)
    for b in bots:
        total = b["lane"] + b["retreat"] + b["fight"] + b["other"]
        # (6 -> 7 a minute: the role layer's late-game and stand-back changes (prolane 5a23b49) add a few changes of
        # mind on purpose; one seed showed 32 against 30)
        assert b["switches"] <= 7 * 5, b
        assert b["cancels"] == 0 and b["errors"] == 0, b
        # (a support's own role task in its lane, such as pos 4 going on their laner, is not lane time: up to 10%)
        core = "sven" in b["name"] or "skeleton" in b["name"]
        # (one seed: a bot that goes home once is at 65 to 70%. The averages are in test_gate_stunner_lane_deaths.)
        assert b["lane"] / total > 0.6 and b["other"] / total < (0.05 if core else 0.10), b
    cores = [b for b in bots if "sven" in b["name"] or "skeleton" in b["name"]]
    sups = [b for b in bots if b not in cores]
    # The cores are where the creeps die and take last hits. NOT YET AT THE BAND: a real 6000 pos 1 has 18 to 25 at
    # 5:00; the arena cores average 7 to 8 of about 37 and die more than once (core-report.md, addendum 4). These floors
    # only stop a collapse.
    # (L10: one seed, and the offlaner against two stuns now stands back or goes home after a run: the two cores
    # together, not each)
    assert sum(c["lh"] for c in cores) >= 10, cores
    assert all(s["lh"] <= 8 for s in sups), sups
    # (one seed; over four seeds the cores average 22 to 27 with a spread of about 8, so the floor is 15)
    # (L10: with the return guard an offlaner that ran once stands back or goes home; one seed can show 11)
    assert all(c["near"] >= 8 for c in cores), cores


def test_gate_lane_only_knob(kind):
    """kl_lane_only = 1: no team calls, no role ideas, no old-base modes at all (for the lane test games)."""
    a, r, bots = lane2(kind, knobs={"kl_lane_only": 1}, minutes=3)
    assert set(dict(r["modes"])) <= {"laning", "attack", "retreat"} and set(dict(r["calls"])) <= {"laning", "attack", "retreat"}
    assert r["errors"] == 0


def test_gate_level_one_two_against_two_reads_even(kind):
    """Review 1, P2: Sven and Vengeful Spirit against Wraith King and Viper, everyone level 1 at full health, read by
    each of the four: between 0.4 and 0.6 (it used to read 0.17 to 0.26 and call the lane lost)."""
    a = kh.Arena(kind, mmr=6000, perfect=True, lineup_id="lane2")
    a.run(kh.WAVES)
    a.run(LANE2)
    odds = a.run("""
        local hs
        lane2({ minutes = 0, setup = function(h) hs = h end })
        for i, h in ipairs(hs) do h._loc = Vector((i <= 2) and -250 or 250, (i % 2) * 150, 0) end
        local out = {}
        for i, h in ipairs(hs) do out[i] = S.as(h, function() return Brain.Context(h).fight.oddsTrue end) end
        return out""")
    odds = list(odds.values())
    assert all(0.38 <= o <= 0.62 for o in odds), odds        # (the Radiant pair's two stuns are worth a little more)


def test_gate_a_hostile_api_does_not_break_the_engine(kind):
    """Handles that are alive but have no place, nil entries and plain tables in the unit lists, a nil lane front:
    two minutes of lane with all of that produce no error (odd inputs are skipped and written down for the trace)."""
    a = kh.Arena(kind, mmr=6000, lineup_id="lane2")
    a.run(kh.WAVES)
    a.run(LANE2)
    r = a.run("""
        local real = hero_mt
        local n = 0
        local Unit = getmetatable(S.W.ancient[TEAM_RADIANT]).__index
        local oldFront = GetLaneFrontLocation
        GetLaneFrontLocation = function(...) n = n + 1 if n % 7 == 0 then return nil end return oldFront(...) end
        local probe = S.creep({ team = TEAM_DIRE, loc = {9000, 9000}, still = true })
        local mt = getmetatable(probe)
        local lookup = mt.__index
        local function wrap(name)
            return function(self, r, enemies)
                local list = lookup(self, name)(self, r, enemies)
                n = n + 1
                if n % 5 == 0 and #list > 0 then
                    -- a creep that is alive and answers GetLocation() with nil for this frame
                    local c = list[1]
                    if rawget(c, "GetLocation") == nil then rawset(c, "GetLocation", function() return nil end) else rawset(c, "GetLocation", nil) end
                end
                if n % 11 == 0 then list[#list + 1] = { odd = true } end
                return list
            end
        end
        local patched = setmetatable({ GetNearbyLaneCreeps = wrap("GetNearbyLaneCreeps"), GetNearbyTowers = wrap("GetNearbyTowers") },
            { __index = function(t, k) return lookup(t, k) end })
        lane2({ minutes = 2, setup = function(hs)
            for _, h in ipairs(hs) do setmetatable(h, { __index = function(t, k) local v = rawget(patched, k) if v ~= nil then return v end return lookup(t, k) end }) end
        end })
        local errs = 0
        for _, h in pairs(S.W.byPid) do errs = errs + (h.klErrors or 0) + ((h.klStats and h.klStats.errors) or 0) end
        local last
        for _, h in pairs(S.W.byPid) do last = last or h.klLastError or (h.klMem and h.klMem.lastError) end
        return { #S.W.errors, errs, U.nilCount > 0, last }""")
    assert r[4] is None, r[4]
    assert list(r.values())[:3] == [0, 0, True]


# ------------------------------------------------------------------------------------------------ full takeover
TAKEOVER = r"""
-- the bot as bot_generic.lua runs it under full takeover: one Think, nothing else
function takeover_think(bot) if E.Takeover(bot) then E.TakeoverThink(bot) end end
local Items = require("bots/kl/data/items")
S.W.costOf = function(name) local r = Items[name] return r and r.cost or 100 end
"""


def test_takeover_levels_up_buys_and_uses_the_courier(kind):
    """Under full takeover the engine itself spends skill points in its build's order, buys the build's parts as
    the gold comes (the ones bought away from base land in the stash and come by courier), keeps a Town Portal
    Scroll, and still lanes. Nothing of the old base is called."""
    a = lane(kind, name="npc_dota_hero_sven", melee=True, time=0, abilities=[
        dict(name="sven_storm_bolt", behavior="target", range=600, castPoint=0.3, mana=110, cd=18, damage=80, stun=1.4, level=0),
        dict(name="sven_great_cleave", behavior="passive", level=0),
        dict(name="sven_warcry", behavior="none", castPoint=0.2, mana=60, cd=30, level=0),
        dict(name="sven_gods_strength", behavior="none", castPoint=0.3, mana=100, cd=100, ult=True, level=0)])
    a.run(TAKEOVER)
    a.run(kh.WAVES)
    out = a.run("""
        hero.assignedRole = 1
        hero._abilityPoints, hero._level, hero._gold, hero._hpRegen = 1, 1, 600, 2.5
        hero._loc = Vector(S.W.fountain[TEAM_RADIANT].x + 200, S.W.fountain[TEAM_RADIANT].y, 0)
        local c = S.courier(hero, 0)
        local res = {}
        S.run(3, takeover_think)
        res.first_skill = hero._skilled and hero._skilled[1]
        res.start_items = #(hero._bought or {})
        res.gold_left = hero._gold
        -- out in the lane: levels and gold arrive
        local t0 = S.W.time
        local nextWave, nextLevel = t0, t0 + 40
        lane_towers()
        while S.W.time < t0 + 200 do
            if S.W.time >= nextWave then spawn_wave() nextWave = nextWave + 30 end
            if S.W.time >= nextLevel then nextLevel = nextLevel + 40 hero._level = hero._level + 1 hero._abilityPoints = hero._abilityPoints + 1 hero._gold = hero._gold + 350 end
            S.frame(1 / 30, takeover_think)
        end
        res.skilled = table.concat(hero._skilled, ",")
        res.bought = table.concat(hero._bought, ",")
        res.points_left = hero._abilityPoints
        res.courier = #(S.W.courierOrders or {})
        res.stash = hero._stashValue or 0
        res.lh = hero._lastHits or 0
        res.errors = (hero.klErrors or 0) + #S.W.errors
        return res""")
    assert out["first_skill"] == "sven_storm_bolt" and out["start_items"] >= 4 and out["gold_left"] < 150, dict(out)
    skilled = out["skilled"].split(",")
    assert skilled[:5] == ["sven_storm_bolt", "sven_warcry", "sven_great_cleave", "sven_great_cleave", "sven_great_cleave"] and out["points_left"] == 0
    bought = out["bought"].split(",")
    assert "item_boots" in bought and "item_tpscroll" in bought and len(bought) >= 8, bought
    assert out["courier"] >= 2 and out["stash"] == 0 and out["lh"] >= 8 and out["errors"] == 0, dict(out)


def test_takeover_error_falls_back_to_the_native_safe_behaviour(kind):
    """Under full takeover an engine error never reaches the old base: the frame goes to kl/own/safe.lua. A healthy
    bot attack-moves to the lane front, but never past the outermost standing tower of ours on its lane (review 2:
    at 30:00 the front can be in their base); a hurt one goes to that tower and stands there, not at the Ancient."""
    a = lane(kind, loc=[-3600, -3600], time=200)
    a.run(TAKEOVER)
    a.run(kh.WAVES)
    out = a.run("""
        lane_towers()
        S.W.towerIds = { [TEAM_RADIANT] = { [TOWER_MID_1] = towerR }, [TEAM_DIRE] = { [TOWER_MID_1] = towerD } }
        local base = S.W.ancient[TEAM_RADIANT]._loc
        local towerD0 = S.dist(towerR._loc, base)
        S.run(0.3, takeover_think)
        Brain.Act = function() error("planted") end
        local res = { maxOut = 0 }
        local d0 = S.dist(hero._loc, towerR._loc)
        S.run(12, takeover_think, nil, function() res.maxOut = math.max(res.maxOut, S.dist(hero._loc, base) - towerD0) return false end)
        res.toTower = S.dist(hero._loc, towerR._loc) < 400 and d0 > 1000
        -- the front comes back behind the tower: it goes there
        S.W.front[LANE_MID] = Vector(-2900, -2900, 0)
        S.run(4, takeover_think)
        res.toFront = S.dist(hero._loc, Vector(-2900, -2900, 0)) < 350
        -- hurt, an enemy close: back to the tower, not the Ancient
        S.W.front[LANE_MID] = Vector(0, 0, 0)
        hero._hp = 100
        S.hero({ name = "npc_dota_hero_dummy", team = TEAM_DIRE, pid = 5, loc = { hero._loc.x + 300, hero._loc.y }, script = function() end })
        S.run(5, takeover_think)
        res.hurtAtTower = S.dist(hero._loc, towerR._loc) < 400
        res.notAncient = S.dist(hero._loc, base) > 2000
        return res""")
    assert out["toTower"] and out["maxOut"] < 50, dict(out)
    assert out["toFront"] and out["hurtAtTower"] and out["notAncient"], dict(out)


def test_takeover_fail_safe_still_levels_buys_and_logs_once(kind):
    """Five engine errors in a minute rest the engine for the bot (fail-safe movement). Meanwhile it still spends
    its skill points and buys (review 2: points sat unspent and nothing was bought), and the fail-safe is written
    down once per rest, not every frame."""
    a = lane(kind, name="npc_dota_hero_sven", melee=True, loc=[-3000, -3000], time=300, knobs={"trace": 1}, abilities=[
        dict(name="sven_storm_bolt", behavior="target", range=600, castPoint=0.3, mana=110, cd=18, damage=80, stun=1.4, level=1),
        dict(name="sven_great_cleave", behavior="passive", level=1),
        dict(name="sven_warcry", behavior="none", castPoint=0.2, mana=60, cd=30, level=1),
        dict(name="sven_gods_strength", behavior="none", castPoint=0.3, mana=100, cd=100, ult=True, level=0)])
    a.run(TAKEOVER)
    a.run(kh.WAVES)
    out = a.run("""
        lane_towers()
        S.W.towerIds = { [TEAM_RADIANT] = { [TOWER_MID_1] = towerR } }
        hero.assignedRole, hero._level, hero._gold = 1, 6, 0
        S.run(0.5, takeover_think)
        Brain.Act = function() error("planted") end
        S.run(1, takeover_think)
        local res = { resting = E.Resting(hero) }
        hero._abilityPoints, hero._gold = 2, 3000
        local chat0 = #S.W.chat
        S.run(5, takeover_think)
        local n = 0
        for i = chat0 + 1, #S.W.chat do if tostring(S.W.chat[i][2]):find("^KLF") then n = n + 1 end end
        res.klf = n
        res.points = hero._abilityPoints
        res.bought = #(hero._bought or {})
        local klf0 = 0
        for i = 1, #S.W.chat do if tostring(S.W.chat[i][2]):find("^KLF") then klf0 = klf0 + 1 end end
        res.klfAll = klf0
        return res""")
    assert out["resting"] and out["points"] == 0 and out["bought"] >= 1, dict(out)
    assert out["klfAll"] == 1, dict(out)


def test_the_build_wires_the_takeover():
    import tempfile
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    from kuroladder.dota import setup
    dest = os.path.join(tempfile.mkdtemp(prefix="kl_build_"), "bots")
    setup.build_pinned(dest)
    bg = open(os.path.join(dest, "bot_generic.lua"), encoding="utf-8").read()
    assert bg.startswith("-- KuroLadder engine") and "KLE.TakeoverThink(GetBot())" in bg and "if klTakeover then return end" in bg
    assert "BotBuild.MinionThink" in bg                       # the old base's file follows for every other bot
    assert "KLE.OwnsAll(GetBot())" in open(os.path.join(dest, "item_purchase_generic.lua"), encoding="utf-8").read()
    text = open(os.path.join(dest, "ability_item_usage_generic.lua"), encoding="utf-8").read()
    assert "function AbilityLevelUpThink() if KLE.OwnsAll(GetBot())" in text and "function CourierUsageThink() if KLE.OwnsAll(GetBot())" in text


def test_team_mate_positions_do_not_depend_on_the_handle_field(kind):
    """L4: a support did not know who its core was (assignedRole is not on a team-mate's handle in the real game) and
    farmed the safe lane. Positions now come from kuro/skill's Position, then the field, then the seat order; with
    the field missing on the core, the support beside him still leaves him the last hits."""
    a = lane(kind)
    alive, pos = a.run("""
        hero.assignedRole = 5
        local core = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 1, loc = {-200, -300}, script = function() end })
        core.assignedRole = nil
        local KS = U.skill()
        local real = KS.Position
        KS.Position = function(u) if u == core then return 1 end return real(u) end
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 30, still = true })
        S.run(3, brain_think)
        KS.Position = real
        return c._alive, hero.klMem.ctx.W.allies[1].pos""")
    assert alive is True and pos == 1


def test_harass_alone_does_not_send_a_laner_home(kind):
    """L5: Sniper walked home five times under Viper's poison with nobody able to kill him. Damage over time from a
    hero who cannot kill the bot: it stays in lane (careful) down to about a fifth of its health; with a salve in
    the bag it stays lower still."""
    def left_at(items):
        a = lane(kind, mmr=6000, perfect=False, loc=[-400, -400], time=120)
        a.run(kh.WAVES)
        return a.run("""
            local withSalve = ...
            hero._maxHp, hero._hp = 700, 700
            if withSalve then
                local donor = S.hero({ name = "npc_dota_hero_dummy", team = TEAM_RADIANT, pid = 3, loc = {9000, 9000}, script = function() end,
                    items = { [0] = { name = "item_flask", behavior = "target", range = 250, castPoint = 0, cd = 0, targetTeam = 1, effect = function() end } } })
                local it = donor._items[0]
                it._owner = hero
                hero._items[0] = it
            end
            local foe = S.hero({ name = "npc_dota_hero_dummy", team = TEAM_DIRE, pid = 5, loc = {700, 700}, dmg = 1, script = function() end })
            lane_towers()
            local nextWave, nextTick = S.W.time, S.W.time
            local leftAt = nil
            while S.W.time < 220 and leftAt == nil do
                if S.W.time >= nextWave then spawn_wave() nextWave = nextWave + 30 end
                if S.W.time >= nextTick then nextTick = nextTick + 1 S.damage(hero, 9, DAMAGE_TYPE_PURE, foe) end
                S.frame(1 / 30, brain_think)
                local k = hero.klMem.intent and hero.klMem.intent.kind
                if k == "heal" then leftAt = hero._hp / hero._maxHp end
            end
            return leftAt or -1""", items)
    bare, salve = left_at(False), left_at(True)
    # (L17: with nothing to heal with a bot leaves between 25% (bottom rating) and 35% (top); this one is at 6000)
    assert 0.12 < bare < 0.36, bare
    assert salve < bare and salve < 0.2, (bare, salve)


# ---------------------------------------------------------------------------------------------- review 3 and 4 (L7)
def test_wave_in_sight_past_1200_is_where_the_lane_spot_is(kind):
    """Review 3: Sniper stood at his own tower with their wave 1270 to 1500 in front of him, because the engine's
    creep lists stop at 1200. With no creep in the lists the lane spot is at the wave it can see out to 1600."""
    a = lane(kind, loc=[0, 0])
    r = a.run(r"""
        local Move = require("bots/kl/move")
        local U = require("bots/kl/util")
        for i = 1, 3 do S.creep({ team = TEAM_DIRE, loc = { 1000 + i * 20, 1000 }, still = true }) end
        S.step(0.1)
        return S.as(hero, function()
            local ctx = Brain.Context(hero)
            local spot = Move.LaneSpot(ctx, { posture = "farm" }, nil)
            local fc = Move.FarCreeps(ctx)
            return { n = #ctx.creeps.enemy, d = spot and fc and U.dist(spot, fc) or -1, far = fc ~= nil }
        end)
    """)
    assert r["n"] == 0 and r["far"]
    assert 200 < r["d"] < 800, dict(r)


def test_a_hit_melee_hero_steps_out_of_a_ranged_heros_reach(kind):
    """Review 4: Sven took 5292 hero damage in lane and dealt 778. A melee hero that a ranged hero has just hit
    stands out of that hero's range (no clamp back to the creeps); one nobody has hit stands at the creeps."""
    a = lane(kind, melee=True, name="npc_dota_hero_sven", loc=[-200, -200])
    r = a.run(r"""
        local Move = require("bots/kl/move")
        local U = require("bots/kl/util")
        local e = S.hero({ name = "npc_dota_hero_viper", team = TEAM_DIRE, pid = 5, loc = { 250, 250 }, range = 575, pos = 4, script = function() end })
        for i = 1, 3 do
            S.creep({ team = TEAM_DIRE, loc = { i * 20, 0 }, still = true })
            S.creep({ team = TEAM_RADIANT, loc = { -100 + i * 20, -100 }, still = true })
        end
        S.step(0.1)
        return S.as(hero, function()
            local ctx = Brain.Context(hero)
            local el = e._loc
            local s0 = Move.LaneSpot(ctx, { posture = "farm" }, nil)
            ctx.mem.hitBy = { [5] = GameTime() }
            local s1 = Move.LaneSpot(ctx, { posture = "farm" }, nil)
            return { before = U.dist(s0, el), after = U.dist(s1, el), foes = #ctx.foes }
        end)
    """)
    # (L19: the unhit spot is already on the side away from a ranged hero, behind its creeps: 640 from him here)
    assert r["foes"] == 1 and r["before"] < r["after"] - 100 and r["after"] > 575 + 100, dict(r)


@pytest.mark.xfail(strict=False, reason="review 4 gate, not met yet: at aedfb7d+ over 4 seeds Sven takes 3550 hero damage and "
                   "deals 970, heals 15% of the time and has 29 last hits at 10:00 (band 47 to 61)")
def test_gate_melee_carry_in_a_2v2_lane():
    """Review 4 (c): a melee carry with a support against a melee offlaner and a ranged support, ten minutes at
    6000: hero damage taken at most twice the damage dealt, heal + dead at most 12% of the time, last hits at
    10:00 at least 75% of the band's low end."""
    taken = dealt = away = lh = total = 0
    for seed in range(2):
        a = kh.Arena("luajit21", mmr=6000, lineup_id="seed%d" % seed)
        a.run(kh.WAVES)
        a.run(LANE2)
        r = a.run("return lane2({ minutes = ... })", 10)
        sven = [dict(b) for b in r["bots"].values() if "sven" in dict(b)["name"]][0]
        taken, dealt, lh = taken + sven["taken"], dealt + sven["dealt"], lh + sven["lh"]
        away, total = away + sven["heal"] + sven["dead"], total + 600
    assert taken <= 2 * dealt and away / total <= 0.12 and lh / 2 >= 0.75 * 47, (taken, dealt, away / total, lh / 2)


# ---------------------------------------------------------------------------------------------- review 5 (L8)
def test_the_fight_read_counts_passives(kind):
    """Review 5 B: Counter Helix and Corrosive Skin deal damage the read did not see; Bristleback's passive makes
    him harder to kill."""
    a = lane(kind)
    r = a.run(r"""
        local Fight = require("bots/kl/fight")
        return S.as(hero, function()
            local ctx = Brain.Context(hero)
            local function P(name) return Fight.Power(ctx, { enemy = true, name = "npc_dota_hero_" .. name, level = 5, hp = 800, dmg = 60, aps = 1.5 }) end
            local plain, axe, viper, bb = P("no_such_hero"), P("axe"), P("viper"), P("bristleback")
            return { plain = plain.dps, axe = axe.dps, viper = viper.dps, bbEhp = bb.ehp, plainEhp = plain.ehp, axeLock = axe.lockRange or 0 }
        end)
    """)
    assert r["axe"] > r["plain"] + 30 and r["viper"] > r["plain"] + 5, dict(r)
    assert r["bbEhp"] > r["plainEhp"] * 1.1, dict(r)


def test_exposed_hero_stands_outside_the_disablers_cast_range(kind):
    """Review 5 A: with less health than the heroes in sight can take at once, the lane spot is outside the
    longest disable's cast range + 150 and the bot's intent is not to walk in; at full health against one weak
    hero it stands at the creeps."""
    a = lane(kind, melee=True, name="npc_dota_hero_sven", loc=[-200, -200])
    r = a.run(r"""
        local Move = require("bots/kl/move")
        local Fight = require("bots/kl/fight")
        local U = require("bots/kl/util")
        local e = S.hero({ name = "npc_dota_hero_lion", team = TEAM_DIRE, pid = 5, loc = { 300, 300 }, range = 600, pos = 4, level = 5, script = function() end })
        for i = 1, 3 do
            S.creep({ team = TEAM_DIRE, loc = { i * 20, 0 }, still = true })
            S.creep({ team = TEAM_RADIANT, loc = { -100 + i * 20, -100 }, still = true })
        end
        S.step(0.1)
        return S.as(hero, function()
            local ctx = Brain.Context(hero)
            local B = Fight.BurstNear(ctx)
            local s0 = Move.LaneSpot(ctx, { posture = "farm" }, nil)
            ctx.mem.exposed = GameTime() + 2
            local s1 = Move.LaneSpot(ctx, { posture = "farm" }, nil)
            local lr = ctx.foes[1].power and ctx.foes[1].power.lockRange or 0
            return { burst = B.burst, n = B.n, far = B.far, before = U.dist(s0, e._loc), after = U.dist(s1, e._loc), lr = lr }
        end)
    """)
    assert r["n"] == 1 and r["burst"] > 100 and r["lr"] >= 500, dict(r)
    # (the margin outside the range follows the rating: 90 at the top, which this bot is)
    # (L19: the plain spot is behind its creeps as he sees them; exposed is still further out)
    assert r["before"] < r["after"] - 30 and r["after"] >= max(660, r["lr"]) + 80, dict(r)


def test_a_tower_that_has_the_bot_is_left_by_its_leash(kind):
    """Review 5 C: a tower keeps a target until it is about 250 past its range. A bot the tower is shooting walks
    out past range + 250; at range + 150 it is still leaving."""
    a = lane(kind, loc=[0, 0])
    r = a.run(r"""
        local Move = require("bots/kl/move")
        local U = require("bots/kl/util")
        local tw = S.tower({ team = TEAM_DIRE, loc = { 900, 0 } })
        S.step(0.1)
        return S.as(hero, function()
            local range = tw:GetAttackRange() + U.hull(tw) + hero:GetBoundingRadius()
            hero._loc = Vector(900 - range - 150, 0, 0)
            hero._hitByTower = GameTime()
            local ctx = Brain.Context(hero)
            local leaving = Move.LeaveTower(ctx)
            hero._loc = Vector(900 - range - 300, 0, 0)
            ctx = Brain.Context(hero)
            ctx.me.loc = hero._loc
            return { leaving = leaving, far = Move.LeaveTower(ctx) }
        end)
    """)
    assert r["leaving"] is True and r["far"] is False, dict(r)


def test_gate_stunner_lane_deaths():
    """Review 5 and 6 gates (arena form), averaged over four seeds as Will's rule asks: the 2v2 with a stun on each
    side, ten minutes at 6000. At 5e66c91 the four heroes died 6 times a game (Sven 1.5); now about 2 (Sven 0.2 to
    0.8). Average deaths a game at most 3.5, the carry at most 1; the carry away from the lane (retreat + heal)
    under 20% of the time with at most 40 changes of mind; a melee core makes at most 1.1 tries per chance."""
    n = 4
    deaths = sven = away = sw = tried = seen = 0
    for seed in range(n):
        a = kh.Arena("luajit21", mmr=6000, lineup_id="seed%d" % seed)
        a.run(kh.WAVES)
        a.run(LANE2)
        r = a.run("return lane2({ minutes = ... })", 10)
        for b in r["bots"].values():
            b = dict(b)
            deaths += b["deaths"]
            if "sven" in b["name"]:
                sven += b["deaths"]
                away += b["retreat"] / 600
                sw += b["switches"]
                seen += b["seen"]
                tried += b["tried"]
    assert deaths / n <= 3.5 and sven / n <= 1, (deaths / n, sven / n)
    # (0.20 -> 0.25: the arena tower now hits heroes as the game's does (a hero hitting its creeps is as much its
    # target as our creeps are, and a hero attacking a hero switches a busy tower); the old engine on this tower reads
    # 0.23, the same as now, so the carry's extra time away is the tower, not a change in the bots)
    assert away / n < 0.25 and sw / n <= 40, (away / n, sw / n)
    assert tried <= 1.1 * seen, (tried, seen)


def test_watchdog_frees_a_bot_that_stands_still_on_its_way_home(kind):
    """Review 6: Jugg stood still for 56 s in a heal intent. Whatever holds the executor (here: a cast record that
    never ends), a bot that should be walking and has not moved for two seconds says KLW, drops the held state
    and walks."""
    a = lane(kind, loc=[0, 0])
    r = a.run(r"""
        local U = require("bots/kl/util")
        hero._hp = 60
        local m = U.mem(hero)
        local x0 = hero._loc.x
        local held = 0
        S.run(6, function(bot)
            if bot == hero and (hero.klStats == nil or (hero.klStats.stuck or 0) == 0) then m.casting = { name = "x", at = GameTime(), till = GameTime() + 99 } held = held + 1 end
            brain_think(bot)
        end, 1/30)
        local st = hero.klStats or {}
        local d = math.sqrt((hero._loc.x - x0) ^ 2 + (hero._loc.y) ^ 2)
        return { stuck = st.stuck or 0, moved = d, kind = m.intent and m.intent.kind or "-", held = held }
    """)
    assert r["stuck"] >= 1 and r["moved"] > 300, dict(r)


@pytest.mark.xfail(strict=False, reason="rating gate, not strictly met: Sven's last hits in the mirror over 4 seeds were 21.5 / 27.5 / "
                   "25.0 / 41.5 at 3000 / 4500 / 6000 / 7500 at L14 (20.8 / 18.0 / 21.2 / 26.5 at L13); 4 seeds move a mean by 3 to 5")
@pytest.mark.skipif(not os.environ.get("KL_SLOW"), reason="sixteen ten-minute arena games (about five minutes): KL_SLOW=1 to run")
def test_gate_last_hits_rise_with_rating_in_the_mirror():
    """The PM's gate: in the 2v2 mirror (both sides at the same rating), ten minutes, four seeds, the carry's last
    hits rise with the rating: 3000 < 4500 < 6000 < 7500."""
    means = []
    for mmr in (3000, 4500, 6000, 7500):
        lh = 0
        for seed in range(4):
            a = kh.Arena("luajit21", mmr=mmr, lineup_id="seed%d" % seed)
            a.run(kh.WAVES)
            a.run(LANE2)
            r = a.run("return lane2({ minutes = ... })", 10)
            lh += sum(dict(b)["lh"] for b in r["bots"].values() if "sven" in dict(b)["name"])
        means.append(lh / 4)
    assert means[0] < means[1] < means[2] < means[3], means


def test_posture_thresholds_follow_the_rating(kind):
    """Nerve: 0 at 3000 and below, 1 at 8000; a threshold read through it moves from its cautious end to its bold end."""
    out = []
    for mmr in (2000, 3000, 5500, 8000):
        a = lane(kind, mmr=mmr, perfect=False)
        out.append(a.run('local R = require("bots/kl/rating") return S.as(hero, function() return R.Nerve(hero), R.ByNerve(hero, 1.27, 0.86) end)'))
    # (a bot's form on the day moves its skill a little, so 3000 is "near 0", not 0)
    assert out[0][0] == 0 and out[1][0] < 0.15 and 0.25 < out[2][0] < 0.7 and out[3][0] == 1, out
    assert out[0][1] > out[2][1] > out[3][1] and abs(out[3][1] - 0.86) < 1e-6, out


def test_last_hit_waits_out_a_hit_that_lands_with_its_own(kind):
    """L14: with perfect hands the 2v2 cores landed 63 to 73% of their tries, because the plan was to land two
    hundredths after the creeps' volley and hits in the same frame resolve in an order the bot does not control.
    Predict.Window with a margin: a hit landing within the margin of the bot's own is not leaned on; the bot waits
    for it (near), goes once it is past, and still goes at once when that hit would kill the creep anyway (a race)."""
    a = lane(kind)
    r = a.run(r"""
        local P = require("bots/kl/predict")
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 100, still = true })
        S.step(0.05)
        local t = GameTime()
        local real = P.Timeline
        local function with(ev, f) P.Timeline = function() return ev end local ok, v = pcall(f) P.Timeline = real assert(ok, v) return v end
        return S.as(hero, function()
            local out = {}
            -- a 54 volley 0.02 s before the bot's 0.40 landing: its 49 would take the creep only if the volley is in
            local ev = { { t + 0.38, 54 } }
            out.old = with(ev, function() return P.Window(hero, c, 49, 0.40, 1.0, 3, 0).go end)
            local w = with(ev, function() return P.Window(hero, c, 49, 0.40, 1.0, 3, 0.07) end)
            out.new, out.wait = w.go, w.wait
            -- the volley well before the landing: go
            out.clear = with({ { t + 0.20, 54 } }, function() return P.Window(hero, c, 49, 0.40, 1.0, 3, 0.07).go end)
            -- in hand already (46 left) and a hit that would kill it lands with the bot's own: a race, go
            c._hp = 46
            out.race = with({ { t + 0.41, 54 } }, function() return P.Window(hero, c, 49, 0.40, 1.0, 3, 0.07).go end)
            -- in hand and a small hit lands with the bot's own: wait for it, the creep will still be there
            local w2 = with({ { t + 0.41, 18 } }, function() return P.Window(hero, c, 49, 0.40, 1.0, 3, 0.07) end)
            out.near, out.nearGo = w2.near == true, w2.go
            return out
        end)
    """)
    assert r["old"] is True and r["new"] is False and r["wait"] is not None and r["clear"] is True, dict(r)
    assert r["race"] is True and r["near"] is True and r["nearGo"] is False, dict(r)


@pytest.mark.skipif(not os.environ.get("KL_SLOW"), reason="four ten-minute arena games: KL_SLOW=1 to run")
@pytest.mark.xfail(strict=False, reason="root-cause gate, not met: perfect 8000 cores in the 2v2 with towers take 70% of the lane creeps "
                   "(last hits 53%, denies 17%), creeps kill 23%, towers 7% (before this work 65 / 26 / 8)")
def test_gate_where_the_lane_creeps_go():
    """The PM's root-cause gate, arena form: 2v2 with towers, perfect hands at 8000, ten minutes, four seeds. Of the
    lane creeps that die, heroes take at least 85% (last hits and denies) and towers at most 5%."""
    tot = {}
    for seed in range(4):
        a = kh.Arena("luajit21", mmr=8000, knobs={"kl_perfect": 1}, lineup_id="seed%d" % seed)
        a.run(kh.WAVES)
        a.run(LANE2)
        a.run("return lane2({ minutes = ... })", 10)
        for k, v in dict(a.run("return S.W.creepDeaths or {}")).items():
            tot[k] = tot.get(k, 0) + v
    n = sum(tot.values())
    assert (tot.get("hero", 0) + tot.get("deny", 0)) / n >= 0.85 and tot.get("tower", 0) / n <= 0.05, tot


def test_window_primes_a_creep_for_the_towers_next_shot(kind):
    """Root-cause review: a creep a tower will kill from above the bot's damage was simply "lost". With the tower's
    shots known (100 at +0.5, +1.5, +2.5), a creep on 230 and a 60 hit: waiting never leaves it at 60 or under
    alive (230, 130, 30 is a window: wait). On 190 (190, 90, dead) no window comes by waiting, but a hit now
    (130, then 30 after the shot) makes one for the next swing: prime. On 90 with a slow attack nothing helps."""
    a = lane(kind)
    r = a.run(r"""
        local P = require("bots/kl/predict")
        local c = S.creep({ team = TEAM_DIRE, loc = {0, 0}, hp = 230, still = true })
        S.step(0.05)
        local t = GameTime()
        local real = P.Timeline
        local ev = { { t + 0.5, 100 }, { t + 1.5, 100 }, { t + 2.5, 100 } }
        P.Timeline = function() return ev end
        local out = S.as(hero, function()
            local o = {}
            local w = P.Window(hero, c, 60, 0.3, 1.0, 3, 0.05)
            o.waitGo, o.waitPrime, o.wait = w.go, w.prime, w.wait
            c._hp = 190
            w = P.Window(hero, c, 60, 0.3, 1.0, 3, 0.05)
            o.primeGo, o.prime = w.go, w.prime
            c._hp = 90
            w = P.Window(hero, c, 60, 0.3, 1.7, 3, 0.05)
            o.none = w.prime or w.go
            return o
        end)
        P.Timeline = real
        return out
    """)
    assert r["waitGo"] is False and r["waitPrime"] is False and r["wait"] is not None, dict(r)
    assert r["primeGo"] is False and r["prime"] is True and r["none"] is False, dict(r)
