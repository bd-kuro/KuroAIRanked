"""Dota teams: Team Ranked, Challengers and the Pro League.

  Team Ranked   A ranked ladder for five-player teams, open to anyone. The ladder's bots play it in a few hundred
                teams of similar skill; you can join one near your level or found your own. Every team has its own
                team MMR, five placement games and a medal, like the solo ladder. Bot teams' games are worked out in
                the background, an hour at a time; yours are real games you play (team queue).
  Challengers   32 teams. Nobody starts in it: it forms at the end of the first act (once Team Ranked has run at
                least a week) from the top 32 of Team Ranked. After that, at every act's end the top 4 of Team
                Ranked move up and the bottom 4 of Challengers drop back.
  Pro League    16 teams. It forms after one full act of Challengers, from Challengers' top 16 (Team Ranked's top 16
                refill Challengers). After that its bottom 4 and Challengers' top 4 swap at every act's end.
  Leagues       Acts are the solo ladder's: calendar months, UTC. Challengers and the Pro League play two matches a
                week for points (3 a win); points start again every act. A league match of yours that you don't
                play before the week ends is played by your stand-in.
  Orgs          An org signs a team the first time it makes Challengers or the Pro League.
  The scene     (13 Dec 2026) Everything below is decided from the teams' own results (tmatches), never from dice alone:
                - every league week ends with a line on who leads Challengers and the Pro League;
                - a Team Ranked bot team that went BENCH_RATE or worse over a week of BENCH_GAMES+ games benches its
                  lowest-MMR player for a free agent in that role with a higher MMR (at most BENCH_MAX a week);
                - a Team Ranked team that won DISBAND_RATE or less of DISBAND_GAMES+ games this act, or played none in
                  two weeks, disbands (at most DISBAND_MAX a week), and a new team forms from free agents in its region;
                - at an act's end (the transfer window) org teams that finished in the bottom half of Challengers or the
                  Pro League replace their lowest-MMR player with the best player in that role from the tier below
                  (Pro League from Challengers teams, Challengers from Team Ranked teams): a player moves up only from
                  a team one tier down, so nobody reaches a league without a team that earned it.
  Tryouts       If you climb (TRYOUT_RISE solo MMR in a week), your Team Ranked team is in the top 32, or your team beats
                teams 150+ MMR above it, a top-32 Team Ranked team whose player in your role is below your MMR asks you
                to try out (Teams page; also in the inbox). A tryout is TRYOUT_DAYS days on their roster: play
                TRYOUT_GAMES team games and win half to stay. Tryouts only ever come from Team Ranked teams.

To qualify, a team needs its placements done and QUALIFY_GAMES team games in the act. All of it is on this PC.
Team games never move ladder MMR. Old saves (twelve orgs with T1/T2 rosters, before 13 Dec 2026) are rebuilt once
into this structure, with nobody in Challengers or the Pro League (VERSION)."""

import calendar
import json
import random
import time

from ..core import SOFT_PULL, hard_act, season_name
from ..sim import HOUR_CURVE
from . import sim as dsim

VERSION = 2                       # 1: orgs with T1/T2 rosters and open teams; 2: Team Ranked -> Challengers -> Pro League
TEAM_COUNT = 320                  # bot teams in Team Ranked
CHAL_SIZE, PRO_SIZE, MOVERS = 32, 16, 4
TEAM_PLACEMENTS = 5               # team games before a team has a medal
QUALIFY_GAMES = 5                 # team games in the act a Team Ranked team needs to move up
FIRST_ACT_DAYS = 7                # Team Ranked must have run this long before an act's end can form Challengers
CATCHUP = 10 * 86400              # bot teams' games are worked out for at most this much time the app was closed
JOIN_GAP = 900                    # a team takes a ranked player whose MMR is within this of its players' average
HOUR, WEEK = 3600, 7 * 86400
BENCH_GAMES, BENCH_RATE, BENCH_MAX = 8, 0.25, 4
DISBAND_GAMES, DISBAND_RATE, DISBAND_MAX, IDLE_DAYS = 15, 0.2, 2, 14
TRANSFERS_MAX = 4
TRYOUT_RISE, TRYOUT_DAYS, TRYOUT_GAMES, TRYOUT_GAP = 300, 5, 3, 150
OFFER_DAYS, DECLINE_DAYS = 4, 7
NEWS_MAX = 80
ROLE_NAME = {1: "carry", 2: "mid", 3: "offlane", 4: "soft support", 5: "hard support"}
TIER_NAME = {"ranked": "Team Ranked", "chal": "Challengers", "pro": "Pro League"}
IN_TIER = {"ranked": "Team Ranked", "chal": "Challengers", "pro": "the Pro League"}
ORGS = ["Kestrel", "Northwind", "Black Lantern", "Vanta", "Paper Tigers", "Halcyon", "Ironclad", "Saffron", "Nightjar", "Meridian",
        "Cold Harbor", "Longshot", "Fifth Roshan", "Smoke Break", "Last Pick", "Courier Snipers", "Red Meridian", "Obsidian", "Blue Hour",
        "Lowground", "Highground", "Sunken Lotus", "Grey Fox", "Ember Tide", "Wolfpack", "Stormcrow", "Glass Cannon", "Old Guard",
        "Second Wind", "Starling", "Riverbend", "Tidecaller", "Quiet Storm", "North Star", "Ninth Wave", "Copperhead", "Silverline",
        "Afterglow", "Driftwood", "Polar", "Rook", "Arcadia", "Lynx", "Monsoon", "Crossroads", "Basilisk", "Undertow", "Kingsguard"]
ADJ = ["Iron", "Pale", "Burning", "Silent", "Crimson", "Hollow", "Gilded", "Feral", "Midnight", "Broken", "Ashen", "Wild", "Northern",
       "Lucky", "Sleepless", "Velvet", "Salty", "Tilted", "Frozen", "Rusty", "Golden", "Lost", "Angry", "Quiet", "Hungry", "Electric",
       "Lazy", "Shadow", "Neon", "Bitter", "Cursed", "Last"]
NOUN = ["Lotus", "Couriers", "Wards", "Roshan Club", "Fountain", "Smoke", "Outpost", "Ancients", "Creep Wave", "Rapier", "Tormentors",
        "Buyback", "Runes", "Aegis", "Lanterns", "Stack", "Gankers", "Treants", "Jungle", "Bounty", "Ravens", "Pull Camp", "Midlane",
        "Tangoes"]


def month_key(ts):
    return time.strftime("%Y-%m", time.gmtime(ts))


def _ym(key):
    y, m = key.split("-")
    return int(y), int(m)


def act_end(key):
    """When the act (a calendar month, UTC) named by key ends."""
    y, m = _ym(key)
    return float(calendar.timegm((y + (m == 12), 1 if m == 12 else m + 1, 1, 0, 0, 0)))


def act_start(key):
    y, m = _ym(key)
    return float(calendar.timegm((y, m, 1, 0, 0, 0)))


def months_between(a, b):
    (y0, m0), (y1, m1) = _ym(a), _ym(b)
    return (y1 - y0) * 12 + (m1 - m0)


def next_monday(ts):
    """Monday 00:00 UTC after ts: league weeks turn over then."""
    day = int(ts // 86400)
    return float((day - (day + 3) % 7 + 7) * 86400)        # day 0 (1 Jan 1970) was a Thursday


def tag_of(name):
    words = [w for w in name.replace("'", "").split() if w]
    tag = "".join(w[0] for w in words).upper()
    if len(tag) < 3 and words:
        tag += words[-1][1:1 + 3 - len(tag)].upper()
    return tag[:4]


class Teams:
    def __init__(self, ladder):
        self.L = ladder
        self.db = ladder.db
        self.rng = random.Random()
        if int(self.L.kv("teams_version") or 1) < VERSION:
            self._migrate()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS teams (id INTEGER PRIMARY KEY, name TEXT, tag TEXT, tier TEXT, org TEXT DEFAULT '', roster TEXT,
                mmr REAL, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, act_games INTEGER DEFAULT 0, peak REAL DEFAULT 0,
                pts INTEGER DEFAULT 0, played INTEGER DEFAULT 0, lw INTEGER DEFAULT 0, ll INTEGER DEFAULT 0,
                activity REAL DEFAULT 2, tz INTEGER DEFAULT 0, region TEXT DEFAULT '', founded INTEGER DEFAULT 0, since REAL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS tmatches (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, a INTEGER, b INTEGER, winner INTEGER,
                tier TEXT, week INTEGER, mine INTEGER DEFAULT 0, da REAL DEFAULT 0, db REAL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS tmatches_a ON tmatches(a);
            CREATE INDEX IF NOT EXISTS tmatches_b ON tmatches(b);
        """)
        if "db" not in [r[1] for r in self.db.execute("PRAGMA table_info(tmatches)")]:
            self.db.execute("ALTER TABLE tmatches ADD COLUMN db REAL DEFAULT 0")
        if not self.db.execute("SELECT 1 FROM teams LIMIT 1").fetchone():
            self._create()
        self.L.set_kv("teams_version", VERSION)

    # ------------------------------------------------------------------ an old save
    def _migrate(self):
        """Once per save: the old structure (orgs with T1 main rosters and T2 academies, independent T2 teams, open
        teams, 8-week seasons, offers from your solo rank) is dropped and rebuilt as Team Ranked only. Nobody is in
        Challengers or the Pro League: they form at act ends from here on. Your team games in the match list stay."""
        self.db.executescript("DROP TABLE IF EXISTS teams; DROP TABLE IF EXISTS tmatches;")
        for k in ("my_team", "fixtures", "team_offers", "team_scouted", "team_season", "team_champions", "team_clock", "team_tiers",
                  "team_sched", "team_news", "team_moves"):
            self.db.execute("DELETE FROM kv WHERE k=?", (k,))
        self.db.commit()

    # ------------------------------------------------------------------ making the teams
    def _new_name(self, rng, used):
        while True:
            name = "%s %s" % (rng.choice(ADJ), rng.choice(NOUN))
            if name not in used:
                used.add(name)
                return name

    def _create(self):
        """A few hundred bot teams, by region: in each, a sample of every role sorted by how well they play, so the
        n-th carry, mid, offlaner and supports make a team of similar skill."""
        rng = random.Random(5757)
        sim, now = self.L.sim, time.time()
        pools = {}
        for b in sim.bots.values():
            pools.setdefault(b["region"], {r: [] for r in range(1, 6)})[b["role"]].append(b)
        rows, used, tid = [], set(), 1
        for region, share, _ in dsim.REGIONS:
            by_role = pools.get(region)
            if not by_role:
                continue
            n = min([int(round(TEAM_COUNT * share / 100.0))] + [len(by_role[r]) for r in range(1, 6)])
            picked = {}
            for r in range(1, 6):
                cand = sorted(by_role[r], key=lambda b: b["id"])
                picked[r] = sorted(rng.sample(cand, n), key=lambda b: sim.play_skill(b, now) + rng.gauss(0, 120))
            for k in range(n):
                five = [picked[r][k] for r in range(1, 6)]
                name = self._new_name(rng, used)
                rows.append((tid, name, tag_of(name), "ranked", "", json.dumps([b["id"] for b in five]),
                             round(sum(b["mmr"] for b in five) / 5.0, 1), round(dsim.clamp(rng.lognormvariate(0.95, 0.5), 0.4, 10.0), 2),
                             five[0]["tz"], region, now))
                tid += 1
        self.db.executemany("INSERT INTO teams (id,name,tag,tier,org,roster,mmr,activity,tz,region,since) VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.db.commit()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _row(r):
        t = dict(r)
        t["roster"] = json.loads(t["roster"])
        return t

    def team(self, tid):
        try:
            r = self.db.execute("SELECT * FROM teams WHERE id=?", (int(tid),)).fetchone()
        except (TypeError, ValueError):
            return None
        return self._row(r) if r else None

    def _tier(self, tier):
        return [self._row(r) for r in self.db.execute("SELECT * FROM teams WHERE tier=?", (tier,)).fetchall()]

    def mine(self):
        m = self.L.kv("my_team")
        return m if m and self.team(m["id"]) else None

    def skill(self, t, ts=None):
        """How well the five play together right now (hidden): the average of their playing levels."""
        bots, vals = self.L.sim.bots, []
        for i in t["roster"]:
            if i == 0:
                vals.append((self.L.player() or {}).get("mmr", dsim.START_MMR))
            elif i in bots:
                vals.append(self.L.sim.play_skill(bots[i], ts))
        return sum(vals) / max(1, len(vals))

    def mmr(self, t):
        """The players' own (solo) MMR, averaged: who a team takes on."""
        bots = self.L.sim.bots
        vals = [bots[i]["mmr"] for i in t["roster"] if i in bots]
        return sum(vals) / max(1, len(vals))

    @staticmethod
    def placed(t):
        return t["wins"] + t["losses"] >= TEAM_PLACEMENTS

    @staticmethod
    def league_order(teams):
        return sorted(teams, key=lambda t: (-t["pts"], -t["lw"], -t["mmr"], t["id"]))

    def ranked_order(self, teams=None):
        """Team Ranked standings: placed teams by team MMR."""
        teams = self._tier("ranked") if teams is None else teams
        return sorted((t for t in teams if self.placed(t)), key=lambda t: (-t["mmr"], t["id"]))

    def _news(self, text, mine=False, ts=None, kind="news"):
        news = self.L.kv("team_news") or []
        news.append(dict(ts=ts or time.time(), text=text, mine=bool(mine), kind=kind))
        self.L.set_kv("team_news", news[-NEWS_MAX:])
        if mine:
            hook = getattr(self.L, "inbox", None)          # the app's inbox (server.py sets it), so it shows on any page
            if hook:
                try:
                    hook(text, "dteams")
                except Exception:
                    pass

    def _ranked_result(self, a, b, a_won, ts, mine=0):
        """One Team Ranked game: both team MMRs move, like a solo game (big steps during placements). a, b: team
        dicts, updated in place; the caller writes them back."""
        e = dsim.expected(a["mmr"], b["mmr"])
        da = dsim.k_for(a["wins"] + a["losses"]) * ((1.0 if a_won else 0.0) - e)
        db = dsim.k_for(b["wins"] + b["losses"]) * ((0.0 if a_won else 1.0) - (1.0 - e))
        for t, won, d in ((a, a_won, da), (b, not a_won, db)):
            t["mmr"] = round(dsim.clamp(t["mmr"] + d, 0.0, dsim.MMR_MAX), 1)
            t["wins" if won else "losses"] += 1
            t["act_games"] += 1
            if self.placed(t):
                t["peak"] = max(t["peak"] or 0.0, t["mmr"])
        return (ts, a["id"], b["id"], a["id"] if a_won else b["id"], "ranked", -1, mine, round(da, 1), round(db, 1))

    def _write(self, teams):
        self.db.executemany("UPDATE teams SET mmr=?, wins=?, losses=?, act_games=?, peak=? WHERE id=?",
                            [(t["mmr"], t["wins"], t["losses"], t["act_games"], t["peak"], t["id"]) for t in teams])

    def _league_result(self, aid, bid, a_won, tier, ts, mine=0):
        for tid, won in ((aid, a_won), (bid, not a_won)):
            self.db.execute("UPDATE teams SET pts=pts+?, played=played+1, lw=lw+?, ll=ll+? WHERE id=?", (3 * int(won), int(won), int(not won), tid))
        self.db.execute("INSERT INTO tmatches (ts,a,b,winner,tier,week,mine,da) VALUES (?,?,?,?,?,?,?,0)",
                        (ts, aid, bid, aid if a_won else bid, tier, 1, mine))

    def _decide(self, aid, bid, ts):
        a, b = self.team(aid), self.team(bid)
        return bool(a and b) and self.rng.random() < dsim.expected(self.skill(a, ts), self.skill(b, ts))

    # ------------------------------------------------------------------ the clock
    def _clock(self, now):
        c = self.L.kv("team_clock")
        if c is None:
            # Team Ranked opens with the ladder, but never before this month: a new save (or one rebuilt from the old
            # structure) cannot cross an act's end while it catches up, so nobody starts in Challengers or Pro.
            opened = float(self.L.kv("ladder_start") or now)
            start = min(now, max(opened, act_start(month_key(now))))
            c = dict(t=start, act=month_key(start), open=start, wk=0)
            self._open_week(c, start)
            self.L.set_kv("team_clock", c)
        return c

    def tick(self, now=None):
        now = now or time.time()
        c = self._clock(now)
        if now - c["t"] < 60:
            return
        while c["t"] < now:
            bound = act_end(c["act"])
            seg = min(now, bound, c["week_end"])
            self._play(c["t"], seg, now)
            c["t"] = seg
            if seg >= bound:
                self._close_week(c)
                self._act_change(c, bound)
                c["act"] = month_key(bound)
                self._open_week(c, bound)
            elif seg >= c["week_end"]:
                self._close_week(c)
                self._week_scene(c)
                self._open_week(c, seg)
        self.L.set_kv("team_clock", c)
        self._tryouts(now)
        self.db.commit()

    def _play(self, t0, t1, now):
        """Everything between t0 and t1: league matches due, and Team Ranked games of the bot teams, an hour at a time
        (only for the last CATCHUP of a long time away)."""
        sched = self.L.kv("team_sched") or []
        due = [s for s in sched if s["ts"] <= t1]
        if due:
            for s in due:
                self._league_result(s["a"], s["b"], self._decide(s["a"], s["b"], s["ts"]), s["tier"], s["ts"])
            self.L.set_kv("team_sched", [s for s in sched if s["ts"] > t1])
        t0 = max(t0, now - CATCHUP)
        if t1 <= t0:
            return
        m = self.L.kv("my_team")
        teams = [t for t in self._tier("ranked") if not (m and m["id"] == t["id"])]
        rng, games, moved = self.rng, [], {}
        h = -int(-t0 // HOUR)                  # every hour that starts in [t0, t1)
        while h * HOUR < t1:
            ts, hour = h * HOUR, h % 24
            queue = []
            for t in teams:
                p = 0.85 if not self.placed(t) else t["activity"] / 24.0 * HOUR_CURVE[(hour + t["tz"]) % 24]
                if rng.random() < p:
                    queue.append(t)
            queue.sort(key=lambda t: t["mmr"] + rng.gauss(0, 80))
            i = 0
            while i + 1 < len(queue):
                a, b = queue[i], queue[i + 1]
                if abs(a["mmr"] - b["mmr"]) <= 700 or not (self.placed(a) and self.placed(b)):
                    at = ts + rng.uniform(0, HOUR * 0.9)
                    games.append(self._ranked_result(a, b, rng.random() < dsim.expected(self.skill(a, at), self.skill(b, at)), at))
                    moved[a["id"]], moved[b["id"]] = a, b
                    i += 2
                else:
                    i += 1
            h += 1
        if games:
            self._write(moved.values())
            self.db.executemany("INSERT INTO tmatches (ts,a,b,winner,tier,week,mine,da,db) VALUES (?,?,?,?,?,?,?,?,?)", games)

    # ------------------------------------------------------------------ league weeks
    def _open_week(self, c, ts):
        """A league week: two matches for every Challengers and Pro League team, paired by points (Swiss). Bot teams'
        matches are played at set times during the week; yours wait for you."""
        end = min(next_monday(ts), act_end(month_key(ts)))
        c.update(week_start=ts, week_end=end, wk=c.get("wk", 0) + 1)
        rng, m = self.rng, self.L.kv("my_team")
        sched, fixtures = [], []
        for tier in ("pro", "chal"):
            teams = self._tier(tier)
            if len(teams) < 2:
                continue
            order = sorted(teams, key=lambda t: (-t["pts"], -t["mmr"] + rng.gauss(0, 60)))
            for rnd in range(2):
                lst = order if rnd == 0 else order[1:] + order[:1]
                for i in range(0, len(lst) - 1, 2):
                    a, b = lst[i], lst[i + 1]
                    if m and m["id"] in (a["id"], b["id"]):
                        fixtures.append(dict(opp=b["id"] if a["id"] == m["id"] else a["id"], tier=tier, wk=c["wk"], done=False))
                        continue
                    sched.append(dict(a=a["id"], b=b["id"], tier=tier, ts=rng.uniform(ts, ts + (end - ts) * 0.95)))
        sched.sort(key=lambda s: s["ts"])
        self.L.set_kv("team_sched", sched)
        self.L.set_kv("fixtures", fixtures)

    def _close_week(self, c):
        """Matches still to play are played now; yours by your stand-in."""
        end = c["week_end"]
        for s in self.L.kv("team_sched") or []:
            self._league_result(s["a"], s["b"], self._decide(s["a"], s["b"], s["ts"]), s["tier"], s["ts"])
        m = self.mine()
        for f in self.L.kv("fixtures") or []:
            if not f["done"] and m and self.team(f["opp"]) and self.team(m["id"])["tier"] == f["tier"]:
                self._league_result(m["id"], f["opp"], self._decide(m["id"], f["opp"], end - 60), f["tier"], end - 60)
        self.L.set_kv("team_sched", [])
        self.L.set_kv("fixtures", [])

    # ------------------------------------------------------------------ the end of an act
    def _act_no(self, key):
        have, no = self.L.kv("season_key"), int(self.L.kv("season_no") or 0)
        return no - months_between(key, have) if have else no

    def _act_change(self, c, bound):
        """The act named c["act"] has ended: champions, then who moves between the tiers, then orgs sign the new
        arrivals, then points start again and team MMRs are pulled toward the start like solo MMRs."""
        key, nxt = c["act"], month_key(bound)
        tiers = self.L.kv("team_tiers") or {}
        everyone = [self._row(r) for r in self.db.execute("SELECT * FROM teams").fetchall()]
        pro = self.league_order([t for t in everyone if t["tier"] == "pro"])
        chal = self.league_order([t for t in everyone if t["tier"] == "chal"])
        ranked = [t for t in self.ranked_order([t for t in everyone if t["tier"] == "ranked"]) if t["act_games"] >= QUALIFY_GAMES]
        m = self.L.kv("my_team")
        mid = m["id"] if m else None
        name = season_name(key, self._act_no(key))
        champs = dict(act=key, name=name)
        if pro:
            champs["pro"] = pro[0]["name"]
        if chal:
            champs["chal"] = chal[0]["name"]
        if pro or chal:
            hist = self.L.kv("team_champions") or []
            hist.append(champs)
            self.L.set_kv("team_champions", hist[-20:])
        move = {}                                   # team id -> new tier
        if tiers.get("pro"):
            for t in pro[-MOVERS:]:
                move[t["id"]] = "chal"
            for t in chal[:MOVERS]:
                move[t["id"]] = "pro"
            for t in chal[MOVERS:][-MOVERS:]:
                move[t["id"]] = "ranked"
        elif tiers.get("chal") and tiers["chal"] <= key:
            for t in chal[:PRO_SIZE]:                # one full act of Challengers played: its top 16 form the Pro League
                move[t["id"]] = "pro"
            tiers["pro"] = nxt
        elif not tiers.get("chal") and bound - c["open"] >= FIRST_ACT_DAYS * 86400 and len(ranked) >= CHAL_SIZE:
            tiers["chal"] = nxt                      # the first time: the top 32 of Team Ranked form Challengers
        if tiers.get("chal"):                        # Team Ranked's best fill Challengers back up to 32
            room = CHAL_SIZE - sum(1 for t in everyone if move.get(t["id"], t["tier"]) == "chal")
            for t in ranked[:max(0, room)]:
                move[t["id"]] = "chal"
        news, signed = [], []
        if move:
            # orgs with no team in a league are free to sign; one whose team is back in Team Ranked lets it go
            held = {t["org"]: t for t in everyone if t["org"]}
            league = {t["org"] for t in everyone if t["org"] and move.get(t["id"], t["tier"]) in ("chal", "pro")}
            free = [o for o in ORGS if o not in league]
            self.rng.shuffle(free)
            free.sort(key=lambda o: o not in held, reverse=True)       # unheld orgs first (popped from the end)
            free.reverse()
            names = {t["name"] for t in everyone}
            for t in sorted(everyone, key=lambda t: (move.get(t["id"]) != "pro", -t["mmr"])):
                to = move.get(t["id"])
                if not to:
                    continue
                self.db.execute("UPDATE teams SET tier=?, since=? WHERE id=?", (to, bound, t["id"]))
                if to in ("chal", "pro") and not t["org"] and free:
                    org = free.pop()
                    old = held.get(org)
                    if old and old["id"] != t["id"]:
                        if old["id"] == mid:
                            self.db.execute("UPDATE teams SET org='' WHERE id=?", (old["id"],))
                            news.append(("%s let your team go." % org, True))
                        else:
                            fresh = self._new_name(self.rng, names)
                            self.db.execute("UPDATE teams SET org='', name=?, tag=? WHERE id=?", (fresh, tag_of(fresh), old["id"]))
                    if t["id"] == mid:              # your own team keeps its name; the org is its sponsor
                        self.db.execute("UPDATE teams SET org=? WHERE id=?", (org, t["id"]))
                        news.append(("%s signed your team, %s." % (org, t["name"]), True))
                    else:
                        self.db.execute("UPDATE teams SET org=?, name=?, tag=? WHERE id=?", (org, org, tag_of(org), t["id"]))
                    signed.append((t["name"], org))
                t["to"] = to
            moves = dict(act=key, name=name, formed=[], up_pro=[], down_pro=[], up_chal=[], down_chal=[], signed=signed)
            for t in everyone:
                to = t.get("to")
                if not to:
                    continue
                k = {("chal", "pro"): "up_pro", ("pro", "chal"): "down_pro", ("ranked", "chal"): "up_chal", ("chal", "ranked"): "down_chal"}[(t["tier"], to)]
                moves[k].append(t["name"])
                if t["id"] == mid:
                    news.append(({"up_pro": "Your team %s made the Pro League!", "down_pro": "Your team %s dropped to Challengers.",
                                  "up_chal": "Your team %s qualified for Challengers!", "down_chal": "Your team %s dropped back to Team Ranked."}[k] % t["name"], True))
            if tiers.get("chal") == nxt:
                moves["formed"].append("chal")
                news.append(("%s: Challengers has formed. The top %d of Team Ranked qualified." % (name, len(moves["up_chal"])), False))
            if tiers.get("pro") == nxt:
                moves["formed"].append("pro")
                news.append(("%s: the Pro League has formed from Challengers' top %d." % (name, len(moves["up_pro"])), False))
            if not moves["formed"]:
                news.append(("%s ended: %d up to the Pro League, %d up to Challengers." % (name, len(moves["up_pro"]), len(moves["up_chal"])), False))
            self.L.set_kv("team_moves", moves)
        self._transfer_window(bound, name, pro, chal, mid)
        no = self._act_no(nxt)
        pull = 1.0 if hard_act(no) else SOFT_PULL
        self.db.execute("UPDATE teams SET pts=0, played=0, lw=0, ll=0, act_games=0, mmr=ROUND(mmr+(?-mmr)*?, 1)", (dsim.START_MMR, pull))
        self.db.execute("DELETE FROM tmatches WHERE mine=0 AND ts<?", (bound - 45 * 86400,))
        self.L.set_kv("team_tiers", tiers)
        for text, mine in news:
            self._news(text, mine, bound, kind="act")

    # ------------------------------------------------------------------ the scene: weeks, rosters, the window
    def _used(self):
        used = set()
        for r in self.db.execute("SELECT roster FROM teams").fetchall():
            used.update(json.loads(r["roster"]))
        try:
            used.update(self.L.social.hold())
        except Exception:
            pass
        return used

    def _free(self, role, used, region=None):
        """Free agents in a role (on no team), best MMR first."""
        out = [b for b in self.L.sim.bots.values() if b["role"] == role and b["id"] not in used and (region is None or b.get("region") == region)]
        out.sort(key=lambda b: -b["mmr"])
        return out

    def _record(self, tid, since, until=None):
        r = self.db.execute("SELECT COUNT(*) n, SUM(winner=?) w FROM tmatches WHERE (a=? OR b=?) AND ts>=? AND ts<?",
                            (tid, tid, tid, since, until or 9e12)).fetchone()
        return int(r["n"] or 0), int(r["w"] or 0)

    def _week_scene(self, c):
        """A league week has ended (not at an act's end: the window handles that): who leads, then Team Ranked's roster
        moves, disbandings and new teams. All from this week's and this act's results."""
        end, start = c["week_end"], c["week_start"]
        for tier in ("pro", "chal"):
            order = self.league_order(self._tier(tier))
            if order and order[0]["played"]:
                t = order[0]
                second = order[1] if len(order) > 1 else None
                gap = " (%d clear)" % (t["pts"] - second["pts"]) if second and t["pts"] > second["pts"] else " (level on points with %s)" % second["name"] if second else ""
                week = max(1, int(-(-(end - act_start(c["act"])) // WEEK)))
                act = season_name(c["act"], self._act_no(c["act"])).split(" (")[0]
                self._news("%s, week %d of %s: %s lead on %d points, %d\u2013%d%s." % (TIER_NAME[tier], week, act, t["name"], t["pts"], t["lw"], t["ll"], gap),
                           ts=end, kind="league")
        m = self.L.kv("my_team")
        mid = m["id"] if m else None
        used = self._used()
        ranked = [t for t in self._tier("ranked") if t["id"] != mid and not t["founded"]]
        # disbandings: a hopeless act, or a team that stopped playing
        act0 = act_start(c["act"])
        gone = []
        for t in ranked:
            if len(gone) >= DISBAND_MAX:
                break
            n, w = self._record(t["id"], act0, end)
            idle = self.placed(t) and self._record(t["id"], end - IDLE_DAYS * 86400, end)[0] == 0 and end - (t["since"] or 0) > IDLE_DAYS * 86400
            if (n >= DISBAND_GAMES and w <= DISBAND_RATE * n) or idle:
                why = "after a %d–%d act" % (w, n - w) if not idle else "after two weeks without a game"
                self.db.execute("DELETE FROM teams WHERE id=?", (t["id"],))
                for i in t["roster"]:
                    used.discard(i)
                self._news("%s (%s) disbanded %s." % (t["name"], t["region"] or "?", why), ts=end, kind="disband")
                gone.append(t)
        ranked = [t for t in ranked if t not in gone]
        # benchings: a bad week
        bench = []
        for t in ranked:
            n, w = self._record(t["id"], start, end)
            if n >= BENCH_GAMES and w <= BENCH_RATE * n:
                bench.append((w / n, -n, t, n, w))
        bench.sort(key=lambda x: (x[0], x[1], x[2]["id"]))
        bots = self.L.sim.bots
        done = 0
        for _, _, t, n, w in bench:
            if done >= BENCH_MAX:
                break
            seats = [(bots[i]["mmr"], k, i) for k, i in enumerate(t["roster"]) if i in bots]
            if not seats:
                continue
            low, seat, out_id = min(seats)
            avg = sum(x[0] for x in seats) / len(seats)
            cands = [b for b in self._free(seat + 1, used, t["region"] or None) if b["mmr"] > low and abs(b["mmr"] - avg) <= JOIN_GAP]
            if not cands:
                continue
            new = min(cands, key=lambda b: abs(b["mmr"] - avg))
            t["roster"][seat] = new["id"]
            used.add(new["id"])
            used.discard(out_id)
            self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(t["roster"]), t["id"]))
            self._news("%s went %d–%d this week and bench %s (%s, %s MMR); %s (%s MMR) takes the seat." % (
                t["name"], w, n - w, bots[out_id]["name"], ROLE_NAME[seat + 1], "{:,}".format(round(low)), new["name"], "{:,}".format(round(new["mmr"]))),
                ts=end, kind="roster")
            done += 1
        for t in gone:
            self._form_team(t["region"], used, end, t["mmr"])

    def _form_team(self, region, used, ts, level):
        """A new Team Ranked team from five free agents in one region: the best free player of a role (the one the region
        is shortest of, by id order) and four around their MMR."""
        rng = random.Random("%d:%s" % (int(ts), region))
        role = 1 + int(ts // 3600) % 5
        # the best free agent near the level of the team that just went (so a region keeps teams at every level)
        anchors = [b for b in self._free(role, used, region or None) if abs(b["mmr"] - level) <= 400] or self._free(role, used, region or None)[-1:]
        if not anchors:
            return None
        anchor = anchors[0]
        roster = []
        for r in range(1, 6):
            if r == role:
                b = anchor
            else:
                cands = self._free(r, used, region or None)
                if not cands:
                    return None
                b = min(cands, key=lambda x: abs(x["mmr"] - anchor["mmr"]))
            used.add(b["id"])
            roster.append(b["id"])
        names = {r["name"] for r in self.db.execute("SELECT name FROM teams").fetchall()}
        name = self._new_name(rng, names)
        bots = self.L.sim.bots
        mmr = round(sum(bots[i]["mmr"] for i in roster) / 5.0, 1)
        self.db.execute("INSERT INTO teams (name,tag,tier,org,roster,mmr,activity,tz,region,since) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (name, tag_of(name), "ranked", "", json.dumps(roster), mmr, round(dsim.clamp(rng.lognormvariate(0.95, 0.5), 0.4, 10.0), 2),
                         anchor.get("tz", 0), region, ts))
        self._news("New team: %s (%s) formed around %s (%s, %s MMR)." % (name, region or "?", anchor["name"], ROLE_NAME[role], "{:,}".format(round(anchor["mmr"]))),
                   ts=ts, kind="new")
        return name

    def _transfer_window(self, ts, act_name, pro, chal, mid):
        """An act's end: org teams that finished in the bottom half of their league sign the best player in their weakest
        seat's role from a team one tier down (Pro League from Challengers, Challengers from Team Ranked's top 40)."""
        bots = self.L.sim.bots
        moved, done = set(), 0
        lines_ = []
        for tier, order in (("pro", pro), ("chal", chal)):
            below = "chal" if tier == "pro" else "ranked"
            for t0 in order[len(order) // 2:]:
                if done >= TRANSFERS_MAX:
                    break
                t = self.team(t0["id"])
                if not t or t["tier"] != tier or not t["org"] or t["id"] == mid or t["id"] in moved:
                    continue
                seats = [(bots[i]["mmr"], k, i) for k, i in enumerate(t["roster"]) if i in bots]
                if not seats:
                    continue
                low, seat, out_id = min(seats)
                src = [x for x in (self._tier(below) if below == "chal" else self.ranked_order()[:40]) if x["id"] not in (mid,) and x["id"] not in moved]
                best = None
                for x in src:
                    i = x["roster"][seat]
                    if i in bots and i != 0 and bots[i]["mmr"] > low + 100 and (best is None or bots[i]["mmr"] > bots[best[1]]["mmr"]):
                        best = (x, i)
                if not best:
                    continue
                x, inn = best
                # a straight swap: the player who loses the seat goes to the team that sold
                t["roster"][seat], x["roster"][seat] = inn, out_id
                self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(t["roster"]), t["id"]))
                self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(x["roster"]), x["id"]))
                moved.update((t["id"], x["id"]))
                lines_.append("Transfer window: %s sign %s (%s, %s MMR) from %s; %s (%s MMR) goes the other way." % (
                    t["name"], bots[inn]["name"], ROLE_NAME[seat + 1], "{:,}".format(round(bots[inn]["mmr"])), x["name"], bots[out_id]["name"],
                    "{:,}".format(round(low))))
                done += 1
        if lines_:
            self._news("%s ended: the transfer window is open." % act_name, ts=ts, kind="window")
            for text in lines_:
                self._news(text, ts=ts, kind="transfer")

    # ------------------------------------------------------------------ tryouts for you
    def signals(self, now=None):
        """What a team sees in your results: [(key, text)]."""
        now = now or time.time()
        p, out = self.L.player(), []
        if not p:
            return out
        snaps = self.L.kv("team_me_snaps") or []
        for day, ts, mmr, games in snaps:
            if now - ts <= 7 * 86400 + 3600 and now - ts >= 0.9 * 86400:
                if p["mmr"] - mmr >= TRYOUT_RISE and self._games_since(ts) >= 5:
                    out.append(("climb", "%+d solo MMR in %d days" % (round(p["mmr"] - mmr), max(1, round((now - ts) / 86400)))))
                break
        m = self.mine()
        if m:
            t = self.team(m["id"])
            if t and t["tier"] == "ranked" and self.placed(t):
                rank = self._rank_of(t)
                if rank and rank <= CHAL_SIZE:
                    out.append(("team", "#%d in Team Ranked with %s" % (rank, t["name"])))
        ups = [u for u in (self.L.kv("team_me_wins") or []) if now - u[0] <= 14 * 86400]
        if len(ups) >= 2:
            best = max(ups, key=lambda u: u[2] - u[3])
            out.append(("upsets", "%d team wins over higher-rated teams in two weeks (best: %s, %s team MMR)" % (len(ups), best[1], "{:,}".format(round(best[2])))))
        return out

    def _games_since(self, ts):
        r = self.db.execute("SELECT COUNT(*) n FROM matches WHERE ts>=? AND outcome IN ('win','loss')", (ts,)).fetchone()
        return int(r["n"] or 0)

    def _tryouts(self, now):
        """Every half hour: a daily snapshot of your solo MMR, the end of a tryout, and (with two signals) an offer."""
        p = self.L.player()
        if not p or now - float(self.L.kv("team_scout_at") or 0) < 1800:
            return
        self.L.set_kv("team_scout_at", now)
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        snaps = self.L.kv("team_me_snaps") or []
        if not snaps or snaps[-1][0] != day:
            snaps.append([day, now, p["mmr"], self._games_since(0)])
            self.L.set_kv("team_me_snaps", snaps[-8:])
        m = self.mine()
        if m and m.get("trial") and m["trial"]["until"] <= now:
            self._tryout_end(m, now)
            return
        off = self.L.kv("team_offer")
        if off and off["until"] < now:
            self.L.set_kv("team_offer", None)
            off = None
        if off or (m and (m.get("trial") or self.team(m["id"])["tier"] != "ranked")):
            return
        if now - float(self.L.kv("team_offer_at") or 0) < DECLINE_DAYS * 86400:
            return
        sig = self.signals(now)
        if len(sig) < 2:
            return
        role = p.get("role", 2)
        declined = self.L.kv("team_declined") or {}
        bots = self.L.sim.bots
        for i, t in enumerate(self.ranked_order()[:CHAL_SIZE]):
            if (m and t["id"] == m["id"]) or t["founded"] or now - declined.get(str(t["id"]), 0) < 30 * 86400:
                continue
            seat = t["roster"][role - 1]
            if seat in bots and bots[seat]["mmr"] < p["mmr"]:
                reasons = [x for _, x in sig]
                text = "%s (Team Ranked #%d) want you to try out at %s: %d days on their roster. They noted: %s." % (
                    t["name"], i + 1, ROLE_NAME[role], TRYOUT_DAYS, "; ".join(reasons))
                self.L.set_kv("team_offer", dict(id=t["id"], team=t["name"], rank=i + 1, role=role, ts=now, until=now + OFFER_DAYS * 86400,
                                                 text=text, why=reasons))
                self.L.set_kv("team_offer_at", now)
                self._news(text, True, now, kind="tryout")
                return

    def answer(self, accept):
        L = self.L
        with L.lock:
            off = L.kv("team_offer")
            if not off:
                raise ValueError("There is no tryout offer to answer.")
            L.set_kv("team_offer", None)
            t = self.team(off["id"])
            if not accept or not t or t["tier"] != "ranked":
                d = L.kv("team_declined") or {}
                d[str(off["id"])] = time.time()
                L.set_kv("team_declined", d)
                if accept:
                    raise ValueError("%s are no longer in Team Ranked, so the tryout is off." % off["team"])
                self._news("You turned down a tryout with %s." % off["team"], True, kind="tryout")
                return self.view()
            if (L.player() or {}).get("role", 2) != off["role"]:
                raise ValueError("The tryout is at %s. Set that role on the Play page first." % ROLE_NAME[off["role"]])
            self.join(t["id"], offer=True)
            m = L.kv("my_team")
            now = time.time()
            m["trial"] = dict(until=now + TRYOUT_DAYS * 86400, games=m.get("games", 0), wins=m.get("wins", 0), team=t["name"])
            L.set_kv("my_team", m)
            self._news("You are trying out with %s for %d days: %d team games, win half, and the seat is yours." % (t["name"], TRYOUT_DAYS, TRYOUT_GAMES),
                       True, kind="tryout")
            self.db.commit()
            return self.view()

    def _tryout_end(self, m, now):
        tr = m["trial"]
        n, w = m.get("games", 0) - tr["games"], m.get("wins", 0) - tr["wins"]
        if n >= TRYOUT_GAMES and 2 * w >= n:
            m.pop("trial")
            self.L.set_kv("my_team", m)
            self._news("%s sign you after the tryout (%d–%d)." % (tr["team"], w, n - w), True, now, kind="tryout")
        else:
            why = "%d of the %d team games they wanted" % (n, TRYOUT_GAMES) if n < TRYOUT_GAMES else "%d–%d" % (w, n - w)
            self.leave()
            self._news("%s went another way after your tryout (%s)." % (tr["team"], why), True, now, kind="tryout")

    # ------------------------------------------------------------------ joining, founding and leaving
    def _busy_check(self):
        L = self.L
        if not L.player():
            raise ValueError("Set up your Dota profile first.")
        if L.current and L.current["phase"] in ("found", "launching", "playing"):
            raise ValueError("Finish or cancel your current match first.")

    def join(self, tid, offer=False):
        L = self.L
        with L.lock:
            self._busy_check()
            p, t = L.player(), self.team(tid)
            if not t:
                raise ValueError("Team not found.")
            m = self.mine()
            if m and m["id"] == t["id"]:
                raise ValueError("You're already on %s." % t["name"])
            if t["tier"] != "ranked":
                raise ValueError("%s are in %s and can't take new players. Teams get there by qualifying: join or found a team in Team Ranked."
                                 % (t["name"], IN_TIER[t["tier"]]))
            if not offer and not p.get("placements_left") and abs(self.mmr(t) - p["mmr"]) > JOIN_GAP:
                raise ValueError("%s are looking for players nearer their own level." % t["name"])
            self.leave()
            seat = p.get("role", 2) - 1
            benched = t["roster"][seat]
            t["roster"][seat] = 0
            self.db.execute("UPDATE teams SET roster=? WHERE id=?", (json.dumps(t["roster"]), t["id"]))
            L.set_kv("my_team", dict(id=t["id"], since=time.time(), seat=seat, benched=benched, games=0, wins=0, founded=False))
            self._news("You joined %s." % t["name"], True)
            self.db.commit()
            return self.view()

    def found(self, name=None):
        """Your own team: you and four ladder players near your MMR, one for each other role. It starts in Team
        Ranked with its placements to play, its team MMR the five players' average."""
        L = self.L
        with L.lock:
            self._busy_check()
            p = L.player()
            name = " ".join(str(name or "").split())[:24]
            if not name:
                name = "%s's Five" % p.get("name", "Player")
            if self.db.execute("SELECT 1 FROM teams WHERE name=? COLLATE NOCASE", (name,)).fetchone():
                raise ValueError("There is already a team called %s." % name)
            self.leave()
            used = set()
            for r in self.db.execute("SELECT roster FROM teams").fetchall():
                used.update(json.loads(r["roster"]))
            used.update(L.social.hold())
            seat = p.get("role", 2) - 1
            roster, rng = [], random.Random()
            for role in range(1, 6):
                if role - 1 == seat:
                    roster.append(0)
                    continue
                b = L._bots_near(p["mmr"], role, 1, used, rng)[0]
                used.add(b["id"])
                roster.append(b["id"])
            bots = L.sim.bots
            mmr = (p["mmr"] + sum(bots[i]["mmr"] for i in roster if i)) / 5.0
            cur = self.db.execute("INSERT INTO teams (name,tag,tier,roster,mmr,activity,tz,region,founded,since) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                  (name, tag_of(name), "ranked", json.dumps(roster), round(mmr, 1), 0, 0, "", 1, time.time()))
            tid = cur.lastrowid
            L.set_kv("my_team", dict(id=tid, since=time.time(), seat=seat, benched=None, games=0, wins=0, founded=True))
            self._news("You founded %s." % name, True)
            self.db.commit()
            return self.view()

    def decline(self, tid):          # offers are gone (2.0 structure); kept so an old window's button does nothing harmful
        return self.view()

    def leave(self):
        L = self.L
        with L.lock:
            m = self.mine()
            if m:
                t = self.team(m["id"])
                if m.get("founded") and t["tier"] == "ranked":
                    self.db.execute("DELETE FROM teams WHERE id=?", (t["id"],))       # a team you made goes with you
                else:
                    seat, back = m["seat"], m.get("benched")
                    if back is None or any(back in json.loads(r["roster"]) for r in self.db.execute("SELECT roster FROM teams").fetchall()):
                        used = set()
                        for r in self.db.execute("SELECT roster FROM teams").fetchall():
                            used.update(json.loads(r["roster"]))
                        back = L._bots_near(self.mmr(t), seat + 1, 1, used, random.Random())[0]["id"]
                    t["roster"][seat] = back
                    self.db.execute("UPDATE teams SET roster=?, founded=0, activity=MAX(activity, 2) WHERE id=?", (json.dumps(t["roster"]), t["id"]))
            L.set_kv("my_team", None)
            L.set_kv("fixtures", [])
            self.db.commit()

    # ------------------------------------------------------------------ playing
    def play(self, fixture=None):
        """Team queue (no fixture): a Team Ranked game against a team near your team's MMR. Or one of this week's
        league matches if your team is in Challengers or the Pro League."""
        L = self.L
        with L.lock:
            m = self.mine()
            if not m:
                raise ValueError("Join or found a team first.")
            mine = self.team(m["id"])
            if (L.player() or {}).get("role", 2) - 1 != m["seat"]:
                raise ValueError("Your seat on %s is %s. Change your role back on the Play page, or leave and rejoin." % (mine["name"], ["carry", "mid", "offlane", "soft support", "hard support"][m["seat"]]))
            fx = L.kv("fixtures") or []
            if fixture is not None:
                if not isinstance(fixture, int) or isinstance(fixture, bool) or not 0 <= fixture < len(fx):
                    raise ValueError("That match is not on this week's list.")
                f = fx[fixture]
                if f["done"]:
                    raise ValueError("That match has been played.")
                opp, league = self.team(f["opp"]), f["tier"]
                if not opp:
                    raise ValueError("That match is not on this week's list.")
            else:
                if mine["tier"] != "ranked":
                    raise ValueError("%s are in %s now: play this week's league matches. Team queue is for Team Ranked." % (mine["name"], IN_TIER[mine["tier"]]))
                rows = self.db.execute("SELECT id FROM teams WHERE tier='ranked' AND id!=? ORDER BY ABS(mmr-?) LIMIT 6", (mine["id"], mine["mmr"])).fetchall()
                if not rows:
                    raise ValueError("No other team is in Team Ranked right now.")
                opp, league = self.team(self.rng.choice(rows)["id"]), None
            return L.find_match(fixed=dict(team=[i for i in mine["roster"] if i], enemy=opp["roster"],
                                           tmatch=dict(opp=opp["id"], opp_name=opp["name"], league=TIER_NAME[league] if league else None,
                                                       fixture=fixture, wk=fx[fixture]["wk"] if fixture is not None else None, team=mine["name"],
                                                       ranked=league is None)))

    def on_result(self, c, won):
        m = self.mine()
        tm = c.get("tmatch") or {}
        if not m or won is None:
            return
        a, b = self.team(m["id"]), self.team(tm.get("opp"))
        if not a or not b:
            return
        fx = self.L.kv("fixtures") or []
        i = tm.get("fixture")
        f = fx[int(i)] if i is not None and 0 <= int(i) < len(fx) and fx[int(i)].get("wk") == tm.get("wk") and fx[int(i)]["opp"] == b["id"] else None
        if i is not None:
            if f and not f["done"]:
                self._league_result(a["id"], b["id"], won, f["tier"], time.time(), mine=1)
                f["done"] = True
                self.L.set_kv("fixtures", fx)
            else:       # the week (or the act) turned over while you played: the result is kept in your match list only
                return
        else:
            if won and b["mmr"] - a["mmr"] >= TRYOUT_GAP:       # a win over a team well above yours (team MMR before the game)
                ups = (self.L.kv("team_me_wins") or []) + [[time.time(), b["name"], b["mmr"], a["mmr"]]]
                self.L.set_kv("team_me_wins", ups[-20:])
            row = self._ranked_result(a, b, won, time.time(), mine=1)
            self._write([a, b])
            self.db.execute("INSERT INTO tmatches (ts,a,b,winner,tier,week,mine,da,db) VALUES (?,?,?,?,?,?,?,?,?)", row)
        m["games"] = m.get("games", 0) + 1
        m["wins"] = m.get("wins", 0) + int(won)
        self.L.set_kv("my_team", m)
        self.db.commit()

    # ------------------------------------------------------------------ views
    def _team_view(self, t, full=False):
        from .ladder import ROLES, medal_label
        bots, sim = self.L.sim.bots, self.L.sim
        p = self.L.player() or {}
        players = []
        for n, i in enumerate(t["roster"]):
            if i == 0:
                players.append(dict(id=0, name=p.get("name", "You"), role=ROLES[n + 1], medal=medal_label(p.get("mmr", 0)) if not p.get("placements_left") else "Uncalibrated", me=True))
            elif i in bots:
                b = bots[i]
                players.append(dict(id=i, name=b["name"], role=ROLES[n + 1], medal=medal_label(b["mmr"]) if sim.is_ranked(b) else "Uncalibrated"))
        placed = self.placed(t)
        out = dict(id=t["id"], name=t["name"], tag=t["tag"], tier=t["tier"], tier_name=TIER_NAME.get(t["tier"], t["tier"]), org=t["org"] or "",
                   mmr=round(t["mmr"]) if placed else None, medal=medal_label(t["mmr"]) if placed else "Placing %d/%d" % (t["wins"] + t["losses"], TEAM_PLACEMENTS),
                   placed=placed, wins=t["wins"], losses=t["losses"], act_games=t["act_games"], pts=t["pts"], played=t["played"], lw=t["lw"], ll=t["ll"],
                   region=t["region"] or "", players=players)
        if full:
            rows = self.db.execute("SELECT * FROM tmatches WHERE a=? OR b=? ORDER BY ts DESC LIMIT 12", (t["id"], t["id"])).fetchall()
            ids = {r["a"] for r in rows} | {r["b"] for r in rows}
            names = {r["id"]: r["name"] for r in self.db.execute("SELECT id, name FROM teams WHERE id IN (%s)" % ",".join(str(int(i)) for i in ids))} if ids else {}
            out["recent"] = [dict(ts=r["ts"], opp=names.get(r["b"] if r["a"] == t["id"] else r["a"], "a disbanded team"), won=r["winner"] == t["id"],
                                  league=TIER_NAME.get(r["tier"]) if r["tier"] in ("chal", "pro") else None,
                                  delta=(r["da"] if r["a"] == t["id"] else r["db"]) if r["tier"] == "ranked" else None, mine=bool(r["mine"])) for r in rows]
            out["rank"] = self._rank_of(t)
        return out

    def _rank_of(self, t):
        if t["tier"] == "ranked":
            if not self.placed(t):
                return None
            return 1 + self.db.execute("SELECT COUNT(*) FROM teams WHERE tier='ranked' AND wins+losses>=? AND (mmr>? OR (mmr=? AND id<?))",
                                       (TEAM_PLACEMENTS, t["mmr"], t["mmr"], t["id"])).fetchone()[0]
        order = self.league_order(self._tier(t["tier"]))
        return 1 + [x["id"] for x in order].index(t["id"])

    def _row_view(self, t, rank, mid):
        from .ladder import medal_label
        return dict(id=t["id"], rank=rank, name=t["name"], tag=t["tag"], org=t["org"] or "", mmr=round(t["mmr"]), medal=medal_label(t["mmr"]),
                    wins=t["wins"], losses=t["losses"], act_games=t["act_games"], pts=t["pts"], played=t["played"], lw=t["lw"], ll=t["ll"],
                    mine=t["id"] == mid)

    def view(self, tid=None):
        L = self.L
        with L.lock:
            self.tick()
            if tid:
                t = self.team(tid)
                return dict(team=self._team_view(t, True)) if t else None
            now = time.time()
            p, m = L.player(), self.mine()
            mid = m["id"] if m else None
            c = L.kv("team_clock")
            tiers = L.kv("team_tiers") or {}
            end = act_end(c["act"])
            sv = L.season_view(now)
            if tiers.get("chal"):
                chal_note = None
            elif end - c["open"] >= FIRST_ACT_DAYS * 86400:
                chal_note = "Not formed yet. It forms at the end of this act from the top %d of Team Ranked." % CHAL_SIZE
            else:
                chal_note = "Not formed yet. Team Ranked has to run a week first, so it forms at the end of next act from the top %d of Team Ranked." % CHAL_SIZE
            if tiers.get("pro"):
                pro_note = None
            elif tiers.get("chal"):
                pro_note = "Not formed yet. It forms at the end of this act from the top %d of Challengers." % PRO_SIZE
            else:
                pro_note = "Not formed yet. It forms after one full act of Challengers, from Challengers' top %d." % PRO_SIZE
            out = dict(onboarded=bool(p), act=dict(name=sv["name"], end=end, days_left=max(0, int((end - now) // 86400))),
                       formed=dict(chal=bool(tiers.get("chal")), pro=bool(tiers.get("pro"))), chal_note=chal_note, pro_note=pro_note,
                       sizes=dict(chal=CHAL_SIZE, pro=PRO_SIZE), movers=MOVERS, placements=TEAM_PLACEMENTS, qualify_games=QUALIFY_GAMES,
                       week_end=c["week_end"], champions=(L.kv("team_champions") or [])[-5:], moves=L.kv("team_moves"),
                       news=list(reversed(L.kv("team_news") or []))[:12], offer=L.kv("team_offer"), signals=[dict(key=k, text=t) for k, t in self.signals(now)],
                       tryout=dict(days=TRYOUT_DAYS, games=TRYOUT_GAMES, rise=TRYOUT_RISE))
            if m:
                t = self.team(m["id"])
                tr = m.get("trial")
                out["mine"] = dict(self._team_view(t, True), my_games=m.get("games", 0), my_wins=m.get("wins", 0), founded=bool(m.get("founded")),
                                   seat_ok=(p or {}).get("role", 2) - 1 == m["seat"],
                                   trial=dict(until=tr["until"], games=m.get("games", 0) - tr["games"], wins=m.get("wins", 0) - tr["wins"]) if tr else None)
                out["fixtures"] = [dict(i=i, opp=self.team(f["opp"])["name"], opp_id=f["opp"], done=f["done"], league=TIER_NAME[f["tier"]])
                                   for i, f in enumerate(L.kv("fixtures") or []) if self.team(f["opp"])]
            ranked_all = self._tier("ranked")
            order = self.ranked_order(ranked_all)
            rows = [self._row_view(t, i + 1, mid) for i, t in enumerate(order[:50])]
            if mid and not any(r["mine"] for r in rows):
                for i, t in enumerate(order):
                    if t["id"] == mid:
                        rows.append(self._row_view(t, i + 1, mid))
            out["ranked"] = dict(rows=rows, teams=len(ranked_all), placed=len(order))
            out["chal"] = [self._row_view(t, i + 1, mid) for i, t in enumerate(self.league_order(self._tier("chal")))]
            out["pro"] = [self._row_view(t, i + 1, mid) for i, t in enumerate(self.league_order(self._tier("pro")))]
            centre = p["mmr"] if p else dsim.START_MMR
            near = sorted((t for t in ranked_all if t["id"] != mid and t["founded"] == 0), key=lambda t: abs(self.mmr(t) - centre))
            out["open"] = [dict(self._team_view(t), avg=round(self.mmr(t))) for t in near[:12]]
            return out
