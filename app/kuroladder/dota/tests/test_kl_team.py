"""The engine's team brain (bots/kl/team): every rule against the mock API, on LuaJIT 2.1 and Lua 5.1.

    python3 -m pytest -q app/kuroladder/dota/tests/test_kl_team.py

Each test builds a game in tests/lua/kl_rig.lua (the engine loaded from the source tree, one Lua environment per
team), sets the scene (clock, deaths, buildings, the Aegis, where heroes stand, chat and pings) and checks what the
team brain decides. The game ids in the test names (W1, S6, L1, Q9, M1 ...) are the real games that made the rule."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lua"))
import kl_rig  # noqa: E402

KL = kl_rig.KL


@pytest.fixture(scope="module", params=kl_rig.RUNTIMES)
def rig(request):
    return kl_rig.Rig(request.param)


@pytest.fixture(scope="module")
def rig_own(request):
    """kuro/skill.lua not installed: the team brain parses the person's chat and pings itself."""
    return kl_rig.Rig("luajit21", kuro=False)


# ------------------------------------------------------------------------------------------------ loading
def test_every_team_file_loads_under_luajit_and_lua51():
    import lupa.luajit21 as LJ
    import lupa.lua51 as L51
    files = []
    for base, _, names in os.walk(KL):
        files += [os.path.join(base, n) for n in names if n.endswith(".lua")]
    assert any(f.endswith(os.path.join("team", "init.lua")) for f in files)
    for mod in (LJ, L51):
        lua = mod.LuaRuntime()
        check = lua.eval("function(s) local f, e = loadstring(s) return e end")
        for f in files:
            err = check(open(f, encoding="utf-8").read())
            assert err is None, (mod.__name__, f, err)


def test_brain_runs_with_the_team_brain_for_ten_bots_without_errors(rig):
    errs = rig.run("""
        local errs = {}
        for step = 1, 120 do
            for pid = 0, 9 do
                local it, err = rig.decide(g, pid)
                if err then errs[#errs + 1] = pid .. ": " .. err end
            end
            rig.step(g, 0.5)
            if step == 40 then rig.kill(g, 5) rig.kill(g, 6) end
            if step == 80 then rig.aegis(g, 1) end
        end
        return table.concat(errs, "\\n")
    """, at=1700, mmrAll=3000, knobs={"engine": 2})
    assert errs == ""


# ------------------------------------------------------------------------------------------------ coordination (rating)
def test_call_skill_is_capped_at_team_mean_plus_015_SM1(rig):
    v = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        g.W.current = rig.hero(g, 1)
        return C.CallSkill(1.0), C.TeamSkill()
    """, mmrRadiant=[935, 6200, 935, 935, 935], mmrDire=[2000] * 5)
    cs, ts = v
    assert abs(ts - (1.0 + 4 * 935 / 6000) / 5) < 1e-6        # a rating counts up to 6000
    assert abs(cs - (ts + 0.15)) < 1e-6


def test_smurf_core_is_a_smurf_support_never_SM1(rig):
    v = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        g.W.current = rig.hero(g, 1)
        return C.Smurf(rig.hero(g, 1)), C.Smurf(rig.hero(g, 4)), C.Smurf(rig.hero(g, 0))
    """, mmrRadiant=[935, 6200, 935, 935, 6200], mmrDire=[2000] * 5)
    mid, sup, carry = v
    assert mid > 0.9 and sup == 0 and carry == 0


def _join_rate(rig, mmr, goal="push"):
    return rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        local n, on = 0, 0
        for i = 1, 400 do
            local plan = { goal = "%s", members = {}, id = i }
            for pid = 0, 4 do
                local b = rig.hero(g, pid)
                g.W.current = b
                n = n + 1
                if C.Joins(b, plan) then on = on + 1 end
            end
        end
        return on / n
    """ % goal, mmrAll=mmr, at=1500)


def test_more_follow_a_call_the_better_the_team_and_never_near_none(rig):
    lo, hi = _join_rate(rig, 300), _join_rate(rig, 8000)
    assert hi > lo + 0.2
    assert lo >= 0.45          # low ranks coherent (Will): their mistakes in execution, not chaos
    assert hi >= 0.85


def test_base_defence_and_closeout_and_orders_are_everyones(rig):
    v = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        local miss = 0
        for i = 1, 100 do
            for _, goal in ipairs({ "base", "closeout" }) do
                local plan = { goal = goal, members = {}, id = i }
                for pid = 0, 4 do g.W.current = rig.hero(g, pid) if not C.Joins(rig.hero(g, pid), plan) then miss = miss + 1 end end
            end
            local order = { goal = "roshan", all = true, members = {} }
            for pid = 0, 4 do if not C.Joins(rig.hero(g, pid), order) then miss = miss + 1 end end
        end
        return miss
    """, mmrAll=200, at=1500)
    assert v == 0


def test_calls_are_heard_sooner_at_the_top(rig):
    v = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        local s = 0
        for k = 1, 50 do for pid = 0, 4 do g.W.current = rig.hero(g, pid) s = s + C.HearDelay(rig.hero(g, pid), "k" .. k) end end
        return s / 250
    """, mmrRadiant=[300] * 5, mmrDire=[300] * 5, at=1500)
    v2 = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        local s = 0
        for k = 1, 50 do for pid = 0, 4 do g.W.current = rig.hero(g, pid) s = s + C.HearDelay(rig.hero(g, pid), "k" .. k) end end
        return s / 250
    """, mmrRadiant=[8000] * 5, mmrDire=[300] * 5, at=1500)
    assert v > 2.0 and v2 < 0.9
    v3 = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        g.W.current = rig.hero(g, 0)
        return C.HearDelay(rig.hero(g, 0), "x")
    """, mmrAll=300, at=1500, knobs={"kl_perfect": 1})
    assert v3 == 0


def test_misreads_are_more_often_at_the_bottom_and_never_perfect(rig):
    body = """
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        local n = 0
        for step = 1, 600 do
            for pid = 0, 4 do g.W.current = rig.hero(g, pid) if C.Misread(rig.hero(g, pid)) then n = n + 1 end end
            rig.step(g, 5)
        end
        return n
    """
    lo = rig.run(body, mmrAll=200, at=600)
    hi = rig.run(body, mmrAll=8000, at=600)
    perfect = rig.run(body, mmrAll=200, at=600, knobs={"kl_perfect": 1})
    assert lo > hi * 1.8 and hi > 0 and perfect == 0


def test_caller_is_a_bot_and_a_support_among_equals(rig):
    v = rig.run("""
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        g.W.current = rig.hero(g, 0)
        return C.Caller(RAD):GetPlayerID()
    """, mmrAll=3000, at=1500, humans=[4])
    assert v == 3                                   # pos 4 (pos 5 is the person)


# ------------------------------------------------------------------------------------------------ the picture
def test_edge_counts_the_dead_by_their_timers(rig):
    v = rig.run("""
        rig.kill(g, 5) rig.kill(g, 6)
        rig.step(g, 1)
        local St = rig.req(g, RAD, "bots/kl/team/state")
        local S = rig.teamTick(g, RAD)
        local e2, lead = St.Edge(S, 2)
        return S.mine, S.theirs, lead, e2, #S.dead
    """, at=1800)
    mine, theirs, lead, e2, dead = v
    assert (mine, theirs, lead, dead) == (5, 3, 2, 2)
    assert 20 < e2 < 100


def test_ahead_and_behind_from_kills_and_towers(rig):
    v = rig.run("""
        for pid = 0, 4 do g.W.kills[pid] = 3 end
        rig.destroy(g, DIRE, "tower", K.TOWER_MID_1)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local S2 = rig.teamTick(g, DIRE)
        return S.ahead, S2.behind
    """, at=1200)
    assert v == (True, True)


# ------------------------------------------------------------------------------------------------ high ground
HG_SETUP = """
    -- their outer towers in mid are down, our wave is at their T3
    rig.destroy(g, DIRE, "tower", K.TOWER_MID_1) rig.destroy(g, DIRE, "tower", K.TOWER_MID_2)
    g.W.front[K.LANE_MID] = 0.86
    rig.wave(g)
    local Obj = rig.req(g, RAD, "bots/kl/team/objective")
"""


def test_highground_with_the_aegis(rig):
    v = rig.run(HG_SETUP + """
        rig.aegis(g, 0)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local ok, why = Obj.MayGoUp(S, K.LANE_MID, 0.6)
        return ok, why
    """, at=1700)
    assert v == (True, "aegis")


def test_highground_needs_a_lead_that_lasts(rig):
    body = HG_SETUP + """
        for pid = 0, 4 do rig.pin(g, pid, 0, 0, 9999) end
        for i = 5, 9 do g.W.byPid[i]._levelFix = 25 end
        rig.step(g, 0)
        rig.kill(g, 5) rig.kill(g, 6)
        rig.step(g, 0.1)
        g.W.front[K.LANE_MID] = 0.5                -- (the wave is not up yet: no entry latched)
        rig.teamTick(g, RAD)                      -- the team sees them die (the top bar's timers start)
        rig.step(g, %d)
        g.W.front[K.LANE_MID] = 0.86
        rig.wave(g)
        local S = rig.teamTick(g, RAD)
        local ok, why, lead, edge = Obj.MayGoUp(S, K.LANE_MID, 0.6)
        return ok, why, lead
    """
    ok, why, lead = rig.run(body % 1, at=1700)
    assert ok and lead == 2 and why == "lead lasts"
    ok2, why2, lead2 = rig.run(body % 75, at=1700)       # 100 s timers, 25 s left, a 13 s walk: too short
    assert not ok2 and lead2 == 2 and why2 == "lead too short"


def test_highground_refused_without_creeps_at_the_tower_but_not_two_up_S6(rig):
    body = HG_SETUP + """
        for pid = 0, 4 do rig.pin(g, pid, 2500, 2200, 9999) end
        g.W.heroes[6]._levelFix = 25 g.W.heroes[7]._levelFix = 25 g.W.heroes[8]._levelFix = 25
        rig.step(g, 0)
        for _, c in ipairs(g.W.creeps) do c._alive = false c._gone = true end
        g.W.creeps = {}
        for i = 1, %d do rig.kill(g, 4 + i) end
        rig.step(g, 1)
        for _, c in ipairs(g.W.creeps) do if c._team == RAD then c._alive = false c._gone = true end end
        local S = rig.teamTick(g, RAD)
        return Obj.MayGoUp(S, K.LANE_MID, 0.6)
    """
    ok1, why1 = rig.run(body % 2, at=1700, knobs={"hg_creeps_skip_up": 3})[:2]
    assert not ok1 and why1 == "no creeps at it"
    ok2, why2 = rig.run(body % 2, at=1700)[:2]       # two up (default hg_creeps_skip_up 2): goes without the wave
    assert ok2


def test_highground_entry_that_takes_nothing_ends_and_locks_out_W1(rig):
    v = rig.run(HG_SETUP + """
        for pid = 0, 4 do rig.pin(g, pid, 4300, 3900, 9999) end
        rig.aegis(g, 0)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local ok = Obj.MayGoUp(S, K.LANE_MID, 0.5)
        -- the Aegis is gone (expired), nothing fell, nobody of theirs died: out after the try limit
        g.W.byPid[0]._aegis = false g.W.byPid[0]._items[5] = nil
        local outs = {}
        for i = 1, 40 do
            rig.step(g, 1)
            S = rig.teamTick(g, RAD)
            local o, why = Obj.MayGoUp(S, K.LANE_MID, 0.5)
            outs[#outs + 1] = why
        end
        return ok, outs[#outs]
    """, at=1700, mmrAll=3000)
    ok, last = v
    assert ok and last in ("just left", "no lead")


def test_highground_late_rule_and_outnumbered_lock_M1_Q9(rig):
    v = rig.run(HG_SETUP + """
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local ok, why = Obj.MayGoUp(S, K.LANE_MID, 0.5)
        rig.kill(g, 0) rig.kill(g, 1)
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        local ok2, why2 = Obj.MayGoUp(S, K.LANE_MID, 0.5)
        return ok, why, ok2, why2
    """, at=60 * 45, mmrAll=3000)
    ok, why, ok2, why2 = v
    assert ok and why == "late"
    assert not ok2


def test_highground_ahead_with_a_wave_and_a_level_entry_is_not_thrown_out(rig):
    """Review 15 (F19a: Radiant 52-33 up, no tier 3 in 48 minutes; at 37:34 "go: level (a gamble)" then "out:
    outnumbered after 0s"). From 25:00 a team clearly ahead on kills with its wave at the tier 3 and not down on
    heroes goes up; an entry made level is not thrown out as "behind" for being level."""
    v = rig.run(HG_SETUP + """
        for pid = 0, 4 do g.W.kills[pid] = 3 end
        for pid = 0, 4 do rig.pin(g, pid, 4300, 3900, 9999) end
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local ok, why = Obj.MayGoUp(S, K.LANE_MID, 0.4)
        local outs = {}
        for i = 1, 5 do
            rig.step(g, 1)
            S = rig.teamTick(g, RAD)
            local o, w = Obj.MayGoUp(S, K.LANE_MID, 0.4)
            outs[#outs + 1] = tostring(o) .. ":" .. w
        end
        return ok, why, table.concat(outs, " ")
    """, at=60 * 27, mmrAll=2500)
    ok, why, outs = v
    assert ok and why == "ahead with a wave", v
    assert "out" not in outs and "just left" not in outs, outs


def test_hold_off_highground_unless_misread_over(rig):
    v = rig.run(HG_SETUP + """
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        return Obj.HoldOffHG(S, K.LANE_MID, 0.5, nil), Obj.HoldOffHG(S, K.LANE_MID, 0.5, "over"), Obj.HoldOffHG(S, K.LANE_TOP, 0.5, nil)
    """, at=1700)
    assert v == (True, False, False)


# ------------------------------------------------------------------------------------------------ lanes and close-outs
def test_pick_lane_takes_the_nearest_outer_tower(rig):
    v = rig.run("""
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        for pid = 0, 4 do rig.pin(g, pid, -6000, 3000, 9999) end
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        return Obj.PickLane(S, 0.5)
    """, at=1700)
    assert v[0] == 1                               # LANE_TOP: the team stands top


def test_closeout_three_up_at_any_minute_two_from_15_one_from_28_if_ahead(rig):
    body = """
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        for pid = 0, 4 do rig.pin(g, pid, 0, 0, 9999) end
        for i = 1, %d do g.W.heroes[5 + i]._levelFix = 20 end
        rig.step(g, 0)
        for i = 1, %d do rig.kill(g, 4 + i) end
        %s
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        return S.close ~= nil
    """
    assert rig.run(body % (3, 3, ""), at=600)
    assert not rig.run(body % (2, 2, ""), at=600)
    assert rig.run(body % (2, 2, ""), at=60 * 16)
    assert not rig.run(body % (1, 1, ""), at=60 * 29)
    assert rig.run(body % (1, 1, "for pid = 0, 4 do g.W.kills[pid] = 3 end"), at=60 * 29)


def test_closeout_is_held_after_the_last_death(rig):
    v = rig.run("""
        for pid = 0, 4 do rig.pin(g, pid, 0, 0, 9999) end
        for i = 1, 3 do g.W.heroes[5 + i]._levelFix = 3 end
        rig.step(g, 0)
        rig.kill(g, 5) rig.kill(g, 6) rig.kill(g, 7)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local a = S.close ~= nil
        rig.step(g, 30)                        -- they are back (level 3: 18 s)
        S = rig.teamTick(g, RAD)
        local b = S.close ~= nil and S.theirs == 5
        rig.step(g, 120)
        S = rig.teamTick(g, RAD)
        return a, b, S.close ~= nil
    """, at=60 * 12)
    assert v == (True, True, False)


def test_closeout_before_20_is_the_three_nearest(rig):
    v = rig.run("""
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        rig.pin(g, 0, 5500, -5800, 9999) rig.pin(g, 1, 5000, -5600, 9999) rig.pin(g, 2, 4800, -5900, 9999)
        rig.pin(g, 3, 4500, -5900, 9999) rig.pin(g, 4, -6000, 5000, 9999)
        rig.step(g, 0)
        rig.kill(g, 5) rig.kill(g, 6) rig.kill(g, 7)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local m = {}
        for _, a in ipairs(S.allies) do m[#m + 1] = Obj.CloseMember(S, a, K.LANE_BOT) and 1 or 0 end
        return S.close, table.concat(m, "")
    """, at=60 * 12)
    assert v[0] == 3 and v[1].count("1") == 3 and v[1][4] == "0"


def test_closeout_intents_and_gate_cap_farm(rig):
    v = rig.run("""
        for pid = 0, 4 do rig.pin(g, pid, 0, 0, 9999) end
        rig.step(g, 0)
        rig.kill(g, 5) rig.kill(g, 6) rig.kill(g, 7)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local out, ctx = rig.assign(g, 0)
        local T = rig.req(g, RAD, "bots/kl/team/init")
        local mult, cap = T.Weigh(ctx, { kind = "farm", score = 0.7 })
        local best = rig.best(out)
        return best.kind, best.score, cap
    """, at=60 * 25)
    kind, score, cap = v
    assert kind in ("push", "custom") and score >= 0.93 and cap == pytest.approx(0.15)


# ------------------------------------------------------------------------------------------------ grouping, defence, the objective
def test_group_with_the_aegis_and_at_the_open_ancient(rig):
    v = rig.run("""
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        rig.aegis(g, 0)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local a = Obj.GroupLane(S)
        rig.destroy(g, DIRE, "tower", K.TOWER_BASE_1) rig.destroy(g, DIRE, "tower", K.TOWER_BASE_2)
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        return a ~= nil, Obj.GroupLane(S)
    """, at=60 * 22)
    assert v == (True, 2)


def test_outer_tower_given_up_to_more_of_them_the_base_never_W1(rig):
    body = """
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        local tw = g.W.towers[RAD][%s]
        local l = tw._loc
        for pid = 5, 9 do rig.pin(g, pid, l.x + 100, l.y + 100, 9999) end
        rig.kill(g, 0) rig.kill(g, 1) rig.kill(g, 2)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local lane, loc, n, base = Obj.Threatened(S)
        return lane ~= nil, base
    """
    assert rig.run(body % "K.TOWER_TOP_1", at=1500) == (False, None)
    assert rig.run(body % "K.TOWER_MID_3", at=1500) == (True, True)


def test_objective_hysteresis_and_defence_wait_Q3(rig):
    v = rig.run("""
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local first = S.obj.kind
        -- two of theirs walk past our T1: not a siege until they stay obj_def_wait (4 s)
        local tw = g.W.towers[RAD][K.TOWER_BOT_1]
        rig.pin(g, 5, tw._loc.x, tw._loc.y, 9999) rig.pin(g, 6, tw._loc.x + 50, tw._loc.y, 9999)
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        rig.step(g, 2.1)
        S = rig.teamTick(g, RAD)
        local early = S.obj.kind
        rig.step(g, 4.1)
        S = rig.teamTick(g, RAD)
        local later = S.obj.kind
        -- they leave: the defence is kept obj_def_hold (15 s)
        rig.pin(g, 5, 0, 0, 9999) rig.pin(g, 6, 0, 0, 9999)
        rig.step(g, 5)
        S = rig.teamTick(g, RAD)
        local kept = S.obj.kind
        rig.step(g, 15)
        S = rig.teamTick(g, RAD)
        return first, early, later, kept, S.obj.kind
    """, at=60 * 14)
    first, early, later, kept, after = v
    assert first == "tower" and early == "tower" and later == "defend" and kept == "defend" and after != "defend"


def test_push_wanted_needs_numbers_and_a_behind_team_needs_two_O2(rig):
    body = """
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        %s
        for i = 1, %d do rig.kill(g, 4 + i) end
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        return (Obj.PushWanted(S))
    """
    assert rig.run(body % ("", 1), at=60 * 12, knobs={"tempo": 0}) is None
    assert rig.run(body % ("", 2), at=60 * 12, knobs={"tempo": 0}) is not None
    behind = "for pid = 5, 9 do g.W.kills[pid] = 4 end rig.destroy(g, RAD, 'tower', K.TOWER_TOP_1) rig.destroy(g, RAD, 'tower', K.TOWER_BOT_1)"
    assert rig.run(body % (behind, 1), at=60 * 25, knobs={"tempo": 0}) is None
    assert rig.run(body % (behind, 2), at=60 * 25, knobs={"tempo": 0}) is not None


def test_end_target_follows_the_games_rules_M1_O2(rig):
    v = rig.run("""
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        local anc = g.W.ancient[DIRE]
        for pid = 0, 4 do rig.pin(g, pid, anc._loc.x - 800, anc._loc.y - 800, 9999) end
        rig.step(g, 0)
        rig.kill(g, 5) rig.kill(g, 6) rig.kill(g, 7)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local none = Obj.EndTarget(S, S.allies[1])                       -- every T3 stands: nothing to hit yet
        rig.destroy(g, DIRE, "tower", K.TOWER_MID_3)
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        local t4wait = Obj.EndTarget(S, S.allies[1])                     -- barracks stand, no wave at it: not yet (O2)
        for id = 0, 5 do rig.destroy(g, DIRE, "barracks", id) end
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        local t4 = Obj.EndTarget(S, S.allies[1])
        rig.destroy(g, DIRE, "tower", K.TOWER_BASE_1) rig.destroy(g, DIRE, "tower", K.TOWER_BASE_2)
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        local a = Obj.EndTarget(S, S.allies[1])
        return none == nil, t4wait == nil, t4 ~= nil and t4._kind, a ~= nil and a._kind
    """, at=60 * 35)
    assert v == (True, True, "tower", "ancient")


def test_free_tower_and_not_with_an_enemy_seen(rig):
    v = rig.run("""
        local Obj = rig.req(g, RAD, "bots/kl/team/objective")
        local tw = g.W.towers[DIRE][K.TOWER_TOP_1]
        g.W.front[K.LANE_TOP] = 0.6
        rig.step(g, 0)
        g.W.front[K.LANE_TOP] = 0.6
        local l = tw._loc
        rig.pin(g, 2, l.x - 600, l.y, 9999)
        for pid = 5, 9 do rig.pin(g, pid, 6000, -6000, 9999) end
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local _, ctx = rig.assign(g, 2)
        local lane = Obj.FreeTower(S, S.byPid[2], ctx)
        rig.pin(g, 7, l.x + 300, l.y, 9999)
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        local _, ctx2 = rig.assign(g, 2)
        return lane, (Obj.FreeTower(S, S.byPid[2], ctx2))
    """, at=60 * 12)
    lane, lane2 = v
    assert lane == 1 and lane2 is None


# ------------------------------------------------------------------------------------------------ Roshan
ROSH_HIT = """
    -- three of ours hitting him at the pit
    local R = g.W.roshan
    local pit = R._loc
    for _, pid in ipairs({ %s }) do
        local h = rig.pin(g, pid, pit.x + 100, pit.y + 100, 9999)
        h._attackTarget = R
    end
"""


def test_roshan_latch_starts_with_three_hitting_and_stops_outnumbered(rig):
    v = rig.run(ROSH_HIT % "0, 1, 2" + """
        local Rosh = rig.req(g, RAD, "bots/kl/team/roshan")
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local r = Rosh.Rec(RAD)
        local latched = r.latch ~= nil
        -- four of theirs turn up at the pit
        for pid = 5, 8 do rig.pin(g, pid, pit.x + 300, pit.y, 9999) end
        rig.step(g, 1)
        S = rig.teamTick(g, RAD)
        return latched, r.latch == nil, r.restAt ~= nil and r.restAt - S.t
    """, at=60 * 30)
    latched, stopped, rest = v
    assert latched and stopped and rest == pytest.approx(300, abs=1)


def test_roshan_latch_wins_over_everything_and_the_tank_steps_out(rig):
    v = rig.run(ROSH_HIT % "0, 1, 2" + """
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local out, ctx = rig.assign(g, 1)
        local best = rig.best(out)
        local mult, cap = T.Weigh(ctx, { kind = "farm", score = 0.8 })
        local m2, cap2 = T.Weigh(ctx, { kind = "base", data = { kind = "push_mid" }, score = 0.8 })
        -- a support he is hitting, at half health, steps out
        local sup = rig.pin(g, 4, pit.x + 50, pit.y, 9999, 0.5)
        R._attackTarget = sup
        rig.step(g, 0.5)
        rig.teamTick(g, RAD)
        local out4 = rig.assign(g, 4)
        local b4 = rig.best(out4)
        return best.why, best.score, cap, b4.why
    """, at=60 * 30)
    why, score, cap, why4 = v
    assert why == "roshan: kill him" and score >= 0.95 and cap == pytest.approx(0.3)
    assert why4 == "roshan: step out"


def test_roshan_call_waits_for_the_ranks_minute_and_numbers(rig):
    body = """
        local Rosh = rig.req(g, RAD, "bots/kl/team/roshan")
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        %s
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        local r = Rosh.Rec(RAD)
        return r.call ~= nil, tostring(r.why)
    """
    # Immortal (8000): from minute 26; Herald (300): from 31. A kill up calls; level waits for roshan_level_from.
    kill1 = "rig.kill(g, 5) g.W.byPid[5]._levelFix = 20"
    assert rig.run(body % kill1, at=60 * 27, mmrAll=8000, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0})[0]
    assert not rig.run(body % kill1, at=60 * 27, mmrAll=300, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0})[0]
    assert rig.run(body % kill1, at=60 * 32, mmrAll=300, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0, "persona": 0})[0]


def test_roshan_not_called_with_them_at_the_pit_or_resting_and_lapses_back_off_L1(rig):
    v = rig.run("""
        local Rosh = rig.req(g, RAD, "bots/kl/team/roshan")
        local pit = rig.req(g, RAD, "bots/kl/team/state").Pit(g.W.time)
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        rig.pin(g, 7, pit.x, pit.y, 30)
        rig.kill(g, 5)
        g.W.byPid[5]._levelFix = 25
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local r = Rosh.Rec(RAD)
        local first = r.call == nil and r.why
        rig.pin(g, 7, 6000, 6000, 9999)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local called = r.call ~= nil
        -- nobody goes (the mock heroes stand still): the call lapses, again and again
        local rests = {}
        for i = 1, 3 do
            g.W.time = r.call + 1
            rig.step(g, 0)
            rig.kill(g, 5)
            rig.teamTick(g, RAD)
            rests[#rests + 1] = math.floor(r.restAt - g.W.time + 0.5)
            g.W.time = r.restAt + 1
            rig.step(g, 0)
            rig.kill(g, 5)
            rig.teamTick(g, RAD)
        end
        return first, called, rests[1], rests[2], rests[3]
    """, at=60 * 30, mmrAll=6000, knobs={"kl_perfect": 1})
    first, called, r1, r2, r3 = v
    assert first == "they are at the pit" and called
    assert (r1, r2, r3) == (90, 150, 480)


def test_roshan_never_roll_not_on_a_team_with_the_person(rig):
    body = """
        local Rosh = rig.req(g, RAD, "bots/kl/team/roshan")
        rig.kill(g, 5)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        return Rosh.Rec(RAD).never
    """
    nevers = sum(1 for seed in range(30) if rig.run(body, at=60 * 33 + seed * 7, mmrAll=300, knobs={"rosh_never_lo": 1, "rosh_never_hi": 1}))
    assert nevers == 30
    assert not rig.run(body, at=60 * 33, mmrAll=300, humans=[4], knobs={"rosh_never_lo": 1, "rosh_never_hi": 1})


def test_roshan_call_brings_followers_and_caps_their_farm(rig):
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        rig.kill(g, 5)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        rig.step(g, 3)
        rig.teamTick(g, RAD)
        local n, whys = 0, {}
        for pid = 0, 4 do
            local out, ctx = rig.assign(g, pid)
            local b = rig.best(out)
            if b and b.why == "roshan: called" then n = n + 1 end
        end
        local p = T.Plan()
        return n, p and p.kind
    """, at=60 * 30, mmrAll=8000, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0, "persona": 0})
    n, kind = v
    assert kind == "roshan" and n >= 4


# ------------------------------------------------------------------------------------------------ plans
def test_base_defence_beats_a_roshan_call_W1(rig):
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        local Rosh = rig.req(g, RAD, "bots/kl/team/roshan")
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        rig.kill(g, 5)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local first = T.Plan() and T.Plan().kind
        -- three of theirs at our mid T3
        local tw = g.W.towers[RAD][K.TOWER_MID_3]
        for pid = 6, 8 do rig.pin(g, pid, tw._loc.x + 100, tw._loc.y, 9999) end
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local p = T.Plan()
        local out = rig.assign(g, 2)
        local b = rig.best(out)
        return first, p.goal, Rosh.Rec(RAD).call == nil, b.kind, b.score
    """, at=60 * 30, mmrAll=6000, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0, "persona": 0})
    first, goal, callOff, kind, score = v
    assert first == "roshan" and goal == "base" and callOff and kind == "defend" and score >= 0.9


def test_defence_plan_before_a_push_plan(rig):
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.kill(g, 5) rig.kill(g, 6)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local first = T.Plan() and T.Plan().goal
        local tw = g.W.towers[RAD][K.TOWER_TOP_1]
        rig.pin(g, 7, tw._loc.x, tw._loc.y, 9999) rig.pin(g, 8, tw._loc.x + 60, tw._loc.y, 9999)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        return first, T.Plan().goal
    """, at=60 * 14, mmrAll=8000, knobs={"persona": 0, "obj_team_lo": 1, "obj_team_hi": 1, "closing": 0})
    assert v == ("push", "defend")


def test_push_plan_is_followed_through_S2_and_dropped_later_by_a_weaker_caller(rig):
    body = """
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.kill(g, 5) rig.kill(g, 6)
        for i = 5, 6 do g.W.byPid[i]._levelFix = 2 end
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local p = T.Plan()
        local id = p and p.id
        -- they are back: the plan is held for plan_push_min (45 s), then dropped after the caller's reaction
        local still, gone = nil, nil
        for i = 1, 90 do
            rig.step(g, 1)
            rig.teamTick(g, RAD)
            local q = T.Plan()
            if i == 30 then still = q ~= nil and q.id == id end
            if (q == nil or q.id ~= id) and gone == nil then gone = i end
        end
        return still, gone
    """
    still, gone_top = rig.run(body, at=60 * 14, mmrAll=8000, knobs={"persona": 0, "obj_team_lo": 1, "obj_team_hi": 1, "closing": 0, "tempo": 0})
    still2, gone_low = rig.run(body, at=60 * 14, mmrAll=300, knobs={"persona": 0, "obj_team_lo": 1, "obj_team_hi": 1, "closing": 0, "tempo": 0})
    assert still and still2
    assert gone_top is not None and gone_low is not None and gone_low > gone_top


def test_siege_with_the_aegis_groups_the_team_and_caps_other_lanes(rig):
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.aegis(g, 0)
        for pid = 0, 4 do rig.pin(g, pid, 0, 0, 9999) end
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        rig.step(g, 2)
        rig.teamTick(g, RAD)
        local p = T.Plan()
        local n = 0
        for pid = 0, 4 do
            local out = rig.assign(g, pid)
            for _, it in ipairs(out) do if it.why and it.why:find("^group") then n = n + 1 end end
        end
        local _, ctx = rig.assign(g, 1)
        local other = p.lane == 1 and "push_bot" or "push_top"
        local m, cap = T.Weigh(ctx, { kind = "base", data = { kind = other }, score = 0.8 })
        return p.goal, n, cap
    """, at=60 * 31, mmrAll=8000, knobs={"persona": 0, "plan_join_siege_lo": 1, "plan_join_siege_hi": 1})
    goal, n, cap = v
    assert goal == "siege" and n == 5 and cap is not None and cap <= 0.4


# ------------------------------------------------------------------------------------------------ the person's orders
# An order is a team call with a weight (team/init.lua level 6; kl_order_want 0.7, the rest capped at kl_order_other
# 0.45 while it runs), not an override: retreats, heals and fights are never capped. Chat speaks to every bot, a
# ping to the bots near it.
ORDER_BODY = """
    local T = rig.req(g, RAD, "bots/kl/team/init")
    local Rep = rig.req(g, RAD, "bots/kuro/report")
    g.W.current = rig.hero(g, 0)
    Rep.Think()                                      -- installs the chat callback (the person is on the team)
    rig.step(g, 1)
    rig.teamTick(g, RAD)
    rig.chat(g, 4, "%s")
    rig.step(g, 0.2)
    rig.teamTick(g, RAD)
    local res = {}
    for pid = 0, 3 do
        local out, ctx = rig.assign(g, pid)
        local b = rig.best(out)
        local m, cap = T.Weigh(ctx, { kind = "farm", score = 0.8 })
        res[#res + 1] = (b and (b.why .. "@" .. string.format("%%.2f", b.score)) or "none") .. "|" .. tostring(cap)
    end
    return table.concat(res, ";")
"""
# the intent the team brain's share wins with after its own gates (what brain.lua's arbitration does with them)
WEIGHED = """
    local function weighed(pid)
        local out, ctx = rig.assign(g, pid)
        local T = rig.req(g, RAD, "bots/kl/team/init")
        local best, bs
        for _, it in ipairs(out) do
            local m, cap = T.Weigh(ctx, it)
            local s = it.score * (m or 1)
            if cap and s > cap then s = cap end
            if bs == nil or s > bs then best, bs = it, s end
        end
        return best and best.why or "none", ctx
    end
"""


@pytest.mark.parametrize("mmr", [300, 1000, 8000])
def test_chat_order_push_mid_is_obeyed_by_every_bot_at_every_rating(rig, mmr):
    v = rig.run(ORDER_BODY % "push mid", at=60 * 20, mmrAll=mmr, humans=[4])
    rows = v.split(";")
    assert len(rows) == 4
    for r in rows:
        assert r.startswith("order: push mid@0.70") and r.endswith("|0.45"), v
    said = [c for c in rig.chat() if "ok, mid" in c]
    assert len(said) == 1                           # one bot answers, once


def test_chat_order_back_roshan_group_and_defend(rig):
    v = rig.run("""
        for pid = 0, 3 do rig.pin(g, pid, 1000, 1500, 9999) end
    """ + ORDER_BODY % "back", at=60 * 20, mmrAll=3000, humans=[4])
    assert all(r.startswith("order: back@0.72") for r in v.split(";")), v
    v2 = rig.run(ORDER_BODY % "rosh", at=60 * 20, mmrAll=300, humans=[4])
    assert all(r.split("@")[0] in ("order: roshan", "roshan: called") for r in v2.split(";")), v2
    v3 = rig.run(ORDER_BODY % "group", at=60 * 20, mmrAll=1000, humans=[4])
    assert all(r.startswith("order: group@0.70") for r in v3.split(";")), v3
    assert any("ok, coming" in c for c in rig.chat())
    v4 = rig.run(ORDER_BODY % "def top", at=60 * 20, mmrAll=2000, humans=[4])
    assert all(r.startswith("order: defend top@0.70") for r in v4.split(";")), v4


def test_chat_roshan_call_wins_after_the_gates(rig):
    v = rig.run(WEIGHED + """
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        rig.step(g, 1) rig.teamTick(g, RAD)
        rig.chat(g, 4, "rosh")
        rig.step(g, 0.2) rig.teamTick(g, RAD)
        local w = {}
        for pid = 0, 3 do w[#w + 1] = (weighed(pid)) end
        return table.concat(w, ";")
    """, at=60 * 20, mmrAll=1000, humans=[4])
    assert all(r in ("order: roshan", "roshan: called") for r in v.split(";")), v


def test_a_hurt_bot_does_not_obey(rig):
    v = rig.run("""
        rig.pin(g, 1, 0, 0, 9999, 0.35)
    """ + ORDER_BODY % "top", at=60 * 20, mmrAll=3000, humans=[4])
    rows = v.split(";")
    assert rows[1].split("|")[0] != "order: push top@0.70" and rows[0].startswith("order: push top@0.70")
    # it says so, once (the order body asks it once; a second look says nothing more)
    assert len([c for c in rig.chat() if c.endswith("can't, low hp")]) == 1, rig.chat()


def test_a_bot_that_cannot_obey_says_so_once(rig):
    v = rig.run("""
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        rig.pin(g, 1, 0, 0, 9999) rig.pin(g, 5, 250, 150, 9999)      -- their carry on our mid: a fight
        rig.pin(g, 2, -3000, 3000, 9999, 0.2)                          -- our offlaner nearly dead
        rig.pin(g, 0, -5000, -5500, 9999) rig.pin(g, 3, -5200, -5300, 9999)
        for pid = 6, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        for i = 1, 4 do rig.step(g, 0.5) rig.teamTick(g, RAD) rig.assign(g, 1) end
        rig.chat(g, 4, "push top")
        for i = 1, 6 do rig.step(g, 0.3) rig.teamTick(g, RAD) for pid = 0, 3 do rig.assign(g, pid) end end
        return 1
    """, at=60 * 20, mmrAll=3000, humans=[4], allVisible=True)
    said = rig.chat()
    assert sum(1 for c in said if "ok, top" in c) == 1, said
    assert sum(1 for c in said if c.endswith("can't, low hp")) == 1, said
    assert sum(1 for c in said if c.endswith("fighting")) == 1, said
    v = rig.run("""
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        rig.pin(g, 2, -3000, 3000, 9999, 0.2)
        rig.step(g, 1) rig.teamTick(g, RAD)
        rig.chat(g, 4, "push top")
        for i = 1, 3 do rig.step(g, 0.3) rig.teamTick(g, RAD) for pid = 0, 3 do rig.assign(g, pid) end end
        return 1
    """, at=60 * 20, mmrAll=3000, humans=[4], knobs={"kl_order_cant": 0})
    assert not [c for c in rig.chat() if "can't" in c], rig.chat()


def test_an_order_is_a_weight_not_an_override(rig):
    """Retreats, heals and fights are never capped by an order, and a bot in a fight answers it with less than a
    fight it can win (0.58+) or a core retreat (0.74+): an order never walks a bot out of a fight or into a death."""
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        rig.pin(g, 1, 0, 0, 9999) rig.pin(g, 5, 250, 150, 9999)      -- their carry right on our mid
        for i = 1, 4 do rig.step(g, 0.5) rig.teamTick(g, RAD) rig.assign(g, 1) end   -- (seen, and reacted to)
        rig.chat(g, 4, "push top")
        rig.step(g, 0.2) rig.teamTick(g, RAD)
        local out, ctx = rig.assign(g, 1)
        local b
        for _, it in ipairs(out) do if it.order then b = it end end
        local caps = {}
        for _, k in ipairs({ "retreat", "heal", "fight" }) do
            local m, cap = T.Weigh(ctx, { kind = k, score = 0.6 })
            caps[#caps + 1] = tostring(cap)
        end
        local m, capLane = T.Weigh(ctx, { kind = "lane", score = 0.5 })
        return b.why, b.score, table.concat(caps, ","), capLane
    """, at=60 * 20, mmrAll=3000, humans=[4], allVisible=True)
    why, score, caps, cap_lane = v
    assert why == "order: push top" and abs(score - 0.5) < 1e-9, v
    assert caps == "nil,nil,nil" and cap_lane == 0.45, v


def test_an_order_goes_through_the_lane_cap(rig):
    """Lane first (brain.lua kl_lane_cap) caps the team's calls while the lanes last; the person's own order is let
    through (kl_order_lane): at 5:00 "push top" is what the whole brain picks."""
    v = rig.run("""
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        rig.step(g, 1) rig.teamTick(g, RAD)
        rig.chat(g, 4, "push top")
        rig.step(g, 0.2) rig.teamTick(g, RAD)
        local whys = {}
        for pid = 0, 3 do
            local it, err = rig.decide(g, pid)
            whys[#whys + 1] = (it and it.why or "none") .. (err and ("!" .. err) or "")
        end
        return table.concat(whys, ";")
    """, at=60 * 5, mmrAll=1000, humans=[4], knobs={"engine": 2})
    assert all(r == "order: push top" for r in v.split(";")), v
    off = rig.run("""
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        rig.step(g, 1) rig.teamTick(g, RAD)
        rig.chat(g, 4, "push top")
        rig.step(g, 0.2) rig.teamTick(g, RAD)
        local it = rig.decide(g, 0)
        return it and it.why or "none"
    """, at=60 * 5, mmrAll=1000, humans=[4], knobs={"engine": 2, "kl_order_lane": 0})
    assert off != "order: push top"


PING_BODY = WEIGHED + """
    local T = rig.req(g, RAD, "bots/kl/team/init")
    local St = rig.req(g, RAD, "bots/kl/team/state")
    %s
    rig.step(g, 1)
    rig.teamTick(g, RAD)
    rig.assign(g, 0)                              -- the first look at the person's pings
    local pit = St.Pit(g.W.time)
    local x, y, normal = %s
    rig.ping(g, 4, x, y, normal)
    rig.step(g, 0.5)
    rig.teamTick(g, RAD)
    local w = {}
    for pid = 0, 3 do w[#w + 1] = (weighed(pid)) end
    return table.concat(w, ";")
"""
# our four bots spread over the map: pos 1 bot lane, pos 2 mid, pos 3 top, pos 4 far in the bottom
SPREAD = """
    rig.pin(g, 0, 5200, -6000, 9999) rig.pin(g, 1, -300, -300, 9999) rig.pin(g, 2, -6000, 4500, 9999) rig.pin(g, 3, 6200, -4500, 9999)
"""


def test_ping_on_buildings_and_roshan_sends_the_bots_near_it(rig):
    tw = rig.run("local t = W.towers[DIRE][K.TOWER_TOP_1] local o = W.towers[RAD][K.TOWER_BOT_1] return t._loc.x, t._loc.y, o._loc.x, o._loc.y")
    # their top tower: the offlaner near it goes, and the nearest other (at least kl_order_ping_min 2); the safe lane does not
    v = rig.run(PING_BODY % (SPREAD, "%f, %f, true" % (tw[0], tw[1])), at=60 * 20, humans=[4]).split(";")
    assert v[2] == "order: push top" and v[1] == "order: push top" and v[0] != "order: push top" and v[3] != "order: push top", v
    # our bottom tower: defend it, the two of ours down there
    v = rig.run(PING_BODY % (SPREAD, "%f, %f, true" % (tw[2], tw[3])), at=60 * 20, humans=[4]).split(";")
    assert v[0] == "order: defend bot" and v[3] == "order: defend bot" and v[2] != "order: defend bot", v
    # the pit: Roshan, at least kl_order_rosh_min 3 of them
    v = rig.run(PING_BODY % (SPREAD, "pit.x, pit.y, true"), at=60 * 20, humans=[4]).split(";")
    assert sum(1 for r in v if r in ("order: roshan", "roshan: called")) >= 3, v
    assert any("ok, rosh" in c for c in rig.chat())


def test_ping_in_base_caution_and_open_ground(rig):
    # in our base, not on a building: everyone defends the base
    v = rig.run(PING_BODY % (SPREAD, "-6200, -5600, true"), at=60 * 20, humans=[4]).split(";")
    assert all(r == "order: defend base" for r in v), v
    # a caution ping: only the bot near it backs off (and only for kl_order_caution_s)
    v = rig.run(PING_BODY % (SPREAD, "-200, 0, false"), at=60 * 20, humans=[4]).split(";")
    assert v[1] == "order: back" and all(r != "order: back" for i, r in enumerate(v) if i != 1), v
    # a ping on open ground means "look": nobody is sent anywhere, nothing is said
    v = rig.run(PING_BODY % (SPREAD, "-3500, 0, true"), at=60 * 20, humans=[4]).split(";")
    assert all(not r.startswith("order:") for r in v), v
    assert not any(c.startswith("ok") for c in rig.chat())


def test_an_order_lasts_30_seconds_and_the_answer_is_not_repeated(rig):
    v = rig.run(WEIGHED + """
        local Rep = rig.req(g, RAD, "bots/kuro/report")
        g.W.current = rig.hero(g, 0)
        Rep.Think()
        rig.step(g, 1) rig.teamTick(g, RAD)
        rig.chat(g, 4, "push bot")
        rig.step(g, 0.2) rig.teamTick(g, RAD)
        local a = weighed(1)
        rig.step(g, 2) rig.chat(g, 4, "push bot") rig.step(g, 0.2) rig.teamTick(g, RAD) rig.assign(g, 1)
        rig.step(g, 20) rig.teamTick(g, RAD)
        local b = weighed(1)
        rig.step(g, 12) rig.teamTick(g, RAD)
        local c = weighed(1)
        return a, b, c
    """, at=60 * 20, mmrAll=2000, humans=[4])
    a, b, c = v
    assert a == "order: push bot" and b == "order: push bot" and c != "order: push bot", v
    assert len([x for x in rig.chat() if "ok, bot" in x]) == 1


def test_orders_without_kuro_skill_the_team_brain_parses_and_answers(rig_own):
    v = rig_own.run(ORDER_BODY % "go bot", at=60 * 20, mmrAll=1500, humans=[4])
    assert all(r.startswith("order: push bot@0.70") for r in v.split(";")), v
    assert len([c for c in rig_own.chat() if "ok, bot" in c]) == 1


def test_orders_through_kuro_skill_with_kl_orders_own_0(rig):
    """kl_orders_own 0: kuro/skill.lua parses (one parser for a team with old-base bots on it); the engine obeys it."""
    v = rig.run(ORDER_BODY % "push mid", at=60 * 20, mmrAll=3000, humans=[4], knobs={"kl_orders_own": 0})
    assert all(r.startswith("order: push mid@0.70") for r in v.split(";")), v
    assert len([c for c in rig.chat() if "ok, mid" in c]) == 1


# ------------------------------------------------------------------------------------------------ pick-offs and smokes
GANK_SCENE = """
    local T = rig.req(g, RAD, "bots/kl/team/init")
    local Gank = rig.req(g, RAD, "bots/kl/team/gank")
    -- our mid, offlaner and soft support together in the middle of the map; one of theirs alone nearby
    rig.pin(g, 1, -600, -300, 9999) rig.pin(g, 2, -500, -500, 9999) rig.pin(g, 3, -700, -600, 9999)
    rig.pin(g, 0, -6000, -6000, 9999) rig.pin(g, 4, -6000, -5800, 9999)
    for pid = 6, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
    rig.pin(g, 5, %s, 9999)
    rig.step(g, 1)
    rig.teamTick(g, RAD)
    for i = 1, 4 do
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        for _, pid in ipairs({ 1, 2, 3 }) do rig.assign(g, pid) end
    end
    local gk = Gank.Rec(RAD).gank
    local n = 0
    if gk then for _ in pairs(gk.members) do n = n + 1 end end
"""


def test_a_hero_alone_is_ganked_by_two_or_three(rig):
    v = rig.run(GANK_SCENE % "-1500, 1200" + """
        rig.step(g, 3)
        rig.teamTick(g, RAD)
        local out = rig.assign(g, 2)
        local b = rig.best(out, "gank")
        return gk ~= nil and gk.pid, n, b and b.kind
    """, at=60 * 15, mmrAll=8000, knobs={"persona": 0, "kl_perfect": 1})
    pid, n, kind = v
    assert pid == 5 and 2 <= n <= 3 and kind == "gank"


def test_no_gank_under_their_tower_unless_misread(rig):
    v = rig.run(GANK_SCENE % "g.W.towers[DIRE][K.TOWER_MID_1]._loc.x, g.W.towers[DIRE][K.TOWER_MID_1]._loc.y" + """
        return gk ~= nil
    """, at=60 * 15, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v is False


def test_gank_called_off_when_more_of_them_turn_up(rig):
    v = rig.run(GANK_SCENE % "-1500, 1200" + """
        if gk == nil then return "none" end
        rig.pin(g, 6, -1400, 1300, 9999) rig.pin(g, 7, -1450, 1250, 9999)
        for i = 1, 6 do rig.step(g, 1) rig.teamTick(g, RAD) end
        local r = Gank.Rec(RAD)
        return r.gank == nil and r.last and r.last.why
    """, at=60 * 15, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v == "called off"


def test_smokes_per_game_and_first_minute_follow_the_medal_tables(rig):
    v = rig.run("""
        local Gank = rig.req(g, RAD, "bots/kl/team/gank")
        return Gank.Curve(Gank.SMOKES, 0.064), Gank.Curve(Gank.SMOKES, 0.95), Gank.Curve(Gank.SMOKE_FIRST, 0.064), Gank.Curve(Gank.SMOKE_FIRST, 0.95)
    """)
    assert v == (0.4, 6.0, 18.6, 7.4)
    due = rig.run("""
        local Gank = rig.req(g, RAD, "bots/kl/team/gank")
        local S = rig.teamTick(g, RAD)
        local p = Gank.SmokePlan(S)
        return p.n, p.first
    """, at=600, mmrAll=8000)
    n, first = due
    assert n >= 4 and first < 60 * 10


# ------------------------------------------------------------------------------------------------ fight calls
FIGHT_SCENE = """
    local T = rig.req(g, RAD, "bots/kl/team/init")
    local F = rig.req(g, RAD, "bots/kl/team/fights")
    for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
    -- our offlaner is in a fight with one of theirs at the river; two team-mates are near, one far
    rig.pin(g, 2, 0, 0, 9999)
    rig.pin(g, 5, 250, 0, 9999)
    g.W.byPid[2]._hitByHero = g.W.time
    rig.pin(g, 1, -1800, -900, 9999) rig.pin(g, 3, -1500, 1200, 9999) rig.pin(g, 0, -6500, -6000, 9999) rig.pin(g, 4, -6400, -6000, 9999)
    rig.step(g, 0.2)
"""


def test_a_fight_call_brings_the_near_ones_who_read_it_as_won(rig):
    v = rig.run(FIGHT_SCENE + """
        local res = {}
        for i = 1, 6 do
            rig.step(g, 0.5)
            g.W.byPid[2]._hitByHero = g.W.time
            rig.teamTick(g, RAD)
            rig.assign(g, 2)
            for _, pid in ipairs({ 1, 3, 0 }) do
                local out = rig.assign(g, pid)
                local b = rig.best(out, "fight")
                if b then res[pid] = b.why end
            end
        end
        local c = F.Rec(RAD).call
        return c ~= nil, res[1] ~= nil, res[3] ~= nil, res[0] == nil
    """, at=60 * 15, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v == (True, True, True, True)


def test_a_fight_read_as_lost_is_not_fed(rig):
    v = rig.run(FIGHT_SCENE + """
        -- four more of theirs are there
        for pid = 6, 9 do rig.pin(g, pid, 300, 100 * pid - 700, 9999) end
        for i = 1, 4 do
            rig.step(g, 0.5)
            g.W.byPid[2]._hitByHero = g.W.time
            rig.teamTick(g, RAD)
            rig.assign(g, 2)
        end
        local out = rig.assign(g, 1)
        return rig.best(out, "fight") == nil
    """, at=60 * 15, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v is True


def test_the_person_being_hit_calls_for_help(rig):
    v = rig.run(FIGHT_SCENE + """
        rig.pin(g, 4, 0, 0, 9999)
        rig.pin(g, 2, -6400, -6000, 9999)
        g.W.byPid[4]._hitByHero = g.W.time
        rig.step(g, 0.5)
        g.W.byPid[4]._hitByHero = g.W.time
        rig.teamTick(g, RAD)
        local c = F.Rec(RAD).call
        return c and c.help, c and c.why
    """, at=60 * 15, mmrAll=3000, humans=[4])
    assert v == (True, "help the person")


# ------------------------------------------------------------------------------------------------ buyback
BB = """
    local T = rig.req(g, RAD, "bots/kl/team/init")
    local bot = rig.hero(g, %d)
    bot._gold = %d
    rig.kill(g, %d)
    g.W.byPid[%d]._levelFix = 22
    Mock.Unit.GetBuybackCost = function() return 2000 end
    Mock.Unit.HasBuyback = function() return true end
    for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
    %s
    rig.step(g, 1)
    rig.teamTick(g, RAD)
    g.W.current = bot
    return T.Buyback(bot)
"""
AT_BASE = "local tw = g.W.towers[RAD][K.TOWER_MID_3] for pid = 5, 7 do rig.pin(g, pid, tw._loc.x + 100, tw._loc.y, 9999) end"


def test_buyback_for_the_base_at_any_minute_with_the_gold(rig):
    assert rig.run(BB % (0, 5000, 0, 0, AT_BASE), at=60 * 22, mmrAll=8000, knobs={"kl_perfect": 1})
    assert not rig.run(BB % (0, 500, 0, 0, AT_BASE), at=60 * 22, mmrAll=8000, knobs={"kl_perfect": 1})
    assert not rig.run(BB % (0, 5000, 0, 0, ""), at=60 * 22, mmrAll=8000, knobs={"kl_perfect": 1})


def test_no_buyback_for_a_support_in_a_fight_nor_early(rig):
    fight = """
        local F = rig.req(g, RAD, "bots/kl/team/fights")
        rig.teamTick(g, RAD)
        local r = F.Rec(RAD)
        r.n = 1 r.call = { id = 1, made = g.W.time, at = g.W.time + 0.9, loc = V(0, 0), by = 1, them = 4, odds = 0.6, members = {} }
    """
    assert rig.run(BB % (0, 9000, 0, 0, fight), at=60 * 35, mmrAll=8000, knobs={"kl_perfect": 1})
    assert not rig.run(BB % (4, 9000, 4, 4, fight), at=60 * 35, mmrAll=8000, knobs={"kl_perfect": 1})
    assert not rig.run(BB % (0, 9000, 0, 0, fight), at=60 * 18, mmrAll=8000, knobs={"kl_perfect": 1})


def test_buyback_mistakes_at_the_bottom_impulse_and_forgetting(rig):
    # (review 15: impulse buybacks are rare now, from 30:00 with 40 s or more to wait)
    impulses = sum(1 for k in range(80) if rig.run(BB % (0, 9000, 0, 0, ""), at=60 * 35 + k * 13, mmrAll=200, lineup="L%d" % k))
    tops = sum(1 for k in range(40) if rig.run(BB % (0, 9000, 0, 0, ""), at=60 * 35 + k * 13, mmrAll=8000, lineup="L%d" % k))
    early = sum(1 for k in range(40) if rig.run(BB % (0, 9000, 0, 0, ""), at=60 * 25 + k * 13, mmrAll=200, lineup="L%d" % k))
    assert 1 <= impulses <= 12 and tops == 0 and early == 0, (impulses, tops, early)
    forgot = sum(1 for k in range(40) if not rig.run(BB % (0, 9000, 0, 0, AT_BASE), at=60 * 25 + k * 13, mmrAll=200, lineup="L%d" % k))
    assert 1 <= forgot <= 15


# ------------------------------------------------------------------------------------------------ the map
def test_alone_deep_with_three_missing_comes_back_not_with_a_friend(rig):
    body = """
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.pin(g, 0, 4500, 1500, 9999)
        %s
        for pid = 1, 4 do if pid ~= 1 or %s then rig.pin(g, pid, -5000, -5000, 9999) end end
        for pid = 5, 9 do rig.pin(g, pid, 6000, 6000, 9999) end
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        rig.assign(g, 0)
        for pid = 5, 7 do g.W.byPid[pid]._hidden = true g.W.byPid[pid]._hiddenAt = g.W.time end
        rig.step(g, 0.1)
        rig.teamTick(g, RAD)                       -- the team sees them go into the fog
        rig.step(g, 6)
        rig.teamTick(g, RAD)
        local out = rig.assign(g, 0)
        local b = rig.best(out, "hold")
        return b and b.why
    """
    v = rig.run(body % ("", "true"), at=60 * 20, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v is not None and v.startswith("map: 3 missing")
    v2 = rig.run(body % ("rig.pin(g, 1, 4400, 1400, 9999)", "false"), at=60 * 20, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v2 is None


def test_ward_spot_is_ahead_of_the_objective_at_the_top_and_nearest_at_the_bottom(rig):
    body = """
        local Map = rig.req(g, RAD, "bots/kl/team/map")
        local St = rig.req(g, RAD, "bots/kl/team/state")
        rig.pin(g, 4, -1000, -1000, 9999)
        rig.step(g, 1)
        local S = rig.teamTick(g, RAD)
        St.Mem(RAD).obj = { kind = "tower", lane = K.LANE_BOT, loc = V(5000, -5500), at = g.W.time, since = g.W.time }
        local spots = { { location = V(-900, -900) }, { location = V(1200, -2600) } }
        local sp = Map.WardSpot(S, S.byPid[4], %s, spots)
        return sp and sp.location.x
    """
    assert rig.run(body % "1.0", at=60 * 15) == 1200
    assert rig.run(body % "0.0", at=60 * 15) is None or rig.run(body % "0.0", at=60 * 15) == -900


# ------------------------------------------------------------------------------------------------ gates
def test_no_pushing_while_outnumbered_W1(rig):
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.kill(g, 1) rig.kill(g, 2)
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local _, ctx = rig.assign(g, 0)
        local m, cap = T.Weigh(ctx, { kind = "base", data = { kind = "push_bot" }, score = 0.7 })
        local m2, cap2 = T.Weigh(ctx, { kind = "farm", score = 0.7 })
        return cap, cap2
    """, at=60 * 20, mmrAll=3000)
    assert v[0] == pytest.approx(0.15) and v[1] is None


def test_push_into_a_highground_the_team_may_not_take_is_capped(rig):
    v = rig.run(HG_SETUP + """
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local _, ctx = rig.assign(g, 0)
        local m, cap = T.Weigh(ctx, { kind = "push", lane = K.LANE_MID, score = 0.7 })
        local m2, cap2 = T.Weigh(ctx, { kind = "push", lane = K.LANE_MID, score = 0.7, level = 2 })
        return cap, cap2
    """, at=60 * 20, mmrAll=3000, knobs={"persona": 0})
    assert v[0] == pytest.approx(0.25) and v[1] is None


def test_off_their_high_ground_when_the_lead_is_gone(rig):
    v = rig.run(HG_SETUP + """
        for pid = 0, 4 do rig.pin(g, pid, 4000, 3600, 9999) end
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local out = rig.assign(g, 0)
        local b = rig.best(out, "retreat")
        return b and b.why
    """, at=60 * 20, mmrAll=8000, knobs={"kl_perfect": 1})
    assert v == "off their high ground"


def test_a_chase_into_the_fog_counts_less_for_a_bot_that_weighs_the_objective(rig):
    v = rig.run("""
        local T = rig.req(g, RAD, "bots/kl/team/init")
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local _, ctx = rig.assign(g, 0)
        local m1 = T.Weigh(ctx, { kind = "fight", score = 0.7, target = { enemy = true, live = false } })
        local m2 = T.Weigh(ctx, { kind = "fight", score = 0.7, target = { enemy = true, live = true } })
        return m1, m2
    """, at=60 * 20, mmrAll=8000, knobs={"persona": 0})
    assert v[0] < 0.7 and v[1] == 1


# ------------------------------------------------------------------------------------------------ the rating in a team call
def test_a_roshan_call_is_followed_by_more_and_sooner_at_the_top(rig):
    body = """
        for pid = 5, 9 do rig.pin(g, pid, 6500, 6000, 9999) end
        rig.kill(g, 5)
        g.W.byPid[5]._levelFix = 25
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local first = {}
        for i = 1, 30 do
            rig.step(g, 0.25)
            rig.teamTick(g, RAD)
            for pid = 0, 4 do
                local out = rig.assign(g, pid)
                local b = rig.best(out)
                if b and b.why == "roshan: called" and first[pid] == nil then first[pid] = i * 0.25 end
            end
        end
        local n, sum = 0, 0
        for _, v in pairs(first) do n = n + 1 sum = sum + v end
        return n, n > 0 and sum / n or 99
    """
    lo = [rig.run(body, at=60 * 34 + k, mmrAll=300, lineup="R%d" % k, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0, "misread_lo": 0, "misread_hi": 0}) for k in range(8)]
    hi = [rig.run(body, at=60 * 34 + k, mmrAll=8000, lineup="R%d" % k, knobs={"rosh_never_lo": 0, "rosh_never_hi": 0, "misread_lo": 0, "misread_hi": 0}) for k in range(8)]
    n_lo, n_hi = sum(x[0] for x in lo), sum(x[0] for x in hi)
    t_lo = sum(x[1] for x in lo if x[0]) / max(1, len([x for x in lo if x[0]]))
    t_hi = sum(x[1] for x in hi if x[0]) / max(1, len([x for x in hi if x[0]]))
    assert n_hi > n_lo and t_hi < t_lo
    assert n_lo >= 0.45 * 5 * 8                    # the bottom still comes, mostly


def test_roshan_pit_follows_the_replay():
    """Review 15 (F19a replay): Roshan sits in the top-left pit until 15:00, then by day (t % 600 < 300) top left
    and at night bottom right. One shared rule; the team state and the vision layer both use it."""
    import kl_harness as kh
    a = kh.Arena("luajit21", mmr=3000, lineup_id="pit")
    r = a.run("""
        local U = require("bots/kl/util")
        local St = require("bots/kl/team/state")
        local out = {}
        for i, t in ipairs({ 0, 400, 899, 905, 1210, 1505, 1810, 2105, 2500 }) do
            local p = U.RoshPit(t)
            assert(St.Pit(t) == p)
            out[i] = p.x < 0 and "TL" or "BR"
        end
        return table.concat(out, " ")""")
    assert r == "TL TL TL BR TL BR TL BR TL", r
