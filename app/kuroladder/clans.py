"""StarCraft II clans: a name, a tag and a roster of up to thirty players, people and bots together.

  Shared ladder   The clans are kept by the service (server/src/clans.js), so everyone on the ladder sees the same
                  ones. This file only asks the service and shapes its answers for the pages.
  Private ladder  The same thing kept on this PC: the tags the bots have always worn are their clans, you can found
                  your own, invite bots (they answer after a few minutes and can say no), ask to join one, leave, kick.
                  A few bots change clans every ten minutes, also for the time the app was closed (up to a day of it).

Both give the pages the same answers (view, detail, do), so there is one Clans page.
A clan's rating is the mean MMR of its five best members who have ever finished placements; it needs three of them
to have a place on the clan ladder. Clans never change anybody's MMR."""

import json
import random
import re
import time

from .core import PLACEMENTS, league_label

TOP_N, MIN_ROSTER, MAX_MEMBERS, MAX_CLANS = 5, 3, 30, 140
INVITE_DAYS, REFUSED_DAYS, MAX_PENDING, MAX_REQUESTS = 7, 3, 15, 3
SLOW, SAMPLE, JOIN_P, LEAVE_P, FOUND_P = 600, 3, 0.06, 0.10, 0.004
NAME_MIN, NAME_MAX, TAG_MIN, TAG_MAX, ABOUT_MAX = 3, 24, 2, 5, 160
LIMITS = dict(top_n=TOP_N, min_roster=MIN_ROSTER, max_members=MAX_MEMBERS, name_min=NAME_MIN, name_max=NAME_MAX, tag_min=TAG_MIN,
              tag_max=TAG_MAX, about_max=ABOUT_MAX, invite_days=INVITE_DAYS)

# The same invented names as the service uses (server/src/clans.js: SEED_NAMES), so a tag means the same clan in both modes.
SEED_NAMES = {
    "KR": "Kill Ratio", "VX": "Vox Nihil", "NOX": "Nox Arcade", "ZEN": "Zen Garden Arson", "ASH": "Ashfall", "ION": "Ion Drift",
    "RVN": "Ravenous Few", "ODN": "Odd Ones", "SOL": "Solstice Shift", "LUX": "Luxury Problems", "FEN": "Fenlight", "TAO": "Tao of Cheese",
    "ARK": "Arkade", "HEX": "Hexed Out", "MYR": "Myriad Hands", "ONI": "Oni Hours", "PAX": "Pax Macro", "QRT": "Quarter Past Late",
    "RIFT": "Riftwalkers", "SKY": "Skyhook Union", "TIDE": "Tidebreak", "UMB": "Umbra Division", "VOID": "Void Hours", "WREN": "Wrens",
    "YRS": "Years Late", "ZRK": "Zerk", "BLD": "Bloodwork", "CRW": "Crowbar Diplomacy", "DSK": "Dusk Shift", "EMB": "Embargo",
    "FRST": "Frostbitten", "GLM": "Gloom Standard", "HVN": "Havenless", "IRN": "Ironlung", "JNX": "Jinxed Again", "KLN": "Kiln",
    "LNR": "Lunar Debt", "MRK": "Murk", "NTH": "Nth Degree", "ORB": "Orbital Decay",
}
SQUAD = {"x": " X", "z": " Zero", "s": " Reserve"}
ADJ = ["Sleepless", "Tilted", "Floating", "Unscouted", "Salty", "Feral", "Hollow", "Borrowed", "Loud", "Burnt", "Idle", "Overdue",
       "Midnight", "Hungover", "Reckless", "Petty", "Crooked", "Last Call", "Cold", "Broke", "Stubborn", "Shameless", "Rented", "Bitter"]
NOUN = ["Overlords", "Pylons", "Depots", "Drones", "Larvae", "Macro Club", "Creep Tumors", "Gateways", "Reapers", "Rally Points",
        "Supply Block", "Third Base", "Proxy", "Scouts", "Hotkeys", "Workers", "Build Order", "Ramp", "Hatchery", "Barcode", "Nydus", "Rematch"]
ABOUTS = [
    "Ladder at night, regrets by morning.", "We scout. We just don't react.", "Beer league macro. Bring your own excuses.",
    "Founded after a 2 am losing streak. Nobody has slept since.", "Practice partners, drinking partners, in that order on a good week.",
    "No coaches, no schedule, no mercy for people who cannon rush us.", "We split the rent on a house once. The clan outlived the lease.",
    "Half of us are washed. The other half never got clean.", "Serious about the game. Unserious about everything else.",
    "If you tilt, you buy the next round.", "Open to anyone who can lose a game without typing a paragraph.",
    "Replays reviewed on Sundays. Hangovers reviewed never.", "We were going to quit after one more game. That was years ago.",
    "Cheese welcome. Bad manners are not. Fine, some bad manners.", "Mostly adults with jobs and a ladder problem.",
    "Built on spite, held together by group chat.", "One of us made Masters once and will not shut up about it.",
    "We keep each other honest and each other's builds stolen.", "Day jobs, night queues, questionable sleep.",
    "Recruiting anyone who still says gg and means it.", "Grudges kept on a spreadsheet.", "Smoke breaks between games, tactics during.",
]


def _hash(t):
    h = 2166136261
    for c in str(t):
        h ^= ord(c)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def seed_name(tag):
    """The clan behind a tag the bots were made with (an unknown tag gets a made-up name that starts with it)."""
    t = str(tag or "")
    if t in SEED_NAMES:
        return SEED_NAMES[t]
    if t[:-1] in SEED_NAMES and t[-1:] in SQUAD:
        return SEED_NAMES[t[:-1]] + SQUAD[t[-1:]]
    return t.upper() + " " + NOUN[_hash(t) % len(NOUN)]


def seed_about(tag):
    return ABOUTS[_hash("about" + str(tag)) % len(ABOUTS)]


def rating_of(mmrs):
    top = sorted((m for m in mmrs if m is not None), reverse=True)[:TOP_N]
    return round(sum(top) / len(top), 1) if top else None


# ---------------------------------------------------------------------- what the window may send
def _int(v, what="number"):
    if isinstance(v, bool) or not isinstance(v, (int, float, str)) or v == "":
        raise ValueError(f"That is not a {what}.")
    try:
        n = int(v.strip()) if isinstance(v, str) else int(v)
    except (ValueError, OverflowError):
        raise ValueError(f"That is not a {what}.")
    if abs(n) > 2 ** 53:
        raise ValueError("That number is too big.")
    return n


def _text(v, limit=400):
    if v is None:
        return ""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        raise ValueError("That is not text.")
    return str(v)[:limit]


def clean_name(s):
    name = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 '\-.]", "", _text(s))).strip()
    if len(name) < NAME_MIN:
        raise ValueError(f"A clan name needs at least {NAME_MIN} letters or numbers.")
    if len(name) > NAME_MAX:
        raise ValueError(f"Keep the clan name to {NAME_MAX} characters.")
    if len(re.findall(r"[A-Za-z]", name)) < 2:
        raise ValueError("A clan name needs at least two letters.")
    return name


def clean_tag(s):
    tag = _text(s).strip()
    if re.search(r"[^A-Za-z0-9]", tag):
        raise ValueError("A tag is letters and numbers only.")
    if not TAG_MIN <= len(tag) <= TAG_MAX:
        raise ValueError(f"A tag is {TAG_MIN} to {TAG_MAX} letters or numbers.")
    return tag


def clean_about(s):
    about = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f<>]", " ", _text(s, 2000))).strip()
    if len(about) > ABOUT_MAX:
        raise ValueError(f"Keep the description to {ABOUT_MAX} characters.")
    return about


def _tag_from(name, n):
    words = [w for w in re.sub(r"[^A-Z0-9 ]", "", name.upper()).split() if w]
    cons = lambda w: w[0] + re.sub(r"[AEIOU]", "", w[1:])      # noqa: E731
    a, b = cons(words[0] if words else "X"), cons(words[-1] if words else "X")
    shapes = [a[:2] + b[:1], a[:1] + b[:2], a[:2] + b[:2], a[:3] + b[:1], a[:1] + b[:3], a[:3]]
    return shapes[n % len(shapes)][:TAG_MAX]


def _league(mmr, ranked):
    return league_label(mmr) if ranked and mmr is not None else "In placements"


def _empty_mine():
    return dict(clan=None, invites=[], requests=[], refused=[], pending=[])


# ---------------------------------------------------------------------- shared ladder: ask the service
class SharedClans:
    mode = "shared"

    def __init__(self, ladder):
        self.L = ladder
        self.data = None            # the service's /clans answer
        self.at = 0.0
        self.mine = None            # the service's view of me (comes with every /ping and every action)
        self.off = None             # why clans cannot be shown (service too old, no connection)

    # -- kept fresh by the ladder's background sync
    def take_mine(self, mine):
        if isinstance(mine, dict):
            self.mine = mine

    def refresh(self, force=False):
        """Download the clan list (at most twice a minute) and put people's tags on their ladder rows."""
        from .online import NetError
        now = time.time()
        if not force and self.data is not None and now - self.at < 30:
            self.apply_tags()
            return self.data
        try:
            data = self.L.net.call("/clans")
            if not isinstance(data, dict) or not isinstance(data.get("clans"), list):
                raise NetError("The shared ladder gave an answer this app does not understand.", 502)
            self.data, self.at, self.off = data, now, None
        except NetError as e:
            self.at = now if self.data is None else self.at
            if e.status == 404:
                self.off = "The shared ladder does not have clans yet. They arrive with its next update."
                self.data = dict(clans=[], humans=[])
            elif self.data is None:
                self.off = str(e)
        self.apply_tags()
        return self.data

    def apply_tags(self):
        """A real player's tag is not in the roster the service sends (bots' tags are): add it from the clan list."""
        tags = self.human_tags()
        with self.L.lock:
            sim = self.L.sim
            for b in list(sim.bots.values()) + list(getattr(sim, "extra", []) or []):
                if b.get("human"):
                    b["clan"] = tags.get(b["id"], "")

    def human_tags(self):
        out = {}
        for row in (self.data or {}).get("humans") or []:
            try:
                out[int(row[0])] = str(row[1])
            except (TypeError, ValueError, IndexError):
                pass
        return out

    def my_clan(self):
        c = (self.mine or {}).get("clan")
        return c if isinstance(c, dict) else None

    def my_tag(self):
        c = self.my_clan()
        return str(c.get("tag") or "") if c else ""

    def registered(self):
        return bool(self.L.account().get("token"))

    def me_who(self):
        return self.L.sim.me_id

    # -- pages
    def _rows(self):
        mine_id = ((self.mine or {}).get("clan") or {}).get("id")
        me = self.me_who()
        out = []
        for r in (self.data or {}).get("clans") or []:
            try:
                cid, name, tag, about, owner, owner_name, size, ranked, rating, rank, created, humans = r[:12]
                out.append(dict(id=int(cid), name=str(name), tag=str(tag), about=str(about or ""), owner_name=str(owner_name or ""),
                                owner_me=me is not None and owner == me, size=int(size), ranked=int(ranked), rating=rating, rank=rank,
                                created=created, humans=int(humans or 0), bot_run=int(owner) > 0, mine=cid == mine_id))
            except (TypeError, ValueError):
                continue
        return out

    def by_tag(self, tag):
        t = str(tag or "").lower()
        if not t:
            return None
        return next((c for c in self._rows() if str(c["tag"]).lower() == t), None)

    def _mine(self):
        m = dict(_empty_mine(), **(self.mine or {}))
        m["pending"] = [dict(p, id=p.get("who")) for p in m.get("pending") or []]
        return m

    def pull_mine(self):
        """Ask the service where I stand right now (it also comes with every /ping, twice a minute). Opening a clan
        page does this, so an answer or an invitation shows up when you look."""
        from .online import NetError
        if not self.registered() or self.off:
            return
        try:
            self.take_mine(self.L.net.call("/clan", dict(do="mine"), timeout=6).get("mine"))
        except NetError:
            pass

    def view(self):
        self.refresh()
        self.pull_mine()
        why = self.off or (None if self.registered() else "Join the shared ladder to start or join a clan.")
        return dict(mode=self.mode, ok=not self.off, can_act=not why, why=why, limits=(self.data or {}).get("limits") or LIMITS,
                    clans=self._rows(), mine=self._mine())

    def detail(self, cid):
        from .online import NetError
        try:
            d = self.L.net.call(f"/clan?id={_int(cid)}")
        except NetError as e:
            raise ValueError("That clan is gone." if e.status == 404 else str(e))
        self.pull_mine()
        me, c = self.me_who(), d["clan"]
        members = []
        for m in d.get("members") or []:
            mine = me is not None and m["who"] == me
            members.append(dict(id=0 if mine else m["who"], name=m["name"], race=m.get("race"), region=m.get("region"), role=m["role"],
                                joined=m.get("joined"), ranked=bool(m.get("ranked")), mmr=m.get("mmr"), wins=m.get("wins", 0),
                                losses=m.get("losses", 0), streak=m.get("streak", 0), counts=bool(m.get("counts")), human=bool(m.get("human")),
                                me=mine, online=m.get("online"), league=_league(m.get("mmr"), m.get("ranked"))))
        events = [dict(ts=e["ts"], kind=e["kind"], name=e.get("name") or "", id=0 if me is not None and e.get("who") == me else e.get("who"))
                  for e in d.get("events") or []]
        mine = self._mine()
        c = dict(c, mine=bool(mine["clan"] and mine["clan"].get("id") == c["id"]), owner_me=me is not None and c.get("owner") == me)
        return dict(mode=self.mode, clan=c, members=members, events=events, mine=mine, limits=d.get("limits") or LIMITS,
                    can_act=self.registered())

    def find(self, name):
        """A player's id from their name (bots and people on the ladder this app has loaded)."""
        n = _text(name, 40).strip().lower()
        if not n:
            raise ValueError("Type a player's name.")
        with self.L.lock:
            hit = next((b["id"] for b in self.L.sim.bots.values() if str(b.get("name", "")).lower() == n), None)
        if hit is None:
            raise ValueError("Nobody on the ladder has that name.")
        return hit

    def do(self, what, b):
        from .online import NetError
        if not self.registered():
            raise ValueError("Join the shared ladder to start or join a clan.")
        what = _text(what, 20)
        body = dict(do=what)
        if what in ("create", "edit"):
            for k in ("name", "tag", "about"):
                if b.get(k) is not None:
                    body[k] = _text(b.get(k), 400)
        if what in ("invite", "kick", "transfer", "approve", "reject") or (what == "cancel" and b.get("who") is not None):
            body["who"] = self.find(b.get("name")) if what == "invite" and b.get("who") in (None, "") else _int(b.get("who"), "player")
        if what in ("accept", "decline", "join") or (what == "cancel" and b.get("who") is None):
            body["clan"] = _int(b.get("id"), "clan")
        try:
            r = self.L.net.call("/clan", body)
        except NetError as e:
            raise ValueError(str(e))
        self.take_mine(r.get("mine"))
        self.refresh(force=True)
        return {k: v for k, v in r.items() if k not in ("mine", "ok")}

    def brief(self):
        m = self.mine or {}
        c = m.get("clan") if isinstance(m.get("clan"), dict) else None
        waiting = sum(1 for p in m.get("pending") or [] if p.get("kind") == "request")
        return dict(tag=c["tag"] if c else "", name=c["name"] if c else "", id=c["id"] if c else None,
                    alerts=len(m.get("invites") or []) + waiting)


# ---------------------------------------------------------------------- private ladder: the same, on this PC
class LocalClans:
    mode = "private"
    KEY = "clans_local"

    def __init__(self, ladder, rng=None):
        self.L = ladder
        self.rng = rng or random.Random()
        self.last_step = 0.0

    # -- storage. Membership is the bot's own clan tag (bots.clan, which the ladder has always had); the rest is one saved record.
    def load(self):
        s = self.L.store.get(self.KEY) or {}
        s.setdefault("next", 1)
        s.setdefault("clans", {})           # id (text) -> dict(id, name, tag, about, owner (bot id, 0 = you), created)
        s.setdefault("me", None)            # dict(clan, role, since)
        s.setdefault("pending", [])         # dict(clan, who (0 = you), kind, name, ts, due, until)
        s.setdefault("events", {})          # id (text) -> [[ts, kind, who, name], ...] newest first
        s.setdefault("last", 0)
        return s

    def save(self, s):
        self.L.store.set(self.KEY, s)
        self._my = self._my_clan(s)

    @staticmethod
    def _my_clan(s):
        c = s["me"] and s["clans"].get(str(s["me"]["clan"]))
        return dict(id=c["id"], name=c["name"], tag=c["tag"], role=s["me"]["role"], since=s["me"].get("since", 0)) if c else None

    def my_clan(self):
        if not hasattr(self, "_my"):
            self._my = self._my_clan(self.load())
        return self._my

    def bots(self):
        return self.L.sim.bots

    def set_tag(self, bid, tag):
        b = self.bots().get(bid)
        if b is not None:
            b["clan"] = tag
        self.L.store.run("UPDATE bots SET clan=? WHERE id=?", (tag, bid))

    def rosters(self):
        by = {}
        for b in self.bots().values():
            if b.get("clan"):
                by.setdefault(b["clan"], []).append(b)
        return by

    @staticmethod
    def rated(b):
        return b["wins"] + b["losses"] >= PLACEMENTS

    def my_mmr(self):
        p = self.L.player()
        return p["mmr"] if p.get("ranked") or p.get("wins", 0) + p.get("losses", 0) >= PLACEMENTS else None

    def event(self, s, cid, kind, who, name, now):
        ev = s["events"].setdefault(str(cid), [])
        ev.insert(0, [int(now), kind, who, name])
        del ev[25:]

    def sync(self, s, now):
        """Every tag a bot wears has a clan behind it; a clan nobody is in is closed; every clan has an owner who is in it."""
        by = self.rosters()
        have = {c["tag"]: c for c in s["clans"].values()}
        for tag in by:
            if tag not in have:
                names = {c["name"].lower() for c in s["clans"].values()}
                name = seed_name(tag)
                if name.lower() in names:
                    name = f"{name} {tag}"
                cid = s["next"]
                s["next"] += 1
                s["clans"][str(cid)] = have[tag] = dict(id=cid, name=name, tag=tag, about=seed_about(tag), owner=-1,
                                                        created=int(self.L.store.get("ladder_born") or now))
        mine = (s["me"] or {}).get("clan")
        for k in list(s["clans"]):
            c = s["clans"][k]
            ms = by.get(c["tag"], [])
            if not ms and c["id"] != mine:
                del s["clans"][k]
                s["events"].pop(k, None)
                continue
            mine_owner = c["id"] == mine and s["me"]["role"] == "owner"
            if mine_owner:
                c["owner"] = 0
            elif c["owner"] <= 0 or not any(b["id"] == c["owner"] for b in ms):
                if ms:
                    c["owner"] = max(ms, key=lambda b: (b["wins"] + b["losses"], -b["id"]))["id"]
                elif c["id"] == mine:               # everyone else left: it is yours
                    s["me"]["role"], c["owner"] = "owner", 0
        s["pending"] = [x for x in s["pending"] if x["until"] > now and str(x["clan"]) in s["clans"] and (x["who"] == 0 or x["who"] in self.bots())]
        return by

    def info(self, c, by, s):
        ms = by.get(c["tag"], [])
        mmrs = [b["mmr"] for b in ms if self.rated(b)]
        mine = bool(s["me"] and s["me"]["clan"] == c["id"])
        if mine and self.my_mmr() is not None:
            mmrs.append(self.my_mmr())
        owner = self.bots().get(c["owner"]) if c["owner"] > 0 else None
        r = rating_of(mmrs)
        return dict(id=c["id"], name=c["name"], tag=c["tag"], about=c.get("about", ""), owner_name=self.L.player()["name"] if c["owner"] == 0 else owner["name"] if owner else "",
                    owner_me=c["owner"] == 0, size=len(ms) + (1 if mine else 0), ranked=len(mmrs), rating=round(r) if r is not None else None, rank=None,
                    created=c.get("created", 0), humans=1 if mine else 0, bot_run=c["owner"] != 0, mine=mine)

    def table(self, s, by):
        rows = [self.info(c, by, s) for c in s["clans"].values()]
        rows.sort(key=lambda c: (not (c["ranked"] >= MIN_ROSTER and c["rating"] is not None), -(c["rating"] or 0), -c["size"], c["id"]))
        n = 0
        for c in rows:
            if c["ranked"] >= MIN_ROSTER and c["rating"] is not None:
                n += 1
                c["rank"] = n
        return rows

    # -- the bots' side
    def bot_joins(self, b, c, cur_owner):
        if cur_owner:
            return False
        p = 0.6
        if self.rated(b) and c["rating"] is not None:
            d = b["mmr"] - c["rating"]
            p *= 0.35 if d > 600 else 0.7 if d > 300 else 1.25 if d < -300 else 1
        if c["size"] <= 2:
            p *= 0.85
        if b.get("clan"):
            p *= 0.3
        return self.rng.random() < min(0.92, p)

    def bot_admits(self, mmr, c):
        if c["size"] >= MAX_MEMBERS:
            return False
        if mmr is None:
            p = 0.6
        elif c["rating"] is None:
            p = 0.8
        else:
            d = mmr - c["rating"]
            p = 0.25 if d < -800 else 0.5 if d < -400 else 0.8 if d < 0 else 0.92
        return self.rng.random() < p

    def answer_due(self, s, by, now):
        changed = False
        for x in list(s["pending"]):
            if x["kind"] not in ("invite", "request") or not x.get("due") or x["due"] > now:
                continue
            c = s["clans"].get(str(x["clan"]))
            info = self.info(c, by, s)
            changed = True
            if x["kind"] == "invite":               # you invited a bot
                b = self.bots().get(x["who"])
                owns = any(k["owner"] == b["id"] for k in s["clans"].values())
                if info["size"] < MAX_MEMBERS and self.bot_joins(b, info, owns):
                    self.set_tag(b["id"], c["tag"])
                    self.event(s, c["id"], "joined", b["id"], b["name"], now)
                    s["pending"].remove(x)
                    by = self.rosters()
                    continue
                self.event(s, c["id"], "declined", b["id"], b["name"], now)
            else:                                   # you asked a bots' clan
                if x["who"] == 0 and not s["me"] and self.bot_admits(self.my_mmr(), info):
                    s["me"] = dict(clan=c["id"], role="member", since=int(now))
                    self.event(s, c["id"], "joined", 0, self.L.player()["name"], now)
                    s["pending"] = [y for y in s["pending"] if y["who"] != 0]
                    continue
            x.update(kind="refused", due=0, until=now + REFUSED_DAYS * 86400)
        return changed

    def churn(self, s, now):
        ids = list(self.bots())
        if not ids:
            return
        for _ in range(SAMPLE):
            b = self.bots()[self.rng.choice(ids)]
            roll = self.rng.random()
            mine = s["me"] and s["clans"].get(str(s["me"]["clan"]))
            if b.get("clan"):
                owns = any(k["owner"] == b["id"] for k in s["clans"].values())
                if not owns and roll < LEAVE_P:
                    c = next((k for k in s["clans"].values() if k["tag"] == b["clan"]), None)
                    self.set_tag(b["id"], "")
                    if c:
                        self.event(s, c["id"], "left", b["id"], b["name"], now)
                continue
            if roll < JOIN_P:
                by = self.rosters()
                rows = [r for r in self.table(s, by) if r["size"] < MAX_MEMBERS]
                # nearest in level, give or take 200 MMR (so equal clans share the newcomers, as after a reset)
                rows.sort(key=lambda r: abs((r["rating"] if r["rating"] is not None else 2600) - b["mmr"]) + self.rng.random() * 200)
                near = rows[:5]
                if not near:
                    continue
                r = near[int(self.rng.random() * self.rng.random() * len(near))]
                if mine and r["id"] == mine["id"] and mine["owner"] == 0:       # your clan: the bot asks, you decide
                    asked = [x for x in s["pending"] if x["clan"] == r["id"]]
                    if len(asked) < 6 and not any(x["who"] == b["id"] for x in asked):
                        s["pending"].append(dict(clan=r["id"], who=b["id"], kind="request", name=b["name"], ts=int(now), due=0, until=now + INVITE_DAYS * 86400))
                    continue
                self.set_tag(b["id"], r["tag"])
                self.event(s, r["id"], "joined", b["id"], b["name"], now)
            elif roll < JOIN_P + FOUND_P and len(s["clans"]) < MAX_CLANS:
                names = {c["name"].lower() for c in s["clans"].values()}
                tags = {c["tag"].lower() for c in s["clans"].values()}
                for k in range(6):
                    name = self.rng.choice(ADJ) + " " + self.rng.choice(NOUN)
                    tag = _tag_from(name, k + self.rng.randrange(3))
                    if name.lower() in names or tag.lower() in tags or len(tag) < TAG_MIN:
                        continue
                    cid = s["next"]
                    s["next"] += 1
                    s["clans"][str(cid)] = dict(id=cid, name=name, tag=tag, about=self.rng.choice(ABOUTS), owner=b["id"], created=int(now))
                    self.set_tag(b["id"], tag)
                    self.event(s, cid, "founded", b["id"], b["name"], now)
                    break

    def step(self, now=None, force=False):
        """Bots answer what is due and a few change clans. Cheap when nothing is due; at most once every 20 seconds."""
        now = now or time.time()
        if not force and now - self.last_step < 20:
            return
        self.last_step = now
        with self.L.lock:
            s = self.load()
            before = json.dumps(s, sort_keys=True)
            by = self.sync(s, now)
            self.answer_due(s, by, now)
            last = s["last"] or now
            n = min(int((now - last) // SLOW), 144)         # a day of it at most
            for k in range(n):
                self.churn(s, now - (n - 1 - k) * SLOW)
            if n or not s["last"]:
                s["last"] = now
                self.sync(s, now)
            if json.dumps(s, sort_keys=True) != before:
                self.save(s)

    # -- pages
    def my_tag(self):
        c = self.my_clan()
        return c["tag"] if c else ""

    def by_tag(self, tag):
        with self.L.lock:
            s = self.load()
            c = next((c for c in s["clans"].values() if c["tag"].lower() == str(tag or "").lower()), None) if tag else None
            return self.info(c, self.rosters(), s) if c else None

    def _mine(self, s, by):
        me = s["me"]
        c = me and s["clans"].get(str(me["clan"]))
        out = _empty_mine()
        if c:
            out["clan"] = dict(id=c["id"], name=c["name"], tag=c["tag"], role=me["role"], since=me.get("since", 0))

        def row(x):
            i = self.info(s["clans"][str(x["clan"])], by, s)
            return dict(clan=i["id"], name=i["name"], tag=i["tag"], size=i["size"], rating=i["rating"] if i["ranked"] >= MIN_ROSTER else None,
                        ts=int(x["ts"]), until=int(x["until"]))
        mine = [x for x in s["pending"] if x["who"] == 0]
        out["requests"] = [row(x) for x in mine if x["kind"] == "request"]
        out["refused"] = [row(x) for x in mine if x["kind"] == "refused"]
        if c and me["role"] == "owner":
            out["pending"] = [dict(who=x["who"], id=x["who"], kind=x["kind"], name=x["name"], ts=int(x["ts"]), until=int(x["until"]), human=False)
                              for x in s["pending"] if x["clan"] == c["id"] and x["who"] != 0]
        return out

    def view(self):
        self.step()
        with self.L.lock:
            s = self.load()
            by = self.rosters()
            return dict(mode=self.mode, ok=True, can_act=True, why=None, limits=LIMITS, clans=self.table(s, by), mine=self._mine(s, by))

    def detail(self, cid):
        self.step()
        cid = _int(cid, "clan")
        with self.L.lock:
            s = self.load()
            c = s["clans"].get(str(cid))
            if not c:
                raise ValueError("That clan is gone.")
            by = self.rosters()
            info = next(r for r in self.table(s, by) if r["id"] == cid)
            sim = self.L.sim
            members = []
            for b in by.get(c["tag"], []):
                ranked = sim.is_ranked(b)
                members.append(dict(id=b["id"], name=b["name"], race=b["race"], region=self.L.region_of(b), role="owner" if c["owner"] == b["id"] else "member",
                                    joined=None, ranked=ranked, rated=self.rated(b), mmr=round(b["mmr"]) if self.rated(b) else None, wins=b["s_wins"],
                                    losses=b["s_losses"], streak=b["streak"], human=False, me=False, online=b["id"] in sim.sessions,
                                    league=_league(b["mmr"], ranked)))
            if info["mine"]:
                p = self.L.player()
                mmr = self.my_mmr()
                members.append(dict(id=0, name=p["name"], race=p["race"], region=p.get("region") or "NA", role=s["me"]["role"], joined=s["me"].get("since"),
                                    ranked=bool(p.get("ranked")), rated=mmr is not None, mmr=round(mmr) if mmr is not None else None, wins=p["s_wins"],
                                    losses=p["s_losses"], streak=p["streak"], human=True, me=True, online=True, league=_league(mmr, p.get("ranked"))))
            members.sort(key=lambda m: (not m["rated"], -(m["mmr"] or 0), m["id"]))
            n = 0
            for m in members:
                m["counts"] = m.pop("rated") and n < TOP_N
                n += 1 if m["counts"] else 0
            events = [dict(ts=e[0], kind=e[1], id=e[2], name=e[3]) for e in s["events"].get(str(cid), [])]
            return dict(mode=self.mode, clan=dict(info, owner=c["owner"]), members=members, events=events, mine=self._mine(s, by), limits=LIMITS, can_act=True)

    def find(self, name):
        n = _text(name, 40).strip().lower()
        if not n:
            raise ValueError("Type a player's name.")
        hit = next((b["id"] for b in self.bots().values() if b["name"].lower() == n), None)
        if hit is None:
            raise ValueError("Nobody on the ladder has that name.")
        return hit

    def do(self, what, b):
        what = _text(what, 20)
        now = time.time()
        self.step(now, force=True)
        with self.L.lock:
            s = self.load()
            by = self.rosters()
            me = s["me"]
            cur = me and s["clans"].get(str(me["clan"]))
            my_name = self.L.player()["name"]
            out = {}

            def owner():
                if not cur:
                    raise ValueError("You are not in a clan.")
                if me["role"] != "owner":
                    raise ValueError("Only the clan's owner can do that.")

            def unique(name, tag, skip=None):
                for c in s["clans"].values():
                    if c["id"] == skip:
                        continue
                    if c["tag"].lower() == tag.lower():
                        raise ValueError("Another clan has that tag. Pick another.")
                    if c["name"].lower() == name.lower():
                        raise ValueError("Another clan has that name. Pick another.")

            def member(who):
                bot = self.bots().get(who)
                if not bot or not cur or bot.get("clan") != cur["tag"]:
                    raise ValueError("That player is not in your clan.")
                return bot

            if what == "create":
                if cur:
                    raise ValueError("Leave your clan before you start another.")
                name, tag, about = clean_name(b.get("name")), clean_tag(b.get("tag")), clean_about(b.get("about"))
                unique(name, tag)
                cid = s["next"]
                s["next"] += 1
                s["clans"][str(cid)] = dict(id=cid, name=name, tag=tag, about=about, owner=0, created=int(now))
                s["me"] = dict(clan=cid, role="owner", since=int(now))
                s["pending"] = [x for x in s["pending"] if x["who"] != 0]
                self.event(s, cid, "founded", 0, my_name, now)
                out["clan"] = cid
            elif what == "edit":
                owner()
                name = clean_name(b["name"]) if b.get("name") is not None else cur["name"]
                tag = clean_tag(b["tag"]) if b.get("tag") is not None else cur["tag"]
                about = clean_about(b["about"]) if b.get("about") is not None else cur.get("about", "")
                unique(name, tag, cur["id"])
                if tag != cur["tag"]:
                    for bot in by.get(cur["tag"], []):
                        self.set_tag(bot["id"], tag)
                if (name, tag) != (cur["name"], cur["tag"]):
                    self.event(s, cur["id"], "renamed", 0, f"{name} <{tag}>", now)
                cur.update(name=name, tag=tag, about=about)
            elif what == "invite":
                owner()
                who = self.find(b.get("name")) if b.get("who") in (None, "") else _int(b.get("who"), "player")
                bot = self.bots().get(who)
                if not bot:
                    raise ValueError("That player is not on the ladder.")
                info = self.info(cur, by, s)
                if info["size"] >= MAX_MEMBERS:
                    raise ValueError(f"The clan is full ({MAX_MEMBERS} members).")
                if bot.get("clan") == cur["tag"]:
                    raise ValueError(f"{bot['name']} is in the clan already.")
                was = next((x for x in s["pending"] if x["clan"] == cur["id"] and x["who"] == who), None)
                if was and was["kind"] == "invite":
                    raise ValueError(f"{bot['name']} has an invitation from you already.")
                if was and was["kind"] == "refused":
                    raise ValueError(f"{bot['name']} said no a little while ago. Ask again in a few days.")
                if was and was["kind"] == "request":
                    s["pending"].remove(was)
                    self.set_tag(who, cur["tag"])
                    self.event(s, cur["id"], "joined", who, bot["name"], now)
                    out["joined"] = bot["name"]
                else:
                    if sum(1 for x in s["pending"] if x["clan"] == cur["id"] and x["kind"] == "invite") >= MAX_PENDING:
                        raise ValueError(f"You have {MAX_PENDING} invitations out already. Wait for some answers or take one back.")
                    s["pending"].append(dict(clan=cur["id"], who=who, kind="invite", name=bot["name"], ts=int(now), due=now + 60 + self.rng.random() * 540,
                                             until=now + INVITE_DAYS * 86400))
                    out.update(invited=bot["name"], bot=True)
            elif what == "cancel":
                if b.get("who") is not None:
                    owner()
                    who = _int(b.get("who"), "player")
                    s["pending"] = [x for x in s["pending"] if not (x["clan"] == cur["id"] and x["who"] == who and x["kind"] == "invite")]
                else:
                    cid = _int(b.get("id"), "clan")
                    s["pending"] = [x for x in s["pending"] if not (x["clan"] == cid and x["who"] == 0 and x["kind"] == "request")]
            elif what == "join":
                if cur:
                    raise ValueError(f"Leave {cur['name']} first.")
                c = s["clans"].get(str(_int(b.get("id"), "clan")))
                if not c:
                    raise ValueError("That clan is gone.")
                info = self.info(c, by, s)
                if info["size"] >= MAX_MEMBERS:
                    raise ValueError(f"{c['name']} is full.")
                was = next((x for x in s["pending"] if x["clan"] == c["id"] and x["who"] == 0), None)
                if was and was["kind"] == "request":
                    raise ValueError(f"You have asked {c['name']} already.")
                if was and was["kind"] == "refused":
                    raise ValueError(f"{c['name']} said no a little while ago. Ask again in a few days.")
                if sum(1 for x in s["pending"] if x["who"] == 0 and x["kind"] == "request") >= MAX_REQUESTS:
                    raise ValueError(f"You are waiting on {MAX_REQUESTS} clans already. Take a request back first.")
                s["pending"].append(dict(clan=c["id"], who=0, kind="request", name=my_name, ts=int(now), due=now + 60 + self.rng.random() * 540,
                                         until=now + INVITE_DAYS * 86400))
                out.update(asked=c["name"], bot_run=True)
            elif what in ("approve", "reject"):
                owner()
                who = _int(b.get("who"), "player")
                req = next((x for x in s["pending"] if x["clan"] == cur["id"] and x["who"] == who and x["kind"] == "request"), None)
                if not req:
                    raise ValueError("That request is no longer open.")
                if what == "reject":
                    req.update(kind="refused", due=0, until=now + REFUSED_DAYS * 86400)
                else:
                    bot = self.bots().get(who)
                    s["pending"].remove(req)
                    if not bot:
                        raise ValueError("That player has left the ladder.")
                    if bot.get("clan"):
                        self.save(s)
                        raise ValueError(f"{bot['name']} has joined another clan since asking.")
                    if self.info(cur, by, s)["size"] >= MAX_MEMBERS:
                        raise ValueError(f"The clan is full ({MAX_MEMBERS} members).")
                    self.set_tag(who, cur["tag"])
                    self.event(s, cur["id"], "joined", who, bot["name"], now)
                    out["joined"] = bot["name"]
            elif what == "leave":
                if not cur:
                    raise ValueError("You are not in a clan.")
                self.event(s, cur["id"], "left", 0, my_name, now)
                rest = by.get(cur["tag"], [])
                s["me"] = None
                if me["role"] == "owner" and rest:
                    heir = max(rest, key=lambda x: (x["wins"] + x["losses"], -x["id"]))
                    cur["owner"] = heir["id"]
                    self.event(s, cur["id"], "owner", heir["id"], heir["name"], now)
                out.update(left=cur["name"], closed=not rest)
            elif what == "kick":
                owner()
                who = _int(b.get("who"), "player")
                if who == 0:
                    raise ValueError("You cannot kick yourself. Leave the clan instead.")
                bot = member(who)
                self.set_tag(who, "")
                self.event(s, cur["id"], "kicked", who, bot["name"], now)
                out["kicked"] = bot["name"]
            elif what == "transfer":
                owner()
                bot = member(_int(b.get("who"), "player"))
                cur["owner"], me["role"] = bot["id"], "member"
                self.event(s, cur["id"], "owner", bot["id"], bot["name"], now)
                out["owner"] = bot["name"]
            elif what == "disband":
                owner()
                for bot in by.get(cur["tag"], []):
                    self.set_tag(bot["id"], "")
                s["me"] = None
                s["clans"].pop(str(cur["id"]), None)
                out["closed"] = True
            elif what == "mine":
                pass
            elif what in ("accept", "decline"):
                raise ValueError("That invitation is no longer open.")
            else:
                raise ValueError("Unknown clan action.")
            self.sync(s, now)
            self.save(s)
            return out

    def brief(self):
        self.step()
        s = self.load()
        c = s["me"] and s["clans"].get(str(s["me"]["clan"]))
        waiting = sum(1 for x in s["pending"] if c and x["clan"] == c["id"] and x["kind"] == "request" and x["who"] != 0) if c and s["me"]["role"] == "owner" else 0
        return dict(tag=c["tag"] if c else "", name=c["name"] if c else "", id=c["id"] if c else None, alerts=waiting)


# ---------------------------------------------------------------------- one per ladder
def clans_for(ladder):
    c = getattr(ladder, "_clans", None)
    if c is None:
        c = ladder._clans = SharedClans(ladder) if getattr(ladder, "online", False) else LocalClans(ladder)
    return c


def my_tag(ladder):
    """Your clan's tag for your own ladder row and profile ('' when you have none). Never raises."""
    try:
        return clans_for(ladder).my_tag()
    except Exception:
        return ""


def brief(ladder):
    """What the menu needs on every page: your tag and how many things are waiting for you. Never raises."""
    try:
        return clans_for(ladder).brief()
    except Exception:
        return dict(tag="", name="", id=None, alerts=0)


def profile_bits(ladder, out):
    """For a profile page: the clan behind the player's tag, and whether you (as your clan's owner) could invite them."""
    try:
        C = clans_for(ladder)
        c = C.by_tag(out.get("clan"))
        mine = C.my_clan()
        can = bool(mine and mine.get("role") == "owner" and not out.get("is_player") and not out.get("retired")
                   and not (c and c["id"] == mine.get("id")))
        return dict(clan_info=dict(id=c["id"], name=c["name"], tag=c["tag"]) if c else None, clan_invite=can)
    except Exception:
        return dict(clan_info=None, clan_invite=False)
