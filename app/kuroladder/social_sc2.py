"""The StarCraft II ladder's chat and bot friends: the lines ladder players say, and where the people come from.
Works on the private ladder and on the shared one (there it only ever talks about and with the ladder's bots; the
real people on the shared ladder are not in it). General chat stays on this PC; whispers to bots go to the
KuroLadder service while smart replies are on (whisper.py)."""

import os
import re
import threading
import time

from .core import data_dir, league_label
from .botdm import BotDMs
from .social import DB, SocialBase

RACE = {"terran": "Terran", "zerg": "Zerg", "protoss": "Protoss", "random": "Random"}
# One-liners in general chat. {map}, {opp_race}, {mins} and {delta} in "won"/"lost" lines are the bot's real last game
# (social picks those only right after he played it); {streak} is his real streak. A line whose numbers are not known
# is not said. Race lines only go to bots of that race.
GENERAL = {
    "lfg": ["anyone want to practice {matchup}? need the reps", "LF practice partner, {league} {race}", "any {opp_race} up for a bo3",
            "looking for someone to test a build against, {race} main", "customs anyone? i'll go easy (i won't)"],
    "won": ["gg to that {opp_race} on {map}, real game", "{mins} min on {map} and i won it. need to lie down", "+{delta}, finally a clean one",
            "held everything on {map} and just won. feels illegal", "W vs {opp_race}. {mins} minutes of pain but W"],
    "lost": ["lost on {map} again. map hates me", "that {opp_race} on {map}... gg i guess", "-{delta}. cool. great. love it",
             "{mins} min game and i throw it at the end. classic me", "who designed {map}. i just want to talk"],
    "win": ["{streak} in a row, the ladder gods smile", "{streak} straight. don't talk to me", "{streak} wins in a row, someone stop me"],
    "loss": ["that's {streak} losses. going outside. brb in 4 minutes", "{streak} in a row lost. it's fine. everything is fine", "lost {streak} straight. time for a break (one more)"],
    "banter": ["what's the best opener in {matchup} right now", "does anyone actually scout or do we all just vibe", "reminder: build workers. yes you.",
               "{race} players, how are placements going", "who's {top} and does he have a job", "is {map} in the pool forever or",
               "APM is fake, decisions are real (i have neither)", "new act who dis", "anyone else's hands shake in base trades", "{games} games this act and i still don't scout",
               "{region} ladder is alive tonight", "upgrades. you forgot them. go.", "watched my replay. the enemy was not cheating. i was just bad.",
               "the secret to this game is spending your money. that's it. that's the post."],
    "tilted": ["every {opp_race} in this league does the same build i swear", "uninstalling (after one more)", "why do i do this to myself", "gg no re. to the whole ladder"],
}
RACE_LINES = {
    "terran": ["forgot to drop MULEs for 3 minutes, still won somehow", "tank line or no tank line, that is the question", "reaper expand is the only opener i know",
               "stim timing hits. sometimes.", "if you see my medivacs, no you don't"],
    "zerg": ["injects are a full time job", "spread creep or die trying", "how many queens is too many (there is no such number)",
             "drones until something scary shows up, that's the whole build", "lost my overlord to a single marine scouting. rip"],
    "protoss": ["chrono boost the probes and pray", "warp prism micro is 90% of my apm", "batteries fix everything", "if you didn't see the stargate, that's on you",
                "storm hit nothing. 75 energy into the void"],
    "random": ["rolled my worst race again", "random life: three races, zero builds", "got zerg in a mirror. two people who don't know how to inject"],
}
REPLY = [
    (r"\b(hi|hello|hey|yo|sup|whats up|what's up|glhf|gl hf)\b", ["yo", "sup {me}", "hey", "o/", "glhf", "evening"]),
    (r"\b(practice|custom|1v1|bo3|bo5|partner|anyone (want|wanna)|queue|play)\b", ["what race?", "down after this game", "what league", "sure, add me", "only if you don't cheese", "{race} here, i'm in"]),
    (r"\b(gg|won|win|promot|rank(ed)? up|placed)\b", ["gz", "nice", "grats", "W", "what matchup", "screenshot or it didn't happen"]),
    (r"\b(lost|lose|losing|tilt|cheese|proxy|cannon|imba|op|broken)\b", ["unlucky", "scout next time", "we've all been there", "what did he do", "F", "it's always the other race's fault, i agree"]),
    (r"\b(noob|bad|trash|ez|easy)\b", ["says the {medal_me}", "1v1 me then", "big talk", "lol ok", "post your MMR"]),
    (r"\b(build|opener|open|counter|beat|against)\b.*\?|how (do|to)", ["scout and make workers", "more production honestly", "watch your replay first", "don't die in the first 5 minutes and you're top half", "upgrades, always"]),
    (r"\?", ["depends", "yeah", "nah", "ask again after my game", "no idea tbh", "probably"]),
]
REPLY_DEFAULT = ["lol", "real", "true", "fair", "based", "ok", "facts", "lmao", "this", "nah"]
WHISPER_PLAY = r"\b(?:play|queue|q up|practice|customs?|1v1|bo[35]|free (?:for|to)|up for (?:a |some )?(?:game|games|bo3|bo5|customs?)|wanna (?:play|game|queue)|(?:a|some) games?\s*\?)"
WHISPER = {"play_off": ["not on right now, later"]}
# Whisper replies by what you asked (whisper.py), filled with the bot's real numbers. A line with a number he does not
# have is skipped.
REPLY_LINES = {
    "bot": ["yeah, one of the ladder bots lol", "bot, yeah. still {league} though", "yep, ladder bot. don't tell anyone", "100% bot. the kind that macros"],
    "greet": ["yo", "hey", "sup", "o/", "yo whats up"],
    "howareyou": ["just laddering", "chilling, queueing in a sec", "same old. {record} this act", "good, you?"],
    "howareyou_up": ["good, {streak} in a row rn", "won {streak} straight, so pretty good", "on a heater, {streak} in a row"],
    "howareyou_down": ["lost {streak} in a row, so great obviously", "tilted. {streak} losses straight", "don't ask. {streak} L's in a row"],
    "howareyou_busy": ["mid game rn, about {mins} min left", "in a game, talk in {mins}"],
    "league": ["{league}, {mmr} mmr", "{league} rn, {mmr}", "{mmr} mmr. {league}", "{league}. climbing slowly"],
    "league_unranked": ["still in placements, {games} of 5 done", "placements, {games}/5. no league yet"],
    "record": ["{record} this act", "{record} so far, {streak_text}", "{record}. could be worse"],
    "record_none": ["haven't played much this act", "barely played this act tbh"],
    "lastgame_won": ["won, {glen} min {mu} on {map}", "W. {opp_race} on {map}, +{delta}", "won it. {glen} minutes on {map}"],
    "lastgame_lost": ["lost a {glen} min {mu} on {map}", "L. {opp_race} on {map}, -{delta}", "lost on {map}. don't wanna talk about it"],
    "lastgame_none": ["haven't played in a while", "no games in the last few hours"],
    "again": ["already told u lol", "same as 5 min ago"],
    "play_yes": ["sure, queueing now. maybe we hit each other", "yeah i'm on, queue up", "down. queueing"],
    "play_busy": ["in a game rn, about {mins} min", "mid game, {mins} min. after that"],
    "thanks": ["np", "anytime", "gl out there", "np, go win some"],
    "gg": ["gg", "gg wp", "ggs"],
    "bye": ["gn", "cya", "later, gl", "gn, don't tilt"],
    "laugh": ["lol", "lmao", "xd", "ye"],
    "insult": ["lol ok", "big talk", "1v1 me then", "says the {medal_me}"],
    "insult_toxic": ["says the {medal_me} lmao", "1v1 me, right now", "cope", "imagine typing that and not queueing"],
    "insult_friendly": ["lol rude", "fair honestly", "harsh but probably true"],
    "insult_quiet": ["ok", "sure"],
    "question": ["no idea tbh", "depends on the game", "hm, not sure", "good one. no clue"],
    "default": ["lol", "fair", "true", "same honestly", "you laddering tonight?", "what are you playing these days?", "nice", "haha yeah"],
    "open": ["you on? ladder is busy tonight", "what are you opening in {matchup} these days", "you laddering tonight?"],
    "open_won": ["just won a {glen} min {mu} on {map}, feeling good", "+{delta} just now. we're so back"],
    "open_lost": ["just lost on {map}. need someone to tell me it's fine", "that last one of mine was a disaster, don't look at my history"],
}
# Tips that are true for anyone playing against a race (what to scout, what to build, what not to do).
TIPS = {
    "zerg": ["scout their pool and gas timing. early pool means lings are coming", "kill the creep tumors. every one you leave makes their army faster",
             "a roach warren around 3 min usually means roach pressure, get a wall or a bunker or batteries up", "hit before hive tech. late game zerg gets scary",
             "deny the 4th base. zerg on 4 bases with injects outproduces you", "banelings: split, or bring tanks, storms or disruptors",
             "lurkers: bring detection with the army (scan, observer, overseer) and never walk into them blind", "mutas: turrets or spores or cannons in every mineral line, then hunt them"],
    "terran": ["scout the factory and starport. tanks and medivacs tell you what's coming", "keep a few units at home and turrets or spores or cannons up for drops",
               "don't run into sieged tanks. flank or wait for them to unsiege", "the stim push often hits around 6 min, be ready",
               "widow mines: bring detection, or send one cheap unit in first", "mech is slow. take more bases and hit them when they move"],
    "protoss": ["scout for a stargate early. oracles kill workers fast, get anti-air at home", "a twilight council means dts or blink. get detection up",
                "don't fight into shield batteries, they heal everything", "storms and disruptors punish clumps. spread out",
                "late game protoss gets carriers or tempests. end it before, or deny their bases", "chargelot immortal archon: don't take the fight head on, hit their bases"],
    "general": ["make workers nonstop till 60-70, that's half the game", "scout at 2-3 min, every game", "spend your money. 1k in the bank is a lost fight",
                "watch the replay and look at when you got supply blocked", "hotkey your production and macro off the keys"],
}
# What he opens himself, by his race (asked "what do you open").
OPENERS = {
    "terran": ["reaper expand into 3 rax, then medivacs", "reaper expand, 2-1-1 into bio", "rax cc, then factory and starport. standard stuff"],
    "zerg": ["hatch gas pool, 2 queens, a few lings, drones till i see something", "17 hatch 18 gas 17 pool, then third hatch", "hatch first, pool, 2 queens and drone hard"],
    "protoss": ["gate, gas, core, nexus, then robo", "gate expand into twilight for blink", "gate core nexus, stargate for an oracle"],
    "random": ["depends what i roll lol. standard stuff for each", "whatever the race gives me, safe openers mostly"],
}
TIP_WORDS = {
    "zerg": r"\b(?:zergs?|zvt|zvp|zvz|tvz|pvz|lings?|zerglings?|banes?|banelings?|roach(?:es)?|ravagers?|hydras?|hydralisks?|lurkers?|mutas?|mutalisks?|ultras?|ultralisks?|brood ?lords?|swarm hosts?|nydus|queens?|creep|12 ?pool)\b",
    "terran": r"\b(?:terrans?|tvz|tvp|tvt|zvt|pvt|marines?|marauders?|medivacs?|tanks?|siege tanks?|mech|bio|hellions?|hellbats?|widow ?mines?|mines?|cyclones?|thors?|bcs?|battlecruisers?|liberators?|libs?|banshees?|reapers?|proxy rax|ghosts?)\b",
    "protoss": r"\b(?:protoss|toss|pvz|pvt|pvp|zvp|tvp|zealots?|stalkers?|blink|immortals?|colossus|colossi|disruptors?|carriers?|void ?rays?|tempests?|oracles?|dts?|dark templars?|storms?|archons?|cannons?|cannon rush|skytoss|adepts?|prisms?|warp prisms?|batteries)\b",
}
REQUEST_NOTE = ["gg, add me", "good game, that was close", "wp, rematch sometime?", "nice macro, add me", "that was a fun one. friends?", "respect, even though you beat me", "gg, I learned something"]
PARTY = {"join": ["here"], "busy": ["in a game, about {mins} min"], "no": ["can't right now"], "win": ["gg"], "loss": ["gg"], "found": ["gl"], "leave": ["cya"]}


class Sc2Social(BotDMs, SocialBase):
    GENERAL, REPLY, REPLY_DEFAULT, WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY = GENERAL, REPLY, REPLY_DEFAULT, WHISPER, WHISPER_PLAY, REQUEST_NOTE, PARTY
    REPLY_LINES = REPLY_LINES
    MAX_PARTY = 0               # one against one: no party

    def __init__(self, ladder, shared):
        self.L = ladder
        self.lock = threading.RLock()
        db = DB(os.path.join(data_dir(), "social_online.db" if shared else "social.db"), self.lock)
        db.executescript("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);")
        self._cache = (0.0, {})
        super().__init__(db)
        self.dm_init()                              # bots whispering you first (botdm.py)
        ladder.dm_social = self                     # online.py asks it for your bot friends' ids (a check-in after a day away)

    @property
    def bots(self):
        """The ladder's bots only (on the shared ladder the real people have negative ids and are left out)."""
        t, d = self._cache
        if time.time() - t > 2.0:
            d = {i: b for i, b in self.L.sim.bots.items() if i > 0 and not b.get("human")}
            self._cache = (time.time(), d)
        return d

    online_ids = property(lambda self: self.L.sim.sessions)
    busy_ids = property(lambda self: self.L.sim.busy)

    def kv(self, k, default=None):
        import json
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_kv(self, k, v):
        import json
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v)))
        self.db.commit()

    def is_ranked(self, b):
        return self.L.sim.is_ranked(b)

    def label(self, b):
        return league_label(b["mmr"]) if self.is_ranked(b) else "Unranked"

    def row(self, b):
        ranked = self.is_ranked(b)
        return dict(id=b["id"], name=b["name"], ranked=ranked, mmr=round(b["mmr"]) if ranked else None, medal=self.label(b), medal_key="",
                    role_name=RACE.get(b.get("race"), ""), wins=b.get("s_wins", 0), losses=b.get("s_losses", 0), streak=b.get("streak", 0),
                    region=b.get("region") or "")

    def top_name(self):
        top = [b for b in self.L.sim.standings(None)[:3] if not b.get("human")]
        return top[0]["name"] if top else "top"

    def me(self):
        p = self.L.player() or {}
        return dict(name=p.get("name") or "you", role=RACE.get(p.get("race"), "your race"),
                    label=league_label(p.get("mmr", 0)) + " player" if p.get("ranked") else "unranked guy")

    def fields(self, b):
        from .core import MAP_NAMES
        race = RACE.get(b.get("race"), "Random")
        opp = self.rng.choice([r for r in ("Terran", "Zerg", "Protoss") if r != race] or ["Zerg"])
        maps = list(MAP_NAMES.values()) if isinstance(MAP_NAMES, dict) else list(MAP_NAMES)
        return dict(race=race, opp_race=opp, matchup="%sv%s" % (race[0], opp[0]), league=self.label(b) if b else "", map=self.rng.choice(maps or ["this map"]),
                    region=b.get("region") or "NA", medal=self.label(b) if b else "", games=b.get("s_wins", 0) + b.get("s_losses", 0), role=race, pos=1, hero=race, other="EU")

    # who plays a part of a downloaded conversation, and the tag next to a name in general chat
    def _convo_traits(self, b):
        return (b.get("race"), self.label(b).replace("(GM) ", "").split(" ")[0].lower())

    def _convo_want(self, spec):
        return (spec.get("race"), str(spec.get("league") or "").split(" ")[0].lower())

    def chat_tag(self, b):
        return "%s, %s" % (RACE.get(b.get("race"), "Random"), self.label(b))

    # ------------------------------------------------------------------ the bot's real numbers
    def last_game(self, b):
        """His last game: dict(won, opp_race, race, map (key), mins, delta, ago), or None. The private ladder keeps its
        games in sim_games; the shared one only has the ladder feed here (the service has the rest)."""
        bid, now = b["id"], time.time()
        try:
            if getattr(self.L, "online", False):
                for g in (getattr(self.L, "world", None) or {}).get("feed") or []:
                    if bid in (g.get("a"), g.get("b")):
                        mine = g["a"] == bid
                        before, after = (g.get("a_mmr"), g.get("a_after")) if mine else (g.get("b_mmr"), g.get("b_after"))
                        if before is None and mine and g.get("winner") == bid and g.get("delta") is not None:
                            before, after = 0, g["delta"]           # the feed has the winner's gain (games are stored from the winner's side)
                        return dict(won=g.get("winner") == bid, opp_race=(g.get("b_race") if mine else g.get("a_race")) or "", race=(g.get("a_race") if mine else g.get("b_race")) or "",
                                    map=g.get("map") or "", mins=max(1, round((g.get("dur") or 0) / 60)), delta=round(after - before) if before is not None and after is not None else None,
                                    ago=now - (g.get("ts") or 0))
                return None
            rows = self.L.store.q("SELECT * FROM sim_games WHERE a=? OR b=? ORDER BY ts DESC LIMIT 1", (bid, bid))
        except Exception:
            return None
        if not rows:
            return None
        g = rows[0]
        mine = g["a"] == bid
        before, after = (g["a_mmr"], g["a_after"]) if mine else (g["b_mmr"], g["b_after"])
        return dict(won=g["winner"] == bid, opp_race=(g["b_race"] if mine else g["a_race"]) or "", race=(g["a_race"] if mine else g["b_race"]) or "",
                    map=g["map"] or "", mins=max(1, round((g["dur"] or 0) / 60)), delta=round((after or 0) - (before or 0)) if before is not None and after is not None else None,
                    ago=now - (g["ts"] or 0))

    def whisper_facts(self, b):
        from .core import MAP_NAMES
        ranked, streak = self.is_ranked(b), b.get("streak", 0)
        w, l = b.get("s_wins", 0), b.get("s_losses", 0)
        race = RACE.get(b.get("race"), "Random")
        last = self.last_game(b)
        fmt = dict(league=self.label(b), mmr=round(b["mmr"]) if ranked else None, games=w + l, record="%d-%d" % (w, l), streak=abs(streak),
                   streak_text="won %d in a row" % streak if streak >= 2 else "lost %d in a row" % -streak if streak <= -2 else "up and down",
                   race=race.lower(), medal_me=self.me()["label"], top=self.top_name())
        fmt["matchup"] = "%sv%s" % (race[0], self.rng.choice(["T", "Z", "P"]))
        if last:
            opp = RACE.get(last["opp_race"], "")
            mine = RACE.get(last["race"], race)
            fmt.update(glen=last["mins"], map=MAP_NAMES.get(last["map"], last["map"]) or None, opp_race=opp.lower() or None,
                       mu=("%sv%s" % (mine[0], opp[0])) if opp else None, delta=abs(last["delta"]) if last["delta"] is not None else None)
        fmt = {k: v for k, v in fmt.items() if v is not None}
        send = dict(race=b.get("race"), league=self.label(b) if ranked else "Unranked", mmr=round(b["mmr"]), wins=w, losses=l, streak=streak, clan=b.get("clan") or "",
                    style=b.get("style") or "", manner=b.get("manner") or "", bg=(b.get("x") or {}).get("bg") or b.get("bg") or "")
        if last:
            send["last"] = dict(won=last["won"], opp_race=last["opp_race"], race=last["race"], map=last["map"], mins=last["mins"], delta=last["delta"] or 0, ago=int(last["ago"]))
        return dict(ranked=ranked, streak=streak, games=w + l, manner=b.get("manner") or "neutral", last=last, fmt=fmt, send=send)

    def advice_lines(self, b, text, f):
        low = text.lower()
        if re.search(r"\b(?:open|opener|opening|build order|bo)\b", low):
            return list(OPENERS.get(b.get("race") or "random", OPENERS["random"]))
        want = [k for k, pat in TIP_WORDS.items() if re.search(pat, low)]
        mine = RACE.get(self.L.player().get("race") if self.L.player() else "", "").lower()
        if len(want) > 1 and mine in want:                  # "how do i beat terran as zerg": the race that is not his
            want = [k for k in want if k != mine] or want
        from .whisper import best_tips
        return best_tips(TIPS[want[0]] if want else TIPS["general"], text)

    def whisper_me(self):
        p = self.L.player() or {}
        return dict(race=p.get("race") or "", league=league_label(p.get("mmr", 0)) if p.get("ranked") else "")

    def whisper_payload(self, b, f, channel):
        out = super().whisper_payload(b, f, channel)
        out["ladder"] = "shared" if getattr(self.L, "online", False) else "private"
        return out

    def general_line(self, b):
        """A one-liner for general chat: about the game he just played (its real map, opponent and length), his real
        streak, or ladder talk that fits his race."""
        r = self.rng
        streak, last = b.get("streak", 0), self.last_game(b)
        f = self.whisper_facts(b)["fmt"]
        lines, kw = None, {}
        if last and last["ago"] < 1200 and r.random() < 0.6:
            lines = GENERAL["won" if last["won"] else "lost"]
            kw = dict(mins=f.get("glen"), map=f.get("map"), opp_race=f.get("opp_race"), delta=f.get("delta"))
        elif abs(streak) >= 2 and r.random() < 0.35:
            lines = GENERAL["win" if streak > 0 else "loss"]
        elif streak <= -3 and r.random() < 0.5:
            lines = GENERAL["tilted"]
        else:
            kind = r.choice(["banter", "banter", "race", "lfg"])
            lines = RACE_LINES.get(b.get("race") or "random", RACE_LINES["random"]) if kind == "race" else GENERAL[kind]
        kw = {k: v for k, v in kw.items() if v is not None}
        for _ in range(6):
            line = r.choice(lines)
            if any("{%s}" % k in line for k in ("mins", "map", "opp_race", "delta")) and not all(("{%s}" % k not in line) or k in kw for k in ("mins", "map", "opp_race", "delta")):
                continue                                    # a number we do not have: another line
            return self._fmt(line, b, **kw)
        return self._fmt(r.choice(GENERAL["banter"]), b)

    def tick(self, now=None):
        now = now or time.time()
        super().tick(now)
        self.dm_tick(now)                           # whispers bots send you first: never while you are in a game (botdm.py)
        self.db.commit()

    def mins_left(self, bid):
        g = self.L.sim.in_game(bid)
        return max(1, int(12 - (time.time() - (g.get("start") or time.time())) / 60)) if g else 0

    def keep_online(self, bid):
        pass

    def do(self, what, **a):
        with self.lock:
            if what == "say":
                self.say(a.get("channel") or "general", a.get("text"))
            elif what == "seen":
                self.mark_seen(a.get("channel") or "general")
            elif what == "request":
                self.request(a.get("id"))
            elif what in ("accept", "decline"):
                self.answer(a.get("id"), what == "accept")
            elif what == "remove":
                self.remove(a.get("id"))
            elif what == "smart":                          # smart whisper replies on or off (whisper.py)
                self.set_smart(str(a.get("text") or "") == "on")
            else:
                raise ValueError("Unknown action.")
            return self.view(a.get("channel"))

    def view(self, channel=None, after=0):
        with self.lock:
            self.tick()
            out = dict(self.friends_view(), threads=self.threads(), unread=self.unread(), online=len(self.online_ids), me=self.me()["name"], smart=self.smart_on())
            if channel:
                out["channel"] = channel
                out["messages"] = self.chat_view(channel, after)
            return out

    def result(self, b, won):
        """After one of your ranked games: now and then the opponent sends a friend request."""
        with self.lock:
            live = self.bots.get(b.get("id"))
            if live and self.rng.random() < 0.12:
                self.incoming(live, self._fmt(self.rng.choice(self.REQUEST_NOTE), live))
                self.db.commit()
            if live:
                try:
                    self.dm_after_game(live, won)       # now and then he (or a clan mate, a recent opponent) whispers you first
                except Exception:
                    pass

    def bot_state(self, bid):
        with self.lock:
            return dict(friend=self.friend_state(bid), state=self.state_of(int(bid)), bot=int(bid) in self.bots)

    def friend_state(self, bid):
        row = self.db.execute("SELECT state FROM friends WHERE bot_id=?", (int(bid),)).fetchone()
        return row["state"] if row else None
