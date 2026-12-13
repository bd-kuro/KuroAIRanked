"""Bots whispering you first (13 Dec 2026), for the StarCraft II chat.

Only real events start one: a bot you just beat or lost to (gg, some salt, a rematch ask), a clan mate or someone you
played lately noticing a promotion or a win streak, a player of the org whose scouts are watching you or who just
offered you a trial (orgs.py), a bot on your friends list checking in after you were away a day or more.

Two ways they are written:
- On the shared ladder, while the KuroLadder service answers: the service sees the same events (your games go through
  it), writes the line with its text model and the same checks as smart replies, and hands it over with /ping
  (server/src/botdms.js). The app sends along only what the service cannot see: the ids of your bot friends (for a
  check-in) and the org news, both from this PC.
- Otherwise (the private ladder, no internet, an older service): written lines here, filled with the real numbers of
  the event.

Either way: rare (at most one per two ranked games, CAP_DAY in 24 hours, one check-in and one org message a day), never
while you are in a game, never a line you already got, and you can answer in the thread like any whisper."""

import random
import re
import threading
import time

CAP_DAY = 8
GAMES_PER = 2
STREAKS = (3, 5, 7, 10, 15, 20)
CHANCE = dict(postgame=0.4, promo=0.9, streak=0.7, scout=1.0, trial=1.0, checkin=0.8)
SERVICE_FRESH = 600            # the service answered /ping with a dms list this recently: it writes them, not this PC
START_GRACE = 300              # ... and right after the app starts, give it this long to answer first
STALE = 3 * 3600
LEAGUES = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"]

# The same written lines as the service's (server/src/botdms.js TEMPLATES). {x} is a real number or name of the
# event; a line with something unknown is not said.
LINES = {
    "postgame_won": ["gg", "gg wp, that was a fun one", "ggs, you almost had me there", "gg. {map} was close", "gg, {mins} min of sweating"],
    "postgame_lost": ["gg, you got me on {map}", "gg wp. rematch sometime?", "ok that one hurt. gg", "gg, i want that one back", "how did i lose that. gg",
                      "gg. queue me again later, i need revenge"],
    "postgame_lost_salty": ["gg i guess. that was so dumb", "lmao gg, i threw that so hard", "{map} is cursed. rematch?", "gg. i hate this game sometimes",
                            "ok gg, but i'm getting that back"],
    "promo": ["saw you hit {league}, grats", "{league} now? nice climb", "grats on {league}", "{league}, nice. told you you'd get there"],
    "promo_clan": ["[{tag}] has a {league} now, grats", "grats on {league}, clan's proud lol", "{league}?? carrying the clan now"],
    "placed": ["placed {league}, not bad at all", "{league} after placements, nice start"],
    "streak": ["{streak} in a row?? save some for the rest of us", "{streak} straight wins, who are you", "{streak} game streak, nice", "{streak} in a row, don't stop now"],
    "streak_clan": ["{streak} in a row, [{tag}] is eating tonight", "{streak} straight, clan chat is talking about you"],
    "scout": ["heard the {org} scouts are watching your games. they're legit", "{org} keeps bringing you up lol. keep playing like that",
              "you're on the {org} radar btw. heard it in our practice chat"],
    "trial": ["saw {org} offered you a trial. take it, it's a good spot", "{org} trial? gl, just play your games", "you got the {org} trial? nice, see you in practice"],
    "checkin": ["yo, haven't seen you on in a while", "you alive? ladder's been weird without you", "back? been a minute", "yo, been {days} days. queueing tonight?"],
}


def norm(t):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+ ]+", " ", str(t or "").lower())).strip()


def line_for(kind, ctx, used, rng=random):
    key = (("postgame_lost_salty" if ctx.get("salty") else "postgame_lost") if ctx.get("won") else "postgame_won") if kind == "postgame" else \
        ("placed" if ctx.get("placed") else "promo_clan" if ctx.get("tag") else "promo") if kind == "promo" else \
        ("streak_clan" if ctx.get("tag") else "streak") if kind == "streak" else kind
    vals = dict(map=ctx.get("map") or "", mins=ctx.get("mins") or "", league=ctx.get("league") or "", tag=ctx.get("tag") or "",
                streak=ctx.get("streak") or "", org=ctx.get("org") or "", days=ctx.get("days") if (ctx.get("days") or 0) >= 2 else "")
    out = []
    for t in LINES.get(key, []) + (LINES.get(kind, []) if key != kind else []):
        if any(vals.get(k) in ("", None) for k in re.findall(r"\{(\w+)\}", t)):
            continue
        s = t.format(**vals)
        if norm(s) not in used:
            out.append(s)
    return rng.choice(out) if out else ""


# ------------------------------------------------------------------ the ladder's side (orgs.py and online.py use these)
def _q(L):
    if not hasattr(L, "_dm_lock"):
        L._dm_lock = threading.Lock()
        L._dm_events = []
        L._dm_in = []
    return L._dm_lock


def queue_event(L, kind, org, bot, note="", squad="academy"):
    """Org news about you (orgs.py): a player of that org may whisper you about it."""
    if kind not in ("scout", "trial") or not org or not bot:
        return
    with _q(L):
        L._dm_events = (L._dm_events + [dict(kind=kind, org=str(org)[:28], bot=int(bot), note=str(note or "")[:200], squad=squad, ts=time.time())])[-6:]


def take_events(L):
    with _q(L):
        out, L._dm_events = [e for e in L._dm_events if time.time() - e["ts"] < 6 * 3600], []
    return out


def put_back_events(L, events):
    with _q(L):
        L._dm_events = (events + L._dm_events)[-6:]


def received(L, items):
    """From /ping (online.py): what the service wrote for this PC."""
    with _q(L):
        L._dm_in.extend([dict(bot=int(i.get("bot") or 0), text=str(i.get("text") or "")[:200], kind=str(i.get("kind") or ""), ts=time.time())
                         for i in items or [] if isinstance(i, dict) and i.get("text")])
        L.dm_service_at = time.time()


def service_writes(L):
    """True while the service writes them (shared ladder, and it answered lately or the app has only just started)."""
    if not getattr(L, "online", False):
        return False
    now = time.time()
    return now - getattr(L, "dm_service_at", 0) < SERVICE_FRESH or now - getattr(L, "dm_started", now) < START_GRACE


class BotDMs:
    """Mixed into Sc2Social. Needs self.L, self.bots, self.kv/set_kv, self.db, self.post, self.rng, self.state_of."""

    def dm_init(self):
        L = self.L
        _q(L)
        if not hasattr(L, "dm_started"):
            L.dm_started = time.time()
        st = self.kv("dm") or {}
        now = time.time()
        # how long you were away: the last time this chat's clock ran (kept every few minutes)
        self._dm_away = now - st["active"] if st.get("active") else 0
        self._dm_checked = False
        self._dm_queue = []                     # [due, bot id, kind, text]
        st["active"] = now
        self.set_kv("dm", st)

    # ------------------------------------------------------------------ state
    def _dm_state(self):
        st = self.kv("dm") or {}
        st.setdefault("log", [])                 # [ts, kind, bot, norm(text)]
        st.setdefault("games", 0)
        return st

    def _dm_used(self, st, bid=None):
        used = {x[3] for x in st["log"]}
        if bid:
            used |= {norm(r["text"]) for r in self.db.execute("SELECT text FROM chat WHERE channel=? AND sender=? ORDER BY id DESC LIMIT 60", ("w:%d" % bid, bid)).fetchall()}
        return used

    def _dm_gate(self, st, kind, now):
        if self._dm_queue:
            return "one is waiting"
        day = [x for x in st["log"] if now - x[0] < 86400]
        if len(day) >= CAP_DAY:
            return "daily cap"
        if kind in ("checkin", "scout", "trial"):
            return "one a day" if any(x[1] == kind for x in day) else ""
        return "" if st["games"] >= GAMES_PER else "too soon after the last"

    def _dm_start(self, st, kind, bid, ctx, now, delay):
        b = self.bots.get(bid)
        if not b:
            return False
        text = line_for(kind, ctx, self._dm_used(st, bid), self.rng)
        if not text:
            return False
        self._dm_queue.append([now + delay, bid, kind, text])
        st["log"] = (st["log"] + [[now, kind, bid, norm(text)]])[-80:]
        if kind in ("postgame", "promo", "streak"):
            st["games"] = 0
        self.set_kv("dm", st)
        return True

    def dm_friend_ids(self):
        return [r["bot_id"] for r in self.db.execute("SELECT bot_id FROM friends WHERE state='friend' ORDER BY ts DESC LIMIT 40").fetchall()]

    # ------------------------------------------------------------------ events
    def dm_after_game(self, b, won):
        """After one of your ranked games (with the ladder's numbers already updated)."""
        now, r = time.time(), self.rng
        st = self._dm_state()
        st["games"] = st.get("games", 0) + 1
        p = self.L.player() or {}
        rank = self._league_rank(p) if p.get("ranked") else -1      # -1: still in placements
        was, st["rank"] = st.get("rank"), rank                     # None: not known yet (the first game this PC saw)
        self.set_kv("dm", st)
        if service_writes(self.L):
            return "service"                    # it saw the same game and decides itself
        streak = int(p.get("streak") or 0)
        kind = "promo" if was is not None and rank >= 0 and rank > was else "streak" if won and streak in STREAKS else "postgame"
        if r.random() >= CHANCE[kind]:
            return "not this time"
        why = self._dm_gate(st, kind, now)
        if why:
            return why
        try:
            last = self.last_game_with_me(b)
        except Exception:
            last = {}
        if kind == "postgame":
            ctx = dict(won=bool(won), salty=bool(won) and (b.get("manner") or "") in ("toxic", "salty", "tilted"), **(last or {}))
            bid = b["id"]
        else:
            ctx = dict(league=LEAGUES[rank].capitalize(), placed=was == -1, streak=streak) if kind == "promo" else dict(streak=streak)
            recent = [i for i in (p.get("last_opps") or [])[-6:] if i in self.bots and i != b["id"]]
            bid = r.choice(recent) if recent else b["id"]
        return kind if self._dm_start(st, kind, bid, ctx, now, r.uniform(20, 90)) else "nothing new to say"

    def _league_rank(self, p):
        from .core import league_label
        word = league_label(p.get("mmr", 0)).replace("(GM) ", "").split(" ")[0].lower()
        return LEAGUES.index(word) if word in LEAGUES else -1

    def last_game_with_me(self, b):
        """The map and length of the game you just played with him (game.py keeps them for this), or {}."""
        from .core import MAP_NAMES
        g = getattr(self.L, "last_ranked", None) or {}
        if g.get("bot_id") != b["id"] or time.time() - g.get("ts", 0) > 600:
            return {}
        out = dict(map=MAP_NAMES.get(g.get("map"), g.get("map") or "") or "")
        if g.get("duration"):
            out["mins"] = max(1, round(g["duration"] / 60))
        return out

    def _dm_local_events(self, now):
        """Org news and the check-in, written here when the service is not writing them."""
        st = self._dm_state()
        for e in take_events(self.L):
            if self._dm_gate(st, e["kind"], now) or self.rng.random() >= CHANCE[e["kind"]]:
                continue
            self._dm_start(st, e["kind"], e["bot"], dict(org=e["org"]), now, self.rng.uniform(30, 120))
            st = self._dm_state()
        if not self._dm_checked and self._dm_away >= 86400:
            self._dm_checked = True
            friends = [i for i in self.dm_friend_ids() if i in self.bots]
            if friends and self.rng.random() < CHANCE["checkin"] and not self._dm_gate(st, "checkin", now):
                self._dm_start(st, "checkin", self.rng.choice(friends), dict(days=int(self._dm_away // 86400)), now, self.rng.uniform(40, 180))

    # ------------------------------------------------------------------ the clock (with the chat's lock held)
    def my_game_on(self):
        c = getattr(self.L, "current", None)
        return bool(c and c.get("phase") in ("found", "launching", "playing"))

    def dm_tick(self, now):
        st = self.kv("dm") or {}
        if now - st.get("active", 0) > 120:
            st["active"] = now
            self.set_kv("dm", st)
        if not service_writes(self.L):
            self._dm_local_events(now)
        elif self._dm_away >= 86400:
            self._dm_checked = True             # the service saw the same gap on its first /ping
        # what the service wrote: into the same queue (it already kept to the caps and never repeats)
        with _q(self.L):
            got, self.L._dm_in = self.L._dm_in, []
        st = self._dm_state()
        for g in got:
            if g["bot"] in self.bots and norm(g["text"]) not in self._dm_used(st, g["bot"]):
                self._dm_queue.append([now + self.rng.uniform(1, 8), g["bot"], g["kind"], g["text"]])
                st["log"] = (st["log"] + [[now, g["kind"], g["bot"], norm(g["text"])]])[-80:]
                self.set_kv("dm", st)
        if not self._dm_queue or self.my_game_on():
            return                                # never while you are in a game: they wait
        keep = []
        for item in self._dm_queue:
            due, bid, kind, text = item
            b = self.bots.get(bid)
            if now - due > STALE or not b:
                continue
            if due > now:
                keep.append(item)
                continue
            self.post("w:%d" % bid, bid, b["name"], text)
        self._dm_queue = keep
