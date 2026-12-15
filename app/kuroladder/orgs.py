"""StarCraft II organizations: a scene that moves with the ladder.

Eight to ten orgs, each with a main roster (two seats), an academy (three) and room for one trialist. Everything they do
is decided from results the app can see, never from dice alone:

  Contracts     Every contract runs to the end of an act (`until`, an act key). At the act's end the orgs look at how the
                player did: a pro who is still in the Pro League, a Challengers member, someone in the Legend League's top
                32, or anyone whose MMR held (no more than 100 below where it was when they signed) is kept for another
                act; the rest are let go. A pro who drops out of the Pro League moves to the academy if there is a seat.
  Window        The first TRANSFER_DAYS days of an act are the transfer window: orgs may sign players under contract
                elsewhere (a pro's call-up to another org's main roster). Outside it they sign free agents only.
  Signings      Main rosters hold Pro League players (before the Pro League forms: the top of the ladder). Academies sign
                unsigned Challengers members, then the Legend League's top 32 (before Challengers forms: the best ranked
                players from #17 to #64 on the ladder).
  Trials        A free agent who has climbed at least RISE MMR in a week (at least RISE_GAMES games, at the Diamond line
                or above) is brought in on a TRIAL_DAYS-day trial. At its end: kept (academy contract) if they played
                TRIAL_GAMES games and did not drop more than 50 MMR, passed on otherwise.
  Releases      Mid-act, an academy player who has fallen RELEASE_DROP below their signing MMR while on a losing run of
                five or more (and is not in Challengers or the Legend League's top 32) is released.
  Orgs          An org left with nobody under contract when the transfer window closes folds. New orgs form when there
                are fewer than ORG_MIN, or when four or more Challengers / Pro League players are unsigned.

You (pid 0): scouts watch for an MMR climb (RISE in a week), reaching Diamond or Masters, a top-32 Legend League place and
wins over higher-rated players. Two of those signals and an org with room watches you; it then offers a trial (an inbox
message; accept or decline on the Orgs page). A trial you pass becomes an academy contract. Challengers earns you a
direct academy offer, the Pro League a main-roster call-up. A contract is a tag, a roster place and news. It never moves a
rating or a bracket: nobody is placed in a tier by an org.

All of it lives on this PC (on the shared ladder too: other people do not see your orgs). Plain JSON in the store."""

import random
import time

from .core import lines, league_label

# All invented. The first eight are the orgs of 1.9 saves.
ORG_POOL = [("Aurora Protocol", "AUR"), ("Null Sector", "NUL"), ("Glasshouse", "GLS"), ("Tidal", "TDL"), ("Ember Line", "EMB"),
            ("Quiet Riot", "QRT"), ("Polar Nine", "PL9"), ("Second Sun", "2SN"), ("Hollow Crown", "HCR"), ("Static Bloom", "STB"),
            ("Iron Lotus", "ILT"), ("Low Orbit", "LOW"), ("Vesper", "VSP"), ("Copper Saints", "CPS"), ("Night Ferry", "NFY"),
            ("Kilowatt", "KWT"), ("Paper Moon", "PMN"), ("Red Shift", "RSH"), ("Blackwater Arc", "BWA"), ("Saltmarsh", "SLT")]
ORGS = ORG_POOL[:8]            # the founding eight (kept for callers of 1.9)
SEATS = 2                      # main roster
ACADEMY = 3
TRIAL_SLOTS = 1
ORG_MIN, ORG_MAX = 7, 10
EVERY = 600                    # seconds between two looks
TRANSFER_DAYS = 3
TRIAL_DAYS = 5
TRIAL_GAMES = 5
RISE, RISE_GAMES = 250, 10
RELEASE_DROP = 400
KEEP_DROP = 100
OFFER_DAYS = 4
DECLINE_DAYS = 14
FAIL_DAYS = 14
GIANT_GAP = 150                # a win over someone this much higher is a scouting signal
MOVES_PER_LOOK = 3             # news-making moves per look (the rest wait for the next one)
LOG_MAX = 150
SNAP_DAYS = 8
VERSION = 2


def next_key(key):
    y, m = (int(x) for x in key.split("-"))
    return f"{y + (m == 12):04d}-{1 if m == 12 else m + 1:02d}"


def _fmt(v):
    return f"{int(round(v)):,}"


def _signed(v):
    v = int(round(v))
    return f"+{v:,}" if v >= 0 else f"−{-v:,}"


class Orgs:
    def __init__(self, ladder):
        self.L = ladder
        self.rng = random.Random()

    # ------------------------------------------------------------------ state
    def state(self):
        s = self.L.store.get("orgs") or {}
        if s.get("v") != VERSION:
            s = self._migrate(s)
        return s

    def _blank_org(self, name, tag, now, key):
        return dict(name=name, tag=tag, since=now, act0=key, main=[], academy=[], trial=[])

    def _migrate(self, old):
        """1.9 saves: orgs were dicts of ids refilled every look. They become contracts to the end of this act."""
        now = time.time()
        key = self._key(now)
        s = dict(v=VERSION, orgs=[], me=None, offer=None, scout=None, declined={}, asked=old.get("asked") or {}, log=[], act=key,
                 window_until=0, at=0, trials={}, gone=[])
        for name, tag in ORGS:
            o = self._blank_org(name, tag, now, key)
            for kind in ("main", "academy"):
                for i in (old.get(kind) or {}).get(name) or []:
                    if i == 0:
                        continue
                    b = self.L.sim.bots.get(i)
                    if b:
                        o[kind].append(self._contract(i, b["mmr"], self._games(b), now, key))
            s["orgs"].append(o)
        me = old.get("me")
        if me and me.get("org") in dict(ORGS):
            kind = "main" if me.get("tier") == "t1" else "academy"
            best = self._my_mmr()
            s["me"] = dict(org=me["org"], kind=kind, since=me.get("since") or now, until=key, mmr0=best)
            o = self._org(s, me["org"])
            o[kind] = (o[kind] + [self._contract(0, best, 0, now, key)])[-(SEATS if kind == "main" else ACADEMY):]
        return s

    def save(self, s):
        self.L.store.set("orgs", s)

    @staticmethod
    def _contract(pid, mmr, games, now, until, end=None):
        c = dict(id=pid, since=now, until=until, mmr0=round(mmr or 0, 1), g0=int(games or 0))
        if end:
            c["end"] = end
        return c

    def _key(self, now):
        info = self.L.act_info(now)
        if info:
            return info["key"]
        return time.strftime("%Y-%m", time.gmtime(now))

    @staticmethod
    def _org(s, name):
        return next((o for o in s["orgs"] if o["name"] == name), None)

    def _bots(self):
        return {b["id"]: b for b in self.L.sim.bots.values() if b["id"] > 0 and not b.get("human")}

    @staticmethod
    def _games(b):
        return int(b.get("wins") or 0) + int(b.get("losses") or 0)

    def _my_mmr(self):
        try:
            return float(self.L.circuit.player_best_mmr()) or float(self.L.player().get("mmr") or 0)
        except Exception:
            return float(self.L.player().get("mmr") or 0)

    def _name(self, pid):
        if pid == 0:
            return self.L.player()["name"]
        b = self.L.sim.bots.get(pid)
        return b["name"] if b else "a player who left the ladder"

    def _where(self, s, pid):
        """(org, kind) of a contract, or (None, None)."""
        for o in s["orgs"]:
            for kind in ("main", "academy", "trial"):
                for c in o[kind]:
                    if c["id"] == pid:
                        return o, kind
        return None, None

    def _signed(self, s):
        return {c["id"] for o in s["orgs"] for k in ("main", "academy", "trial") for c in o[k]}

    def _log(self, s, now, kind, text, ids, org=None, mine=False):
        if getattr(self, "_quiet", False):
            return                                  # the first look: the scene as it already stands is not news
        s["log"].insert(0, dict(ts=now, kind=kind, text=text, ids=[i for i in ids if i is not None], org=org))
        del s["log"][LOG_MAX:]
        if mine:
            self._inbox(text, now)

    def _dm(self, kind, o, why, squad="academy"):
        """A player of that org whispers you about it now and then (botdm.py; on the shared ladder the service writes it)."""
        if getattr(self, "_quiet", False) or not o:
            return
        ids = [c["id"] for k in ("main", "academy") for c in o.get(k) or [] if c["id"] > 0 and c["id"] in self.L.sim.bots]
        if not ids:
            return
        try:
            from .botdm import queue_event
            queue_event(self.L, kind, o["name"], self.rng.choice(ids), "; ".join(why or [])[:200], squad)
        except Exception:
            pass

    def _inbox(self, text, now, link="orgs"):
        try:
            self.L.living._add([], [dict(ts=now, kind="org", text=text, ids=[], link=link)])
        except Exception:
            pass

    # ------------------------------------------------------------------ form (from daily snapshots)
    def _snaps(self):
        if getattr(self, "_sc", None) is None:
            self._sc = self.L.store.get("org_snaps") or []
        return self._sc

    def _snapshot(self, now):
        """Once a day: MMR and games played of everyone near the top (and everyone under contract, and you)."""
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        snaps = self._snaps()
        if snaps and snaps[-1][0] == day:
            return
        line = lines()["lines"][3]
        s = self.L.store.get("orgs") or {}
        keep = {c["id"] for o in s.get("orgs", []) for k in ("main", "academy", "trial") for c in o[k]}
        row = {}
        for b in self._bots().values():
            if b["mmr"] >= line - 300 or b["id"] in keep:
                row[str(b["id"])] = [round(b["mmr"]), self._games(b)]
        p = self.L.player()
        row["0"] = [round(self._my_mmr()), int(p.get("wins") or 0) + int(p.get("losses") or 0)]
        snaps.append([day, now, row])
        self._sc = snaps[-SNAP_DAYS:]
        self.L.store.set("org_snaps", self._sc)

    def form(self, pid, now=None):
        """(MMR change, games) over the last week, from the oldest snapshot no more than seven days old; None if unknown."""
        now = now or time.time()
        if pid == 0:
            p = self.L.player()
            mmr, games = self._my_mmr(), int(p.get("wins") or 0) + int(p.get("losses") or 0)
        else:
            b = self.L.sim.bots.get(pid)
            if not b:
                return None
            mmr, games = b["mmr"], self._games(b)
        for day, ts, row in self._snaps():
            if now - ts <= 7 * 86400 + 3600 and str(pid) in row:
                m0, g0 = row[str(pid)]
                if now - ts < 86400 * 0.9:
                    return None            # not a day's history yet
                return dict(delta=mmr - m0, games=games - g0, days=max(1, round((now - ts) / 86400)))
        return None

    # ------------------------------------------------------------------ what the circuit says
    def _circuit(self, now):
        C = self.L.circuit
        key = self._key(now)
        t1, t2 = list(C.t1()), list(C.t2())
        try:
            chl = {r["pid"]: (i + 1, r["points"]) for i, r in enumerate(C.challengers_rows(key))} if t2 else {}
        except Exception:
            chl = {}
        try:
            legend = {r["pid"]: (i + 1, r["rating"]) for i, r in enumerate(C.legend_rows()) if r["placed"] and i < 32}
        except Exception:
            legend = {}
        return dict(t1=t1, t2=t2, chl=chl, legend=legend, formed=bool(t1))

    def _secure(self, pid, cx):
        """In the Pro League, Challengers or the Legend League's top 32: a place earned this act."""
        return pid in cx["t1"] or pid in cx["t2"] or pid in cx["legend"]

    # ------------------------------------------------------------------ the look
    def tick(self, now=None, force=False):
        now = now or time.time()
        s = self.state()
        if len(self.L.sim.bots) < 50:              # the shared ladder's roster has not loaded yet
            return s
        if not force and now - s.get("at", 0) < EVERY:
            return s
        s["at"] = now
        self._sc = None
        self._snapshot(now)
        key = self._key(now)
        cx = self._circuit(now)
        bots = self._bots()
        moves = [0]

        def budget():
            moves[0] += 1
            return moves[0] <= MOVES_PER_LOOK

        if not s.get("seeded"):
            # a new save (or one from 1.9): the rosters as they already stand, filled at once and without news
            s["seeded"] = True
            s["act"] = key
            self._quiet = True
            try:
                self._main_fill(s, now, key, cx, bots, lambda: True)
                self._academy_fill(s, now, key, cx, bots, lambda: True)
            finally:
                self._quiet = False
        if s.get("act") != key:
            self._act_end(s, s.get("act"), key, now, cx, bots)
        self._gone(s, bots, now)
        self._orgs_fold_and_form(s, now, key, cx)
        self._trials_end(s, now, key, cx)
        self._releases(s, now, cx, budget)
        self._main_fill(s, now, key, cx, bots, budget)
        self._academy_fill(s, now, key, cx, bots, budget)
        self._trials_start(s, now, key, cx, bots, budget)
        self._scout_me(s, now, key, cx)
        self.save(s)
        return s

    def _gone(self, s, bots, now):
        """Players who left the ladder leave their orgs."""
        for o in s["orgs"]:
            for kind in ("main", "academy", "trial"):
                o[kind] = [c for c in o[kind] if c["id"] == 0 or c["id"] in bots]

    def _act_end(self, s, old, key, now, cx, bots):
        """Contracts that ran to the end of the act: kept or let go, from the act's results. Then the window opens."""
        s["act"] = key
        info = self.L.act_info(now)
        # the window is the act's first days; an app that was closed through them still gets a day of it
        s["window_until"] = max((info["start"] if info else now) + TRANSFER_DAYS * 86400, now + 86400)
        if not old:
            return
        kept, gone = 0, 0
        for o in s["orgs"]:
            for kind in ("main", "academy"):
                stay = []
                for c in o[kind]:
                    if c.get("until", old) > old:
                        stay.append(c)
                        continue
                    pid = c["id"]
                    mmr = self._my_mmr() if pid == 0 else (bots[pid]["mmr"] if pid in bots else None)
                    if mmr is None:
                        continue
                    name = self._name(pid)
                    if kind == "main" and cx["formed"] and pid not in cx["t1"]:
                        if pid in cx["t2"] and len(o["academy"]) < ACADEMY:
                            c.update(until=key, mmr0=round(mmr, 1))
                            o["academy"].append(c)
                            self._log(s, now, "move", f"{name} drops out of the Pro League and moves to {o['name']}'s academy.", [pid], o["name"], pid == 0)
                            if pid == 0:
                                s["me"].update(kind="academy", until=key)
                        else:
                            self._log(s, now, "release", f"{o['name']} let {name}'s contract run out after dropping out of the Pro League.", [pid], o["name"], pid == 0)
                            if pid == 0:
                                s["me"] = None
                        gone += 1
                        continue
                    ok = self._secure(pid, cx) or mmr >= c["mmr0"] - KEEP_DROP or (kind == "main" and not cx["formed"] and self._top(pid, 32))
                    if ok:
                        c.update(until=key)
                        stay.append(c)
                        kept += 1
                        if pid == 0:
                            s["me"]["until"] = key
                            self._inbox(f"{o['name']} renewed your contract through the new act.", now)
                    else:
                        self._log(s, now, "release", f"{o['name']} let {name}'s contract run out: {_fmt(c['mmr0'])} to {_fmt(mmr)} MMR over the contract.", [pid], o["name"], pid == 0)
                        gone += 1
                        if pid == 0:
                            s["me"] = None
                o[kind] = stay
            o["trial"] = [c for c in o["trial"] if c["id"] == 0]      # trials of bots end with the act; yours runs on
        self._log(s, now, "window", f"The transfer window is open for {TRANSFER_DAYS} days: {kept} contract{'s' if kept != 1 else ''} renewed, "
                  f"{gone} ran out.", [])

    def _top(self, pid, n):
        rows = [b for b in self.L.sim.standings(None) if b.get("id") and b["id"] > 0 and not b.get("human")][:n]
        return any(b["id"] == pid for b in rows)

    def _orgs_fold_and_form(self, s, now, key, cx):
        if now < s.get("window_until", 0):
            return
        if s.get("fold_checked") != key:
            s["fold_checked"] = key
            for o in list(s["orgs"]):
                if not (o["main"] or o["academy"] or o["trial"]) and o.get("act0") != key and len(s["orgs"]) > 1:
                    s["orgs"].remove(o)
                    s["gone"] = (s.get("gone", []) + [o["name"]])[-8:]
                    self._log(s, now, "fold", f"{o['name']} [{o['tag']}] have folded: nobody under contract when the transfer window closed.", [], o["name"])
        signed = self._signed(s)
        unsigned = [pid for pid in cx["t1"] + cx["t2"] if pid not in signed and pid != 0]
        if len(s["orgs"]) < ORG_MIN or (len(unsigned) >= 4 and len(s["orgs"]) < ORG_MAX):
            have = {o["name"] for o in s["orgs"]} | set(s.get("gone", []))
            pool = [x for x in ORG_POOL if x[0] not in have]
            if pool:
                name, tag = pool[0]
                s["orgs"].append(self._blank_org(name, tag, now, key))
                why = f"with {len(unsigned)} circuit players unsigned" if len(s["orgs"]) > ORG_MIN else "to fill out the scene"
                self._log(s, now, "new", f"New org: {name} [{tag}] enter the scene {why}.", [], name)

    def _releases(self, s, now, cx, budget):
        for o in s["orgs"]:
            for c in list(o["academy"]):
                pid = c["id"]
                if pid == 0 or self._secure(pid, cx):
                    continue
                b = self.L.sim.bots.get(pid)
                if not b:
                    continue
                if b["mmr"] <= c["mmr0"] - RELEASE_DROP and int(b.get("streak") or 0) <= -5:
                    if not budget():
                        return
                    o["academy"].remove(c)
                    self._log(s, now, "release", f"{o['name']} release {b['name']} after a {-b['streak']}-game losing run: "
                              f"{_fmt(c['mmr0'])} to {_fmt(b['mmr'])} MMR since signing.", [pid], o["name"])

    def _weakest_org(self, s, kind, cap):
        cands = [o for o in s["orgs"] if len(o[kind]) < cap]
        if not cands:
            return None
        return min(cands, key=lambda o: (len(o["main"]) + len(o["academy"]), o["name"]))

    def _main_fill(self, s, now, key, cx, bots, budget):
        if cx["formed"]:
            wanted = [pid for pid in cx["t1"] if pid in bots]
            why = "made the Pro League"
        else:
            wanted = [b["id"] for b in self.L.sim.standings(None) if b.get("id") in bots][:16]
            why = "top 16 on the ladder"
        window = now < s.get("window_until", 0)
        for pid in wanted:
            o, kind = self._where(s, pid)
            if kind == "main":
                continue
            b = bots[pid]
            if o and len(o["main"]) < SEATS:          # promoted within the org
                if not budget():
                    return
                c = next(c for c in o[kind] if c["id"] == pid)
                o[kind].remove(c)
                o["main"].append(self._contract(pid, b["mmr"], self._games(b), now, key))
                self._log(s, now, "promote", f"{o['name']} promote {b['name']} to the main roster ({why}, {_fmt(b['mmr'])} MMR).", [pid], o["name"])
                continue
            if o and not window:
                continue                              # under contract: other orgs wait for the window
            dest = self._weakest_org(s, "main", SEATS)
            if not dest:
                continue
            if not budget():
                return
            if o:
                c = next(c for c in o[kind] if c["id"] == pid)
                o[kind].remove(c)
                text = f"Transfer: {dest['name']} sign {b['name']} from {o['name']} for their main roster ({why})."
                k = "transfer"
            else:
                text = f"{dest['name']} sign {b['name']} to their main roster ({why}, {_fmt(b['mmr'])} MMR)."
                k = "sign"
            dest["main"].append(self._contract(pid, b["mmr"], self._games(b), now, key))
            self._log(s, now, k, text, [pid], dest["name"])

    def _academy_fill(self, s, now, key, cx, bots, budget):
        signed = self._signed(s)
        cands = []
        for pid, (place, pts) in sorted(cx["chl"].items(), key=lambda kv: kv[1][0]):
            if pid in bots and pid not in signed and pid not in cx["t1"]:
                cands.append((pid, f"Challengers member, {place}{_th(place)} on {pts} point{'s' if pts != 1 else ''}" if pts else "Challengers member"))
        for pid, (place, rating) in sorted(cx["legend"].items(), key=lambda kv: kv[1][0]):
            if pid in bots and pid not in signed and pid not in cx["t1"] and pid not in cx["t2"]:
                cands.append((pid, f"#{place} in the Legend League at {_fmt(rating)}"))
        if not cx["t2"]:
            # before Challengers forms the academies scout the ladder itself: the best ranked players not on a main roster
            taken = signed | {pid for pid, _ in cands}
            ranked = [b for b in self.L.sim.standings(None) if b.get("id") in bots]
            for i, b in enumerate(ranked[:64]):
                if b["id"] not in taken and b["id"] not in cx["t1"] and i >= 16:
                    cands.append((b["id"], f"#{i + 1} on the ladder at {_fmt(b['mmr'])} MMR"))
        window = now < s.get("window_until", 0)
        for pid, why in cands:
            dest = self._weakest_org(s, "academy", ACADEMY)
            out = None
            if not dest and window and (pid in cx["t2"] or pid in cx["legend"]):
                # the window: an org lets an academy player who has not earned a circuit place go for one who has
                for o in sorted(s["orgs"], key=lambda o: o["name"]):
                    loose = [c for c in o["academy"] if c["id"] != 0 and not self._secure(c["id"], cx) and c["id"] in bots]
                    if loose:
                        dest, out = o, min(loose, key=lambda c: bots[c["id"]]["mmr"])
                        break
            if not dest or not budget():
                return
            b = bots[pid]
            if out:
                dest["academy"].remove(out)
                why += f"; {bots[out['id']]['name']} leaves to make room"
            dest["academy"].append(self._contract(pid, b["mmr"], self._games(b), now, key))
            self._log(s, now, "sign", f"{dest['name']} sign {b['name']} to their academy ({why}).", [pid] + ([out["id"]] if out else []), dest["name"])

    def _trials_start(self, s, now, key, cx, bots, budget):
        line = lines()["lines"][4]
        signed = self._signed(s)
        tried = s.setdefault("trials", {})
        rising = []
        for pid, b in bots.items():
            if pid in signed or b["mmr"] < line or now - tried.get(str(pid), 0) < 30 * 86400:
                continue
            f = self.form(pid, now)
            if f and f["delta"] >= RISE and f["games"] >= RISE_GAMES:
                rising.append((f["delta"], pid, f))
        rising.sort(reverse=True)
        for delta, pid, f in rising[:2]:
            dest = next((o for o in sorted(s["orgs"], key=lambda o: (len(o["academy"]), o["name"]))
                         if len(o["trial"]) < TRIAL_SLOTS and len(o["academy"]) < ACADEMY + 1), None)
            if not dest or not budget():
                return
            b = bots[pid]
            dest["trial"].append(self._contract(pid, b["mmr"], self._games(b), now, key, end=now + TRIAL_DAYS * 86400))
            tried[str(pid)] = now
            self._log(s, now, "trial", f"{dest['name']} bring in {b['name']} on a {TRIAL_DAYS}-day trial after climbing {_signed(delta)} MMR "
                      f"in {f['days']} day{'s' if f['days'] != 1 else ''} ({f['games']} games, now {_fmt(b['mmr'])}).", [pid], dest["name"])

    def _trials_end(self, s, now, key, cx):
        for o in s["orgs"]:
            for c in list(o["trial"]):
                if c.get("end", 0) > now:
                    continue
                o["trial"].remove(c)
                pid = c["id"]
                if pid == 0:
                    self._my_trial_end(s, o, c, now, key, cx)
                    continue
                b = self.L.sim.bots.get(pid)
                if not b:
                    continue
                d, g = b["mmr"] - c["mmr0"], self._games(b) - c["g0"]
                if g >= TRIAL_GAMES and d >= -50:
                    out = self._make_room(s, o, now, cx)
                    o["academy"].append(self._contract(pid, b["mmr"], self._games(b), now, self._until(now, key)))
                    self._log(s, now, "trial_pass", f"{o['name']} sign {b['name']} after the trial: {_signed(d)} MMR in {g} games." +
                              (f" {out} makes way." if out else ""), [pid], o["name"])
                else:
                    self._log(s, now, "trial_fail", f"{o['name']} pass on {b['name']} after the trial: {_signed(d)} MMR in {g} games.", [pid], o["name"])

    def _until(self, now, key):
        """A contract signed late in an act runs through the next one too."""
        info = self.L.act_info(now)
        if info and info["end"] - now < 10 * 86400:
            return next_key(key)
        return key

    def _make_room(self, s, o, now, cx):
        """A full academy lets its player in the worst form go to make a seat. Returns their name, or None."""
        if len(o["academy"]) < ACADEMY:
            return None
        cands = [c for c in o["academy"] if c["id"] != 0 and not self._secure(c["id"], cx) and c["id"] in self.L.sim.bots]
        if not cands:
            return None
        worst = min(cands, key=lambda c: self.L.sim.bots[c["id"]]["mmr"] - c["mmr0"])
        o["academy"].remove(worst)
        name = self.L.sim.bots[worst["id"]]["name"]
        self._log(s, now, "release", f"{o['name']} release {name} to make room in the academy.", [worst["id"]], o["name"])
        return name

    # ------------------------------------------------------------------ you
    def signals(self, now=None):
        """What a scout sees in your results: a list of (key, text, weight)."""
        now = now or time.time()
        out = []
        f = self.form(0, now)
        if f and f["delta"] >= RISE and f["games"] >= 5:
            out.append(("climb", f"{_signed(f['delta'])} MMR in {f['days']} day{'s' if f['days'] != 1 else ''} ({f['games']} games)", 1))
        ln = lines()["lines"]
        try:
            ranked = self.L.circuit.player_ranked()
        except Exception:
            ranked = bool(self.L.player().get("ranked"))
        best = self._my_mmr()
        if ranked and best >= ln[5]:
            out.append(("league", f"reached Masters ({_fmt(best)} MMR)", 2))
        elif ranked and best >= ln[4]:
            out.append(("league", f"reached Diamond ({_fmt(best)} MMR)", 1))
        try:
            me = self.L.circuit.legend_me()
            if me.get("placed") and me.get("place") and me["place"] <= 32:
                out.append(("legend", f"#{me['place']} in the Legend League ({me['rating']} rating)", 2 if me["place"] <= 16 else 1))
        except Exception:
            pass
        rows = self.L.store.q("SELECT opp_name, opp_mmr, mmr_before FROM matches WHERE kind IN ('ranked','event','legend') AND outcome='win' "
                              "AND ts > ? AND opp_mmr IS NOT NULL AND mmr_before IS NOT NULL AND opp_mmr - mmr_before >= ? ORDER BY opp_mmr DESC",
                              (now - 14 * 86400, GIANT_GAP))
        if len(rows) >= 2:
            out.append(("giant", f"{len(rows)} wins over higher-rated players in two weeks (best: {rows[0]['opp_name']}, {_fmt(rows[0]['opp_mmr'])})", 1))
        return out

    def _scout_me(self, s, now, key, cx):
        if s.get("offer") and s["offer"]["until"] < now:
            s["offer"] = None
        if s.get("offer"):
            return
        me = s.get("me")
        tier = self.L.circuit.tier()
        # earned places first: Challengers brings an academy offer, the Pro League a call-up
        if tier == "t1" and not (me and me["kind"] == "main") and now - s["asked"].get("t1", 0) > 14 * 86400:
            org = self._org(s, me["org"]) if me else None
            org = org if org and len(org["main"]) < SEATS else self._weakest_org(s, "main", SEATS + 1)
            if org:
                self._offer(s, org, "main", now, f"{org['name']} are calling you up: you made the Pro League, and they want you on the main roster.", [])
                s["asked"]["t1"] = now
            return
        if tier == "t2" and not me and now - s["asked"].get("t2", 0) > 14 * 86400:
            org = self._weakest_org(s, "academy", ACADEMY + 1)
            if org:
                self._offer(s, org, "academy", now, f"{org['name']}'s academy has been watching your games. You earned a place in Challengers, and they want you on the roster.", [])
                s["asked"]["t2"] = now
            return
        if me or now - s["asked"].get("trial", 0) < 3 * 86400 or now - s.get("failed", 0) < FAIL_DAYS * 86400:
            return
        sig = self.signals(now)
        score = sum(w for _, _, w in sig)
        sc = s.get("scout")
        if score < 2:
            if sc and now - sc["since"] > 7 * 86400:
                s["scout"] = None                     # they lost interest
            return
        declined = s.get("declined", {})
        # a bot on trial does not stop an org trying you out as well (your trial is a seat of its own)
        orgs = [o for o in s["orgs"] if now - declined.get(o["name"], 0) > DECLINE_DAYS * 86400]
        if not orgs:
            return
        reasons = [t for _, t, _ in sig]
        if not sc or not self._org(s, sc["org"]) or sc["org"] not in {o["name"] for o in orgs}:
            o = min(orgs, key=lambda o: (len(o["academy"]), len(o["main"]), o["name"]))
            s["scout"] = dict(org=o["name"], since=now, why=reasons)
            self._inbox(f"Scouts from {o['name']} have been watching your games: {'; '.join(reasons)}.", now)
            self._dm("scout", o, reasons)
            self._log(s, now, "scout", f"{o['name']} are scouting {self._name(0)}.", [0], o["name"])
            if score < 3:
                return
        sc = s["scout"]
        if score >= 3 or now - sc["since"] >= 12 * 3600:
            o = self._org(s, sc["org"])
            self._offer(s, o, "trial", now, f"{o['name']} want you on a {TRIAL_DAYS}-day academy trial. Their scouts noted: {'; '.join(reasons)}.", reasons)
            s["asked"]["trial"] = now

    def _offer(self, s, org, kind, now, text, why):
        s["offer"] = dict(org=org["name"], tag=org["tag"], kind=kind, tier={"main": "t1", "academy": "t2"}.get(kind, "trial"), ts=now,
                          until=now + OFFER_DAYS * 86400, text=text, why=why)
        self._inbox(text + " Answer on the Orgs page.", now)
        if kind == "trial":
            self._dm("trial", org, why)

    def _my_games(self, since):
        r = self.L.store.one("SELECT COUNT(*) n, SUM(outcome='win') w FROM matches WHERE kind IN ('ranked','event','legend') AND outcome IN ('win','loss') AND ts >= ?", (since,))
        return int((r or {}).get("n") or 0), int((r or {}).get("w") or 0)

    def _my_trial_end(self, s, o, c, now, key, cx):
        n, w = self._my_games(c["since"])
        d = self._my_mmr() - c["mmr0"]
        if n >= TRIAL_GAMES and (d >= -75 or w * 2 >= n):
            out = self._make_room(s, o, now, cx)
            o["academy"].append(self._contract(0, self._my_mmr(), 0, now, self._until(now, key)))
            s["me"] = dict(org=o["name"], kind="academy", since=now, until=self._until(now, key), mmr0=round(self._my_mmr(), 1))
            self._log(s, now, "trial_pass", f"{o['name']} sign {self._name(0)} after the trial: {w}–{n - w}, {_signed(d)} MMR." +
                      (f" {out} makes way." if out else ""), [0], o["name"])
            self._inbox(f"You passed your trial: {o['name']} signed you to their academy ({w}–{n - w} in the trial, {_signed(d)} MMR).", now)
        else:
            s["me"] = None
            s["failed"] = now
            why = f"you played {n} of the {TRIAL_GAMES} games they wanted" if n < TRIAL_GAMES else f"{w}–{n - w}, {_signed(d)} MMR"
            result = f"{n} of {TRIAL_GAMES} required games played" if n < TRIAL_GAMES else why
            self._log(s, now, "trial_fail", f"{o['name']} pass on {self._name(0)} after the trial ({result}).", [0], o["name"])
            self._inbox(f"{o['name']} passed on you after the trial: {why}.", now)

    def answer(self, accept, now=None):
        now = now or time.time()
        with self.L.lock:
            s = self.tick(now)
            o = s.get("offer")
            if not o:
                raise ValueError("There is no offer to answer.")
            org = self._org(s, o["org"])
            if not org:
                s["offer"] = None
                self.save(s)
                raise ValueError("That org has folded.")
            key = self._key(now)
            if accept:
                self._drop(s)
                kind = o.get("kind") or {"t1": "main", "t2": "academy"}[o["tier"]]
                best = self._my_mmr()
                if kind == "trial":
                    org["trial"].append(self._contract(0, best, 0, now, key, end=now + TRIAL_DAYS * 86400))
                    s["me"] = dict(org=org["name"], kind="trial", since=now, until=key, end=now + TRIAL_DAYS * 86400, mmr0=round(best, 1))
                    self._log(s, now, "trial", f"{org['name']} bring in {self._name(0)} on a {TRIAL_DAYS}-day trial.", [0], org["name"])
                else:
                    seats = SEATS if kind == "main" else ACADEMY
                    if len(org[kind]) >= seats:
                        c = org[kind].pop()
                        self._log(s, now, "release", f"{org['name']} release {self._name(c['id'])} to make room.", [c["id"]], org["name"])
                    org[kind].append(self._contract(0, best, 0, now, self._until(now, key)))
                    s["me"] = dict(org=org["name"], kind=kind, since=now, until=self._until(now, key), mmr0=round(best, 1))
                    self._log(s, now, "sign", f"{org['name']} sign {self._name(0)} to their {'main roster' if kind == 'main' else 'academy'}.", [0], org["name"])
                s["scout"] = None
            else:
                s.setdefault("declined", {})[o["org"]] = now
                s["scout"] = None
            s["offer"] = None
            self.save(s)
            return self.view(now)

    def _drop(self, s):
        for o in s["orgs"]:
            for kind in ("main", "academy", "trial"):
                o[kind] = [c for c in o[kind] if c["id"] != 0]
        s["me"] = None

    def leave(self, now=None):
        now = now or time.time()
        with self.L.lock:
            s = self.state()
            if s.get("me"):
                self._log(s, now, "leave", f"{self._name(0)} leaves {s['me']['org']}.", [0], s["me"]["org"])
            self._drop(s)
            self.save(s)
            return self.view(now)

    def tag(self):
        """Your org's tag, if you are signed (shown on your profile)."""
        s = self.state()
        me = s.get("me")
        o = self._org(s, me["org"]) if me else None
        return o["tag"] if o else None

    def tags(self):
        """pid -> org tag for everyone under contract (for tables)."""
        s = self.state()
        return {c["id"]: o["tag"] for o in s["orgs"] for k in ("main", "academy", "trial") for c in o[k]}

    def log(self, limit=60):
        return list(self.state().get("log", []))[:limit]

    def view(self, now=None):
        now = now or time.time()
        with self.L.lock:
            s = self.tick(now)
            bots, p = self._bots(), self.L.player()

            def who(c, kind):
                i = c["id"]
                f = self.form(i, now)
                base = dict(id=i, kind=kind, since=c["since"], until=c.get("until"), end=c.get("end"), form=round(f["delta"]) if f else None)
                if i == 0:
                    return dict(base, name=p["name"], race=p.get("race"), league="you", me=True)
                b = bots.get(i)
                if not b:
                    return None
                return dict(base, name=b["name"], race=b.get("race"),
                            league=league_label(b["mmr"]) if self.L.sim.is_ranked(b) else "Unranked", mmr=round(b["mmr"]))
            orgs = [dict(name=o["name"], tag=o["tag"], since=o["since"],
                         main=[w for w in (who(c, "main") for c in o["main"]) if w],
                         academy=[w for w in (who(c, "academy") for c in o["academy"]) if w],
                         trial=[w for w in (who(c, "trial") for c in o["trial"]) if w]) for o in s["orgs"]]
            me = s.get("me")
            mo = self._org(s, me["org"]) if me else None
            sig = self.signals(now) if not me else []
            return dict(orgs=orgs, offer=s.get("offer"), me=dict(me, tag=mo["tag"]) if me and mo else None, tier=self.L.circuit.tier(),
                        circuit_started=bool(self.L.circuit.t1()), log=s.get("log", [])[:40], scout=s.get("scout"),
                        window=dict(open=now < s.get("window_until", 0), until=s.get("window_until", 0), act=s.get("act")),
                        signals=[dict(key=k, text=t, weight=w) for k, t, w in sig],
                        rules=dict(main=SEATS, academy=ACADEMY, trial_days=TRIAL_DAYS, trial_games=TRIAL_GAMES, rise=RISE,
                                   transfer_days=TRANSFER_DAYS, giant_gap=GIANT_GAP))


def _th(n):
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
