"""The pro circuit: the Legend League, Challengers (tier 2), the Pro League (tier 1) and the Kuro World Cup.

Every tier is earned. Nobody is placed in one.

  Legend League   An open ladder with a rating of its own: the way into Challengers. Anyone at Platinum 1 or above on the main
                  ladder can play it, and everyone starts each act at the same Legend rating. A few hundred of
                  the ladder's stronger or busier bots play it in the background, plus lower-ranked bots who opt
                  in; their games are decided by hidden skill, the way tournament games between bots are. Your
                  own Legend games are real games against bots near your Legend rating. They never change MMR.
  Challengers     32 members. It forms at the end of the first act that had a Legend League: that act's top 32
                  (at least LEGEND_MIN_GAMES games each). After that, at each act's end, the bottom 4 of the
                  Challengers standings drop back to the Legend League and the best Legend League players who are
                  not members fill it up to 32 again (the top 4, as a rule). Every Saturday at 20:00 the members
                  play a Challengers Week, two brackets of 16. If you are drawn, your bracket waits for you until
                  the next week starts.
  Pro League      16 pros. It does not exist until Challengers has played one full act: at the end of that act
                  the top 16 of the Challengers standings form it. After that the top 4 of Challengers move up and
                  the bottom 4 of the Pro League drop down at each act's end. Pro League Week every Saturday 20:00.
  World Cup       Only once the Pro League exists: in the last 7 days of an episode's final act the 16 pros play
                  the Kuro World Cup, seeded by their Pro League points over the episode.

Saves from before this had a Pro League filled from the top of the ladder and Challengers open to anyone
at Diamond. They are reset once (_migrate): no pros, no Challengers members. Their finished events stay in
the list, but only events marked v=2 (made by this version) earn circuit points.

Everything here runs in the app, on either ladder. On the shared ladder the bots are the shared bots, and the
server keeps your tier and your titles so everyone sees them. Everything stored is plain JSON."""

import json
import random
import time
import zlib

from . import events as ev
from .core import PRO_MIN_LADDER, season_bounds, lines

T1_SIZE = 16
T2_SIZE = 32
MOVERS = 4              # up and down at each act's end
KWC_DAYS = 7            # the World Cup opens this many days before an episode's last act ends
CHALLENGER_KINDS = ("challengers", "challengers_open")
LEAGUE_KINDS = ("pro_league",)
CIRCUIT_KINDS = CHALLENGER_KINDS + LEAGUE_KINDS + ("kwc",)
EVERY = 60              # seconds between looks
VERSION = 2             # events made by this version carry st["v"] = 2; older ones count for nothing

# the Legend League
LEGEND_START = 1000.0   # everyone's Legend rating at the start of an act
LEGEND_V = 2            # 2: games start when the league opens; Platinum 1 and up only
LEGEND_MIN_GAMES = 10   # games in an act to be placed in its standings (and to qualify for Challengers)
LEGEND_STRONG = 200     # the ladder's top bots by MMR who play it
LEGEND_BUSY = 8.0       # ... and bots this active (games a day, roughly) who are in the top half
LEGEND_OPT_IN = 0.03    # ... and this share of the other ranked bots, who opt in
LEGEND_CAP = 400        # at most this many bots a act
LEGEND_ROUND = 3 * 3600  # bots' Legend games are played out in rounds of this many seconds
LEGEND_MAX_ROUNDS = 400  # catch-up after a long time closed: at most this many rounds (50 days) at once
LEGEND_PICK_EVERY = 1800


def saturdays(start, end):
    """Every Saturday 20:00 (local time) from start up to end."""
    out = []
    t = start
    # look two days past the end: the steps keep the start's time of day, so without this a Saturday
    # 20:00 was missed until the clock passed that time of day (three hours late after clocks go back)
    while t < end + 2 * 86400:
        lt = time.localtime(t)
        if lt.tm_wday == 5:
            when = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 20, 0, 0, 0, 0, -1))
            if start <= when < end:
                out.append(when)
        t += 86400
    return out


def episode_of(no):
    return int(no or 0) // 3 + 1


def legend_k(games):
    return 40.0 if games < 10 else 24.0


def legend_expected(ra, rb):
    return 1.0 / (1.0 + 10 ** (-(ra - rb) / 400.0))


def _hash01(*parts):
    return zlib.crc32(":".join(str(p) for p in parts).encode()) / 2 ** 32


class Circuit:
    def __init__(self, ladder):
        self.L = ladder
        self._at = 0.0
        self._pros = None
        self._picked = 0.0

    # ------------------------------------------------------------------ state
    def state(self):
        c = self.L.store.get("circuit") or {}
        c.setdefault("key", None)
        c.setdefault("t1", [])          # the Pro League: empty until it forms
        c.setdefault("t2", [])          # Challengers members: empty until it forms
        c.setdefault("t2_since", None)  # the first act Challengers played
        c.setdefault("acts", {})        # act key -> act number, to add up an episode
        c.setdefault("done", [])        # weeks of this act already played
        c.setdefault("kwc", [])         # episodes whose World Cup has been made
        c.setdefault("log", [])         # who moved up and down, newest first
        c.setdefault("opens", [])       # (before v2) weeks of this act you entered a Challengers Open
        c.setdefault("legend_last", None)  # the last finished act's Legend League top 32
        return c

    def save(self, c):
        self.L.store.set("circuit", c)
        self._pros = set(c["t1"])

    def t1(self):
        return list(self.state()["t1"])

    def t2(self):
        return list(self.state()["t2"])

    def is_pro(self, pid):
        if self._pros is None:
            self._pros = set(self.state()["t1"])
        return int(pid) in self._pros

    def tier(self):
        """Your tier this act: 't1' (a pro), 't2' (a Challengers member) or None (the Legend League is open to you)."""
        c = self.state()
        if 0 in c["t1"]:
            return "t1"
        return "t2" if 0 in c["t2"] else None

    def player_ranked(self):
        """Ranked on the main ladder this act, with any race."""
        p = self.L.player()
        return bool(p.get("ranked")) or any(e.get("ranked") for e in (p.get("races") or {}).values())

    def ready(self):
        """Bots join the Legend League once the ladder has taken shape."""
        from .core import lines
        return lines().get("n", 0) >= PRO_MIN_LADDER

    def week_of(self, now, info):
        """This act's week number: 1 until the first Saturday 20:00, then one more each Saturday."""
        return len(saturdays(info["start"], min(now, info["end"]) + 1)) + 1

    # ------------------------------------------------------------------ once per save: the old circuit goes
    def _migrate(self, c, now):
        if c.get("v") == VERSION:
            return False
        had = bool(c.get("t1")) or bool(c.get("done")) or bool(c.get("log"))
        c.update(t1=[], t2=[], t2_since=None, log=[], opens=[], v=VERSION, migrated=now)
        self._pros = set()
        if had:
            self._inbox("The pro circuit has changed: every tier is now earned. Nobody is in the Pro League or Challengers yet. "
                        "Play the Legend League (Tournaments page): its top 32 at the end of this act form Challengers, "
                        "and Challengers' top 16 an act later form the Pro League.", now)
            self._news(["The pro circuit starts over. The Legend League is open to everyone ranked; its top 32 this act form "
                        "Challengers."], [], now)
        return True

    # ------------------------------------------------------------------ bots
    def _bots(self):
        return [b for b in self.L.sim.bots.values() if not b.get("human") and not b.get("is_player") and b["id"] > 0]

    def _alive(self, pid):
        return pid == 0 or (pid in self.L.sim.bots and not self.L.sim.bots[pid].get("human"))

    def _me_entrant(self):
        p = self.L.player()
        return dict(pid=0, name=p["name"], clan="", race=p.get("race", "terran"), mmr=round(p["mmr"]), seed=0)

    def _entrant(self, pid):
        if pid == 0:
            return self._me_entrant()
        b = self.L.sim.bots.get(pid)
        return ev.entrant(b, 0) if b else None

    def _insert(self, kind, name, when, key, st, running):
        st["v"] = VERSION
        if not running:
            ev.progress(st, self.L.sim, when)
        eid = self.L.store.run("INSERT INTO events (kind,name,created,finished,status,season,state) VALUES (?,?,?,?,?,?,?)",
                               (kind, name, when, None if running else when, "running" if running else "finished", key,
                                json.dumps(st)))
        if running:
            ev.progress(st, self.L.sim, when)       # play out every other series that is ready
            self.L.events.save(eid, st)
        return eid

    def _name(self, pid):
        if pid == 0:
            return self.L.player()["name"]
        b = self.L.sim.bots.get(pid)
        return b["name"] if b else "?"

    # ------------------------------------------------------------------ the Legend League
    def legend(self):
        g = self.L.store.get("legend") or {}
        g.setdefault("key", None)
        g.setdefault("at", 0.0)        # the last round played out
        g.setdefault("m", {})          # str(pid) -> [rating, wins, losses]
        g.setdefault("last", [])       # your last opponents
        return g

    def _legend_for(self, key, start, now=None):
        g = self.legend()
        if g["key"] != key or g.get("v") != LEGEND_V:
            # The bots' Legend games start when the league opens, not at the start of the act: an act that is already
            # under way does not get its Legend games played out in one go (13 Dec 2026: the first save that opened
            # mid-act had two weeks of games behind it, and bots far ahead of anyone who could join). Your own
            # rating and record are kept if the league is only being restarted for that.
            now = max(float(start), time.time() if now is None else float(now))
            mine = g["m"].get("0") if g["key"] == key else None
            g = dict(key=key, at=now - now % LEGEND_ROUND, m={"0": mine} if mine else {}, last=[], v=LEGEND_V)
            self._picked = 0.0
        return g

    def legend_line(self):
        """The MMR to play in the Legend League: Platinum 1 (the top third of Platinum)."""
        ln = lines()["lines"]
        return ln[3] + 2.0 * (ln[4] - ln[3]) / 3.0

    def player_best_mmr(self):
        p = self.L.player()
        best = [e.get("mmr") or 0 for e in (p.get("races") or {}).values() if e.get("ranked")]
        if p.get("ranked"):
            best.append(p.get("mmr") or 0)
        return max(best) if best else 0

    def _legend_pick(self, g):
        """Who plays the Legend League this act: the strongest, the busiest, and some who opt in. Once in, in for the act."""
        line = self.legend_line()
        ranked = sorted((b for b in self._bots() if self.L.sim.is_ranked(b) and b["mmr"] >= line), key=lambda b: -b["mmr"])
        if not ranked:
            return 0
        m = g["m"]
        added = 0
        n_bots = sum(1 for k in m if k != "0")
        want = ranked[:LEGEND_STRONG]
        half = ranked[:max(1, len(ranked) // 2)]
        want += sorted((b for b in half[LEGEND_STRONG:] if (b.get("activity") or 0) >= LEGEND_BUSY), key=lambda b: -(b.get("activity") or 0))
        want += [b for b in ranked[LEGEND_STRONG:] if _hash01(g["key"], b["id"]) < LEGEND_OPT_IN]
        for b in want:
            if n_bots >= LEGEND_CAP:
                break
            k = str(b["id"])
            if k not in m:
                m[k] = [LEGEND_START, 0, 0]
                n_bots += 1
                added += 1
        return added

    def _legend_game(self, g, a, b, a_won):
        ea, eb = g["m"][str(a)], g["m"][str(b)]
        exp = legend_expected(ea[0], eb[0])
        da = legend_k(ea[1] + ea[2]) * ((1.0 if a_won else 0.0) - exp)
        db = legend_k(eb[1] + eb[2]) * ((0.0 if a_won else 1.0) - (1.0 - exp))
        ea[0], eb[0] = round(ea[0] + da, 1), round(eb[0] + db, 1)
        ea[1 if a_won else 2] += 1
        eb[2 if a_won else 1] += 1
        return da

    def legend_advance(self, until, key, start):
        """Play out the bots' Legend League games up to `until`, in rounds. Returns how many games were played."""
        g = self._legend_for(key, start, until)
        dirty = self.L.store.get("legend") is None or (self.L.store.get("legend") or {}).get("key") != key
        bots = self.L.sim.bots
        if len(bots) < 50:                  # the shared ladder's roster has not loaded yet
            return 0
        now = time.time()
        if now - self._picked >= LEGEND_PICK_EVERY or not g["m"]:
            if self.ready() and self._legend_pick(g):
                dirty = True
            self._picked = now
        first = g["at"] + LEGEND_ROUND
        if first > until:
            if dirty:
                self.L.store.set("legend", g)
            return 0
        n = int((until - g["at"]) // LEGEND_ROUND)
        if n > LEGEND_MAX_ROUNDS:
            g["at"] += (n - LEGEND_MAX_ROUNDS) * LEGEND_ROUND
            n = LEGEND_MAX_ROUNDS
        played = 0
        members = [(int(k), v) for k, v in g["m"].items() if k != "0"]
        for i in range(n):
            t = g["at"] + LEGEND_ROUND
            g["at"] = t
            rng = random.Random(f"{key}:legend:{int(t)}")
            on = []
            for pid, e in members:
                b = bots.get(pid)
                if not b or b.get("human"):
                    continue
                per_day = min(4.0, max(0.6, 1.0 + (b.get("activity") or 0) * 0.15))
                if rng.random() < per_day * LEGEND_ROUND / 86400:
                    on.append((e[0] + rng.gauss(0, 60), pid, b))
            on.sort(key=lambda x: -x[0])
            for j in range(0, len(on) - 1, 2):
                _, pa, ba = on[j]
                _, pb, bb = on[j + 1]
                w, _l, _info = self.L.sim.play(ba, bb, t, record=False, rated=False)
                self._legend_game(g, pa, pb, w is ba)
                played += 1
        self.L.store.set("legend", g)
        return played

    def legend_rows(self, g=None):
        """This act's Legend League: [{pid, rating, wins, losses, games, placed}], best first. Placed rows (at least
        LEGEND_MIN_GAMES games) come first; the rest follow by rating."""
        g = g or self.legend()
        out = []
        for k, (r, w, lo) in g["m"].items():
            pid = int(k)
            if not self._alive(pid):
                continue
            out.append(dict(pid=pid, rating=round(r), wins=w, losses=lo, games=w + lo, placed=w + lo >= LEGEND_MIN_GAMES))
        out.sort(key=lambda x: (not x["placed"], -x["rating"], -x["wins"]))
        return out

    def legend_me(self, g=None):
        g = g or self.legend()
        rows = self.legend_rows(g)
        for i, r in enumerate(rows):
            if r["pid"] == 0:
                return dict(r, place=i + 1 if r["placed"] else None, of=sum(1 for x in rows if x["placed"]))
        return dict(pid=0, rating=round(LEGEND_START), wins=0, losses=0, games=0, placed=False, place=None,
                    of=sum(1 for x in rows if x["placed"]))

    def legend_why_not(self):
        """Why you can't play a Legend League game right now, or None."""
        if not self.L.act_info(time.time()):
            return "The shared ladder can't be reached right now."
        if not self.player_ranked():
            return "The Legend League is open from Platinum 1 up. Finish your placements first."
        if self.player_best_mmr() < self.legend_line():
            return "The Legend League is open from Platinum 1 up (%d MMR on any race). You are at %d." % (round(self.legend_line()), round(self.player_best_mmr()))
        g = self.legend()
        if sum(1 for k in g["m"] if k != "0" and self._alive(int(k))) < 4:
            return "The Legend League fills up once the ladder has taken shape. Try again soon."
        return None

    def legend_opponent(self):
        """A bot from the Legend League near your Legend rating, for a real game. Returns (bot, stakes)."""
        why = self.legend_why_not()
        if why:
            raise ValueError(why)
        g = self.legend()
        mine = g["m"].get("0", [LEGEND_START, 0, 0])
        recent = set(g.get("last") or [])
        busy = getattr(self.L.sim, "busy", set())
        rng = random.Random()
        cands = []
        for k, e in g["m"].items():
            pid = int(k)
            b = self.L.sim.bots.get(pid)
            if pid == 0 or not b or b.get("human") or pid in recent or pid in busy:
                continue
            cands.append((abs(e[0] - mine[0]) + rng.uniform(0, 45), b, e))
        if not cands:
            raise ValueError("Nobody in the Legend League is free right now. Try again in a minute.")
        cands.sort(key=lambda x: x[0])
        _, b, e = rng.choice(cands[:6])
        exp = legend_expected(mine[0], e[0])
        k = legend_k(mine[1] + mine[2])
        stakes = dict(rating=round(mine[0]), opp_rating=round(e[0]), win=round(k * (1 - exp)), loss=-round(k * exp))
        return b, stakes

    def legend_record(self, bot_id, won, now=None):
        """One of your Legend League games is over: both Legend ratings move. MMR never does."""
        now = now or time.time()
        info = self.L.act_info(now) or self._fallback(now)
        g = self._legend_for(info["key"], info["start"], now)
        g["m"].setdefault("0", [LEGEND_START, 0, 0])
        g["m"].setdefault(str(bot_id), [LEGEND_START, 0, 0])
        before = g["m"]["0"][0]
        self._legend_game(g, 0, int(bot_id), bool(won))
        g["last"] = ([x for x in g.get("last") or [] if x != bot_id] + [int(bot_id)])[-3:]
        self.L.store.set("legend", g)
        me = self.legend_me(g)
        return dict(before=round(before), after=me["rating"], delta=round(me["rating"] - before), games=me["games"],
                    place=me["place"], of=me["of"], need=max(0, LEGEND_MIN_GAMES - me["games"]))

    # ------------------------------------------------------------------ standings
    def standings(self, kinds, key):
        """Circuit points for one act: [{pid, points, events, titles}], best first. Only this version's events count."""
        rows = self.L.store.q(f"SELECT state FROM events WHERE status='finished' AND season=? AND kind IN "
                              f"({','.join('?' * len(kinds))})", (key, *kinds))
        pts, played, wins = {}, {}, {}
        for r in rows:
            st = json.loads(r["state"])
            if st.get("v") != VERSION or st.get("champion") is None:
                continue
            for pid, p in ev.points_table(st).items():
                pts[pid] = pts.get(pid, 0) + p
                played[pid] = played.get(pid, 0) + 1
            cp = st["entrants"][st["champion"]]["pid"]
            wins[cp] = wins.get(cp, 0) + 1
        out = [dict(pid=pid, points=v, events=played[pid], titles=wins.get(pid, 0)) for pid, v in pts.items()]
        out.sort(key=lambda x: (-x["points"], -x["titles"]))
        return out

    def _mmr(self, pid):
        if pid == 0:
            return self.L.player()["mmr"]
        b = self.L.sim.bots.get(pid)
        return b["mmr"] if b else 0

    def _member_rows(self, members, kinds, key):
        have = {r["pid"]: r for r in self.standings(kinds, key)}
        rows = [have.get(pid, dict(pid=pid, points=0, events=0, titles=0)) for pid in members]
        rows.sort(key=lambda r: (-r["points"], -r["titles"], -self._mmr(r["pid"])))
        return rows

    def league_rows(self, key):
        """The Pro League table: all 16 pros, with 0 points for those who have not played yet."""
        return self._member_rows(self.state()["t1"], LEAGUE_KINDS, key)

    def challengers_rows(self, key):
        """The Challengers table: every member, with 0 points for those who have not played yet."""
        return self._member_rows(self.state()["t2"], ("challengers",), key)

    def view_rows(self, rows, limit=None):
        """Standings rows with names, races and MMR for the page."""
        p = self.L.player()
        c = self.state()
        t1, t2 = set(c["t1"]), set(c["t2"])
        out = []
        for r in rows[:limit] if limit else rows:
            b = self.L.sim.bots.get(r["pid"])
            if r["pid"] == 0:
                out.append(dict(r, name=p["name"], race=p["race"], mmr=round(p["mmr"]) if p.get("ranked") else None, me=True,
                                pro=0 in t1, chl=0 in t2))
            elif b:
                out.append(dict(r, name=b["name"], race=b["race"], mmr=round(b["mmr"]), me=False, pro=r["pid"] in t1,
                                chl=r["pid"] in t2))
        return out

    # ------------------------------------------------------------------ the clock
    def tick(self, now=None, force=False):
        now = now or time.time()
        if not force and now - self._at < EVERY:
            return 0
        self._at = now
        info = self.L.act_info(now)
        if not info:                       # the shared ladder has not been reached yet
            return 0
        # Act metadata can arrive before the shared roster. Don't settle the
        # previous act or spend this week's draw against an empty mirror.
        if getattr(self.L, "online", False) and len(self.L.sim.bots) < 50:
            self._at = 0
            return 0
        key = info["key"]
        c = self.state()
        self._migrate(c, now)
        made = 0
        if c["key"] and c["key"] != key:
            g = self.legend()
            if g["key"] == c["key"]:
                self.legend_advance(info["start"], c["key"], 0)     # the old act's last Legend games
            self.act_change(c, c["key"], key, now)
        if c["key"] != key:
            c["key"] = key
            c["done"] = []
            c["opens"] = []
        c["acts"][key] = info["no"]
        if len(c["acts"]) > 12:
            c["acts"] = dict(sorted(c["acts"].items())[-12:])
        self.legend_advance(min(now, info["end"]), key, info["start"])
        self._repair(c)
        for i, when in enumerate(saturdays(info["start"], min(now + 1, info["end"]))):
            week = i + 1
            if week in c["done"]:
                continue
            c["done"].append(week)
            self._close_running(("pro_league", "challengers"), before=when)
            made += self._challengers_week(c, key, week, when)
            made += 1 if self._league_week(c, key, week, when) else 0
        ep = episode_of(info["no"])
        if (len(c["t1"]) >= T1_SIZE and info["no"] % 3 == 2 and now >= info["end"] - KWC_DAYS * 86400
                and ep not in c["kwc"]):
            if self._kwc(c, key, ep, now) is not None:
                c["kwc"].append(ep)
                made += 1
        self.save(c)
        self._report_tier()
        return made

    def _repair(self, c):
        """Members who left the ladder: a pro is replaced by the best Challengers member; Challengers refills at the act's end."""
        if len(self.L.sim.bots) < 50:      # the shared ladder's roster has not loaded yet
            return
        c["t2"] = [pid for pid in c["t2"] if self._alive(pid)]
        if not c["t1"]:
            return
        gone = [pid for pid in c["t1"] if not self._alive(pid)]
        if not gone and len(c["t1"]) >= T1_SIZE:
            return
        c["t1"] = [pid for pid in c["t1"] if pid not in gone]
        ups = [r["pid"] for r in self._member_rows(c["t2"], ("challengers",), c["key"]) if r["pid"] != 0][:T1_SIZE - len(c["t1"])]
        c["t1"] += ups
        c["t2"] = [pid for pid in c["t2"] if pid not in ups]

    # ------------------------------------------------------------------ events
    def _challengers_week(self, c, key, week, when):
        """The members play a Challengers Week: two brackets of 16 (one, if there are fewer than 32). Returns how many."""
        members = [pid for pid in c["t2"] if self._alive(pid)]
        if len(members) < 16:
            return 0
        rng = random.Random(f"{key}:chl:{week}")
        order = list(members)
        rng.shuffle(order)
        groups = [order[:16], order[16:32]] if len(order) >= 32 else [order[:16]]
        if 0 in members and not any(0 in g for g in groups):
            groups[0][-1] = 0              # a member who plays is never left out of the draw
        made = 0
        for gi, grp in enumerate(groups):
            ents = [e for e in (self._entrant(pid) for pid in grp) if e]
            if len(ents) < 16:
                continue
            mine = 0 in grp
            name = f"Challengers Week {week}" + (f", Group {'AB'[gi]}" if len(groups) > 1 else "")
            st = ev.new_state("challengers", ents)
            self._insert("challengers", name, when, key, st, running=mine)
            if mine:
                self._inbox(f"{name} is ready. Your bracket waits for you until next Saturday at 20:00.", when)
            made += 1
        return made

    def _league_week(self, c, key, week, when):
        ents = [e for e in (self._entrant(pid) for pid in c["t1"]) if e]
        if len(ents) < 16:
            return None
        mine = 0 in c["t1"]
        st = ev.new_state("pro_league", ents)
        eid = self._insert("pro_league", f"Pro League Week {week}", when, key, st, running=mine)
        if mine:
            self._inbox(f"Pro League Week {week} is ready. Your bracket waits for you until next Saturday at 20:00.", when)
        return eid

    def _kwc(self, c, key, ep, now):
        keys = [k for k, no in c["acts"].items() if episode_of(no) == ep]
        pts = {}
        for k in keys:
            for r in self.standings(LEAGUE_KINDS, k):
                pts[r["pid"]] = pts.get(r["pid"], 0) + r["points"]
        ents = []
        for pid in c["t1"]:
            e = self._entrant(pid)
            if not e:
                continue
            e["points"] = pts.get(pid, 0)
            ents.append(e)
        if len(ents) < 16:
            return None
        ents.sort(key=lambda e: (-e["points"], -e["mmr"]))
        for i, e in enumerate(ents):
            e["seed"] = i + 1
        mine = 0 in c["t1"]
        st = ev.new_state("kwc", ents, seeded=True)
        eid = self._insert("kwc", f"Kuro World Cup E{ep}", now, key, st, running=mine)
        if mine:
            self._inbox(f"You are in the Kuro World Cup E{ep}, seeded {next(e['seed'] for e in ents if e['pid'] == 0)} of 16. "
                        "Play it before the act ends.", now)
        else:
            self._news([f"The Kuro World Cup E{ep} has been played."], [], now)
        return eid

    def _close_running(self, kinds, before=None):
        """Forfeit whatever is left of your bracket in events that have run out of time."""
        rows = self.L.store.q(f"SELECT id, state, created FROM events WHERE status='running' AND kind IN "
                              f"({','.join('?' * len(kinds))})", kinds)
        for r in rows:
            if before is not None and r["created"] >= before:
                continue
            st = json.loads(r["state"])
            while ev.pending_player_match(st):
                ev.forfeit_player(st)
                ev.progress(st, self.L.sim)
            ev.progress(st, self.L.sim)
            self.L.events.save(r["id"], st)
            p = self.L.player()
            self.L.finish_event(r["id"], st, p)
            self.L.save_player(p)

    # ------------------------------------------------------------------ the end of an act
    def act_change(self, c, old_key, new_key, now):
        """Challengers forms from the Legend League, the Pro League from Challengers, then the movers."""
        self._close_running(("pro_league", "kwc", "challengers_open", "challengers"))
        g = self.legend()
        legend = [r for r in self.legend_rows(g) if r["placed"]] if g["key"] == old_key else []
        c["legend_last"] = dict(key=old_key, rows=[dict(pid=r["pid"], name=self._name(r["pid"]), rating=r["rating"],
                                                         wins=r["wins"], losses=r["losses"]) for r in legend[:T2_SIZE]])
        alive = self._alive
        entry = dict(key=old_key, ts=now, formed=None, up=[], down=[], chl_up=[], chl_down=[], champion=None)
        nm = lambda pid, pts=None: dict(pid=pid, name=self._name(pid), points=pts)  # noqa: E731
        mine = []

        if not c["t2"] and not c["t1"]:
            # Challengers forms: the Legend League's top 32
            top = [r["pid"] for r in legend if alive(r["pid"])][:T2_SIZE]
            if len(top) >= 16:
                c["t2"], c["t2_since"] = top, new_key
                entry.update(formed="challengers", chl_up=[nm(pid, None) for pid in top])
                self._news([f"Challengers is formed: the Legend League's top {len(top)}, led by "
                            f"{', '.join(self._name(pid) for pid in top[:3])}."], [pid for pid in top[:3] if pid], now)
                if 0 in top:
                    mine.append(f"You made Challengers: you finished {top.index(0) + 1} of the Legend League. "
                                "Your Challengers Week bracket opens every Saturday at 20:00.")
        else:
            # Departed members must not consume a seat when we refill from Legend.
            c["t2"] = [pid for pid in c["t2"] if alive(pid)]
            chl = self._member_rows(c["t2"], ("challengers",), old_key)
            if not c["t1"]:
                if c["t2_since"] and c["t2_since"] <= old_key and len(chl) >= T1_SIZE:
                    # the Pro League forms: Challengers' top 16 after a full act
                    pros = [r["pid"] for r in chl[:T1_SIZE]]
                    c["t1"] = pros
                    c["t2"] = [pid for pid in c["t2"] if pid not in pros]
                    entry.update(formed="pro", up=[nm(r["pid"], r["points"]) for r in chl[:T1_SIZE]])
                    self._news([f"The Pro League is formed: {', '.join(self._name(pid) for pid in pros[:3])} and "
                                f"{len(pros) - 3} more earned it in Challengers."], [pid for pid in pros[:3] if pid], now)
                    if 0 in pros:
                        mine.append("You made it: you are one of the first 16 pros. The Pro League starts this act.")
            else:
                # Fill vacant pro seats by the finished act's standings before
                # exchanging the usual four, without relegating departed pros.
                c["t1"] = [pid for pid in c["t1"] if alive(pid)]
                t1 = set(c["t1"])
                vacancies = max(0, T1_SIZE - len(t1))
                ups = [r for r in chl if r["pid"] not in t1][:vacancies + MOVERS]
                table = self._member_rows(c["t1"], LEAGUE_KINDS, old_key)
                downs = list(reversed(table))[:max(0, len(ups) - vacancies)]
                down_ids = {r["pid"] for r in downs}
                up_ids = {r["pid"] for r in ups}
                c["t1"] = [pid for pid in c["t1"] if pid not in down_ids] + [r["pid"] for r in ups]
                # the bottom 4 of Challengers drop back to the Legend League
                stay = [r for r in chl if r["pid"] not in up_ids]
                drop = list(reversed(stay))[:MOVERS]
                drop_ids = {r["pid"] for r in drop}
                c["t2"] = [pid for pid in c["t2"] if pid not in up_ids and pid not in drop_ids] + [r["pid"] for r in downs]
                entry.update(up=[nm(r["pid"], r["points"]) for r in ups], down=[nm(r["pid"], r["points"]) for r in downs],
                             chl_down=[nm(r["pid"], r["points"]) for r in drop],
                             champion=nm(table[0]["pid"], table[0]["points"]) if table else None)
                if ups:
                    story = f"Up to the Pro League: {', '.join(x['name'] for x in entry['up'])}."
                    if downs:
                        story += f" Down to Challengers: {', '.join(x['name'] for x in entry['down'])}."
                    self._news([story],
                               [x["pid"] for x in entry["up"] + entry["down"] if x["pid"]], now)
                if 0 in up_ids:
                    mine.append("You made it: you are a pro in the Pro League next act.")
                if 0 in down_ids:
                    mine.append("You dropped out of the Pro League. You are back in Challengers next act.")
                if 0 in drop_ids:
                    mine.append("You dropped out of Challengers. Win your way back through the Legend League.")
            # Challengers fills up to 32 again from the best of the Legend League who are not members
            taken = set(c["t1"]) | set(c["t2"]) | {x["pid"] for x in entry["chl_down"]}     # who just dropped can't bounce straight back
            fill = [r["pid"] for r in legend if r["pid"] not in taken and alive(r["pid"])][:max(0, T2_SIZE - len(c["t2"]))]
            c["t2"] += fill
            entry["chl_up"] = [nm(pid, None) for pid in fill]
            if fill:
                self._news([f"Up to Challengers from the Legend League: {', '.join(self._name(pid) for pid in fill[:6])}"
                            f"{' and more' if len(fill) > 6 else ''}."], [pid for pid in fill[:6] if pid], now)
            if 0 in fill:
                mine.append(f"You made Challengers: you finished {[r['pid'] for r in legend].index(0) + 1} of the Legend League.")
        if entry["formed"] or entry["up"] or entry["chl_up"] or entry["chl_down"]:
            c["log"].insert(0, entry)
            del c["log"][24:]
        for text in mine:
            self._inbox(text, now)

    # ------------------------------------------------------------------ telling people
    def _news(self, texts, ids, now):
        try:
            self.L.living._add([dict(ts=now, kind="circuit", text=t, ids=ids) for t in texts], [])
        except Exception:
            pass

    def _inbox(self, text, now):
        try:
            item = dict(ts=now, kind="circuit", text=text, ids=[])
            self.L.living._add([], [item])
        except Exception:
            pass

    def _report_tier(self):
        """The shared ladder keeps your tier for the act, so others see it and you can wear it as a title."""
        fn = getattr(self.L, "report_pro_tier", None)
        if fn:
            try:
                fn(self.tier())
            except Exception:
                pass

    # ------------------------------------------------------------------ the page
    def view(self):
        now = time.time()
        info = self.L.act_info(now) or self._fallback(now)
        key = info["key"]
        c = self.state()
        tier = self.tier()
        week = self.week_of(now, info)
        nxt = [t for t in saturdays(now, info["end"])]
        ep = episode_of(info["no"])
        kwc_at = info["end"] - KWC_DAYS * 86400 if info["no"] % 3 == 2 else None
        g = self.legend()
        if g["key"] != key:
            g = dict(key=key, at=0, m={}, last=[])
        rows = self.legend_rows(g)
        me = self.legend_me(g)
        top = self.view_legend(rows[:20])
        if me["games"] and not any(r["pid"] == 0 for r in rows[:20]):
            top += self.view_legend([r for r in rows if r["pid"] == 0])
        place = next((i + 1 for i, r in enumerate(rows) if r["pid"] == 0), None)
        why = self.legend_why_not()
        stage = "pro" if c["t1"] else "challengers" if c["t2"] else "legend"
        pro_due = bool(c["t2"]) and not c["t1"] and bool(c["t2_since"]) and c["t2_since"] <= key
        return dict(
            started=bool(c["t1"]), stage=stage, tier=tier, week=week, next_week=nxt[0] if nxt else None, act_end=info["end"],
            episode=ep, movers=MOVERS, t1_size=T1_SIZE, t2_size=T2_SIZE, pro_due=pro_due,
            legend=dict(rating=me["rating"], wins=me["wins"], losses=me["losses"], games=me["games"], placed=me["placed"],
                        place=me["place"], row=place, of=me["of"], members=len(rows), min_games=LEGEND_MIN_GAMES,
                        can_play=why is None, why=why, top=top, ranked=self.player_ranked(), line=round(self.legend_line()), best=round(self.player_best_mmr()),
                        last=c.get("legend_last")),
            league=self.view_rows(self.league_rows(key)) if c["t1"] else [],
            challengers=self.view_rows(self.challengers_rows(key)) if c["t2"] else [],
            log=c["log"][:6],
            kwc=dict(at=kwc_at, played=ep in c["kwc"], episode=ep, final_act=info["no"] % 3 == 2, pro_league=bool(c["t1"])))

    def view_legend(self, rows):
        p = self.L.player()
        c = self.state()
        t1, t2 = set(c["t1"]), set(c["t2"])
        out = []
        for r in rows:
            b = self.L.sim.bots.get(r["pid"])
            if r["pid"] == 0:
                out.append(dict(r, name=p["name"], race=p["race"], clan="", me=True, pro=0 in t1, chl=0 in t2))
            elif b:
                out.append(dict(r, name=b["name"], race=b["race"], clan=b.get("clan", ""), me=False, pro=r["pid"] in t1,
                                chl=r["pid"] in t2))
        return out

    @staticmethod
    def _fallback(now):
        key, start, end = season_bounds(now)
        return dict(key=key, start=start, end=end, no=0)
