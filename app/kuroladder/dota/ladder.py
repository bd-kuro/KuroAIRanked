"""The Dota 2 ladder (solo): your profile and medal, named bot players, matchmaking, the game flow and rating.

One game: Find match picks 4 named bot teammates and 5 named bot opponents near your MMR, with their heroes.
Start writes that lineup into Open Hyper AI's Customize file, installs our pinned bot script if needed, writes the
live-stats config and opens Dota. You make the Local Host lobby. The replay Dota saves decides the result.
Saved in dota.db next to the StarCraft II ladder; nothing here touches the StarCraft II side.
"""

import json
import os
import random
import secrets
import sqlite3
import threading
import time

from ..core import SOFT_PULL, data_dir, hard_act, season_name
from ..roster import make_name
from . import SCRIPT_VERSION, draft, setup, sim as dsim, tune, watch
from ..social import DB as _DB
from .social import Social
from .cup import Cups
from .teams import Teams

HERE = os.path.dirname(os.path.abspath(__file__))
HEROES = json.load(open(os.path.join(HERE, "heroes.json"), encoding="utf-8"))
GSI_PORT = 47816
PLACEMENTS = 5
# The level a bot plays at in your game (its hidden playing level, sim.play_skill) is held near its rating, as real
# matchmaking keeps a player's actual level close to his MMR: inside LOBBY_SKILL_BAND of its MMR it is its own level;
# a level further out (a bot far off its rating on the world's clock) becomes a gaussian draw (sd LOBBY_SKILL_SD) on
# its own side of its MMR, inside the band. A bot's habit and leanings are untouched.
LOBBY_SKILL_BAND = 600.0
LOBBY_SKILL_SD = 300.0
ROSTER_SIZE = 5000

# Dota's medals. The first seven have 5 stars each; Immortal has none.
MEDALS = [("herald", "Herald", 0), ("guardian", "Guardian", 770), ("crusader", "Crusader", 1540), ("archon", "Archon", 2310),
          ("legend", "Legend", 3080), ("ancient", "Ancient", 3850), ("divine", "Divine", 4620), ("immortal", "Immortal", 5620)]
ROLES = {1: "Carry", 2: "Mid", 3: "Offlane", 4: "Soft support", 5: "Hard support"}
START = {"new": 900, "some": 1800, "experienced": 3000}
HABITS = ["farms the jungle all game", "dives towers too early", "buys wards every time", "flames after first blood",
          "always says glhf", "never buys a TP scroll", "rotates for every rune", "goes Roshan at the worst time",
          "chases kills into fog", "splits a lane and never groups", "silent, all business", "spams the chat wheel",
          "pings everything", "plays safe to a fault", "tilts after two deaths", "carries a smoke at all times"]
# What a habit means for how the bot plays (kuro/skill.lua: aggr, greed, aware, team, each 0..1). The rest of a
# bot's leanings are its own, made from its id, so the same bot plays the same way every time you meet it.
HABIT_TRAITS = {"farms the jungle all game": dict(greed=0.92, team=0.25), "dives towers too early": dict(aggr=0.95, aware=0.3),
                "buys wards every time": dict(team=0.9, aware=0.75), "flames after first blood": dict(aware=0.35, team=0.3),
                "never buys a TP scroll": dict(aware=0.2), "rotates for every rune": dict(aggr=0.65, greed=0.35),
                "goes Roshan at the worst time": dict(aggr=0.8, aware=0.2), "chases kills into fog": dict(aggr=0.95, aware=0.2),
                "splits a lane and never groups": dict(greed=0.8, team=0.05), "silent, all business": dict(aware=0.8, team=0.7),
                "plays safe to a fault": dict(aggr=0.05), "tilts after two deaths": dict(aware=0.25),
                "carries a smoke at all times": dict(team=0.9, aggr=0.7)}


# Teamplay and map awareness grow with real skill (not with MMR): better players smoke, rotate, group and read the
# map more (dota-macro / dota_objectives data: smokes 0 -> 6 per team, gank size 2.3 -> 2.7 from Herald to Divine).
# Only the centre moves, by up to 0.15 either way: a bot keeps its own leaning, and some top players stay solo.
SKILL_LEAN = {"team": 0.30, "aware": 0.30}


def bot_traits(bot_id, habit, skill=None):
    """A bot's leanings (0..1). skill: its hidden playing level in MMR units (sim.play_skill), not its rating."""
    rng = random.Random(int(bot_id) * 7919 + 13)
    t = dict((k, rng.betavariate(2.2, 2.2)) for k in ("aggr", "greed", "aware", "team"))
    if skill is not None:
        s = max(0.0, min(1.0, float(skill) / 6000.0))
        for k, w in SKILL_LEAN.items():
            t[k] = t[k] + (s - 0.5) * w
    t = dict((k, round(max(0.0, min(1.0, v)), 2)) for k, v in t.items())
    t.update(HABIT_TRAITS.get(habit, {}))       # a habit is who the bot is, at any level
    return t


def lobby_skill(mmr, play, rng, band=None, sd=None):
    """A bot's playing level in a found game: its hidden level held within `band` of its MMR (LOBBY_SKILL_BAND)."""
    band = LOBBY_SKILL_BAND if band is None else band
    sd = LOBBY_SKILL_SD if sd is None else sd
    dev = float(play) - float(mmr)
    if band <= 0:
        dev = 0.0
    elif abs(dev) > band:
        x = band + 1
        while x > band:                                 # a half-gaussian on the side it was off to, inside the band
            x = abs(rng.gauss(0.0, sd))
        dev = x if dev > 0 else -x
    return max(dsim.SKILL_MIN, min(dsim.SKILL_MAX, float(mmr) + dev))


def lineup_seats(c):
    """Every bot's rating and leanings by team and role, for the lineup file. The bot script reads this before the
    by-hero tables: if you pick a hero a bot was going to play, that bot plays another hero in the same seat."""
    out = {}
    for side, bots in (("radiant", c["team"]), ("dire", c["enemy"])):
        rows = out.setdefault(side, {})
        for i, b in enumerate(bots):
            role = int(b.get("role") or 0)
            if not 1 <= role <= 5 or role in rows:
                role = next((r for r in range(1, 6) if r not in rows and (side == "dire" or r != int(c.get("my_role") or 2))), None)
                if role is None:
                    continue
            rows[role] = dict(bot_traits(b["id"], b.get("habit"), b.get("skill", b["mmr"])), mmr=b.get("skill", b["mmr"]))
    return out


POOL_WEIGHTS = (0.5, 0.27, 0.15, 0.08)      # how often a bot plays its first, second, third and fourth hero

HERO_NAMES = {"skeleton_king": "Wraith King", "wisp": "Io", "nevermore": "Shadow Fiend", "zuus": "Zeus",
              "obsidian_destroyer": "Outworld Destroyer", "furion": "Nature's Prophet", "magnataur": "Magnus",
              "rattletrap": "Clockwerk", "shredder": "Timbersaw", "windrunner": "Windranger", "life_stealer": "Lifestealer",
              "queenofpain": "Queen of Pain", "vengefulspirit": "Vengeful Spirit", "doom_bringer": "Doom",
              "abyssal_underlord": "Underlord", "centaur": "Centaur Warrunner", "treant": "Treant Protector",
              "necrolyte": "Necrophos", "antimage": "Anti-Mage", "keeper_of_the_light": "Keeper of the Light",
              "drow_ranger": "Drow Ranger", "skywrath_mage": "Skywrath Mage", "nyx_assassin": "Nyx Assassin",
              "ogre_magi": "Ogre Magi", "dark_seer": "Dark Seer", "monkey_king": "Monkey King", "faceless_void": "Faceless Void",
              "phantom_assassin": "Phantom Assassin", "templar_assassin": "Templar Assassin", "storm_spirit": "Storm Spirit",
              "ember_spirit": "Ember Spirit", "earth_spirit": "Earth Spirit", "void_spirit": "Void Spirit"}


def hero_name(npc):
    if not npc:
        return "?"
    k = npc.replace("npc_dota_hero_", "")
    return HERO_NAMES.get(k) or " ".join(w.capitalize() for w in k.split("_"))


def medal_of(mmr):
    """(key, name, stars): stars 1-5, 0 for Immortal."""
    mmr = max(0, mmr or 0)
    for i in range(len(MEDALS) - 1, -1, -1):
        key, name, lo = MEDALS[i]
        if mmr >= lo:
            if key == "immortal":
                return key, name, 0
            hi = MEDALS[i + 1][2]
            return key, name, min(5, 1 + int((mmr - lo) * 5 // (hi - lo)))
    return MEDALS[0][0], MEDALS[0][1], 1


def medal_label(mmr):
    key, name, stars = medal_of(mmr)
    return name if not stars else "%s %d" % (name, stars)


def expected(a, b):
    return 1.0 / (1.0 + 10 ** ((b - a) / 1000.0))      # Dota-sized scale: 1000 MMR apart = about 91%


def lobby_difficulty(mmr):
    """Valve's bot difficulty to pick in the lobby for opponents who play at this level (their hidden skill).
    Never Unfair (it gives bots bonus gold and XP)."""
    # First real game (11 Dec): on Easy, enemy cores had 2-16 last hits at 10 minutes, far below real Heralds.
    # Hard cores had 21-36 (Herald to low Archon). So Easy only for the very bottom, Hard from Crusader up.
    return "Easy" if mmr < 300 else "Medium" if mmr < 1540 else "Hard"


# A hard reset: raise this and every Dota save starts over on next launch (all MMR back to placement, a fresh
# roster). The old save is kept beside it as dota_before_reset_<n>.db. 1 = 12 Dec 2026, with the roster at 10,000;
# 2 = 13 Dec 2026, back to 5,000 (opening after a few days away took 17-20 s with 10,000) before anyone had played;
# 3 = 13 Dec 2026, medals from calibration (they were bunched in Crusader and Archon), still before anyone had played.
RESET_EPOCH = 3
PLACEMENT_HEAD = 36        # hours of games a new ladder has behind it when it opens (enough for every bot's placements)


def _hard_reset(db_path):
    marker = os.path.join(os.path.dirname(db_path), "dota_reset.txt")
    try:
        done = int(open(marker, encoding="utf-8").read().strip() or 0)
    except (OSError, ValueError):
        done = 0
    if done >= RESET_EPOCH:
        return None
    keep = None
    if os.path.exists(db_path):
        keep = os.path.join(os.path.dirname(db_path), "dota_before_reset_%d.db" % RESET_EPOCH)
        if os.path.exists(keep):
            os.remove(keep)
        os.replace(db_path, keep)
        for ext in ("-wal", "-shm", "-journal"):
            if os.path.exists(db_path + ext):
                os.replace(db_path + ext, keep + ext)
    with open(marker, "w", encoding="utf-8") as f:
        f.write(str(RESET_EPOCH))
    return keep


# What a hard reset keeps: who you are, not how you did. Your name, role and how much Dota you said you had played
# come back (placements start again from there), and so does the game integration token, so Dota does not have to be
# set up again. (13 Dec 2026: three resets in a row each sent Will back to "Set up your Dota 2 ladder".)
CARRY_KEYS = ("gsi_token",)


def _carry_over(old_path, new):
    import sqlite3
    try:
        old = sqlite3.connect("file:%s?mode=ro" % old_path, uri=True)
        try:
            rows = dict(old.execute("SELECT k, v FROM kv WHERE k IN ('player', %s)" % ",".join("'%s'" % k for k in CARRY_KEYS)).fetchall())
        finally:
            old.close()
    except Exception:
        return
    for k in CARRY_KEYS:
        if k in rows and new.kv(k) is None:
            new.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, rows[k]))
    if "player" in rows and new.player() is None:
        try:
            was = json.loads(rows["player"])
        except ValueError:
            return
        if not isinstance(was, dict) or not was.get("name"):
            return
        start = was.get("start")
        mmr = float(START[start]) if start in START else float(was["mmr"]) if not was.get("games") else float(START["some"])
        p = dict(name=was["name"], mmr=mmr, games=0, wins=0, losses=0, placements_left=PLACEMENTS, streak=0, peak=None,
                 role=was.get("role", 2))
        if start in START:
            p["start"] = start
        new.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", ("player", json.dumps(p)))
    new.db.commit()


class DotaLadder:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "dota.db")
        was = _hard_reset(self.path) if path is None else None
        self.lock = threading.RLock()
        self.db = _DB(self.path, self.lock)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS bots (id INTEGER PRIMARY KEY, name TEXT, mmr REAL, role INTEGER, pool TEXT, habit TEXT,
                                             wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS matches (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, status TEXT, outcome TEXT,
                mmr_before REAL, mmr_after REAL, delta REAL, placement INTEGER, duration REAL, hero TEXT, role INTEGER,
                lineup TEXT, result TEXT, reason TEXT);
        """)
        self.db.commit()
        if "sim" not in [r[1] for r in self.db.execute("PRAGMA table_info(bots)")]:
            self.db.execute("ALTER TABLE bots ADD COLUMN sim TEXT")
        if was:
            _carry_over(was, self)
        self._make_roster()
        self.sim = dsim.Sim(self.db)
        self.social = Social(self)
        self.cups = Cups(self)
        self.teams = Teams(self)
        self.current = None
        self.gsi = None
        self.dota_root = None
        self._poller = None
        self.reader_status = "checking"
        threading.Thread(target=self._check_reader, daemon=True).start()
        if self.kv("world_start") is None and not os.environ.get("KL_NO_WORLD"):
            threading.Thread(target=self._fetch_world_start, daemon=True).start()
        self._ticker = threading.Thread(target=self._tick_loop, daemon=True, name="kl-dota-clock")
        self._ticker.start()

    def _tick_loop(self):
        """The ladder goes on by itself: catch up on the time the app was closed, then a step every half minute."""
        while True:
            try:
                self.tick()
            except Exception:
                pass
            time.sleep(30)

    def tick(self, now=None):
        with self.lock:
            c = self.current
            hold = [b["id"] for b in c["team"] + c["enemy"]] if c and c["phase"] in ("found", "launching", "playing") else []
            self._timeline(now)
            n = self.sim.advance(now, hold=hold + self.social.hold())
            self.social.tick(now)
            self.teams.tick(now)
            return n

    # ------------------------------------------------------------------ one world, one clock
    # The Dota ladder lives on the StarCraft II ladder's timeline: it opened when the shared ladder did, and its acts
    # and episodes turn over on the same days (acts are calendar months, UTC; a new act pulls every MMR a quarter of
    # the way back to the start, the first act of an episode puts everyone back on it).
    WORLD_URL = os.environ.get("KL_ONLINE_URL") or "https://kuroairanked.bd-enryu.workers.dev"

    def _fetch_world_start(self):
        """Ask the shared ladder when it opened. Tried in the background until it answers once."""
        import urllib.request
        while True:
            try:
                with urllib.request.urlopen(self.WORLD_URL + "/health", timeout=8) as r:
                    h = json.loads(r.read().decode("utf-8"))
                created = float(h.get("created") or 0)
                if created > 0:
                    with self.lock:
                        self.set_kv("world_start", created)
                        self.set_kv("world_season_no", int(h.get("season_no") or 0))
                        self.db.commit()
                    return
            except Exception:
                pass
            time.sleep(600)

    def _timeline(self, now=None):
        """Called with the lock held, before each step of the ladder."""
        now = now or time.time()
        start, opened = self.kv("world_start"), self.kv("ladder_start")
        if start and opened and self.kv("timeline") != start:
            gap = float(opened) - float(start)
            if gap > 60 and self.kv("sim_time") is not None:
                # the ladder opened earlier than it thought: play out the hours that were missing
                self.set_kv("ladder_start", float(start))
                self.set_kv("sim_time", float(self.kv("sim_time")) - gap)
                self.sim.live, self.sim.busy, self.sim.sessions, self.sim.ready = [], set(), {}, {}
            self.set_kv("timeline", start)
            if self.kv("world_season_no") is not None and not self.kv("season_synced"):
                self.set_kv("season_no", int(self.kv("world_season_no")))
                self.set_kv("season_synced", 1)
        key = time.strftime("%Y-%m", time.gmtime(now))
        have = self.kv("season_key")
        if have is None:
            self.set_kv("season_key", key)
            self.set_kv("season_no", int(self.kv("season_no") or 0))
        elif key > have:
            # one act for every month that went by (the app may have been closed for more than one); a clock that
            # was set back into an earlier month changes nothing
            (y0, m0), (y1, m1) = [[int(x) for x in k.split("-")] for k in (have, key)]
            no = int(self.kv("season_no") or 0)
            for _ in range(min(36, (y1 - y0) * 12 + (m1 - m0))):
                no += 1
                pull = 1.0 if hard_act(no) else SOFT_PULL
                for b in self.sim.bots.values():
                    b["mmr"] = round(b["mmr"] + (dsim.START_MMR - b["mmr"]) * pull, 1)
                    self.sim.dirty.add(b["id"])
                p = self.player()
                if p and not p.get("placements_left"):
                    p["mmr"] = round(p["mmr"] + (dsim.START_MMR - p["mmr"]) * pull, 1)
                    self.set_kv("player", p)
            self.sim._rank = None
            self.set_kv("season_key", key)
            self.set_kv("season_no", no)
            self.sim.save()

    def season_view(self, now=None):
        now = now or time.time()
        key, no = self.kv("season_key") or time.strftime("%Y-%m", time.gmtime(now)), int(self.kv("season_no") or 0)
        y, m = [int(x) for x in key.split("-")]
        import calendar
        end = calendar.timegm((y + (m == 12), 1 if m == 12 else m + 1, 1, 0, 0, 0))
        return dict(key=key, number=no, name=season_name(key, no), end=end, days_left=max(0, int((end - now) // 86400)),
                    next_hard=hard_act(no + 1))

    def _check_reader(self):
        try:
            import gem  # noqa: F401  (the replay reader; loading it once also makes the first result faster)
            self.reader_status = "ok"
        except Exception as e:
            self.reader_status = "missing: %s" % e

    # ------------------------------------------------------------------ storage
    def kv(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_kv(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))
        self.db.commit()

    def player(self):
        return self.kv("player", None)

    def _make_roster(self):
        """The bot players. Made once; an older save (400 bots with a fixed MMR) is carried into the new ladder:
        what used to be a bot's MMR becomes its ceiling, and everyone starts again unranked at the same MMR."""
        have = self.db.execute("SELECT id, name, mmr, sim FROM bots ORDER BY id").fetchall()
        used = {r["name"] for r in have}
        rng = random.Random(570 + len(have))
        for r in have:
            if not r["sim"]:
                self.db.execute("UPDATE bots SET mmr=?, wins=0, losses=0, sim=? WHERE id=?",
                                (dsim.START_MMR, json.dumps(dsim.new_traits(random.Random(r["id"]), r["mmr"])), r["id"]))
        rows = []
        for i in range(len(have), ROSTER_SIZE):
            pot = min(6400, max(150, rng.gauss(2600, 1150)))
            role = 1 + i % 5
            name = make_name(rng, used, "gold")
            rows.append((i + 1, name, dsim.START_MMR, role, json.dumps(self._pool(rng, role)), rng.choice(HABITS),
                         json.dumps(dsim.new_traits(rng, pot))))
        self.db.executemany("INSERT INTO bots (id,name,mmr,role,pool,habit,sim) VALUES (?,?,?,?,?,?,?)", rows)
        if self.kv("placement_head") is None:
            # once (13 Dec 2026): a ladder whose bots have not played yet gets the same head start as a new one
            if self.kv("sim_time") is not None and not self.db.execute("SELECT 1 FROM bots WHERE wins+losses>0 LIMIT 1").fetchone():
                back = float(self.kv("sim_time")) - PLACEMENT_HEAD * 3600
                self.set_kv("sim_time", back)
                self.set_kv("ladder_start", back)
            self.set_kv("placement_head", 1)
        if self.kv("sim_time") is None:
            # the ladder opened when you first played here (or now)
            first = self.db.execute("SELECT MIN(ts) FROM matches").fetchone()[0]
            # a brand-new ladder opens with its placements already played: everyone sat down PLACEMENT_HEAD hours ago
            opened = float(first or time.time() - PLACEMENT_HEAD * 3600)
            self.set_kv("ladder_start", opened)
            self.set_kv("sim_time", opened)
        self.db.commit()

    @staticmethod
    def _pool(rng, role):
        """A bot's heroes, most played first. Small on purpose: two to four, like most people's ranked pool."""
        good = [h for h, d in HEROES.items() if d["pos"][role - 1] >= 40 and not d["weak"] and h not in setup.BLOCKED_HEROES]
        rng.shuffle(good)
        return good[:rng.choice((2, 3, 3, 4))]

    # ------------------------------------------------------------------ profile
    def onboard(self, name, start):
        if not isinstance(start, str) or start not in START:
            raise ValueError("Pick how much Dota you have played.")
        name = (str(name or "").strip() or "Player")[:24]
        p = self.player() or {}
        p.update(name=name, start=start, mmr=float(START[start]), games=0, wins=0, losses=0, placements_left=PLACEMENTS, streak=0, peak=None,
                 role=p.get("role", 2))
        self.set_kv("player", p)
        return self.view()

    def set_role(self, role):
        p = self.player()
        if not p:
            raise ValueError("Set up your Dota profile first.")
        if role not in ROLES:
            raise ValueError("Unknown role.")
        p["role"] = role
        self.set_kv("player", p)
        return self.view()

    # ------------------------------------------------------------------ Dota on this PC
    def find_dota(self):
        if not self.dota_root or not os.path.isdir(self.dota_root):
            self.dota_root = setup.find_dota(self.kv("dota_path", "") or "")
        return self.dota_root

    def dota_status(self):
        root = self.find_dota()
        if not root:
            return dict(found=False)
        p = setup.paths(root)
        return dict(found=True, path=root, script=setup.installed_version(p), script_wanted=SCRIPT_VERSION, reader=self.reader_status,
                    replays=os.path.isdir(os.path.join(p["game"], "replays")))

    # ------------------------------------------------------------------ matchmaking
    def _bots_near(self, mmr, role, n, exclude, rng):
        rows = [b for b in self.sim.bots.values() if b["role"] == role and b["id"] not in exclude and b["id"] not in self.sim.busy]
        rows.sort(key=lambda b: abs(b["mmr"] - mmr))
        rows = rows[:12 + n]
        rng.shuffle(rows)
        rows.sort(key=lambda b: abs(b["mmr"] - mmr) // 150)
        return rows[:n]

    def find_match(self, fixed=None):
        with self.lock:
            p = self.player()
            if not p:
                raise ValueError("Set up your Dota profile first.")
            if self.current and self.current["phase"] in ("found", "launching", "playing"):
                return self.current_view()
            if not self.find_dota():
                raise ValueError("Dota 2 was not found on this PC.")
            rng = random.Random()
            if fixed is None and (self.cups.current() or {}).get("done") is False:
                raise ValueError("You're in a cup. Play your cup game from the Tournaments page, or leave the cup.")
            party = [self.sim.bots[i] for i in (fixed["team"] if fixed else self.social.hold()) if i in self.sim.bots]
            foes = [self.sim.bots[i] for i in fixed["enemy"] if i in self.sim.bots] if fixed else []
            in_party = set(self.social.hold())
            mmr = (p["mmr"] + sum(b["mmr"] for b in party)) / (1 + len(party))          # a party is matched on its average
            used, heroes = {b["id"] for b in party + foes}, set()
            team, enemy = [], []
            my_role = p.get("role", 2)
            seats = {}                                   # role -> party member: their own role if it is free, else the next free one
            for b in party:
                free = [x for x in sorted(ROLES) if x != my_role and x not in seats]
                seats[b["role"] if b["role"] in free else free[0]] = b
            eseats = {}
            for b in foes:
                free = [x for x in sorted(ROLES) if x not in eseats]
                eseats[b["role"] if b["role"] in free else free[0]] = b

            def pick(role, side):
                b = seats.get(role) if side is team else eseats.get(role)
                b = b or self._bots_near(mmr + rng.gauss(0, 120), role, 1, used, rng)[0]
                used.add(b["id"])
                side.append(dict(id=b["id"], name=b["name"], mmr=b["mmr"], ranked=self.sim.is_ranked(b), role=role, hero=None,
                                 habit=b["habit"], skill=round(lobby_skill(b["mmr"], self.sim.play_skill(b), rng)), party=side is team and b["id"] in in_party,
                                 _pool=list(b["pool"])))
            for role in sorted(ROLES):
                if role != p.get("role", 2):
                    pick(role, team)
            for role in sorted(ROLES):
                pick(role, enemy)
            # the draft (draft.py): each bot picks from its own pool (its signature about half the time), and the better
            # it is the more it picks for its team's line-up and against theirs; supports first, cores last
            picks = draft.draft([dict(role=x["role"], mmr=x["skill"], pool=x["_pool"]) for x in team],
                                [dict(role=x["role"], mmr=x["skill"], pool=x["_pool"]) for x in enemy],
                                rng, taken=heroes, blocked=setup.BLOCKED_HEROES)
            for side, key in ((team, "ours"), (enemy, "theirs")):
                for x in side:
                    pool = x.pop("_pool")
                    x["hero"] = picks.get((key, x["role"])) or next((h for h in pool if h not in heroes), None) or \
                        rng.choice([h for h, d in HEROES.items() if d["pos"][x["role"] - 1] >= 30 and not d["weak"] and h not in heroes and h not in setup.BLOCKED_HEROES])
                    heroes.add(x["hero"])
            avg_enemy = sum(b["mmr"] for b in enemy) / 5
            enemy_skill = sum(b["skill"] for b in enemy) / 5
            self.current = dict(phase="found", lineup_id="KL-" + secrets.token_hex(4), ts=time.time(), team=team, enemy=enemy,
                                my_role=p.get("role", 2), avg_team=(sum(b["mmr"] for b in team) + p["mmr"]) / 5, avg_enemy=avg_enemy,
                                difficulty=lobby_difficulty(enemy_skill), placement=p.get("placements_left", 0) > 0 and not fixed,
                                cup=fixed.get("cup") if fixed else None, tmatch=fixed.get("tmatch") if fixed else None)
            self.social.on_found()
            return self.current_view()

    def cancel(self, force=False):
        with self.lock:
            c = self.current
            if c and c["phase"] == "playing" and not force:
                raise ValueError("The game is running. Finish it in Dota; leaving counts as a loss.")
            self.current = None
            return None

    def void_match(self, mid):
        """Owner tool: call off one of your own Dota games. Your MMR, record and placement game go back; the game
        stays in the list marked called off. The bots keep what they got from it."""
        with self.lock:
            r = self.db.execute("SELECT * FROM matches WHERE id=?", (int(mid),)).fetchone()
            if not r or r["outcome"] not in ("win", "loss"):
                raise ValueError("That game has no result to call off.")
            p = self.player()
            lineup = json.loads(r["lineup"] or "{}")
            if not lineup.get("cup") and not lineup.get("tmatch"):
                p["mmr"] = round(float(p["mmr"]) - float(r["delta"] or 0), 1)
                p["games"] = max(0, int(p.get("games", 0)) - 1)
                k = "wins" if r["outcome"] == "win" else "losses"
                p[k] = max(0, int(p.get(k, 0)) - 1)
                if r["placement"]:
                    p["placements_left"] = min(PLACEMENTS, int(p.get("placements_left", 0)) + 1)
                p["streak"] = 0
                self.set_kv("player", p)
            self.db.execute("UPDATE matches SET status='void', outcome='void', delta=0, mmr_after=mmr_before, reason='Called off' WHERE id=?", (int(mid),))
            self.db.commit()
            return dict(ok=True, mmr=p["mmr"], placements_left=p.get("placements_left", 0))

    def dismiss(self):
        with self.lock:
            if self.current and self.current["phase"] in ("done", "void"):
                self.current = None
            return self.current_view()

    # ------------------------------------------------------------------ starting a game
    def start_gsi(self):
        if self.gsi is None:
            token = self.kv("gsi_token") or setup.new_token()
            self.set_kv("gsi_token", token)
            err = None
            for port in range(GSI_PORT, GSI_PORT + 6):          # the next port up if something (even this app) holds the first
                try:
                    self.gsi = watch.GsiServer(port, token).start()
                    break
                except OSError as e:
                    err = e
            if self.gsi is None:
                raise ValueError("Could not open a port for Dota's live stats: %s" % err)
        return self.gsi

    def launch(self, open_dota=True):
        with self.lock:
            c = self.current
            if not c or c["phase"] not in ("found", "launching"):
                raise ValueError("Find a match first.")
            root = self.find_dota()
            if not root:
                raise ValueError("Dota 2 was not found on this PC.")
            g = self.start_gsi()
            g.reset()
            p = setup.paths(root)
            installed = setup.install_script(p)
            setup.write_gsi_config(p, g.port, g.token)
            # Open Hyper AI gives roles by seat. You sit in the first seat and take your own role; the bot whose seat
            # had it plays the role your seat came with. Heroes are listed by role, names by seat.
            mine = int(c.get("my_role") or 2)
            by_role = {int(b["role"]): b for b in c["team"]}
            heroes_by_role = [by_role[r]["hero"] if r in by_role else "Random" for r in range(1, 6)]
            seat_roles = [(1 if s == mine else s) for s in range(2, 6)]
            names_by_seat = [by_role[r]["name"] for r in seat_roles if r in by_role]
            if len(names_by_seat) != len(c["team"]):
                names_by_seat = [b["name"] for b in c["team"]]
            setup.write_lineup(p, c["lineup_id"], names_by_seat, [b["name"] for b in c["enemy"]],
                               heroes_by_role, [b["hero"] for b in c["enemy"]], human_role=mine,
                               skill=dict([(b["hero"], b.get("skill", b["mmr"])) for b in c["team"] + c["enemy"]],
                                          radiant=sum(b.get("skill", b["mmr"]) for b in c["team"]) / 4.0,
                                          dire=sum(b.get("skill", b["mmr"]) for b in c["enemy"]) / 5.0),
                               knobs=setup.app_knobs(tune.knobs(self.kv("learned", {}))), engine=setup.APP_ENGINE,
                               traits=dict((b["hero"], bot_traits(b["id"], b.get("habit"), b.get("skill", b["mmr"]))) for b in c["team"] + c["enemy"]),
                               seats=lineup_seats(c))
            c["match"] = watch.Match(c["lineup_id"], "radiant", os.path.join(p["game"], "replays"), started_after=time.time() - 5,
                                     expected_heroes={"radiant": [b["hero"] for b in c["team"]], "dire": [b["hero"] for b in c["enemy"]]},
                                     gsi=g)
            c["phase"], c["launched"], c["installed"] = "launching", time.time(), installed
            if open_dota:
                try:
                    os.startfile(setup.launch_url())       # Windows: Steam starts Dota with live stats on
                except Exception:
                    pass
            self._start_poller()
            return self.current_view()

    def _start_poller(self):
        if self._poller and self._poller.is_alive():
            return

        def loop():
            while True:
                time.sleep(2)
                try:
                    with self.lock:
                        c = self.current
                        if not c or c["phase"] not in ("launching", "playing"):
                            return
                        self.poll()
                except Exception:
                    pass
        self._poller = threading.Thread(target=loop, daemon=True)
        self._poller.start()

    def poll(self):
        with self.lock:
            c = self.current
            if not c or c["phase"] not in ("launching", "playing"):
                return
            m = c["match"]
            st = m.step()
            if st == "running" or (self.gsi and self.gsi.seen_running):
                c["phase"] = "playing"
            if st in ("done", "void", "abandoned"):
                c["result_id"] = self._record(c, m)
                c["phase"] = "done" if st in ("done", "abandoned") else "void"
                c["reason"] = m.reason

    # ------------------------------------------------------------------ results
    def _my_stats(self, players, c):
        planned = {b["hero"] for b in c["team"]}
        rad = [x for x in players if x.get("team") == "radiant"]
        mine = [x for x in rad if x.get("name")] or [x for x in rad if x.get("hero") not in planned]
        return mine[0] if mine else {}

    def _record(self, c, m):
        p = self.player()
        r = m.result()
        status = r["status"]
        won = r["won"] if status == "done" else (False if status == "abandoned" else None)
        me = self._my_stats(r["players"], c)
        before = p["mmr"]
        if status == "done" and r.get("players"):
            try:        # the bots learn from what they did in this game (dota/tune.py)
                learned, _notes = tune.learn(self.kv("learned", {}), c["team"] + c["enemy"], r["players"], r.get("duration_s"))
                self.set_kv("learned", learned)
            except Exception:
                pass
        delta = 0.0
        placement = p.get("placements_left", 0) > 0 and not c.get("cup") and not c.get("tmatch")
        if won is not None and c.get("cup"):
            self.cups.on_result(won)                    # a cup game: nobody's MMR moves
        elif won is not None and c.get("tmatch"):
            self.teams.on_result(c, won)                # a team game: the team's rating moves, not ladder MMR
        elif won is not None:
            games = p.get("games", 0)
            k = 180 if placement else 50 if games < 20 else 30
            delta = round(k * ((1.0 if won else 0.0) - expected(c["avg_team"], c["avg_enemy"])), 1)
            p["mmr"] = max(0.0, before + delta)
            p["games"] = games + 1
            p["wins" if won else "losses"] = p.get("wins" if won else "losses", 0) + 1
            p["streak"] = (max(0, p.get("streak", 0)) + 1) if won else (min(0, p.get("streak", 0)) - 1)
            if placement:
                p["placements_left"] = p["placements_left"] - 1
            if not p.get("placements_left"):
                p["peak"] = max(p.get("peak") or 0, p["mmr"])
            self.set_kv("player", p)
            # the bots in your game are rated on it too, like any other ladder game
            live = self.sim.bots
            self.sim.rate([live[b["id"]] for b in c["team"] if b["id"] in live], [live[b["id"]] for b in c["enemy"] if b["id"] in live],
                          won, time.time(), extra_r=[before], heroes={b["id"]: b["hero"] for b in c["team"] + c["enemy"]},
                          dur=r.get("duration_s"))
            self.sim.save()
            self.social.after_match([b["id"] for b in c["team"]], [b["id"] for b in c["enemy"]], won, me, hero_name(me.get("hero") or ""))
        outcome = "void" if won is None else ("win" if won else "loss")
        lineup = {k: c.get(k) for k in ("lineup_id", "team", "enemy", "my_role", "avg_team", "avg_enemy", "difficulty", "cup", "tmatch")}
        cur = self.db.execute("INSERT INTO matches (ts,status,outcome,mmr_before,mmr_after,delta,placement,duration,hero,role,lineup,result,reason) "
                              "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              (time.time(), status, outcome, before, p["mmr"], delta, int(placement), r.get("duration_s"),
                               me.get("hero") or (r.get("me") or {}).get("hero"), c["my_role"], json.dumps(lineup),
                               json.dumps(dict(players=r["players"], me=r.get("me"), replay=r.get("replay"), dota_version=r.get("dota_version"))),
                               r.get("reason") or ""))
        self.db.commit()
        return cur.lastrowid

    # ------------------------------------------------------------------ views
    def profile_view(self):
        p = self.player()
        if not p:
            return dict(onboarded=False)
        ranked = not p.get("placements_left")
        key, name, stars = medal_of(p["mmr"])
        rank = 1 + sum(1 for b in self.sim.standings() if b["mmr"] > p["mmr"]) if ranked else None
        return dict(onboarded=True, rank=rank, ranked_players=len(self.sim.standings()) + (1 if ranked else 0), name=p["name"], ranked=ranked, mmr=round(p["mmr"]) if ranked else None,
                    medal=key if ranked else "uncalibrated", medal_name=medal_label(p["mmr"]) if ranked else "Uncalibrated",
                    stars=stars if ranked else 0, placements_left=p.get("placements_left", 0), placements_total=PLACEMENTS,
                    wins=p.get("wins", 0), losses=p.get("losses", 0), streak=p.get("streak", 0),
                    peak=round(p["peak"]) if p.get("peak") else None, role=p.get("role", 2), role_name=ROLES[p.get("role", 2)])

    def _side_view(self, side):
        return [dict(id=b["id"], name=b["name"], medal=medal_label(b["mmr"]) if b.get("ranked", True) else "Uncalibrated",
                     medal_key=medal_of(b["mmr"])[0] if b.get("ranked", True) else "uncalibrated", role=b["role"],
                     role_name=ROLES[b["role"]], hero=b["hero"], hero_name=hero_name(b["hero"]), habit=b["habit"], party=bool(b.get("party"))) for b in side]

    def current_view(self):
        c = self.current
        if not c:
            return None
        out = dict(phase=c["phase"], lineup_id=c["lineup_id"], team=self._side_view(c["team"]), enemy=self._side_view(c["enemy"]),
                   my_role=c["my_role"], my_role_name=ROLES[c["my_role"]], difficulty=c["difficulty"], placement=c["placement"],
                   cup=c.get("cup"), tmatch=c.get("tmatch"), avg_enemy=medal_label(c["avg_enemy"]), result_id=c.get("result_id"), reason=c.get("reason", ""),
                   installed=c.get("installed"))
        if self.gsi and c["phase"] in ("launching", "playing"):
            with self.gsi.lock:
                out["live"] = dict(state=self.gsi.state, me=dict(self.gsi.player), seen=self.gsi.last_at > 0,
                                   clock=((self.gsi.last or {}).get("map") or {}).get("clock_time"))
        return out

    def matches(self, limit=30):
        rows = self.db.execute("SELECT id,ts,status,outcome,delta,placement,duration,hero,role,mmr_after,(lineup LIKE '%\"cup\": {%') AS cup, (lineup LIKE '%\"tmatch\": {%') AS tmatch FROM matches ORDER BY id DESC LIMIT ?",
                               (limit,)).fetchall()
        return [dict(r, hero_name=hero_name(r["hero"]), role_name=ROLES.get(r["role"], "")) for r in rows]

    def match(self, mid):
        r = self.db.execute("SELECT * FROM matches WHERE id=?", (int(mid),)).fetchone()
        if not r:
            return None
        lineup, res = json.loads(r["lineup"]), json.loads(r["result"])
        names = {}
        for b in lineup["team"]:
            names[("radiant", b["hero"])] = (b["name"], medal_label(b["mmr"]) if b.get("ranked", True) else "Uncalibrated", b["id"])
        for b in lineup["enemy"]:
            names[("dire", b["hero"])] = (b["name"], medal_label(b["mmr"]) if b.get("ranked", True) else "Uncalibrated", b["id"])
        p = self.player() or {}
        players = []
        for x in res.get("players") or []:
            nm, md, bid = names.get((x.get("team"), x.get("hero")), (None, None, None))
            mine = x.get("hero") == r["hero"] and x.get("team") == "radiant"
            players.append(dict(x, hero_name=hero_name(x.get("hero")), player=(p.get("name") if mine else nm) or x.get("name") or "Bot",
                                medal=md, me=mine, bot_id=None if mine else bid))
        return dict(id=r["id"], ts=r["ts"], status=r["status"], outcome=r["outcome"], delta=r["delta"], placement=bool(r["placement"]),
                    mmr_before=r["mmr_before"], mmr_after=r["mmr_after"], duration=r["duration"], hero=r["hero"], hero_name=hero_name(r["hero"]),
                    role_name=ROLES.get(r["role"], ""), reason=r["reason"], players=players, difficulty=lineup.get("difficulty"),
                    replay=res.get("replay"), medal_after=medal_label(r["mmr_after"]), cup=lineup.get("cup"), tmatch=lineup.get("tmatch"))

    def view(self):
        return dict(social=dict(unread=self.social.unread(), party=len(self.social.party), max_party=self.social.MAX_PARTY,
                                party_names=[self.sim.bots[i]["name"] for i in self.social.party if i in self.sim.bots]), profile=self.profile_view(), dota=self.dota_status(), current=self.current_view(), recent=self.matches(10),
                    roles=ROLES, start_options=[["new", "Brand new to Dota"], ["some", "Played a little"], ["experienced", "Played a lot"]])

    # ------------------------------------------------------------------ the ladder pages
    def _row(self, b, rank=None):
        ranked = self.sim.is_ranked(b)
        return dict(id=b["id"], name=b["name"], rank=rank, ranked=ranked, mmr=round(b["mmr"]) if ranked else None,
                    medal=medal_label(b["mmr"]) if ranked else "Uncalibrated", medal_key=medal_of(b["mmr"])[0] if ranked else "uncalibrated",
                    role=b["role"], role_name=ROLES[b["role"]], wins=b["wins"], losses=b["losses"], streak=b["streak"], region=b["region"],
                    in_game=b["id"] in self.sim.busy, online=b["id"] in self.sim.sessions)

    def ladder_view(self, page=0, per=50, medal=None, q=None, region=None):
        """Everyone who has finished placements, best first, with you slotted in. page -1 = the page you are on."""
        with self.lock:
            p = self.player()
            rows = [self._row(b) for b in self.sim.standings()]
            if p and not p.get("placements_left"):
                key = medal_of(p["mmr"])[0]
                me = dict(id=0, name=p["name"], ranked=True, mmr=round(p["mmr"]), medal=medal_label(p["mmr"]), medal_key=key,
                          role=p.get("role", 2), role_name=ROLES[p.get("role", 2)], wins=p.get("wins", 0), losses=p.get("losses", 0),
                          streak=p.get("streak", 0), region=p.get("region", "NA"), me=True, in_game=False, online=True)
                i = sum(1 for r in rows if r["mmr"] > me["mmr"])
                rows.insert(i, me)
            for i, r in enumerate(rows):
                r["rank"] = i + 1
            counts = {}
            for r in rows:
                counts[r["medal_key"]] = counts.get(r["medal_key"], 0) + 1
            total_all = len(rows)
            if region:
                rows = [r for r in rows if r["region"] == region]
            if medal == "uncalibrated":
                rows = sorted((self._row(b) for b in self.sim.bots.values() if not self.sim.is_ranked(b) and (not region or b["region"] == region)),
                              key=lambda r: (-(r["wins"] + r["losses"]), r["name"].lower()))
            elif medal:
                rows = [r for r in rows if r["medal_key"] == medal]
            if q:
                rows = [r for r in rows if str(q).lower() in r["name"].lower()]
            page = int(page)
            if page < 0:
                mine = next((i for i, r in enumerate(rows) if r.get("me")), 0)
                page = mine // per
            return dict(rows=rows[page * per:(page + 1) * per], total=len(rows), page=page, per=per, ranked=total_all,
                        uncalibrated=sum(1 for b in self.sim.bots.values() if not self.sim.is_ranked(b)),
                        medals=[dict(key=k, name=n, floor=lo, count=counts.get(k, 0)) for k, n, lo in MEDALS],
                        playing=len(self.sim.live) * 10, online=len(self.sim.sessions), opened=self.kv("ladder_start"),
                        season=self.season_view())

    def bot_view(self, bid):
        with self.lock:
            b = self.sim.bots.get(int(bid))
            if not b:
                return None
            ranked = self.sim.is_ranked(b)
            rank = 1 + sum(1 for x in self.sim.standings() if x["mmr"] > b["mmr"]) if ranked else None
            out = self._row(b, rank)
            vs = self.db.execute("SELECT id, ts, outcome, lineup FROM matches WHERE lineup LIKE ? ORDER BY id DESC LIMIT 20",
                                 ('%"id": ' + str(b["id"]) + ',%',)).fetchall()
            with_you = []
            for m in vs:
                lu = json.loads(m["lineup"])
                side = "team" if any(x["id"] == b["id"] for x in lu["team"]) else "enemy" if any(x["id"] == b["id"] for x in lu["enemy"]) else None
                if side:
                    with_you.append(dict(id=m["id"], ts=m["ts"], outcome=m["outcome"], side=side))
            fr = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (b["id"],)).fetchone()
            out.update(friend=fr["state"] if fr else None, state=self.social.state_of(b["id"]), habit=b["habit"], heroes=[dict(hero=h, hero_name=hero_name(h)) for h in b["pool"]],
                       peak=round(b["peak"]) if ranked and b["peak"] else None, peak_medal=medal_label(b["peak"]) if ranked and b["peak"] else None,
                       recent=[dict(ts=x[0], won=bool(x[1]), delta=x[2] if ranked else None, hero=x[3], hero_name=hero_name(x[3]), dur=x[4])
                               for x in b["recent"]], with_you=with_you)
            return out

    def stats_view(self):
        """Your own numbers, from the replays of the games you played here."""
        rows = self.db.execute("SELECT id, ts, outcome, duration, hero, role, result, mmr_after, placement FROM matches "
                               "WHERE outcome IN ('win','loss') ORDER BY id").fetchall()
        heroes, roles, tot, curve = {}, {}, dict(games=0, wins=0, k=0, d=0, a=0, gpm=0, lh10=0, n=0, n10=0, dur=0), []
        for r in rows:
            res = json.loads(r["result"] or "{}")
            me = next((x for x in res.get("players") or [] if x.get("team") == "radiant" and x.get("hero") == r["hero"]), None) or {}
            won = r["outcome"] == "win"
            tot["games"] += 1
            tot["wins"] += won
            tot["dur"] += r["duration"] or 0
            if me:
                tot["n"] += 1
                for k in ("k", "d", "a", "gpm"):
                    tot[k] += me.get(k) or 0
                if me.get("lh10") is not None:
                    tot["n10"] += 1
                    tot["lh10"] += me["lh10"]
            for key, table, label in ((r["hero"], heroes, hero_name(r["hero"])), (r["role"], roles, ROLES.get(r["role"], "?"))):
                t = table.setdefault(key, dict(name=label, games=0, wins=0, k=0, d=0, a=0))
                t["games"] += 1
                t["wins"] += won
                for k in ("k", "d", "a"):
                    t[k] += me.get(k) or 0
            if not r["placement"]:
                curve.append([r["ts"], round(r["mmr_after"])])
        n, n10, g = max(1, tot["n"]), max(1, tot["n10"]), max(1, tot["games"])
        return dict(games=tot["games"], wins=tot["wins"], losses=tot["games"] - tot["wins"],
                    avg=dict(k=round(tot["k"] / n, 1), d=round(tot["d"] / n, 1), a=round(tot["a"] / n, 1), gpm=round(tot["gpm"] / n),
                             lh10=round(tot["lh10"] / n10, 1) if tot["n10"] else None, dur=round(tot["dur"] / g)),
                    heroes=sorted(heroes.values(), key=lambda t: -t["games"]), roles=sorted(roles.values(), key=lambda t: -t["games"]),
                    curve=curve, profile=self.profile_view())

    # ------------------------------------------------------------------ chat, friends, party (dota/social.py)
    def social_do(self, what, **a):
        with self.lock:
            S = self.social
            if what == "say":
                S.say(a.get("channel") or "general", a.get("text"))
            elif what == "seen":
                S.mark_seen(a.get("channel") or "general")
            elif what == "request":
                S.request(a.get("id"))
            elif what in ("accept", "decline"):
                S.answer(a.get("id"), what == "accept")
            elif what == "remove":
                S.remove(a.get("id"))
            elif what == "invite":
                S.invite(a.get("id"))
            elif what == "kick":
                S.kick(a.get("id"))
            elif what == "leave":
                for i in list(S.party):
                    S.kick(i)
            elif what == "smart":                          # smart whisper replies on or off (whisper.py)
                S.set_smart(str(a.get("text") or "") == "on")
            else:
                raise ValueError("Unknown action.")
            return self.social_view(a.get("channel"))

    def social_view(self, channel=None, after=0):
        with self.lock:
            S = self.social
            S.tick()
            out = dict(S.friends_view(), threads=S.threads(), unread=S.unread(), online=len(self.sim.sessions), me=(self.player() or {}).get("name"), smart=S.smart_on())
            if channel:
                out["channel"] = channel
                out["messages"] = S.chat_view(channel, after)
            return out

    def tuning_view(self):
        with self.lock:
            return dict(bands=tune.view(self.kv("learned", {})), script=SCRIPT_VERSION)

    def learn_view(self):
        from . import learn
        with self.lock:
            out = learn.view(self.stats_view(), self.profile_view())
            try:        # your own links (a personal guide, notes): my_links.json next to the app folder, never shipped
                from ..core import app_root
                links = json.load(open(os.path.join(app_root(), "my_links.json"), encoding="utf-8"))
                out["links"] = [dict(title=str(x["title"])[:80], url=str(x["url"])) for x in links if str(x.get("url", "")).startswith("https://")][:6]
            except Exception:
                out["links"] = []
            return out
