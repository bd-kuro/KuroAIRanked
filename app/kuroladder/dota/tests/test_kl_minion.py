"""The engine's minion layer (bots/kl/minion): illusions, summons, dominated creeps, wards that are units and the
hero-like units (Spirit Bear, Tempest Double, Meepo clones), played in the physical arena (lua/kl_sim.lua) the way
Dota runs them: MinionThink(unit) from the owner's bot script, and a bot script of their own for the hero-like units.
The arena is strict: an unmodelled API call, a look at hidden information or at a fogged enemy raises."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lua"))
import kl_harness as kh  # noqa: E402

ENGINE = os.path.join(os.path.dirname(HERE), "engine", "bots", "kl")


@pytest.fixture(params=kh.RUNTIMES)
def kind(request):
    return request.param


PRE = r"""
knobs({ engine = 2 })
function mthink(bot)
	if E.Takeover(bot) then
		if bot.klSub then E.TakeoverThink(bot) else Brain.Decide(bot) Brain.Act(bot) end
	end
end
S.W.minionThink = function(o, u) E.MinionThink(o, u) end
Minion = require("bots/kl/minion/init")
Items = require("bots/kl/data/items")
S.W.costOf = function(name) local r = Items[name] return r and r.cost or 100 end
S.W.time, S.W.offset = 900, 0
S.W.front[LANE_TOP] = Vector(-5500, 1500, 0)
S.W.front[LANE_MID] = Vector(0, 0, 0)
S.W.front[LANE_BOT] = Vector(1500, -5500, 0)
function hero(name, team, pid, x, y, o)
	o = o or {}
	o.name, o.team, o.pid, o.loc = name, team, pid, { x, y }
	o.hp = o.hp or 1500
	o.pos = o.pos or 1
	o.level = o.level or 12
	return S.hero(o)
end
function dummy(x, y, o)
	o = o or {}
	return hero(o.name or "npc_dota_hero_lion", TEAM_DIRE, o.pid or 5, x, y, { hp = o.hp or 900, script = function() end, ms = o.ms, level = o.level or 1, dmg = 20 })
end
function unit(owner, name, x, y, o)
	o = o or {}
	o.owner, o.name, o.loc = owner, name, { x, y }
	return S.unit(o)
end
function orders(u) return u._orders or 0 end
function last(u) return u._lastOrder or {} end
function errs()
	local n = #S.W.errors + #S.W.violations
	for _, u in ipairs(S.W.units) do n = n + (u.klMinionErrors or 0) + (u.klErrors or 0) end
	return n
end
"""


class MArena(kh.Arena):
    def run(self, code, *args):
        """Lua results as Python: a list-like table becomes a 0-based list (nil holes as None)."""
        r = super().run(code, *args)
        if r is None or isinstance(r, (int, float, str, bool, tuple)):
            return r
        try:
            keys = list(r.keys())
        except AttributeError:
            return r
        if keys and all(isinstance(k, int) for k in keys):
            return [r[i] for i in range(1, max(keys) + 1)]
        return r


def arena(kind, mmr=8000, perfect=True, knobs=None):
    a = MArena(kind, mmr=mmr, perfect=perfect, knobs=knobs)
    a.run(PRE)
    return a


# ------------------------------------------------------------------------------------------------ loading
def test_every_minion_file_loads_in_both_runtimes():
    import lupa.luajit21
    import lupa.lua51
    files = sorted(os.listdir(os.path.join(ENGINE, "minion")))
    assert {"init.lua", "kinds.lua", "control.lua", "spells.lua", "behave.lua", "sub.lua"} <= set(files)
    for mod in (lupa.luajit21, lupa.lua51):
        lua = mod.LuaRuntime()
        check = lua.eval("function(s, n) local f, e = loadstring(s, n) return f ~= nil, e end")
        for f in files + ["../entry.lua", "../heroes/lib/hlib_heroes_d.lua"]:
            src = open(os.path.join(ENGINE, "minion", f), encoding="utf-8").read()
            ok, err = check(src, f)
            assert ok, (mod.__name__, f, err)


def test_unit_kinds_from_their_names(kind):
    a = arena(kind)
    names = {
        "npc_dota_lycan_wolf3": "wolf", "npc_dota_beastmaster_boar_2": "boar", "npc_dota_beastmaster_hawk_1": "hawk",
        "npc_dota_broodmother_spiderling": "swarm", "npc_dota_eidolon": "eidolon", "npc_dota_visage_familiar2": "familiar",
        "npc_dota_warlock_golem_1": "brute", "npc_dota_brewmaster_earth_2": "brew_earth", "npc_dota_brewmaster_storm_2": "brew_storm",
        "npc_dota_brewmaster_fire_1": "brew_fire", "npc_dota_brewmaster_void_1": "brew_void", "npc_dota_neutral_centaur_khan": "creep",
        "npc_dota_tusk_frozen_sigil2": "sigil", "npc_dota_lich_ice_spire": "static", "npc_dota_shadow_shaman_ward_1": "ward",
        "npc_dota_venomancer_plague_ward_2": "ward", "npc_dota_juggernaut_healing_ward": "healward", "npc_dota_unit_undying_zombie": "skip",
        "npc_dota_lone_druid_bear3": "bear", "npc_dota_invoker_forged_spirit": "spirit", "npc_dota_furion_treant": "brute",
        "npc_dota_warlock_minor_imp": "imp", "npc_dota_something_new": "fighter",
    }
    got = a.run("""
        local names = ...
        local h = hero("npc_dota_hero_lycan", TEAM_RADIANT, 0, 0, 0)
        local out = {}
        for _, n in ipairs(names) do out[n] = (Minion.Kinds.Of(unit(h, n, 0, 0))) end
        local ill = unit(h, "npc_dota_hero_lycan", 0, 0, { kind = "hero", illusion = true })
        local td = unit(h, "npc_dota_hero_arc_warden", 0, 0, { kind = "hero", mods = { modifier_arc_warden_tempest_double = true } })
        out.illusion = Minion.Kinds.Of(ill)
        out.tempest = Minion.Kinds.Of(td)
        return out""", a.table(list(names)))
    for n, k in names.items():
        assert got[n] == k, (n, got[n], k)
    assert got["illusion"] == "illusion" and got["tempest"] == "tempest"


# ------------------------------------------------------------------------------------------------ illusions
def test_illusions_hit_the_heros_focus_and_damage_it(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_terrorblade", TEAM_RADIANT, 0, 0, 0)
        local e = dummy(450, 0)
        local i1 = unit(h, "npc_dota_hero_terrorblade", -100, 60, { kind = "hero", illusion = true, life = 30, dmg = 40 })
        local i2 = unit(h, "npc_dota_hero_terrorblade", -100, -60, { kind = "hero", illusion = true, life = 30, dmg = 40 })
        S.run(4, mthink)
        return { last(i1).target == e and last(i2).target == e, e._hp, errs() }""")
    assert r[0] is True and r[1] < 900 - 150 and r[2] == 0, r


def test_a_weak_player_only_a_moves_his_units_with_the_hero(kind):
    a = arena(kind, mmr=500, perfect=False)
    r = a.run("""
        local h = hero("npc_dota_hero_terrorblade", TEAM_RADIANT, 0, 0, 0)
        local e = dummy(450, 0)
        local ill = {}
        for i = 1, 3 do ill[i] = unit(h, "npc_dota_hero_terrorblade", -200, -100 + 100 * i, { kind = "hero", illusion = true, life = 30 }) end
        S.run(6, mthink)
        local am, direct = 0, 0
        for i = 1, 3 do if last(ill[i]).amove then am = am + 1 end if last(ill[i]).kind == "attack" then direct = direct + 1 end end
        return { am, direct, errs() }""")
    assert r[0] >= 2 and r[1] == 0 and r[2] == 0, r


def test_micro_is_slower_and_sparser_at_a_low_rating(kind):
    """Same chase scene: the time to the first new order (reaction) and the orders a minute both follow the rating."""
    def scene(mmr, perfect):
        a = arena(kind, mmr=mmr, perfect=perfect)
        return a.run("""
            local h = hero("npc_dota_hero_naga_siren", TEAM_RADIANT, 0, 0, 0)
            local ill = {}
            for i = 1, 3 do ill[i] = unit(h, "npc_dota_hero_naga_siren", -100, -100 + 100 * i, { kind = "hero", illusion = true, life = 90 }) end
            -- the hero's focus keeps running about: every switch is a new decision for the hands
            local e = dummy(600, 0, { ms = 0 })
            local first = nil
            local t0 = S.W.time
            for k = 1, 60 * 30 do
                if k % 90 == 0 then e._loc = Vector(400 + (k % 270), (k % 180) - 90, 0) end
                S.frame(1 / 30, mthink)
                if first == nil and orders(ill[1]) > 0 then first = S.W.time - t0 end
            end
            local n = 0
            for i = 1, 3 do n = n + orders(ill[i]) end
            return { first or 99, n, errs() }""")
    hi = scene(8000, False)
    lo = scene(1000, False)
    assert hi[2] == 0 and lo[2] == 0
    assert lo[0] >= hi[0], (lo, hi)
    assert lo[1] < hi[1] * 0.7, (lo, hi)


def test_a_good_players_images_fake_into_the_fog_when_he_runs(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_naga_siren", TEAM_RADIANT, 0, 0, 0, { hp = 1500 })
        local ill = {}
        for i = 1, 4 do ill[i] = unit(h, "npc_dota_hero_naga_siren", 0, -150 + 75 * i, { kind = "hero", illusion = true, life = 30 }) end
        h._hp = 150
        local e1 = dummy(300, 0)
        local e2 = dummy(350, 100, { pid = 6, name = "npc_dota_hero_axe" })
        S.run(2.5, mthink)
        -- where each image went, against where the hero went
        local hx, hy = h._loc.x, h._loc.y
        local spread = 0
        for i = 1, 4 do spread = math.max(spread, S.dist(ill[i]._loc, h._loc)) end
        local fakes = 0
        for i = 1, 4 do if last(ill[i]).kind == "move" and S.dist(last(ill[i]).loc, h._loc) > 600 then fakes = fakes + 1 end end
        return { h.klMem.intent.kind, fakes, errs() }""")
    assert r[0] == "retreat" and r[1] >= 1 and r[2] == 0, r


def test_images_split_push_other_lanes_when_safe(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_terrorblade", TEAM_RADIANT, 0, -3000, -3000)
        local ill = {}
        for i = 1, 2 do ill[i] = unit(h, "npc_dota_hero_terrorblade", -3000, -3000 + 50 * i, { kind = "hero", illusion = true, life = 60, ms = 350 }) end
        S.run(6, mthink)
        local g1, g2 = last(ill[1]).loc, last(ill[2]).loc
        return { g1 and g1.x, g1 and g1.y, g2 and g2.x, g2 and g2.y, errs() }""")
    assert None not in r[:4] and r[4] == 0, r
    g1, g2 = (r[0], r[1]), (r[2], r[3])
    assert ((g1[0] - g2[0]) ** 2 + (g1[1] - g2[1]) ** 2) ** 0.5 > 2000, r     # two different lanes


def test_no_split_into_a_seen_enemy(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_terrorblade", TEAM_RADIANT, 0, -3000, -3000)
        local ill = unit(h, "npc_dota_hero_terrorblade", -3000, -2950, { kind = "hero", illusion = true, life = 60 })
        -- an enemy stands on every lane front (seen: our ward-less team sees it through a creep of ours there)
        for i, f in ipairs({ S.W.front[LANE_TOP], S.W.front[LANE_MID], S.W.front[LANE_BOT] }) do
            dummy(f.x, f.y, { pid = 5 + i })
            S.creep({ team = TEAM_RADIANT, loc = { f.x - 100, f.y - 100 }, still = true })
        end
        S.run(4, mthink)
        local g = last(ill).loc
        local far = 0
        if g ~= nil then for _, f in ipairs({ S.W.front[LANE_TOP], S.W.front[LANE_MID], S.W.front[LANE_BOT] }) do
            if S.dist(g, f) < 800 then far = far + 1 end end end
        return { far, errs() }""")
    assert r[0] == 0 and r[1] == 0, r


# ------------------------------------------------------------------------------------------------ summons
def test_wolves_scout_a_vision_spot_and_give_vision(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_lycan", TEAM_RADIANT, 0, -1000, -1000)
        local w = {}
        for i = 1, 3 do w[i] = unit(h, "npc_dota_lycan_wolf3", -1000, -1000 + 40 * i, { life = 50, ms = 400 }) end
        S.run(12, mthink)
        local spots = require("bots/kl/data/wardspots").obs[TEAM_RADIANT].mid
        local onSpot = 0
        for i = 1, 3 do
            for _, s in ipairs(spots) do if S.dist(w[i]._loc, Vector(s.x, s.y, 0)) < 300 then onSpot = onSpot + 1 break end end
        end
        return { onSpot, errs() }""")
    assert r[0] >= 1 and r[1] == 0, r


def test_boar_goes_for_the_hero_not_the_creep(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_beastmaster", TEAM_RADIANT, 0, 0, 0)
        local e = dummy(500, 0)
        S.creep({ team = TEAM_DIRE, loc = { 120, 0 }, still = true })
        local b = unit(h, "npc_dota_beastmaster_boar_2", 50, 0, { life = 60 })
        S.run(3, mthink)
        return { last(b).target == e, errs() }""")
    assert r[0] is True and r[1] == 0, r


def test_spiderlings_and_eidolons_farm_and_push_lanes_of_their_own(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_broodmother", TEAM_RADIANT, 0, -3000, -3000)
        local sp = {}
        for i = 1, 3 do sp[i] = unit(h, "npc_dota_broodmother_spiderling", -3000, -3000 + 30 * i, { life = 40, ms = 400 }) end
        local h2 = hero("npc_dota_hero_enigma", TEAM_RADIANT, 1, -3500, -3500)
        local ei = unit(h2, "npc_dota_eidolon", -3500, -3450, { life = 40, range = 450 })
        S.run(6, mthink)
        local goals = {}
        for i = 1, 3 do local o = last(sp[i]) goals[#goals + 1] = o.loc and (math.floor(o.loc.x) .. "," .. math.floor(o.loc.y)) or "none" end
        return { goals[1], goals[2], goals[3], last(ei).loc ~= nil and S.dist(last(ei).loc, h2._loc) > 1500, errs() }""")
    assert len({r[0], r[1], r[2]}) >= 2 and "none" not in r[:3] and r[3] is True and r[4] == 0, r


def test_hawk_perches_on_a_tree_at_a_vision_spot_and_dives_the_focus(kind):
    a = arena(kind)
    r = a.run("""
        local spots = require("bots/kl/data/wardspots").obs[TEAM_RADIANT].mid
        local s = spots[1]
        S.W.trees = { 7, 8 }
        S.W.treeLoc = { [7] = Vector(s.x + 100, s.y, 0), [8] = Vector(s.x + 3000, s.y, 0) }
        local h = hero("npc_dota_hero_beastmaster", TEAM_RADIANT, 0, s.x - 800, s.y)
        local hk = unit(h, "npc_dota_beastmaster_hawk_2", s.x - 700, s.y, { life = 25, ms = 600,
            abilities = { { name = "beastmaster_hawk_perch", behavior = "target", cd = 1 }, { name = "beastmaster_hawk_dive", behavior = "target", cd = 0, range = 2000 } } })
        S.run(6, mthink)
        local perched = hk._treeCasts or 0
        -- a fight: the hawk dives the focus
        local e = dummy(h._loc.x + 400, h._loc.y)
        S.run(3, mthink)
        local dove = 0
        for _, c in ipairs(hk._casts or {}) do if c.name == "beastmaster_hawk_dive" and c.target == e then dove = dove + 1 end end
        return { perched, dove, errs() }""")
    assert r[0] >= 1 and r[1] >= 1 and r[2] == 0, r


def test_familiars_chain_their_stone_form_on_the_focus(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_visage", TEAM_RADIANT, 0, 0, 0)
        local e = dummy(300, 0, { ms = 0 })
        local f = {}
        for i = 1, 2 do f[i] = unit(h, "npc_dota_visage_familiar2", 250, -30 + 60 * i, { range = 180, ms = 430,
            abilities = { { name = "visage_summon_familiars_stone_form", behavior = "none", castPoint = 0, cd = 11, radius = 375, stun = 1.0 } } }) end
        local times = {}
        for k = 1, 30 * 6 do
            S.frame(1 / 30, mthink)
        end
        for i = 1, 2 do for _, c in ipairs(f[i]._casts or {}) do times[#times + 1] = c.t end end
        table.sort(times)
        return { #times, times[2] and (times[2] - times[1]) or 0, errs() }""")
    assert r[0] == 2 and r[1] >= 0.9 and r[2] == 0, r


def test_dominated_creeps_use_their_spells(kind):
    """Centaur's stomp on heroes in reach, the troll priest's heal on the hurt hero, the ogre's Frost Armor on the
    hero being hit, the hellcaller's Shockwave on the focus."""
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_chen", TEAM_RADIANT, 0, 0, 0, { hp = 1500 })
        local e = dummy(260, 0, { ms = 0 })
        local c1 = unit(h, "npc_dota_neutral_centaur_khan", 150, 0, { abilities = { { name = "centaur_khan_war_stomp", behavior = "none", radius = 250, cd = 10, stun = 2 } } })
        local c2 = unit(h, "npc_dota_neutral_forest_troll_high_priest", -150, 0, { range = 500,
            abilities = { { name = "forest_troll_high_priest_heal", behavior = "target", range = 350, cd = 2, targetTeam = 1 } } })
        local c3 = unit(h, "npc_dota_neutral_ogre_magi", -200, 80, { abilities = { { name = "ogre_magi_frost_armor", behavior = "target", range = 800, cd = 5, targetTeam = 1 } } })
        local c4 = unit(h, "npc_dota_neutral_satyr_hellcaller", -150, -100, { abilities = { { name = "satyr_hellcaller_shockwave", behavior = "point", range = 800, cd = 8, damage = 100 } } })
        h._hp = 700
        h._hitByHero = S.W.time
        S.run(4, mthink)
        local function cast(u, n) for _, c in ipairs(u._casts or {}) do if c.name == n then return true end end return false end
        return { cast(c1, "centaur_khan_war_stomp"), cast(c2, "forest_troll_high_priest_heal"), cast(c3, "ogre_magi_frost_armor"),
            cast(c4, "satyr_hellcaller_shockwave"), errs() }""")
    assert r == [True, True, True, True, 0], r


def test_a_weak_player_forgets_his_creeps_spells(kind):
    def scene(mmr):
        a = arena(kind, mmr=mmr, perfect=False)
        return a.run("""
            local n = 0
            for k = 1, 8 do
                local h = hero("npc_dota_hero_chen", TEAM_RADIANT, 0, 4000 * k, 0)
                local e = dummy(4000 * k + 250, 0, { ms = 0, pid = 5 + k })
                local c = unit(h, "npc_dota_neutral_centaur_khan", 4000 * k + 150, 0, { abilities = { { name = "centaur_khan_war_stomp", behavior = "none", radius = 250, cd = 100, stun = 2 } } })
                S.run(2, mthink)
                if c._casts ~= nil then n = n + 1 end
                h._alive, e._alive, c._alive = false, false, false
            end
            return n""")
    assert scene(500) < scene(8000)


def test_brewlings_fight_where_they_are_with_their_spells(kind):
    """The split Brewmaster is far away (hidden): the spirits read the fight around themselves. Earth hurls its
    boulder, Void pulses, all hit the enemy."""
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_brewmaster", TEAM_RADIANT, 0, -4000, -4000)
        local e = dummy(3000, 3300, { ms = 0 })
        local earth = unit(h, "npc_dota_brewmaster_earth_2", 3000, 3000, { hp = 2000,
            abilities = { { name = "brewmaster_earth_hurl_boulder", behavior = "target", range = 800, cd = 5, stun = 1.6, damage = 100 } } })
        local void = unit(h, "npc_dota_brewmaster_void_1", 3050, 3050, { abilities = { { name = "brewmaster_void_astral_pulse", behavior = "none", radius = 500, cd = 12, damage = 50 } } })
        local fire = unit(h, "npc_dota_brewmaster_fire_1", 2950, 3000, {})
        S.run(4, mthink)
        local function cast(u, n) for _, c in ipairs(u._casts or {}) do if c.name == n then return true end end return false end
        return { cast(earth, "brewmaster_earth_hurl_boulder"), cast(void, "brewmaster_void_astral_pulse"), last(fire).target == e, errs() }""")
    assert r == [True, True, True, 0], r


def test_wards_shoot_the_focus_sigil_follows_it_healing_ward_goes_to_the_hurt(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_shadow_shaman", TEAM_RADIANT, 0, 0, 0, { hp = 1500 })
        local e = dummy(500, 0, { ms = 0 })
        local w = unit(h, "npc_dota_shadow_shaman_ward_2", 200, 100, { range = 600, ms = 0 })
        local h2 = hero("npc_dota_hero_tusk", TEAM_RADIANT, 1, 0, 300)
        local sg = unit(h2, "npc_dota_tusk_frozen_sigil2", 0, 300, { ms = 350 })
        local h3 = hero("npc_dota_hero_juggernaut", TEAM_RADIANT, 2, -300, 0, { hp = 1500 })
        h3._hp = 500
        local hw = unit(h3, "npc_dota_juggernaut_healing_ward", -800, 0, { ms = 420 })
        S.run(3, mthink)
        return { last(w).target == e, S.dist(sg._loc, e._loc) < 300, S.dist(hw._loc, h3._loc) < 450, errs() }""")
    assert r == [True, True, True, 0], r


@pytest.mark.parametrize("name", ["npc_dota_warlock_golem_2", "npc_dota_invoker_forged_spirit", "npc_dota_furion_treant",
                                  "npc_dota_warlock_minor_imp", "npc_dota_neutral_satyr_trickster"])
def test_fighting_summons_hit_the_focus(kind, name):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_warlock", TEAM_RADIANT, 0, 0, 0)
        local e = dummy(400, 0)
        local u = unit(h, ..., 100, 50, { life = 40 })
        S.run(3, mthink)
        return { last(u).kind, last(u).target == e, errs() }""", name)
    assert r[1] is True and r[2] == 0, r


# ------------------------------------------------------------------------------------------------ the hands
def test_no_order_inside_a_units_cast_point_and_deaf_units_are_left_alone(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_chen", TEAM_RADIANT, 0, 0, 0)
        local e = dummy(300, 0, { ms = 0 })
        local c = unit(h, "npc_dota_neutral_mud_golem", 100, 0, { abilities = { { name = "mud_golem_hurl_big_boulder", behavior = "target", range = 800, castPoint = 1.0, cd = 30, stun = 1 } } })
        S.run(1.5, mthink)
        local cancels = (c._castCancels or 0)
        -- a unit the game will not let the script order
        local d = unit(h, "npc_dota_lycan_wolf2", -2000, 0, { life = 60 })
        d._deaf = true
        S.run(12, mthink)
        local o1 = orders(d)
        S.run(6, mthink)
        local r = Minion.Control.State(h).units[d]
        return { cancels, c._casts and #c._casts or 0, r and r.uncontrolled or false, orders(d) - o1, errs() }""")
    assert r[0] == 0 and r[1] == 1 and r[2] is True and r[3] == 0 and r[4] == 0, r


def test_hero_module_hooks_job_and_queued_order(kind):
    """A hero module can call Minion.Job (Naga after Song: images split for 20 s) and queue one order."""
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_naga_siren", TEAM_RADIANT, 0, -3000, -3000)
        local i1 = unit(h, "npc_dota_hero_naga_siren", -3000, -2950, { kind = "hero", illusion = true, life = 60 })
        local e = dummy(-2600, -3000)
        S.run(1, mthink)
        local before = last(i1).target == e
        Minion.Job(h, "illusion", "split", 20)
        S.W.byPid[5]._alive = false
        S.run(3, mthink)
        local split = last(i1).loc ~= nil and S.dist(last(i1).loc, h._loc) > 1500
        local spot = Vector(-3500, -3500, 0)
        Minion.Order(h, i1, { kind = "move", loc = spot, why = "test" }, 2)
        S.run(0.5, mthink)
        return { before, split, last(i1).loc ~= nil and S.dist(last(i1).loc, spot) < 10, errs() }""")
    assert r == [True, True, True, 0], r


# ------------------------------------------------------------------------------------------------ hero-like units
def test_spirit_bear_runs_as_its_own_bot_inside_the_leash(kind):
    a = arena(kind)
    r = a.run("""
        local d = hero("npc_dota_hero_lone_druid", TEAM_RADIANT, 0, 0, 0)
        local b = unit(d, "npc_dota_lone_druid_bear2", 150, 0, { kind = "bear", bot = true, hp = 1800, dmg = 50, level = 12,
            abilities = { { name = "lone_druid_spirit_bear_return", behavior = "none", cd = 30, channel = 3 },
                          { name = "lone_druid_spirit_bear_fetch", behavior = "target", range = 200, cd = 30, damage = 300 } } })
        local e = dummy(450, 0, { ms = 0 })
        S.run(3, mthink)
        local sub = b.klSub
        local hit = e._hp < 900
        -- an enemy past the leash: the bear does not go for it
        e._alive = false
        local far = dummy(1700, 0, { pid = 6, ms = 0 })
        S.run(3, mthink)
        local stayed = S.dist(b._loc, d._loc) < 1200
        return { sub, hit, stayed, b._bought == nil, errs() }""")
    assert r == ["bear", True, True, True, 0], r


def test_tempest_double_plays_the_engine_without_shop_or_skills(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_arc_warden", TEAM_RADIANT, 0, 0, 0, { abilities = {
            { name = "arc_warden_flux", behavior = "target", range = 500, cd = 16, damage = 80 } } })
        h._gold = 5000
        local td = unit(h, "npc_dota_hero_arc_warden", 80, 80, { kind = "hero", bot = true, hp = 1200, dmg = 60, range = 625, life = 18,
            mods = { modifier_arc_warden_tempest_double = true },
            abilities = { { name = "arc_warden_flux", behavior = "target", range = 500, cd = 16, damage = 80 } } })
        td._gold, td._abilityPoints = 5000, 3
        local e = dummy(550, 0, { ms = 0 })
        S.run(4, mthink)
        local fluxed = false
        for _, c in ipairs(td._casts or {}) do if c.name == "arc_warden_flux" then fluxed = true end end
        return { td.klSub, fluxed, e._hp < 900, td._bought == nil, (td._skilled == nil), errs() }""")
    assert r == ["tempest", True, True, True, True, 0], r


def test_meepo_clones_farm_apart_and_leave_on_the_lowest_meepo(kind):
    a = arena(kind)
    r = a.run("""
        S.W.time = 1500
        local m = hero("npc_dota_hero_meepo", TEAM_RADIANT, 0, -3000, -3000)
        local c1 = unit(m, "npc_dota_hero_meepo", -2950, -3000, { kind = "hero", bot = true, hp = 1200 })
        local c2 = unit(m, "npc_dota_hero_meepo", -3000, -2950, { kind = "hero", bot = true, hp = 1200 })
        S.run(5, mthink)
        local i1, i2 = c1.klMem.intent, c2.klMem.intent
        local apart = i1 ~= nil and i2 ~= nil and i1.loc ~= nil and i2.loc ~= nil and S.dist(i1.loc, i2.loc) > 1500
        -- one Meepo low with an enemy on it: the others leave too
        local e = dummy(c1._loc.x + 300, c1._loc.y, { ms = 0 })
        c1._hp = 200
        c2._loc = Vector(c1._loc.x + 500, c1._loc.y, 0)
        S.run(1, mthink)
        return { c1.klSub, i1 and i1.kind, apart, c2.klMem.intent.kind, c1._bought == nil, errs() }""")
    assert r[0] == "clone" and r[1] in ("farm", "push") and r[2] is True and r[3] == "retreat" and r[4] is True and r[5] == 0, r


def test_units_keep_going_when_the_owner_is_dead(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_lycan", TEAM_RADIANT, 0, -3000, -3000)
        local w = unit(h, "npc_dota_lycan_wolf3", -2900, -3000, { life = 50 })
        S.run(0.5, mthink)
        h._alive = false
        local e = dummy(-2700, -3000)
        S.run(2, mthink)
        return { last(w).kind, last(w).loc ~= nil and S.dist(last(w).loc, e._loc) > S.dist(w._loc, e._loc), errs() }""")
    assert r[0] == "move" and r[1] is True and r[2] == 0, r


def test_the_build_installs_the_minion_layer():
    import tempfile
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    from kuroladder.dota import setup
    dest = os.path.join(tempfile.mkdtemp(prefix="kl_build_"), "bots")
    setup.build_pinned(dest)
    for f in ("init", "kinds", "control", "spells", "behave", "sub"):
        assert os.path.exists(os.path.join(dest, "kl", "minion", f + ".lua")), f
    assert "KLE.MinionThink(GetBot(), hMinionUnit)" in open(os.path.join(dest, "bot_generic.lua"), encoding="utf-8").read()


def test_a_middling_player_keeps_his_units_home_and_with_him(kind):
    """At 4000 (s = 0.5) the units fight and farm with the hero but are not sent off alone, and his images run with
    him instead of faking."""
    a = arena(kind, mmr=4000, perfect=False)
    r = a.run("""
        local h = hero("npc_dota_hero_terrorblade", TEAM_RADIANT, 0, -3000, -3000)
        local ill = unit(h, "npc_dota_hero_terrorblade", -3000, -2950, { kind = "hero", illusion = true, life = 60 })
        S.run(6, mthink)
        local o = last(ill)
        local away = o.loc ~= nil and S.dist(o.loc, h._loc) > 1500
        return { away, errs() }""")
    assert r == [False, 0], r


def test_a_broken_minion_layer_falls_back_to_the_basic_follow(kind):
    a = arena(kind)
    r = a.run("""
        local h = hero("npc_dota_hero_lycan", TEAM_RADIANT, 0, 0, 0)
        local w = unit(h, "npc_dota_lycan_wolf3", -800, 0, { life = 50 })
        Minion.Think = function() error("planted") end
        S.run(1, mthink)
        return { h.klMinionErrors or 0, last(w).kind, h.klErrors or 0 }""")
    assert r[0] >= 1 and r[1] == "move" and r[2] == 0, r


def test_minion_cost_stays_small(kind):
    """Twelve units for twenty seconds: the layer's share of the frame stays a fraction of the hero's own loop."""
    import time
    a = arena(kind)
    a.run("""
        local h = hero("npc_dota_hero_naga_siren", TEAM_RADIANT, 0, -3000, -3000)
        for i = 1, 12 do unit(h, "npc_dota_hero_naga_siren", -3000 + 20 * i, -3000, { kind = "hero", illusion = true, life = 999 }) end
        dummy(-2500, -3000)""")
    a.run("S.W.minionThink = nil")
    t0 = time.perf_counter()
    a.run("S.run(20, mthink)")
    base = time.perf_counter() - t0
    a.run("S.W.minionThink = function(o, u) E.MinionThink(o, u) end")
    t0 = time.perf_counter()
    a.run("S.run(20, mthink)")
    withm = time.perf_counter() - t0
    assert a.run("return errs()") == 0
    assert withm < base * 3.5 + 0.5, (base, withm)
