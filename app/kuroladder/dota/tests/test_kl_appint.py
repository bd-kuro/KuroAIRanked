"""App integration (branch appint): the app installs and runs our engine, the lineup it writes, the human team-mate,
and play at low ratings.

  python3 -m pytest -q app/kuroladder/dota/tests/test_kl_appint.py

1. launch(): the find-match -> launch path into a made-up Dota folder: the installed files are our engine (bots/kl,
   full takeover in bot_generic.lua), someone else's bots folder is moved aside, an older copy of ours is replaced,
   and the Customize file has the person's role, the skills, the engine switch and no debug knob.
2. The human team-mate: a support beside a human core leaves him the last hits as it does a bot core.
3. Low ratings (the app puts the bots near the person's rating; a new player starts at 900): the rating profile is
   sane below 3000, and a 2v2 lane under full takeover at 1000 and 2000 runs with no error and no bot frozen.
"""
import math
import os
import re
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
APP = os.path.dirname(os.path.dirname(DOTA))
sys.path.insert(0, os.path.join(HERE, "lua"))
if APP not in sys.path:
    sys.path.insert(0, APP)
import kl_harness as kh  # noqa: E402
import kl_rig  # noqa: E402

DEBUG = re.compile(r"^(trace|trace_ping|trace_.*|kl_trace.*|kl_perfect)$")


@pytest.fixture(params=kh.RUNTIMES)
def kind(request):
    return request.param


# ------------------------------------------------------------------------------------------------ 1. launch()
def _fake_dota(tmp):
    root = os.path.join(tmp, "dota 2 beta")
    os.makedirs(os.path.join(root, "game", "dota", "cfg"))
    os.makedirs(os.path.join(root, "game", "dota", "scripts", "vscripts", "game"))
    return root


def _ladder(tmp, monkeypatch):
    monkeypatch.setenv("KL_DATA", os.path.join(tmp, "data"))
    monkeypatch.setenv("KL_NO_WORLD", "1")
    from kuroladder.dota import ladder as L
    monkeypatch.setattr(L.DotaLadder, "_tick_loop", lambda self: None)
    return L, L.DotaLadder(os.path.join(tmp, "dota.db"))


def _engine_files():
    src = os.path.join(DOTA, "engine", "bots")
    out = {}
    for base, _, names in os.walk(src):
        for n in names:
            if n.endswith(".lua"):
                p = os.path.join(base, n)
                out[os.path.relpath(p, src)] = p
    return out


@pytest.mark.parametrize("role", [2, 4])
def test_launch_installs_our_engine_and_a_clean_lineup(monkeypatch, role):
    from lupa import lua51
    from kuroladder.dota import setup, SCRIPT_VERSION
    with tempfile.TemporaryDirectory() as tmp:
        L, d = _ladder(tmp, monkeypatch)
        root = _fake_dota(tmp)
        d.set_kv("dota_path", root)
        d.onboard("Kuro", "new")                     # a new player: about 900, the bots around him
        d.set_role(role)
        p = setup.paths(root)
        # someone else's bots folder (the downloaded Open Hyper AI, say): moved aside, never deleted
        os.makedirs(p["bots"])
        with open(os.path.join(p["bots"], "someone_elses.lua"), "w") as f:
            f.write("-- not ours")
        c = d.find_match()
        try:
            d.launch(open_dota=False)
            cur = d.current
            inst = cur["installed"]
            assert inst["changed"] and inst["version"] == SCRIPT_VERSION and inst["backup"], inst
            assert os.path.isfile(os.path.join(inst["backup"], "someone_elses.lua"))
            assert not os.path.exists(os.path.join(p["bots"], "someone_elses.lua"))
            # the installed files are our engine, byte for byte, plus the full takeover in bot_generic.lua
            for rel, src in _engine_files().items():
                got = os.path.join(p["bots"], rel)
                assert os.path.isfile(got), rel
                if not rel.endswith("generic.lua") and not rel.startswith("ability_item_usage"):
                    with open(got, "rb") as a, open(src, "rb") as b:
                        assert a.read() == b.read(), rel
            gen = open(os.path.join(p["bots"], "bot_generic.lua"), encoding="utf-8").read()
            assert gen.startswith(setup._ENGINE_TAKEOVER_HOOK) and "KLE.TakeoverThink" in gen
            assert "kl/entry" in open(os.path.join(p["bots"], "mode_laning_generic.lua"), encoding="utf-8").read()
            assert "KLE.OwnsAll" in open(os.path.join(p["bots"], "item_purchase_generic.lua"), encoding="utf-8").read()
            assert setup.installed_version(p) == SCRIPT_VERSION and setup.installed_build(p) == setup.build_id()
            rep = open(os.path.join(p["bots"], "kuro", "report.lua"), encoding="utf-8").read()
            assert ('local VERSION = "%s"' % SCRIPT_VERSION) in rep
            # every installed engine file loads in Dota's Lua (5.1 / LuaJIT)
            lua = lua51.LuaRuntime()
            check = lua.eval("function(s) local f, e = loadstring(s) return e end")
            for base, _, names in os.walk(os.path.join(p["bots"], "kl")):
                for n in names:
                    assert check(open(os.path.join(base, n), encoding="utf-8").read()) is None, n
            # the lineup
            C = lua.execute(open(p["customize"], encoding="utf-8").read())
            assert C.KuroHumanRole == role
            heroes = [C.Radiant_Heros[i] for i in range(1, 6)]
            assert heroes[role - 1] == "Random" and all(h.startswith("npc_dota_hero_") for i, h in enumerate(heroes) if i != role - 1), heroes
            by_role = {b["role"]: b for b in cur["team"]}
            assert sorted(by_role) == sorted(r for r in range(1, 6) if r != role)
            skill = dict(C.KuroSkill.items())
            for b in cur["team"] + cur["enemy"]:
                assert skill[b["hero"]] == int(b.get("skill", b["mmr"])), b
                # (the bots' hidden playing level, sim.play_skill: it spreads well around their rating, down to 50)
                assert 0 <= skill[b["hero"]] <= 8000
            seats = C.KuroSeats
            assert role not in dict(seats.radiant.items()) and len(dict(seats.dire.items())) == 5
            assert C.KuroEngine["default"] == "kl"
            knobs = dict(C.KuroKnobs.items())
            assert knobs["kl_takeover"] == 1 and knobs["engine"] == 2 and knobs["kl_minion"] == 1 and knobs["kl_lane_only"] == 0
            assert knobs["kl_orders_own"] == 1 and knobs.get("orders", 1) == 1 and knobs.get("order_pings", 1) == 1
            assert not [k for k in knobs if DEBUG.match(k)], knobs
            assert "kl_glyph_with_human" not in knobs                  # the glyph stays the person's
            assert C.Allow_AI_GPT_Response is False
            # a second launch with the same build changes nothing
            assert setup.install_script(p)["changed"] is False
        finally:
            d.current = None
            if d.gsi is not None:
                d.gsi.stop()


def test_install_replaces_an_older_copy_of_ours_and_a_same_version_other_build():
    from kuroladder.dota import setup, SCRIPT_VERSION
    with tempfile.TemporaryDirectory() as tmp:
        p = setup.paths(_fake_dota(tmp))
        # the 3.1 release (the old script only): ours, so replaced, no backup kept
        os.makedirs(os.path.join(p["bots"], "kuro"))
        with open(os.path.join(p["bots"], setup.MARKER), "w") as f:
            f.write("KuroLadder bot script 3.1\nOpen Hyper AI abc\n")
        r = setup.install_script(p)
        assert r["changed"] and r["backup"] is None and r["was"] == "3.1"
        assert os.path.isfile(os.path.join(p["bots"], "kl", "entry.lua"))
        assert not [n for n in os.listdir(os.path.dirname(p["bots"])) if n.startswith("bots") and n != "bots"]
        # same version, another build (a test build, an older engine): replaced too
        mk = os.path.join(p["bots"], setup.MARKER)
        with open(mk, "w") as f:
            f.write("KuroLadder bot script %s\nOpen Hyper AI abc\nbuild 000000000000\n" % SCRIPT_VERSION)
        os.remove(os.path.join(p["bots"], "kl", "entry.lua"))
        r = setup.install_script(p)
        assert r["changed"] and os.path.isfile(os.path.join(p["bots"], "kl", "entry.lua"))
        assert setup.install_script(p)["changed"] is False


def test_install_failure_leaves_the_old_folder(monkeypatch):
    """The new copy is built beside the old one; if the old one cannot be moved (Dota running), it stays whole."""
    from kuroladder.dota import setup
    with tempfile.TemporaryDirectory() as tmp:
        p = setup.paths(_fake_dota(tmp))
        os.makedirs(p["bots"])
        with open(os.path.join(p["bots"], "someone_elses.lua"), "w") as f:
            f.write("x")
        real = os.rename

        def locked(a, b):
            if os.path.normpath(a) == os.path.normpath(p["bots"]):
                raise PermissionError("in use")
            return real(a, b)
        monkeypatch.setattr(os, "rename", locked)
        with pytest.raises(ValueError):
            setup.install_script(p)
        monkeypatch.setattr(os, "rename", real)
        assert os.listdir(p["bots"]) == ["someone_elses.lua"]
        assert not os.path.exists(p["bots"] + ".kl_new")


def test_app_knobs_drop_every_debug_knob():
    from kuroladder.dota import setup
    k = setup.app_knobs({"trace": 1, "trace_ping": 1, "kl_trace_intent": 1, "kl_trace_shop": 1, "kl_perfect": 1, "kl_lane_only": 1,
                         "kl_takeover": 0, "engine": 0, "lh_shift@2": 0.1, "farm_mult@1": 1.2})
    assert k["lh_shift@2"] == 0.1 and k["farm_mult@1"] == 1.2
    assert k["kl_takeover"] == 1 and k["engine"] == 2 and k["kl_lane_only"] == 0
    assert not [n for n in k if DEBUG.match(n)], k
    text = setup.render_lineup("L-1", ["a"], ["b"], knobs=k, engine=setup.APP_ENGINE, human_role=2, skill={"radiant": 1000, "dire": 1000})
    assert "kl_perfect" not in text and "trace" not in text.split("Customize.KuroKnobs", 1)[1]


def test_the_heroes_the_old_base_could_not_play_are_drafted_now():
    """PM: Dark Willow, Io, Lone Druid and Muerta are unblocked because each has an engine module that passes
    test_kl_heroes_all.py; a hero of the old list without a module would stay blocked."""
    from kuroladder.dota import setup
    for h in setup.OLD_BASE_BUGGED:
        assert os.path.isfile(os.path.join(DOTA, "engine", "bots", "kl", "heroes", h[len("npc_dota_hero_"):] + ".lua")), h
    assert setup.BLOCKED_HEROES == []
    assert "Customize.Ban = {\n}" in setup.render_lineup("L-1", ["a"], ["b"])


def test_script_version_matches_report_lua_and_is_new():
    """The PC has 3.1 (the old script alone) installed: the version must move on, or install_script keeps it."""
    from kuroladder.dota import SCRIPT_VERSION
    rep = open(os.path.join(DOTA, "overlay", "bots", "kuro", "report.lua"), encoding="utf-8").read()
    assert re.search(r'local VERSION = "([^"]+)"', rep).group(1) == SCRIPT_VERSION
    assert tuple(int(x) for x in SCRIPT_VERSION.split(".")) > (3, 1)


def test_lobby_skill_is_held_within_600_of_the_rating():
    """PM: a bot rated 2500 playing at 50 is not real matchmaking. The level a bot plays at in a found game is its own
    hidden level inside MMR +- LOBBY_SKILL_BAND, a half-gaussian on its own side inside the band beyond it."""
    import random
    from kuroladder.dota import ladder as L
    rng = random.Random(5)
    assert L.lobby_skill(2500, 2800, rng) == 2800 and L.lobby_skill(2500, 1950, rng) == 1950
    ups = [L.lobby_skill(2500, 4215, rng) for _ in range(400)]
    downs = [L.lobby_skill(2500, 50, rng) for _ in range(400)]
    assert all(2500 <= x <= 3100 for x in ups) and all(1900 <= x <= 2500 for x in downs)
    mean_up = sum(ups) / len(ups) - 2500
    assert 150 < mean_up < 350                         # (a half-gaussian of sd 300 inside 600: mean about 220)
    assert L.lobby_skill(900, 5000, rng, band=0) == 900


def test_found_match_bots_play_near_their_rating(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        L, d = _ladder(tmp, monkeypatch)
        d.set_kv("dota_path", _fake_dota(tmp))
        d.onboard("Kuro", "new")
        spread, habits = [], set()
        for _ in range(8):
            d.find_match()
            c = d.current
            for b in c["team"] + c["enemy"]:
                spread.append(b["skill"] - b["mmr"])
                habits.add(b["habit"])
            seats = L.lineup_seats(c)
            # leanings still vary bot to bot
            assert len({tuple(sorted((k, v) for k, v in r.items() if k != "mmr")) for r in seats["dire"].values()}) >= 3
            d.current = None
        assert all(abs(x) <= L.LOBBY_SKILL_BAND + 1 for x in spread), spread
        assert max(spread) - min(spread) > 300 and len(habits) >= 4         # still a spread, and the habits


# ------------------------------------------------------------------------------------------------ 2. the human team-mate
YIELD = r"""
local o = ...
S.W.time = 300
S.W.front[LANE_BOT] = Vector(0, 0, 0)
sup = S.hero({ name = "npc_dota_hero_lion", team = TEAM_RADIANT, pid = 0, loc = { -350, -350 }, hp = 600, dmg = 50, range = 550, ap = 0.3,
	spa = 1.7, projSpeed = 1100, pos = 5, level = 3, facing = 45 })
if o.core then
	local h = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 1, loc = { o.core[1], o.core[2] }, pos = 1, script = function() end })
	if o.human then h._human = true h._bot = false end
end
local c = S.creep({ team = TEAM_DIRE, loc = { 0, -400 }, hp = 30, still = true })
S.run(3, brain_think)
return c._alive
"""


@pytest.mark.parametrize("mmr,perfect", [(8000, True), (1000, False)])
def test_a_support_leaves_the_last_hits_to_a_human_core_as_to_a_bot(kind, mmr, perfect):
    def alive(**o):
        a = kh.Arena(kind, mmr=mmr, perfect=perfect, knobs={"kl_sup_alone_share": 1})
        return a.run(YIELD, a.table(o))
    assert alive(core=[-60, -100], human=True) is True          # the human carry beside him: his creep
    assert alive(core=[-60, -100], human=False) is True         # (the same for a bot carry)
    if perfect:
        assert alive(core=[-60, 900], human=True) is False      # he is too far to get it: the support takes it
        assert alive() is False                                 # no core about: the support's (share 1)


def test_the_human_is_a_core_on_the_blackboard_and_never_the_caller():
    rig = kl_rig.Rig("luajit21")
    v = rig.run("""
        rig.step(g, 1)
        rig.teamTick(g, RAD)
        local out, ctx = rig.assign(g, 0)
        local h = rig.hero(g, 1)
        local A = ctx.W.allies[1]
        local C = rig.req(g, RAD, "bots/kl/team/coord")
        return A.pos, tostring(A.unit == h), tostring(h:IsBot()), C.Caller(RAD):GetPlayerID()
    """, at=600, mmrAll=1000, humans=[1])
    pos, same, isbot, caller = v
    assert pos == 2 and same == "true" and isbot == "false" and caller != 1


# ------------------------------------------------------------------------------------------------ 3. low ratings
@pytest.mark.parametrize("mmr", [0, 500, 1000, 2000, 3000])
def test_rating_profile_is_sane_below_3000(kind, mmr):
    """Nothing a rating scales may reach a value that freezes or loops a bot: thinking and reacting take a finite,
    positive time, the bot has orders to give (apm), tracks at least one enemy, keeps memory for some seconds."""
    a = kh.Arena(kind, mmr=mmr, perfect=False)
    P = a.run("""
        local h = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = { 0, 0 }, pos = 1 })
        local P = S.as(h, Rating.Profile, h)
        local out = {}
        for k, v in pairs(P) do if type(v) == "number" then out[k] = v end end
        out.nerve = S.as(h, Rating.Nerve, h)
        out.reacted = S.as(h, Rating.Reacted, h, "x", GameTime() - 5) and 1 or 0
        return out
    """)
    P = dict(P)
    for k, v in P.items():
        assert math.isfinite(v), (k, v)
    assert 0 <= P["s"] <= 0.45
    assert 0.05 <= P["think"] <= 0.5 and 0.1 <= P["react"] <= 1.0 and P["reacted"] == 1
    assert P["apm"] >= 60 and P["trackN"] >= 1 and P["memHalf"] >= 5 and P["glance"] > 0
    assert 0 < P["lapse"] < 5 and 0 <= P["lhLapse"] < 0.5 and 0 <= P["comboDrop"] < 0.5
    # (nerve: 0 at 3000 and below; a bot's form on the day moves its skill a little)
    assert P["denyRate"] > 0 and (P["nerve"] == 0 if mmr <= 2000 else P["nerve"] < 0.15)
    assert 0 <= P["glanceMiss"] < 0.9


def test_rating_is_ordered_below_3000(kind):
    rows = []
    for mmr in (500, 1000, 2000, 3000):
        a = kh.Arena(kind, mmr=mmr, perfect=False, knobs={"persona": 0})
        rows.append(dict(a.run("""
            local h = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = { 0, 0 }, pos = 1 })
            local P = S.as(h, Rating.Profile, h)
            return { react = P.react, lhErr = P.lhErr, readSd = P.readSd, apm = P.apm, denyRate = P.denyRate }""")))
    for lo, hi in zip(rows, rows[1:]):
        assert lo["react"] >= hi["react"] and lo["lhErr"] >= hi["lhErr"] and lo["readSd"] >= hi["readSd"], rows
        assert lo["apm"] <= hi["apm"] and lo["denyRate"] <= hi["denyRate"], rows


def _lane2_takeover(kind, mmr, minutes):
    import test_kl_engine as te
    a = kh.Arena(kind, mmr=mmr, perfect=False, lineup_id="appint%d" % mmr)
    a.run(kh.WAVES)
    a.run(te.LANE2)
    a.run(r"""
        -- the app's game: full takeover (bot_generic.lua's Think), whatever think the scene passes; and for each hero
        -- the longest time alive, away from the fountain, with no new order and no movement
        function takeover_think(bot) if E.Takeover(bot) then E.TakeoverThink(bot) end end
        idle = {}
        local frame0 = S.frame
        S.frame = function(dt, think)
            frame0(dt, takeover_think)
            for _, u in ipairs(S.W.units) do
                if u._kind == "hero" and u._bot then
                    local r = idle[u] or { orders = -1, x = 0, y = 0, since = S.W.time, worst = 0 }
                    idle[u] = r
                    local f = S.W.fountain[u._team]
                    local home = f ~= nil and math.sqrt((u._loc.x - f.x) ^ 2 + (u._loc.y - f.y) ^ 2) < 1200
                    local moved = math.abs(u._loc.x - r.x) + math.abs(u._loc.y - r.y) > 20
                    if not u._alive or home or moved or (u._orders or 0) ~= r.orders then
                        r.since, r.orders, r.x, r.y = S.W.time, u._orders or 0, u._loc.x, u._loc.y
                    end
                    r.worst = math.max(r.worst, S.W.time - r.since)
                end
            end
        end
    """)
    r = a.run("return lane2({ minutes = ... })", minutes)
    worst = a.run("""
        local out = {}
        for u, r in pairs(idle) do out[u._name] = r.worst end
        return out""")
    errs = a.run("return #S.W.errors, #S.W.violations")
    bots = [dict(b) for b in r["bots"].values()]
    return bots, dict(worst), errs


@pytest.mark.parametrize("mmr", [1000, 2000])
def test_a_lane_at_low_rating_under_full_takeover(kind, mmr):
    """Five minutes of the 2v2 safe lane at 1000 and at 2000, as the app runs it (full takeover): no error, no rule
    the sim forbids, no bot frozen for 15 s away from its fountain, and the cores still farm (a low-rated core takes
    fewer last hits, not none)."""
    bots, worst, (errors, violations) = _lane2_takeover(kind, mmr, 5)
    assert errors == 0 and violations == 0, (errors, violations)
    assert all(b["errors"] == 0 for b in bots), bots
    assert all(w < 15 for w in worst.values()), worst
    cores = [b for b in bots if "sven" in b["name"] or "skeleton" in b["name"]]
    assert sum(c["lh"] for c in cores) >= 3, cores


@pytest.mark.parametrize("mmr", [1000, 2000])
def test_ten_bots_with_the_team_brain_at_low_rating(mmr):
    """The whole brain for nine bots and a human (the app's game) for a minute at a time through the game: no error,
    and every living bot always has something to do."""
    rig = kl_rig.Rig("luajit21")
    errs = rig.run("""
        local errs = {}
        g.W.current = rig.hero(g, 0)
        rig.req(g, RAD, "bots/kuro/report").Think()      -- the chat callback (the person's orders)
        for step = 1, 160 do
            for pid = 0, 9 do
                if pid ~= 2 and rig.hero(g, pid)._alive then
                    local it, err = rig.decide(g, pid)
                    if err then errs[#errs + 1] = pid .. ": " .. err end
                    if it == nil then errs[#errs + 1] = pid .. ": no intent at " .. g.W.time end
                end
            end
            rig.step(g, 0.5)
            if step == 40 then rig.kill(g, 5) rig.kill(g, 1) end
            if step == 60 then rig.chat(g, 2, "push mid") end
            if step == 100 then rig.aegis(g, 0) end
        end
        return table.concat(errs, "\\n")
    """, at=300, mmrAll=mmr, humans=[2], knobs={"engine": 2, "kl_takeover": 1})
    assert errs == ""
