"""Python side of the offline Lua harness: builds the bots folder exactly as installed, works out which lines of it
are ours, starts a Lua runtime with the mock API, and hands games and diagnostics back as Python objects.

See ../test_lua_harness.py for how to run it; mock_api.lua says what the mock does and does not cover."""
import difflib
import importlib
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))      # .../app
if APP not in sys.path:
    sys.path.insert(0, APP)
from kuroladder.dota import setup  # noqa: E402

RUNTIMES = ("luajit21", "lua51")
RADIANT = ["npc_dota_hero_juggernaut", "npc_dota_hero_lina", "npc_dota_hero_centaur", "npc_dota_hero_lion", "npc_dota_hero_crystal_maiden"]
DIRE = ["npc_dota_hero_phantom_assassin", "npc_dota_hero_zuus", "npc_dota_hero_axe", "npc_dota_hero_witch_doctor", "npc_dota_hero_lich"]
HEROES = RADIANT + DIRE
TEAM_RADIANT, TEAM_DIRE = 2, 3
LANE_TOP, LANE_MID, LANE_BOT = 1, 2, 3
KINDS = ["farm", "push_top", "push_mid", "push_bot", "roam", "roshan", "retreat", "ward", "fight"]
HOOKED_FILES = ["mode_farm_generic.lua", "mode_push_tower_top_generic.lua", "mode_push_tower_mid_generic.lua",
                "mode_push_tower_bot_generic.lua", "mode_roam_generic.lua", "mode_roshan_generic.lua", "mode_retreat_generic.lua",
                "mode_ward_generic.lua", "mode_team_roam_generic.lua", "mode_laning_generic.lua",
                "ability_item_usage_generic.lua", "hero_selection.lua", "team_desires.lua", os.path.join("FunLib", "jmz_func.lua")]

_built = {}


def build(root=None):
    """The complete bots folder (upstream + overlay + hooks) under root/bots. Built once per process."""
    if "root" in _built and root is None:
        return _built["root"]
    root = root or tempfile.mkdtemp(prefix="kl_lua_")
    setup.build_pinned(os.path.join(root, "bots"))
    _built["root"] = root
    _built["ours"] = our_lines(root)
    _built["repaired"] = repair(root, _built["ours"])
    return root


def repair(root, ours):
    """Files that do not compile as installed because our appended hook sits after the file's final `return`:
    a copy with the hook moved in front of that `return` is written next to it as <name>.repaired.lua, so the hook
    can still be exercised. The installed file is left as it is, and the compile check reports it.
    Returns {"bots/x.lua": "bots/x.repaired.lua"}."""
    out = {}
    lua = importlib.import_module("lupa.lua51").LuaRuntime()
    check = lua.eval("function(src) local f, err = loadstring(src) return err end")
    for key, mine in ours.items():
        if mine is True or not mine:
            continue
        path = os.path.join(root, key)
        text = open(path, encoding="utf-8", errors="replace").read()
        if check(text) is None:
            continue
        lines = text.split("\n")
        tail = [n for n in mine if all(m in mine or not lines[m - 1].strip() for m in range(n, len(lines) + 1))]
        if not tail:
            continue
        first = tail[0]
        k = first - 1                                  # the last upstream line before our block
        while k > 0 and not lines[k - 1].strip():
            k -= 1
        if k == 0 or not lines[k - 1].strip().startswith("return"):
            continue
        fixed = lines[:k - 1] + lines[first - 1:] + [lines[k - 1], ""]
        new_text = "\n".join(fixed)
        if check(new_text) is not None:
            continue
        rel = key[:-4] + ".repaired.lua"
        with open(os.path.join(root, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write(new_text)
        start = k                                     # our block now starts where the `return` was
        ours_fixed = [start + i for i in range(len(lines) - first + 1)]
        out[key] = dict(file=rel, ours=ours_fixed)
    return out


def planted_copy(edits):
    """A copy of the built folder with text replaced inside single lines, for checking that the harness notices a
    mistake. edits: [(relative file, old text, new text)]; each old text must occur exactly once. The caller
    deletes the folder."""
    src = build()
    dst = tempfile.mkdtemp(prefix="kl_lua_planted_")
    shutil.rmtree(dst)
    shutil.copytree(src, dst)
    for rel, old, new in edits:
        path = os.path.join(dst, rel)
        text = open(path, encoding="utf-8").read()
        if text.count(old) != 1 or "\n" in old or "\n" in new:
            raise ValueError("planted edit must match one place within a line: %s %r (%d found)" % (rel, old, text.count(old)))
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text.replace(old, new))
    return dst


def cleanup():
    root = _built.pop("root", None)
    if root and os.path.basename(root).startswith("kl_lua_"):
        shutil.rmtree(root, ignore_errors=True)


def _lines(path):
    return open(path, encoding="utf-8", errors="replace").read().replace("\r\n", "\n").split("\n")


def our_lines(root):
    """{"bots/x.lua": True (the whole file is ours) or [line numbers our installer added or changed]}."""
    out = {}
    bots = os.path.join(root, "bots")
    overlay = os.path.join(setup.OVERLAY, "bots")
    changed = set()
    for base, _, files in os.walk(overlay):
        for f in files:
            if f.endswith(".lua"):
                changed.add(os.path.relpath(os.path.join(base, f), overlay))
    for h in setup.HOOKS:
        changed.add(h[0])
    for rel in sorted(changed):
        key = "bots/" + rel.replace(os.sep, "/")
        up = os.path.join(setup.UPSTREAM_BOTS, rel)
        if not os.path.isfile(up):
            out[key] = True
            continue
        a, b = _lines(up), _lines(os.path.join(bots, rel))
        # hooks leave long runs untouched: strip the common head and tail before diffing the middle
        i = 0
        while i < len(a) and i < len(b) and a[i] == b[i]:
            i += 1
        j = 0
        while j < len(a) - i and j < len(b) - i and a[len(a) - 1 - j] == b[len(b) - 1 - j]:
            j += 1
        mine = []
        sm = difflib.SequenceMatcher(None, a[i:len(a) - j], b[i:len(b) - j], autojunk=False)
        for tag, _, _, j1, j2 in sm.get_opcodes():
            if tag in ("replace", "insert"):
                mine.extend(range(i + j1 + 1, i + j2 + 1))
        out[key] = mine
    return out


def knob_names():
    """Every knob name our Lua reads (knob("x", default), Kuro.Knob("x", ...), slope("x", ...) -> x_lo / x_hi)."""
    names = {}
    src_dir = os.path.join(setup.OVERLAY, "bots")
    for base, _, files in os.walk(src_dir):
        for f in files:
            if not f.endswith(".lua"):
                continue
            text = open(os.path.join(base, f), encoding="utf-8").read()
            for m in re.finditer(r'[kK]nob\(\s*["\']([a-z0-9_]+)["\']\s*(?:\.\.[^,]*)?,\s*(-?[0-9.]+|nil)', text):
                names[m.group(1)] = None if m.group(2) == "nil" else float(m.group(2))
            for m in re.finditer(r'slope\(\s*"([a-z0-9_]+)"\s*,\s*(-?[0-9.]+)\s*,\s*(-?[0-9.]+)', text):
                names[m.group(1) + "_lo"] = float(m.group(2))
                names[m.group(1) + "_hi"] = float(m.group(3))
    return names


def lineup_text(skill=None, knobs=None, traits=None, human_role=None, radiant=None, dire=None, seats=None, engine=None):
    """The lineup file as the app writes it (setup.render_lineup)."""
    return setup.render_lineup("L-harness", ["R%d" % i for i in range(1, 6)], ["D%d" % i for i in range(1, 6)],
                               list(radiant or RADIANT), list(dire or DIRE), skill=skill, knobs=knobs, traits=traits,
                               human_role=human_role, seats=seats, engine=engine)


def default_skill(mmr=None):
    """A lineup skill table: MMR by hero and the two team averages. mmr: one number for everyone, a list of ten, or None for a spread."""
    if mmr is None:
        mmr = [5200, 4300, 3400, 2500, 1600, 4900, 4000, 3100, 2200, 1300]
    if isinstance(mmr, (int, float)):
        mmr = [mmr] * 10
    s = dict(zip(HEROES, mmr))
    s["radiant"] = sum(mmr[:5]) / 5.0
    s["dire"] = sum(mmr[5:]) / 5.0
    return s


def default_traits(value=0.5):
    return dict((h, dict(aggr=value, greed=value, aware=value, team=value)) for h in HEROES)


class Runtime:
    """One Lua state (luajit21 or lua51) with the mock and the harness loaded."""

    def __init__(self, kind="luajit21", root=None):
        """root: a copy of the built folder to run instead (see planted_copy); line numbers must match the build."""
        self.kind = kind
        build()
        self.root = root or _built["root"]
        mod = importlib.import_module("lupa." + kind)
        self.lua = mod.LuaRuntime(unpack_returned_tuples=True)
        self.lupa = mod
        g = self.lua.globals()
        self.mock = self.lua.eval("dofile(...)", os.path.join(HERE, "mock_api.lua"))
        self.h = self.lua.eval("dofile(...)", os.path.join(HERE, "harness.lua"))
        self.h.init(self.mock, self.root)
        ours = self.lua.eval("{}")
        for key, v in _built["ours"].items():
            if v is True:
                ours[key] = True
            else:
                t = self.lua.eval("{}")
                for n in v:
                    t[n] = True
                ours[key] = t
        self.mock.ours = ours
        rep = self.lua.eval("{}")
        for key, r in _built["repaired"].items():
            rep[key] = r["file"]
            t = self.lua.eval("{}")
            for n in r["ours"]:
                t[n] = True
            ours[r["file"]] = t
        self.h.repaired = rep
        # upstream files that use goto compile on LuaJIT (what Dota runs) but not on plain Lua 5.1
        self.needs_luajit = set()
        if kind != "luajit21":
            nl = self.lua.eval("{}")
            bots = os.path.join(self.root, "bots")
            for base, _, files in os.walk(bots):
                for f in files:
                    if f.endswith(".lua") and re.search(r"^\s*goto\s+\w+|::\w+::", open(os.path.join(base, f), encoding="utf-8", errors="replace").read(), flags=re.M):
                        rel = "bots/" + os.path.relpath(os.path.join(base, f), bots).replace(os.sep, "/")
                        nl[rel] = True
                        self.needs_luajit.add(rel)
            self.h.needs_luajit = nl
        self._mk = self.lua.eval("""
            function(text)
                return function(G)
                    local f, err = loadstring(text, "@game/Customize/general.lua")
                    if f == nil then error(err, 0) end
                    setfenv(f, G)
                    return f()
                end
            end""")
        self._missing = self.lua.eval("""function() return function(G) error("module 'game/Customize/general' not found:\\n\\tno file 'game/Customize/general.lua'", 0) end end""")
        self.version = self.lua.eval("(jit and jit.version) or _VERSION")
        self.same = self.lua.eval("function(a, b) return rawequal(a, b) end")      # two handles are the same Lua object
        del g

    def table(self, d=None):
        """A Python dict / list as a Lua table (lists become 1-based arrays; integer keys stay integers)."""
        if isinstance(d, dict):
            t = self.lua.eval("{}")
            for k, v in d.items():
                t[k] = self.table(v) if isinstance(v, (dict, list, tuple)) else v
            return t
        if isinstance(d, (list, tuple)):
            t = self.lua.eval("{}")
            for i, v in enumerate(d):
                t[i + 1] = self.table(v) if isinstance(v, (dict, list, tuple)) else v
            return t
        return self.lua.eval("{}")

    def game(self, seed=1, skill="default", knobs=None, traits=None, human_role=None, lineup=True, light=False,
             set_assigned_role=False, humans=None, no_selection=False, start_at=0, radiant=None, dire=None, human_hero=None,
             seats=None, extra=None, engine="base"):
        """A new game. skill="default": the spread from default_skill(); None: the lineup has no KuroSkill table.
        lineup=False: there is no game/Customize/general.lua at all. engine: the lineup's engine switch; "base" (the
        default here) keeps every bot on the old base, which is what this harness tests (heroes with an engine module
        would otherwise switch to bots/kl); None = the app's default rule."""
        if skill == "default":
            skill = default_skill()
        cfg = dict(seed=seed, radiant=list(radiant or RADIANT), dire=list(dire or DIRE), light=light,
                   set_assigned_role=set_assigned_role, no_selection=no_selection)
        if humans:
            cfg["humans"] = dict((int(p), True) for p in humans)
        if human_hero:
            cfg["human_hero"] = human_hero
        cfg.update(extra or {})
        t = self.table(cfg)
        if lineup:
            r = list(radiant or RADIANT)
            if human_role:
                r[human_role - 1] = "Random"
            t["customize"] = self._mk(lineup_text(skill=skill, knobs=knobs, traits=traits, human_role=human_role, radiant=r, dire=dire, seats=seats,
                                                  engine=engine))
        else:
            t["customize"] = self._missing()
        g = self.h.newGame(t)
        if start_at is not None:
            g.W.time = start_at
        return Game(self, g)

    def diag(self):
        d = json.loads(self.h.diag())
        for k in ("chat", "lines", "pings"):
            if not isinstance(d.get(k), list):
                d[k] = []
        d["broken"] = dict(self.h.broken.items()) if self.h.broken is not None else {}
        return d

    def reset(self):
        self.h.resetDiag()

    def fuzz(self, games=200, dt=120, seed=2026, light=True, first=1):
        """Random lineups and random events for `games` games of 60 simulated minutes. Returns the run's counts;
        what went wrong is in diag()."""
        base = self._mk(lineup_text(engine="base"))(self.lua.eval("setmetatable({}, { __index = _G })"))
        knobs = self.table(dict((k, (False if v is None else v)) for k, v in knob_names().items()))
        o = self.table(dict(games=games, dt=dt, seed=seed, light=light, first=first, no_selection=light, radiant=RADIANT, dire=DIRE))
        o["base"], o["knobs"] = base, knobs
        st = self.h.fuzz(o)
        return dict(st.items())

    def api(self):
        """What the mock answers: unit methods and globals driven by the simulated world, and those that are constants."""
        def keys(t):
            return set(str(k) for k in t.keys())
        unit_const, ability_const, global_const = keys(self.mock.UNIT_CONSTANTS), keys(self.mock.ABILITY_CONSTANTS), keys(self.mock.GLOBAL_CONSTANTS)
        self.mock.newWorld(self.table(dict(seed=1, radiant=RADIANT, dire=DIRE)))
        env = self.mock.newTeamEnv(self.mock.World, TEAM_RADIANT)
        env_keys = set(str(k) for k in self.lua.eval("function(t) local o = {} for k in pairs(t) do o[k] = true end return o end")(env).keys())
        return dict(unit_modelled=keys(self.mock.Unit) - unit_const, unit_constant=unit_const,
                    ability_modelled=keys(self.mock.Ability) - ability_const, ability_constant=ability_const,
                    global_modelled=env_keys - global_const, global_constant=global_const)

    def compile_all(self):
        """Compile every .lua file of the built folder under this runtime. {relative path: error}."""
        bad = {}
        bots = os.path.join(self.root, "bots")
        for base, _, files in os.walk(bots):
            for f in files:
                if f.endswith(".lua") and not f.endswith(".repaired.lua"):
                    rel = "bots/" + os.path.relpath(os.path.join(base, f), bots).replace(os.sep, "/")
                    err = self.h.compileOnly(rel)
                    if err is not None:
                        bad[rel] = str(err)
        return bad


class Game:
    def __init__(self, rt, g):
        self.rt, self.g, self.W = rt, g, g.W

    # --- the clock
    @property
    def time(self):
        return self.W.time

    def set_time(self, t):
        self.W.time = t
        self.rt.mock.setWorld(self.W)
        self.rt.mock.step(self.W, 0)

    def tick(self, dt=1.0, real=True, think=True, modules=True, bases=None, quiet=False):
        """One frame for all ten bots. real: upstream's own GetDesire under the hooks. bases: also run every hook on
        these base desires. quiet: the world moves on and no script is called at all."""
        o = self.rt.table(dict(real=real, think=think, modules=modules, quiet=quiet))
        if bases:
            o["set"] = self.rt.table(list(bases))
        self.g.tick(self.g, dt, o)

    def run(self, until, dt=1.0, **kw):
        while self.W.time < until:
            self.tick(dt, **kw)

    # --- the world
    def event(self, name, **a):
        self.g.event(self.g, name, self.rt.table(a))

    def bot(self, pid):
        return self.W.byPid[pid]

    def bots(self, team=None):
        return [self.W.byPid[p] for p in range(10) if (team is None or (p < 5) == (team == TEAM_RADIANT)) and not self.W.byPid[p]._human]

    def S(self, team):
        return self.g.byTeam[team].S

    def F(self, team):
        return self.g.byTeam[team].F

    # --- calls
    def desire(self, pid, kind, base):
        """The installed, hooked GetDesire of this bot's mode file, with upstream's own GetDesire replaced by `base`."""
        rec = self.g.rec(self.g, pid)
        B = rec[0] if isinstance(rec, tuple) else rec
        v = self.g.desire(self.g, B, kind, self.rt.table({"v": base}))
        return v[0] if isinstance(v, tuple) else v

    def real_desire(self, pid, kind):
        rec = self.g.rec(self.g, pid)
        B = rec[0] if isinstance(rec, tuple) else rec
        v = self.g.desire(self.g, B, kind, None)
        return v if isinstance(v, tuple) else (v, None, None)

    def call(self, team, fn, *args):
        """Call a Lua function with `GetBot()` answering for args[0] when it is a bot."""
        self.rt.mock.setWorld(self.W)
        return fn(*args)

    def tp(self, pid, base=0):
        """The installed Town Portal Scroll rule of this bot (ability_item_usage_generic.lua) with upstream's own
        rule answering `base`: (desire, location, cast type, reason)."""
        rec = self.g.rec(self.g, pid)
        B = rec[0] if isinstance(rec, tuple) else rec
        self.W.current = B.unit
        self.rt.mock.setWorld(self.W)
        B.probe.tp.set = self.rt.table({"v": base})
        try:
            r = B.tp(B.unit._items[15])
        finally:
            B.probe.tp.set = None
        return r if isinstance(r, tuple) else (r, None, None, None)

    def smoke(self, pid, base=0):
        """The installed Smoke of Deceit rule of this bot with upstream's own rule answering `base`."""
        rec = self.g.rec(self.g, pid)
        B = rec[0] if isinstance(rec, tuple) else rec
        self.W.current = B.unit
        self.rt.mock.setWorld(self.W)
        B.probe.smoke.set = self.rt.table({"v": base})
        try:
            r = B.smoke(None)
        finally:
            B.probe.smoke.set = None
        return r if isinstance(r, tuple) else (r, None, None, None)

    def Sup(self, team):
        return self.g.byTeam[team].env.require("bots/kuro/support")

    def Gank(self, team):
        return self.g.byTeam[team].env.require("bots/kuro/gank")

    def env(self, team):
        return self.g.byTeam[team].env

    def with_bot(self, pid):
        self.W.current = self.W.byPid[pid]
        self.rt.mock.setWorld(self.W)
        return self.W.current


def our_api_use(root=None):
    """Names our own lines take from outside their file: (methods called on a handle, bare capitalised names:
    API functions and constants), each {name: "file:line"}. Names the file itself declares are left out."""
    root = build(root)
    methods, names = {}, {}
    for key, mine in _built["ours"].items():
        lines = _lines(os.path.join(root, key))
        text = "\n".join(lines)
        declared = set()
        for m in re.finditer(r"\blocal\s+(?:function\s+)?([A-Za-z_][\w\s,]*)", text):
            declared.update(x.strip() for x in m.group(1).split(","))
        declared.update(m.group(1) for m in re.finditer(r"\bfunction\s+([A-Za-z_]\w*)\s*\(", text))
        for m in re.finditer(r"\bfunction\b[^(\n]*\(([^)]*)\)", text):             # parameters
            declared.update(x.strip() for x in m.group(1).split(","))
        declared.update(m.group(1) for m in re.finditer(r"^([A-Za-z_]\w*)\s*=[^=]", text, flags=re.M))
        nums = range(1, len(lines) + 1) if mine is True else mine
        for n in nums:
            code = re.sub(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'', '""', lines[n - 1])
            code = code.split("--")[0]
            for m in re.finditer(r":([A-Z][A-Za-z_0-9]*)\(", code):
                methods.setdefault(m.group(1), "%s:%d" % (key, n))
            for m in re.finditer(r"(?<![.:\w])([A-Z][A-Za-z_0-9]*)\b(?!\s*=[^=])", code):
                if m.group(1) not in declared:
                    names.setdefault(m.group(1), "%s:%d" % (key, n))
    return methods, names


def scripted_timeline(game):
    """The scripted events of the 60-minute game every runtime plays: deaths (respawning on level-based timers),
    towers falling, lane fronts moving, the Aegis, Roshan dying and coming back, low health, enemies close by."""
    sch = lambda t, name, **a: game.g.schedule(game.g, t, name, game.rt.table(a))
    R, D = TEAM_RADIANT, TEAM_DIRE
    # the lanes: first blood, trades, a dive
    sch(120, "kill", pid=7, by=0)
    sch(150, "low_hp", pid=0, frac=0.3, seconds=40)
    sch(200, "foes_near", pid=1, n=2, dist=500, seconds=40)
    sch(270, "kill", pid=2, by=5)
    sch(330, "low_hp", pid=6, frac=0.15, seconds=30)
    sch(400, "kill", pid=4, by=9)
    sch(480, "foes_near", pid=5, n=3, dist=300, seconds=30)
    sch(520, "kill", pid=5, by=1)
    # lane fronts drift all game; towers fall along the way
    for m in range(1, 60):
        sch(60 * m, "front", lane=LANE_TOP, amount=0.5 + 0.35 * ((m * 7) % 11 - 5) / 5.0)
        sch(60 * m + 20, "front", lane=LANE_MID, amount=0.5 + 0.3 * ((m * 5) % 9 - 4) / 4.0)
        sch(60 * m + 40, "front", lane=LANE_BOT, amount=0.5 + 0.4 * ((m * 3) % 13 - 6) / 6.0)
    for i, (t, team, tid) in enumerate([(640, D, 0), (700, R, 6), (840, D, 3), (980, R, 3), (1150, D, 6), (1300, R, 0),
                                        (1500, D, 1), (1700, D, 4), (1900, R, 7), (2100, D, 7), (2300, D, 2), (2500, R, 4),
                                        (2700, D, 5), (2900, D, 8), (3100, R, 1), (3300, D, 9), (3400, D, 10)]):
        sch(t, "tower", team=team, id=tid, gone=(i % 2 == 0))
    # mid game: pick-offs, a three-for-nothing at minute 15 and again at 20, Roshan, the Aegis used
    for m in range(10, 58):
        sch(60 * m + 7, "kill", pid=(m * 3) % 10, by=(m * 3 + 5) % 10)
        if m % 3 == 0:
            sch(60 * m + 25, "low_hp", pid=(m * 7) % 10, frac=0.25, seconds=45)
        if m % 4 == 1:
            sch(60 * m + 30, "foes_near", pid=(m * 5) % 10, n=1 + m % 3, dist=400 + 100 * (m % 5), seconds=40)
    sch(15 * 60, "kill_n", team=D, n=3)
    sch(18 * 60 + 30, "roshan_kill", pid=0)
    sch(20 * 60, "kill_n", team=D, n=3)
    sch(21 * 60, "kill", pid=0, by=5)             # the Aegis is used
    sch(23 * 60, "kills", pid=1, n=9)             # Radiant clearly ahead on the scoreboard
    sch(25 * 60, "kill_n", team=R, n=5)           # a team wipe
    sch(27 * 60, "gather", team=D, lane=LANE_MID, seconds=90)
    sch(30 * 60 + 10, "roshan_kill", pid=5)
    sch(33 * 60, "kill_n", team=R, n=2)
    sch(36 * 60, "kill_n", team=D, n=4)
    sch(40 * 60, "kill_n", team=D, n=5)
    sch(42 * 60 + 30, "roshan_kill")
    sch(45 * 60, "kill_n", team=R, n=1)
    sch(46 * 60, "channel", pid=1, on=True)
    sch(47 * 60, "channel", pid=1, on=False)
    sch(50 * 60, "castable", on=False)
    sch(52 * 60, "castable", on=True)
    sch(55 * 60, "kill_n", team=R, n=4)
    sch(3590, "ancient_hp", team=D, hp=0)         # the game ends: the report line


def worker(kind, out_path, games=200, real_dt=10, real_fuzz=0, fuzz_dt=120):
    """Everything slow, for one Lua runtime, in its own process: compile every file, the scripted 60-minute game
    with upstream's own code running, and the fuzz run. Writes one JSON file."""
    import time
    res = dict(runtime=kind, timings={})
    t0 = time.time()
    rt = Runtime(kind)
    res["version"] = rt.version
    res["compile_errors"] = rt.compile_all()
    res["timings"]["compile"] = round(time.time() - t0, 2)
    t0 = time.time()
    # (close_tp_team: every far bot may teleport to a close-out, so that the hook is reached in every run; the default,
    # one or two bots per close-out, has its own test)
    g = rt.game(seed=7, traits=default_traits(), start_at=-60, knobs={"close_tp_team": 1})        # from the horn at -1:00 to 60:00
    scripted_timeline(g)
    ticks = 0
    while g.time < 3600:
        g.tick(real_dt, bases=[0, 0.3, 0.6, 0.92])
        ticks += 1
    res["real"] = rt.diag()
    res["real"]["loaded"] = json.loads(g.g.loadedReport(g.g))
    res["real"]["picked"] = dict(radiant=list(g.g.byTeam[TEAM_RADIANT].picked.values()), dire=list(g.g.byTeam[TEAM_DIRE].picked.values()))
    res["real"]["assigned_role"] = [g.bot(p).assignedRole for p in range(10)]
    res["real"]["build_notes"] = [g.bot(p).kuroBuildNote for p in range(10)]
    res["real"]["build_len"] = [len(list(g.bot(p).kuroBuilds[g.bot(p).assignedRole].buy.values())) if g.bot(p).kuroBuilds and g.bot(p).assignedRole and g.bot(p).kuroBuilds[g.bot(p).assignedRole] else 0 for p in range(10)]
    res["real"]["position"] = [(g.g.byTeam[TEAM_RADIANT if p < 5 else TEAM_DIRE].J.GetPosition(g.bot(p))) for p in range(10)]
    res["real"]["ticks"] = ticks
    res["timings"]["real_game"] = round(time.time() - t0, 2)
    rt.reset()
    if real_fuzz:
        t0 = time.time()
        res["real_fuzz_stats"] = rt.fuzz(games=real_fuzz, dt=fuzz_dt, seed=77, light=False)
        res["real_fuzz"] = rt.diag()
        res["timings"]["real_fuzz"] = round(time.time() - t0, 2)
        rt.reset()
    t0 = time.time()
    res["fuzz_stats"] = rt.fuzz(games=games, dt=fuzz_dt, seed=2026, light=True)
    res["fuzz_dt"] = fuzz_dt
    res["fuzz"] = rt.diag()
    res["timings"]["fuzz"] = round(time.time() - t0, 2)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f)
    cleanup()
    return res


def coverage(kind="luajit21", games=30, real_dt=30):
    """Which of our own lines ran in the scripted game (upstream running) plus a short fuzz. Returns
    {file: (lines that can run, lines that ran, [lines that did not run])}. Slow (a line hook): a tool, not a test."""
    rt = Runtime(kind)
    active = rt.lua.eval("""function(src)
        -- lines that hold code: the line numbers of every function of the chunk
        local f = loadstring(src) if f == nil then return {} end
        local out = {}
        local function walk(fn)
            local info = debug.getinfo(fn, "L")
            if info and info.activelines then for n in pairs(info.activelines) do out[n] = true end end
        end
        walk(f)
        return out
    end""")
    rt.h.coverageStart()
    g = rt.game(seed=7, traits=default_traits(), start_at=-60)
    scripted_timeline(g)
    while g.time < 3600:
        g.tick(real_dt, bases=[0, 0.3, 0.6, 0.92])
    for role in (2, 4):
        rt.game(seed=11, humans=[0], human_role=role, traits=default_traits())
    rt.fuzz(games=games, seed=99)
    hit = json.loads(rt.h.coverageStop())
    out = {}
    for key, mine in sorted(_built["ours"].items()):
        lines = _lines(os.path.join(rt.root, key))
        nums = list(range(1, len(lines) + 1)) if mine is True else list(mine)
        got = set(hit.get(key, [])) | set(hit.get(_built["repaired"].get(key, {}).get("file", ""), []))
        if key in _built["repaired"]:
            shift = _built["repaired"][key]["ours"][0] - mine[0]
            got = set(n - shift for n in hit.get(_built["repaired"][key]["file"], []))
        code = [n for n in nums if re.sub(r"--.*", "", lines[n - 1]).strip() not in ("", "end", "else", "do", "})", "}", ")")]
        missed = [n for n in code if n not in got]
        out[key] = (len(code), len(code) - len(missed), missed)
    return out


def summarize(diag, top=8):
    """A short text view of a diagnostics dict, for assertion messages."""
    out = []
    for name in ("errors", "violations", "swallowed"):
        items = sorted(diag.get(name, {}).items(), key=lambda kv: -kv[1].get("n", 0))
        for key, e in items[:top]:
            out.append("%s x%d: %s" % (name, e.get("n", 0), key[:300]))
            if e.get("trace"):
                out.append("    " + e["trace"].replace("\n", "\n    ")[:1200])
            if e.get("first"):
                out.append("    first: %s" % json.dumps(e["first"]))
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "worker":
        worker(sys.argv[2], sys.argv[3], games=int(sys.argv[4]) if len(sys.argv) > 4 else 200,
               real_dt=float(sys.argv[5]) if len(sys.argv) > 5 else 10, real_fuzz=int(sys.argv[6]) if len(sys.argv) > 6 else 0,
               fuzz_dt=float(sys.argv[7]) if len(sys.argv) > 7 else 120)
    elif len(sys.argv) >= 2 and sys.argv[1] == "coverage":
        cov = coverage(sys.argv[2] if len(sys.argv) > 2 else "luajit21")
        for key, (n, got, missed) in cov.items():
            print("%-44s %4d of %4d code lines ran%s" % (key, got, n, "" if not missed else "; not run: " + ",".join(map(str, missed))))
        cleanup()
    else:
        print("       harness.py coverage [luajit21|lua51]     which of our own lines ran (slow)")
        print("usage: harness.py worker <luajit21|lua51> <out.json> [fuzz games] [real game dt] [real fuzz games] [fuzz dt]")
