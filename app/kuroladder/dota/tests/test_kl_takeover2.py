"""The full takeover's second layer (branch takeover2) in the physical arena (tests/lua/kl_sim.lua): support
purchases, "has it" over courier and stash, the secret shop, the skill build, the inventory (swaps, selling, the
neutral slot), the item actives of kl/mech/items_more.lua, picking things up (the Aegis), the glyph and the scan.

  python3 -m pytest -q app/kuroladder/dota/tests/test_kl_takeover2.py
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lua"))
import kl_harness as kh  # noqa: E402


@pytest.fixture(params=kh.RUNTIMES)
def kind(request):
    return request.param


SCENE = r"""
local o = ...
S.W.time = o.time or 100
S.W.front[LANE_MID] = Vector(0, 0, 0)
Items = require("bots/kl/data/items")
S.W.costOf = function(name) local r = Items[name] return (r and r.cost) or 100 end
S.W.stack = { item_ward_observer = 1, item_ward_sentry = 1, item_tpscroll = 1, item_smoke_of_deceit = 1, item_dust = 1, item_tango = 3, item_flask = 1 }
Shop = require("bots/kl/own/shop")
Inv = require("bots/kl/own/inv")
Skills = require("bots/kl/own/skills")
ItemsMech = require("bots/kl/mech/items")
Pickup = require("bots/kl/own/pickup")
Glyph = require("bots/kl/own/glyph")
Team = require("bots/kl/team/init")
function takeover_think(bot) if E.Takeover(bot) then E.TakeoverThink(bot) end end
local loc = o.loc or { -350, -350 }
hero = S.hero({ name = o.name or "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = loc, hp = o.hp or 700, mana = o.mana or 300,
	maxMana = o.maxMana, dmg = 55, range = o.range or 150, ap = 0.4, spa = 1.6, projSpeed = o.range and o.range > 300 and 900 or 0,
	pos = o.pos or 1, level = o.level or 6, facing = 45, abilities = o.abilities, items = o.items })
hero._gold = o.gold or 600
-- the order a rule gives now (ctx as the bot sees it, the situation forced)
function rule(name, sit, F)
	S.W.time = S.W.time + 0.05                    -- (a fresh context: it is built once per frame)
	return S.as(hero, function()
		local ctx = Brain.Context(hero)
		ctx.sit = sit or "lane"
		ctx.intent = ctx.intent or nil
		local f = ItemsMech.Rules[name]
		if f == nil then return "no rule" end
		return f(ctx, ctx.sit, F or ctx.fight)
	end)
end
function as_ctx(f) S.W.time = S.W.time + 0.01 return S.as(hero, function() local ctx = Brain.Context(hero) return f(ctx) end) end
"""


def scene(kind, mmr=8000, knobs=None, perfect=True, **o):
    a = kh.Arena(kind, mmr=mmr, knobs=knobs, perfect=perfect)
    a.run(SCENE, a.table(o))
    return a


# ------------------------------------------------------------------------------------------------ shop
def test_has_it_counts_the_courier_and_the_stash(kind):
    """Review 2 (L4): six bots bought a second TP 20 to 40 s after the first while it rode the courier. A TP or salve
    bought away from base sits in the stash, then on the courier: neither is bought again (the core's rebuy timers
    are off here, so only "has it" stands between the bot and a second one)."""
    a = scene(kind, time=200, loc=[-2500, -2500], gold=2000, knobs={"kl_tp_rebuy": 0, "kl_flask_rebuy": 0})
    out = a.run("""
        local res = {}
        hero._hp = 300
        -- the build is not this test's business
        as_ctx(function(ctx) ctx.mem.shopQ, ctx.mem.shopI = {}, 1 end)
        for i = 1, 20 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        res.inStash = hero._items[9] ~= nil
        local c = S.courier(hero, 0)
        hero:ActionImmediate_Courier(c, COURIER_ACTION_TAKE_STASH_ITEMS)
        c._state = COURIER_STATE_DELIVERING_ITEMS
        for i = 1, 40 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        local n = { tp = 0, flask = 0 }
        for _, b in ipairs(hero._bought or {}) do if b == "item_tpscroll" then n.tp = n.tp + 1 elseif b == "item_flask" then n.flask = n.flask + 1 end end
        res.tp, res.flask = n.tp, n.flask
        res.courierHas = #(S.W.couriers[0]._carry or {})
        res.counted = as_ctx(function(ctx) return Inv.Count(ctx, "item_tpscroll") end)
        return res""")
    assert out["tp"] == 1 and out["flask"] == 1, dict(out)
    assert out["inStash"] and out["courierHas"] >= 2 and out["counted"] == 1, dict(out)


def test_secret_shop_part_does_not_block_the_queue(kind):
    """A secret-shop part the courier cannot get (no way to the secret shop here) waits kl_secret_wait seconds, is
    written down once and goes to the end of the queue: the next part is bought meanwhile."""
    a = scene(kind, time=600, loc=[-6800, -6400], gold=5000, knobs={"trace": 1, "kl_secret_wait": 20})
    out = a.run("""
        S.courier(hero, 0)
        S.W.secret = { item_ultimate_orb = true }
        as_ctx(function(ctx) ctx.mem.shopQ, ctx.mem.shopI = { { part = "item_ultimate_orb", of = "item_skadi" }, { part = "item_boots", of = "item_boots" } }, 1 end)
        local res = {}
        for i = 1, 60 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        res.bought = table.concat(hero._bought or {}, ",")
        local notes = 0
        for _, c in ipairs(S.W.chat) do if tostring(c[2]):find("KLB secret part item_ultimate_orb") then notes = notes + 1 end end
        res.notes = notes
        return res""")
    assert "item_boots" in out["bought"] and "item_ultimate_orb" not in out["bought"], dict(out)
    assert out["notes"] == 1, dict(out)


def test_support_buys_its_vision_and_the_first_observer_early(kind):
    """A pos 5 buys an observer before the horn (first ward by about 1:00) and then what its role asks for
    (R.Shopping: observers, sentries) before its build; a pos 4 buys smoke only when the team brain says one is due
    (Team.SmokeBuy)."""
    a = scene(kind, time=-80, loc=[-6800, -6400], pos=5, gold=600, name="npc_dota_hero_crystal_maiden", range=600)
    out = a.run("""
        local res = {}
        S.W.stock = { item_ward_observer = 2, item_ward_sentry = 10, item_smoke_of_deceit = 3, item_dust = 3 }
        for i = 1, 4 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        res.first = (hero._bought or {})[1]
        res.at = S.W.time
        for i = 1, 60 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        -- the ward went down and the stock came back: another one
        for slot = 0, 8 do local it = hero._items[slot] if it and it._name == "item_ward_observer" then hero._items[slot] = nil end end
        S.W.stock.item_ward_observer = 1
        for i = 1, 60 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        local n = {}
        for _, b in ipairs(hero._bought or {}) do n[b] = (n[b] or 0) + 1 end
        res.obs, res.sen = n.item_ward_observer or 0, n.item_ward_sentry or 0
        return res""")
    assert out["first"] == "item_ward_observer" and out["at"] < 0, dict(out)
    assert out["obs"] >= 2 and out["sen"] >= 1, dict(out)
    # pos 4: smoke only when due
    for due in (False, True):
        a = scene(kind, time=400, loc=[-6800, -6400], pos=4, gold=1000, name="npc_dota_hero_lion", range=600)
        smokes = a.run("""
            local due = ...
            Team.SmokeBuy = function() return due end
            for i = 1, 20 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
            local n = 0
            for _, b in ipairs(hero._bought or {}) do if b == "item_smoke_of_deceit" then n = n + 1 end end
            return n""", due)
        assert smokes == (1 if due else 0), (due, smokes)


def test_first_observer_is_rating_scaled_but_sure_at_immortal(kind):
    """At 6000 a pos 5 always buys the first observer; across many Herald supports some forget it."""
    def bought(mmr, seed):
        a = kh.Arena(kind, mmr=mmr, lineup_id="L-obs-%d" % seed)
        a.run(SCENE, a.table(dict(time=-60, loc=[-6800, -6400], pos=5, name="npc_dota_hero_crystal_maiden", range=600)))
        return a.run("""
            for i = 1, 4 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
            for _, b in ipairs(hero._bought or {}) do if b == "item_ward_observer" then return true end end
            return false""")
    assert all(bought(6000, s) for s in range(8))
    assert not all(bought(300, s) for s in range(12))


def test_unknown_spell_in_the_build_is_logged_once_and_skipped(kind):
    a = scene(kind, knobs={"trace": 1}, level=3, abilities=[
        dict(name="sven_storm_bolt", behavior="target", range=600, level=0),
        dict(name="sven_great_cleave", behavior="passive", level=0),
        dict(name="sven_warcry", behavior="none", level=0)])
    out = a.run("""
        hero._abilityPoints = 2
        as_ctx(function(ctx) ctx.mem.build = { skills = { "sven_old_name", "sven_storm_bolt", "sven_old_name", "sven_warcry" } } end)
        for i = 1, 6 do S.W.time = S.W.time + 0.6 as_ctx(function(ctx) Skills.Think(ctx) end) end
        local notes = 0
        for _, c in ipairs(S.W.chat) do if tostring(c[2]) == "KLK unknown spell sven_old_name" then notes = notes + 1 end end
        return table.concat(hero._skilled or {}, ","), notes, hero._abilityPoints""")
    assert out == ("sven_storm_bolt,sven_warcry", 1, 0)


# ------------------------------------------------------------------------------------------------ inventory
def items(*names, at=None):
    return {slot: dict(name=n, behavior="passive") for slot, n in (at or enumerate(names))}


def test_finished_item_never_stays_in_the_backpack(kind):
    """A Black King Bar that landed in the backpack while branches and a circlet hold main slots is swapped in
    (out of a fight), at every rating; a weak player takes longer."""
    names = ["item_branches", "item_circlet", "item_boots", "item_magic_wand", "item_tango", "item_quelling_blade",
             "item_black_king_bar", "item_ward_sentry"]
    def run(mmr, perfect):
        a = scene(kind, mmr=mmr, perfect=perfect, time=900, loc=[-2500, -2500], items={i: dict(name=n, behavior="passive") for i, n in enumerate(names)})
        return a.run("""
            local t0 = S.W.time
            local res = {}
            while S.W.time < t0 + 90 do
                S.W.time = S.W.time + 0.25
                as_ctx(function(ctx) Inv.Think(ctx) end)
                local bkb = hero:FindItemSlot("item_black_king_bar")
                if bkb >= 0 and bkb <= 5 and res.at == nil then res.at = S.W.time - t0 end
            end
            res.slot = hero:FindItemSlot("item_black_king_bar")
            res.swaps = S.W.swaps or 0
            res.branchesOut = hero:FindItemSlot("item_branches") >= 6
            return res""")
    top = run(8000, True)
    low = run(800, False)
    assert top["slot"] <= 5 and top["at"] <= 1 and top["swaps"] <= 2 and top["branchesOut"], dict(top)
    assert low["slot"] <= 5 and low["at"] > top["at"] and low["at"] < 60, dict(low)


def test_no_swap_in_a_fight(kind):
    a = scene(kind, time=900, loc=[-2500, -2500], items={i: dict(name=n, behavior="passive") for i, n in enumerate(
        ["item_branches", "item_circlet", "item_boots", "item_magic_wand", "item_tango", "item_quelling_blade", "item_black_king_bar"])})
    swaps = a.run("""
        S.hero({ name = "npc_dota_hero_axe", team = TEAM_DIRE, pid = 5, loc = { hero._loc.x + 400, hero._loc.y }, script = function() end })
        for i = 1, 20 do S.W.time = S.W.time + 0.25 as_ctx(function(ctx) Inv.Think(ctx) end) end
        return S.W.swaps or 0""")
    assert swaps == 0


def test_sells_early_items_at_the_shop_when_slots_fill(kind):
    """At the fountain with all nine slots full and an item waiting in the stash: the cheapest early item is sold
    (here the quelling blade), never the TP, wards, the Aegis or a part the build still needs; away from a shop nothing is sold."""
    full = ["item_branches", "item_ward_observer", "item_boots", "item_magic_stick", "item_aegis", "item_black_king_bar",
            "item_blink", "item_circlet", "item_quelling_blade"]
    for loc, expect in (([-6800, -6400], "item_branches"), ([-2500, -2500], None)):
        a = scene(kind, time=1300, loc=loc, items={i: dict(name=n, behavior="passive") for i, n in enumerate(full)})
        sold = a.run("""
            hero._items[9] = S.makeItem(hero, "item_ultimate_orb")
            as_ctx(function(ctx) ctx.mem.shopQ, ctx.mem.shopI = { { part = "item_branches", of = "item_magic_wand" }, { part = "item_recipe_magic_wand", of = "item_magic_wand" } }, 1 end)
            for i = 1, 8 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Inv.Think(ctx) end) end
            return table.concat(hero._sold or {}, ","), S.W.badSells or 0""")
        if expect is None:
            assert sold == ("", 0)
        else:
            # branches and the stick are parts of the wand still to come: the quelling blade goes first (cheapest), then
            # the circlet (past its minute, the bot is home); nothing kept is ever sold
            names = sold[0].split(",")
            assert names[0] == "item_quelling_blade" and sold[1] == 0, sold
            assert not set(names) & {"item_branches", "item_magic_stick", "item_ward_observer", "item_aegis", "item_black_king_bar", "item_blink", "item_boots"}, sold


def test_build_sell_pairs_and_late_junk(kind):
    """The build's sell pairs (once the first is owned the second goes), sold when the bot is at the shop."""
    a = scene(kind, time=1900, loc=[-6800, -6400], items={i: dict(name=n, behavior="passive") for i, n in enumerate(
        ["item_bracer", "item_black_king_bar", "item_travel_boots", "item_blink", "item_greater_crit", "item_satanic", "item_branches"])})
    sold = a.run("""
        as_ctx(function(ctx) ctx.mem.build = { buy = {}, sell = { "item_travel_boots", "item_bracer" } } end)
        for i = 1, 10 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Inv.Think(ctx) end) end
        return table.concat(hero._sold or {}, ",")""")
    assert sold.split(",")[0] == "item_bracer" and "item_black_king_bar" not in sold and "item_travel_boots" not in sold, sold


def test_neutral_item_goes_to_the_neutral_slot(kind):
    a = scene(kind, time=800, loc=[-2500, -2500], items={0: dict(name="item_boots", behavior="passive"), 7: dict(name="item_trusty_shovel", behavior="point"),
                                                           16: dict(name="item_arcane_ring", behavior="none")})
    out = a.run("""
        for i = 1, 4 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Inv.Think(ctx) end) end
        local first = hero._items[16] and hero._items[16]._name
        hero._items[6] = S.makeItem(hero, "item_essence_ring")
        for i = 1, 4 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Inv.Think(ctx) end) end
        return first, hero._items[16] and hero._items[16]._name""")
    # same tier: nothing changes; a higher tier replaces the one in the slot
    assert out == ("item_arcane_ring", "item_essence_ring")


def test_neutral_slot_empty_is_written_down_once_per_tier(kind):
    a = scene(kind, time=60 * 7 + 10, loc=[-2500, -2500], knobs={"trace": 1})
    n = a.run("""
        for i = 1, 40 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Inv.Think(ctx) end) end
        local n = 0
        for _, c in ipairs(S.W.chat) do if tostring(c[2]) == "KLV neutral slot empty at tier 1" then n = n + 1 end end
        return n""")
    assert n == 1


# ------------------------------------------------------------------------------------------------ item actives
def test_arcane_boots_midas_bottle(kind):
    a = scene(kind, time=700, mana=100, maxMana=500, items={0: dict(name="item_arcane_boots", behavior="none", cd=50),
                                                          1: dict(name="item_hand_of_midas", behavior="target", range=600, cd=0),
                                                          2: dict(name="item_bottle", behavior="none", cd=0.5)})
    out = a.run("""
        local res = {}
        local o = rule("item_arcane_boots", "lane")
        res.arcane = o and o.why
        hero._mana = 450
        res.arcaneFull = rule("item_arcane_boots", "lane") == nil
        -- midas: a small creep only after the wait, a siege creep at once
        local small = S.creep({ team = TEAM_DIRE, loc = { -200, -200 }, hp = 300, maxHp = 300, still = true })
        res.midasWait = rule("item_hand_of_midas", "lane") == nil
        local big = S.creep({ team = TEAM_DIRE, loc = { -150, -250 }, hp = 900, maxHp = 900, still = true })
        local m = rule("item_hand_of_midas", "lane")
        res.midasBig = m ~= nil and m.target == big
        big._alive = false
        S.W.time = S.W.time + 20
        res.midasWaitAgain = rule("item_hand_of_midas", "lane") == nil
        for i = 1, 14 do S.W.time = S.W.time + 1 rule("item_hand_of_midas", "fight") end
        local m2 = rule("item_hand_of_midas", "lane")
        res.midasSmallLater = m2 ~= nil and m2.target == small
        res.midasNotInFight = rule("item_hand_of_midas", "fight") == nil
        -- bottle: no charges, then hurt (not by a hero), then hit by a hero
        hero._items[2]._charges = 0
        hero._hp = 300
        res.bottleEmpty = rule("item_bottle", "lane") == nil
        hero._items[2]._charges = 3
        local b = rule("item_bottle", "lane")
        res.bottle = b and b.why
        hero._hitByHero = S.W.time
        res.bottleHit = rule("item_bottle", "lane") == nil
        return res""")
    assert out["arcane"] == "arcane" and out["arcaneFull"], dict(out)
    assert out["midasWait"] and out["midasBig"] and out["midasSmallLater"] and out["midasNotInFight"], dict(out)
    assert out["bottleEmpty"] and out["bottle"] == "bottle" and out["bottleHit"], dict(out)


def test_items_are_pressed_in_play(kind):
    """Through the whole loop (lane executor -> Items.Think -> Cast.Issue): Arcane Boots and Midas are used in a
    real lane, not only answered by their rule."""
    a = scene(kind, time=300, loc=[-900, -900], mana=50, maxMana=500,
              items={0: dict(name="item_arcane_boots", behavior="none", cd=50, castPoint=0),
                     1: dict(name="item_hand_of_midas", behavior="target", range=600, cd=90, castPoint=0)})
    a.run(kh.WAVES)
    out = a.run("""
        lane_minutes(2, takeover_think)
        local used = {}
        for _, c in ipairs(hero._casts or {}) do used[c.name] = (used[c.name] or 0) + 1 end
        return used.item_arcane_boots or 0, used.item_hand_of_midas or 0, #S.W.errors""")
    assert out[0] >= 1 and out[1] >= 1 and out[2] == 0, out


def test_armlet_on_in_a_fight_and_off_after(kind):
    a = scene(kind, time=900, items={0: dict(name="item_armlet", behavior="toggle", cd=0)})
    out = a.run("""
        local res = {}
        res.idle = rule("item_armlet", "lane") == nil
        local v = { loc = Vector(hero._loc.x + 100, hero._loc.y, 0) }
        local on = rule("item_armlet", "fight", { target = v, shouldFight = true, seen = 1, them = { lock = 0, burst = 0 }, threatToMe = 0 })
        res.on = on and on.why
        hero._items[0]._on = true
        S.W.time = S.W.time + 1.5
        res.stays = rule("item_armlet", "fight", { target = v, shouldFight = true, seen = 1 }) == nil
        S.W.time = S.W.time + 5
        local off = rule("item_armlet", "lane", { seen = 0 })
        res.off = off and off.why
        hero._items[0]._on = false
        hero._hp = 200
        S.W.time = S.W.time + 2
        res.notLow = rule("item_armlet", "fight", { target = v, shouldFight = true, seen = 1 }) == nil
        return res""")
    assert dict(out) == {"idle": True, "on": "armlet on", "stays": True, "off": "armlet off", "notLow": True}


def test_soul_ring_ghost_cheese_refresher_consumables(kind):
    a = scene(kind, time=1500, mana=50, maxMana=400, items={0: dict(name="item_soul_ring", behavior="none"), 1: dict(name="item_ghost", behavior="none"),
                                                           2: dict(name="item_cheese", behavior="none"), 3: dict(name="item_moon_shard", behavior="target"),
                                                           4: dict(name="item_ultimate_scepter_roshan", behavior="none")})
    out = a.run("""
        local res = {}
        local F = { shouldFight = true, seen = 1, threatToMe = 200 }
        res.soul = rule("item_soul_ring", "fight", F) ~= nil
        res.soulLane = rule("item_soul_ring", "lane", F) == nil
        hero._hp = 200
        res.soulLow = rule("item_soul_ring", "fight", F) == nil
        -- ghost: an attacker on the bot, losing
        S.hero({ name = "npc_dota_hero_phantom_assassin", team = TEAM_DIRE, pid = 5, loc = { hero._loc.x + 120, hero._loc.y }, dmg = 120, script = function() end })
        hero._hitByHero = S.W.time
        res.ghost = rule("item_ghost", "retreat", { shouldFight = false, seen = 1, threatToMe = 200 }) ~= nil
        hero._hp = 120
        res.cheese = rule("item_cheese", "retreat", { seen = 1, threatToMe = 200 }) ~= nil
        hero._hp = 650
        res.noCheese = rule("item_cheese", "retreat", { seen = 1, threatToMe = 200 }) == nil
        -- consumed when nobody is near
        res.moonNear = rule("item_moon_shard", "lane") == nil
        return res""")
    assert all(out.values()), dict(out)
    a = scene(kind, time=1500, items={3: dict(name="item_moon_shard", behavior="target"), 4: dict(name="item_ultimate_scepter_roshan", behavior="none")})
    out = a.run("""
        local m = rule("item_moon_shard", "lane")
        local b = rule("item_ultimate_scepter_roshan", "lane")
        return m and m.target == hero, b and b.why""")
    assert out == (True, "blessing")


def test_mek_greaves_by_team_need_and_phase_and_treads(kind):
    a = scene(kind, time=1500, items={0: dict(name="item_mekansm", behavior="none"), 1: dict(name="item_phase_boots", behavior="none"),
                                      2: dict(name="item_power_treads", behavior="none")}, name="npc_dota_hero_sniper", range=550)
    out = a.run("""
        local res = {}
        local ally = S.hero({ name = "npc_dota_hero_lion", team = TEAM_RADIANT, pid = 1, loc = { hero._loc.x + 300, hero._loc.y }, hp = 200, script = function() end })
        ally._maxHp = 700
        res.mekOneHurt = rule("item_mekansm", "lane", { seen = 0 }) == nil
        hero._hp = 250
        res.mekTwoHurt = rule("item_mekansm", "lane", { seen = 0 }) ~= nil
        -- phase: walking far
        local ctxIntent = function(loc) return as_ctx(function(ctx) ctx.intent = { kind = "farm", loc = loc } return ItemsMech.Rules.item_phase_boots(ctx, "farm", {}) end) end
        res.phaseFar = ctxIntent(Vector(hero._loc.x + 2000, hero._loc.y, 0)) ~= nil
        res.phaseNear = ctxIntent(Vector(hero._loc.x + 200, hero._loc.y, 0)) == nil
        -- treads: Sniper is agility; from strength it clicks (cycle), at agility it stops; running: strength
        res.treadsClick = rule("item_power_treads", "lane") ~= nil
        hero._items[2]._stat = ATTRIBUTE_AGILITY
        S.W.time = S.W.time + 1
        res.treadsDone = rule("item_power_treads", "lane") == nil
        res.treadsRun = rule("item_power_treads", "retreat") ~= nil
        return res""")
    assert all(out.values()), dict(out)


def test_dust_on_a_hero_that_vanished_in_our_vision(kind):
    a = scene(kind, time=900, items={0: dict(name="item_dust", behavior="none", cd=30)})
    out = a.run("""
        local foe = S.hero({ name = "npc_dota_hero_riki", team = TEAM_DIRE, pid = 5, loc = { hero._loc.x + 400, hero._loc.y }, script = function() end })
        for i = 1, 10 do S.W.time = S.W.time + 0.1 as_ctx(function(ctx) end) end
        local before = rule("item_dust", "lane") == nil
        foe._invis = true
        S.W.time = S.W.time + 0.3
        as_ctx(function(ctx) end)
        S.W.time = S.W.time + 0.3
        local o = rule("item_dust", "lane")
        S.W.time = S.W.time + 5
        local late = rule("item_dust", "lane") == nil
        return before, o ~= nil, late""")
    assert out == (True, True, True)


# ------------------------------------------------------------------------------------------------ pickups
PICK = r"""
local o = ...
local pit = Vector(-1000, 1000, 0)
aegis = S.makeItem(nil, "item_aegis")
S.W.dropped = { { item = aegis, location = pit, playerid = -1 } }
sup = S.hero({ name = "npc_dota_hero_crystal_maiden", team = TEAM_RADIANT, pid = 1, loc = { pit.x + 100, pit.y }, pos = 5, range = 600 })
hero._loc = Vector(pit.x - 500, pit.y - 300, 0)
if o.human then hero._human = true hero._bot = false end
"""


def test_the_pos_1_takes_the_aegis(kind):
    """Roshan died: the support standing on the Aegis leaves it, the pos 1 a few steps away walks over and picks it
    up within seconds. Under full takeover nobody else would."""
    a = scene(kind, time=1500, loc=[-1500, 700], pos=1)
    a.run(PICK, a.table({}))
    out = a.run("""
        S.run(8, takeover_think, 1/15, function() return #S.W.dropped == 0 end)
        return table.concat(hero._picked or {}, ","), table.concat(sup._picked or {}, ","), S.W.time - 1500, #S.W.errors""")
    assert out[0] == "item_aegis" and out[1] == "" and out[2] < 6 and out[3] == 0, out


def test_a_human_pos_1_takes_the_aegis_himself(kind):
    a = scene(kind, time=1500, loc=[-1500, 700], pos=1)
    a.run(PICK, a.table({"human": True}))
    left = a.run("""
        S.run(5, takeover_think, 1/15)
        return #S.W.dropped, table.concat(sup._picked or {}, ",")""")
    assert left == (1, "")


def test_aegis_holder_with_full_main_slots_makes_room(kind):
    a = scene(kind, time=1500, loc=[-1500, 700], pos=1, items={i: dict(name=n, behavior="passive") for i, n in enumerate(
        ["item_branches", "item_black_king_bar", "item_blink", "item_power_treads", "item_greater_crit", "item_satanic"])})
    a.run(PICK, a.table({}))
    out = a.run("""
        S.run(8, takeover_think, 1/15, function() return #S.W.dropped == 0 end)
        return hero:FindItemSlot("item_aegis"), hero:FindItemSlot("item_branches")""")
    assert 0 <= out[0] <= 5 and out[1] >= 6, out


def test_own_dropped_item_and_unseen_items(kind):
    """The bot takes back its own dropped item; an item on ground the team cannot see is not known."""
    a = scene(kind, time=900, loc=[-2500, -2500])
    out = a.run("""
        local mine = S.makeItem(hero, "item_blink")
        local far = S.makeItem(nil, "item_gem")
        S.W.dropped = { { item = mine, location = Vector(-2300, -2400, 0), owner = hero, playerid = 0 },
                        { item = far, location = Vector(4000, 4000, 0), playerid = -1 } }
        local seen = as_ctx(function(ctx) return #Pickup.Visible(ctx) end)
        S.run(5, takeover_think, 1/15, function() return #S.W.dropped == 1 end)
        return seen, table.concat(hero._picked or {}, ",")""")
    assert out == (1, "item_blink")


# ------------------------------------------------------------------------------------------------ glyph and scan
GLYPH = r"""
local o = ...
t2 = S.tower({ team = TEAM_RADIANT, loc = { -3000, -3000 }, hp = o.hp or 900 })
t2._maxHp = 2500
S.W.towerIds = { [TEAM_RADIANT] = { [o.id == 1 and TOWER_MID_1 or TOWER_MID_2] = t2 } }
attacker = S.hero({ name = "npc_dota_hero_ursa", team = TEAM_DIRE, pid = 5, loc = { -2900, -2900 }, script = function(u, W, dt)
	if o.hit ~= false then S.damage(t2, 150 * dt, DAMAGE_TYPE_PHYSICAL, u) end end })
"""


@pytest.mark.parametrize("case,expect", [
    (dict(), True),                          # a T2 at a third of its health, a hero on it: glyph
    (dict(hit=False), False),                # nobody on it
    (dict(hp=2300), False),                  # healthy
    (dict(id=1, late=True), False),          # a T1 after 20:00 is not worth the glyph
    (dict(human=True), False),               # a human on the team decides himself (knob kl_glyph_with_human)
])
def test_glyph_under_siege(kind, case, expect):
    a = scene(kind, time=2000 if case.get("late") else 900, loc=[-5000, -5000])
    a.run(GLYPH, a.table(case))
    out = a.run("""
        local human = ...
        if human then S.hero({ name = "npc_dota_hero_axe", team = TEAM_RADIANT, pid = 2, loc = { -6000, -6000 }, script = function() end })._human = true end
        S.run(4, function(bot) as_ctx(function(ctx) Glyph.Think(ctx) end) end, 1/10)
        return #(S.W.glyphs or {})""", bool(case.get("human")))
    assert (out == 1) == expect, (case, out)


def test_glyph_is_slower_and_sometimes_forgotten_at_low_rating(kind):
    def first(mmr, seed):
        a = kh.Arena(kind, mmr=mmr, lineup_id="L-g-%d" % seed)
        a.run(SCENE, a.table(dict(time=900, loc=[-5000, -5000])))
        a.run(GLYPH, a.table(dict(hp=1200)))
        return a.run("""
            local t0 = S.W.time
            S.run(12, function(bot) as_ctx(function(ctx) Glyph.Think(ctx) end) end, 1/10, function() return #(S.W.glyphs or {}) > 0 end)
            if #(S.W.glyphs or {}) == 0 then return -1 end
            return S.W.glyphs[1].t - t0""")
    top = [first(7500, s) for s in range(4)]
    low = [first(500, s) for s in range(10)]
    assert all(t >= 0 for t in top)
    got = [t for t in low if t >= 0]
    assert len(got) < len(low) or min(got) > max(top), (top, low)


def test_scan_on_a_contested_roshan(kind):
    """With a scan call in the API the team scans the pit when it goes for Roshan with enemies unaccounted for;
    without one it writes that down once and does nothing."""
    for api in (True, False):
        a = scene(kind, time=1800, loc=[2800, -2600], knobs={"trace": 1})
        out = a.run("""
            local api = ...
            S.hero({ name = "npc_dota_hero_crystal_maiden", team = TEAM_RADIANT, pid = 1, loc = { 2900, -2700 }, pos = 5, script = function() end })
            local scans = {}
            if api then rawset(hero, "ActionImmediate_Scan", function(self, loc) scans[#scans + 1] = loc end) end
            local res = {}
            for i = 1, 6 do
                S.W.time = S.W.time + 0.5
                as_ctx(function(ctx)
                    ctx.W.plan = { kind = "roshan", loc = Vector(2980, -2816, 0) }
                    ctx.W.missing = 4
                    Glyph.Think(ctx)
                end)
            end
            local notes = 0
            for _, c in ipairs(S.W.chat) do if tostring(c[2]):find("no scan") then notes = notes + 1 end end
            return #scans, notes""", api)
        assert out == ((1, 0) if api else (0, 1)), (api, out)


# ------------------------------------------------------------------------------------------------ Lone Druid's bear
BEAR = r"""
local o = ...
Bear = require("bots/kl/own/bear")
bear = S.hero({ name = "npc_dota_lone_druid_bear2", team = TEAM_RADIANT, pid = 9, loc = o.bearLoc, hp = 1500, script = function() end })
bear._payer = hero
bear._ownerPid = 0
local realList = GetUnitList
function GetUnitList(kind) if kind == UNIT_LIST_ALLIES then return { hero, bear } end return realList(kind) end
"""


def test_bear_buys_its_items_in_the_shop(kind):
    """Lone Druid under takeover: the bear's build is bought before the Druid's own, with the Druid's gold; in a shop's
    range the bear buys for itself."""
    a = scene(kind, time=-60, loc=[-6800, -6400], name="npc_dota_hero_lone_druid", pos=1, gold=1500)
    a.run(BEAR, a.table({"bearLoc": [-6750, -6400]}))
    out = a.run("""
        for i = 1, 10 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        local names = {}
        for s = 0, 8 do local it = bear._items[s] if it then names[#names + 1] = it._name end end
        return table.concat(names, ","), #(hero._bought or {}), hero._gold""")
    assert out[0].startswith("item_quelling_blade,item_boots"), out
    assert out[2] < 1500 - 100 - 500, out


def test_druid_carries_bear_items_and_hands_them_over(kind):
    """The bear out of a shop's range: the Druid buys its part, carries it, and when the bear is next to him (calm)
    drops it at its feet and the bear picks it up. Nothing for the bear is sold by the Druid's inventory."""
    a = scene(kind, time=300, loc=[-6800, -6400], name="npc_dota_hero_lone_druid", pos=1, gold=700)
    a.run(BEAR, a.table({"bearLoc": [-2000, -2000]}))
    out = a.run("""
        as_ctx(function(ctx) ctx.mem.bearQ, ctx.mem.bearI = { { part = "item_boots", of = "item_boots" }, { part = "item_blades_of_attack", of = "item_phase_boots" } }, 1 end)
        for i = 1, 4 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        local res = { druidHas = hero:FindItemSlot("item_boots") >= 0 }
        bear._loc = Vector(hero._loc.x + 150, hero._loc.y, 0)
        for i = 1, 30 do
            S.W.time = S.W.time + 0.1
            as_ctx(function(ctx) Shop.Think(ctx) Inv.Think(ctx) end)
            S.step(0.1)
        end
        res.bearHas = bear:FindItemSlot("item_boots") >= 0
        res.druidGone = hero:FindItemSlot("item_boots") < 0
        res.sold = #(hero._sold or {})
        return res""")
    assert dict(out) == {"druidHas": True, "bearHas": True, "druidGone": True, "sold": 0}


def test_bear_keeps_the_buyback_reserve(kind):
    a = scene(kind, time=1500, loc=[-6800, -6400], name="npc_dota_hero_lone_druid", pos=1, gold=2500)
    a.run(BEAR, a.table({"bearLoc": [-6750, -6400]}))
    out = a.run("""
        Team.BuybackReserve = function() return 2000 end
        as_ctx(function(ctx) ctx.mem.bearQ, ctx.mem.bearI = { { part = "item_mithril_hammer", of = "item_basher" } }, 1 end)
        for i = 1, 6 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        local first = bear:FindItemSlot("item_mithril_hammer")
        hero._gold = 3700
        for i = 1, 6 do S.W.time = S.W.time + 0.5 as_ctx(function(ctx) Shop.Think(ctx) end) end
        return first, bear:FindItemSlot("item_mithril_hammer")""")
    assert out[0] < 0 and out[1] >= 0, out
