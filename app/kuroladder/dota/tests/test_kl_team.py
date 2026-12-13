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
