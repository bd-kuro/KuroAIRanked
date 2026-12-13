"""Bots answering your whispers (and talking in whispers on their own).

Two ways to answer, and the second is the fallback of the first:

1. Smart replies (on unless you switch them off in a whisper thread; 13 Dec 2026: on by default, and a save that never
   touched the box counts as on): the app sends the thread (its last lines, yours and the bot's), who the bot is and
   his ladder numbers to the KuroLadder service, which writes the reply with a text model and checks it
   (server/src/whispers.js). This is the only part of the chat that sends what you type anywhere. It needs a shared
   ladder account on this PC; without one, or with the box off, the written lines below answer.
2. Written lines, on this PC: the app reads what you asked (a greeting, his league, his last game, a game invite, a
   tip, ...) and answers from lines filled with the bot's real numbers: his league and MMR, his record, his streak,
   his last game. Nothing a bot says about himself is made up, and he does not say the same line twice in a thread.

A game gives its lines (REPLY_LINES) and its numbers (whisper_facts); this module picks and fills them."""

import json
import os
import random
import re
import sqlite3
import threading
import time

# What you said, by intent. The first that matches wins; the order matters ("how do i beat" before "how are you").
INTENTS = [
    ("bot", r"\b(?:are|r)\s+(?:you|u|ya)\s+(?:a\s+|an\s+)?(?:bot|ai|real|human|person|npc|program)\b|\bu?r? ?a bot\b|\bbot\s*\?|\bany humans?\b"),
    ("bye", r"\b(?:gn|good ?night|cya|bye|later|gtg|g2g|logging off|off for (?:the night|today)|heading out)\b"),
    ("thanks", r"\b(?:thanks|thank you|thx|ty|tyty|tysm|appreciate)\b"),
    ("league", r"\b(?:what|which)\s+(?:league|rank|mmr|medal|tier)\b|\b(?:your|ur)\s+(?:mmr|league|rank|medal|tier)\b|\bwhat (?:are|r) (?:you|u) (?:at|ranked)\b|\bwhere (?:are|r) (?:you|u) on the ladder\b"),
    ("record", r"\bhow(?:'s| is|s) (?:the |ur |your )?(?:ladder|climb|season|act|grind|night|session)\b|\brecord\b|\bwin ?rate\b|\bhow many (?:games|wins)\b"),
    ("lastgame", r"\bhow(?:'d| did| was) (?:your|ur|that|the) (?:last )?game\b|\bdid (?:you|u) win\b|\b(?:your|ur) last game\b|\bhow(?:'d| did) it go\b"),
    ("play", None),                 # the game's own WHISPER_PLAY
    ("advice", r"\bhow (?:do|to|can|should|would) (?:i|you|u|we|one)\b|\bany tips?\b|\btips?\b|\badvice\b|\bwhat should i\b|\bwhat do (?:you|u) (?:open|build|go|get|buy)\b|\bcounter\b|\bhow (?:do|to) (?:beat|stop|hold|deal|play)\b"),
    ("howareyou", r"\bhow (?:are|r) (?:you|u|ya)\b|\bhow(?:'s| is|s) it going\b|\bhow (?:you|u) doing\b|\bwyd\b|\bwhat (?:are|r) (?:you|u) (?:up to|doing)\b|\bwhat u doing\b|\bwhats? up\b|^sup\b"),
    ("greet", r"\b(?:hi|hello|hey|heya|yo|o/|hiya|evening|morning)\b"),
    ("gg", r"\b(?:gg|wp|good game|well played|nice game)\b"),
    ("insult", r"\b(?:noob|trash|garbage|dogwater|bad at|you suck|u suck|ez|easy|bot behavior|loser|washed)\b"),
    ("laugh", r"^(?:lol|lmao|lmfao|haha+|hah|xd|kek|lul|rofl)\W*$"),
    ("question", r"\?\s*$"),
]
# a question asked again soon after it was answered gets "like i said" and the same facts
FACT_INTENTS = ("league", "record", "lastgame", "bot")
SMART_TIMEOUT = 15
THREAD_SENT = 12


def norm(t):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+ ]+", " ", str(t or "").lower())).strip()


def intent_of(text, play_pattern):
    low = " ".join(str(text or "").lower().split())
    for name, pat in INTENTS:
        pat = play_pattern if name == "play" else pat
        if pat and re.search(pat, low):
            return name
    return "default"


def best_tips(tips, text):
    """The tips that share a word with the question ("oracles" -> the oracle tip) if any, else all of them."""
    stem = lambda w: w[:5]
    stop = {stem(w) for w in ("how", "what", "should", "tips", "tip", "with", "against", "beat", "your", "they", "there", "about", "play", "deal", "stop", "hold", "you", "the",
                              "and", "for", "any", "can", "get", "when", "them", "him", "his", "game", "games", "always", "keep", "every")}
    asked = {stem(w) for w in re.findall(r"[a-z]{3,}", str(text or "").lower())} - stop
    hit = [t for t in tips if asked & {stem(w) for w in re.findall(r"[a-z]{3,}", t.lower())}]
    return hit or list(tips)


def service_token():
    """The shared ladder account's token (ladder_online.db), or None: smart replies need it. Read-only."""
    try:
        from .core import data_dir
        path = os.path.join(data_dir(), "ladder_online.db")
        if not os.path.exists(path):
            return None
        con = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=2)
        try:
            row = con.execute("SELECT value FROM meta WHERE key='net'").fetchone()
        finally:
            con.close()
        return (json.loads(row[0]) or {}).get("token") if row else None
    except Exception:
        return None


class Whispers:
    """Mixed into SocialBase. Needs: self.db, self.rng, self.bots, self.kv/set_kv, self.state_of, self._mins_left,
    self._fmt, WHISPER_PLAY, REPLY_LINES (intent -> lines, with variants like "league_unranked"), whisper_facts(b),
    and the game name CONVO_GAME."""

    REPLY_LINES = {}
    SMART_KEY = "smart_whispers"

    # ------------------------------------------------------------------ settings
    def smart_on(self):
        """On unless switched off: a save that never touched the box (None) is on."""
        v = self.kv(self.SMART_KEY)
        if v is None:
            # (on by default only on the owner's copy, which has dev.json: Will asked for it on 13 Dec; a friend's copy
            # keeps the old promise that nothing typed leaves the PC until they tick the box)
            try:
                from .server import dev_cfg
                return bool(dev_cfg())
            except Exception:
                return False
        return bool(v)

    def set_smart(self, on):
        self.set_kv(self.SMART_KEY, bool(on))

    # ------------------------------------------------------------------ the thread
    def thread_lines(self, channel, n=THREAD_SENT):
        rows = self.db.execute("SELECT sender, text, ts FROM chat WHERE channel=? ORDER BY id DESC LIMIT ?", (channel, n)).fetchall()
        return [dict(me=r["sender"] == 0, text=r["text"], ts=r["ts"]) for r in reversed(rows)]

    def _memory(self, channel):
        mem = self.kv("wmem") or {}
        return mem.get(channel) or []

    def _remember(self, channel, intent):
        mem = self.kv("wmem") or {}
        lst = (mem.get(channel) or [])[-9:] + [[intent, time.time()]]
        mem[channel] = lst
        if len(mem) > 60:                                   # only the newest threads are remembered
            for k in sorted(mem, key=lambda c: mem[c][-1][1] if mem[c] else 0)[:len(mem) - 60]:
                mem.pop(k, None)
        self.set_kv("wmem", mem)

    # ------------------------------------------------------------------ written replies
    def _variant(self, intent, b, f, st):
        """The key of REPLY_LINES for this intent, this bot and this moment."""
        if intent == "play":
            return "play_busy" if st == "game" else "play_yes"
        if intent == "league":
            return "league" if f.get("ranked") else "league_unranked"
        if intent == "lastgame":
            last = f.get("last")
            return "lastgame_none" if not last else "lastgame_won" if last["won"] else "lastgame_lost"
        if intent == "howareyou":
            if st == "game":
                return "howareyou_busy"
            s = f.get("streak", 0)
            return "howareyou_up" if s >= 2 else "howareyou_down" if s <= -2 else "howareyou"
        if intent == "record":
            return "record" if f.get("ranked") or f.get("games") else "record_none"
        if intent == "insult":
            return "insult_" + (f.get("manner") or "neutral") if ("insult_" + (f.get("manner") or "neutral")) in self.REPLY_LINES else "insult"
        if intent == "open":
            last = f.get("last")
            return "open_won" if last and last["won"] and last.get("ago", 9e9) < 3600 else "open_lost" if last and last.get("ago", 9e9) < 3600 else "open"
        return intent

    def _fill(self, line, b, f, **kw):
        # people type league, map and hero names in lowercase too
        d = {k: (v.lower() if isinstance(v, str) and k not in ("medal_me", "role_me") else v) for k, v in (f.get("fmt") or {}).items()}
        d.update(kw)
        try:
            return line.format(**d)
        except Exception:
            return None                                    # a line whose numbers are not known is not said

    def whisper_reply(self, b, text, channel, intent=None):
        """(intent, line): a written answer to `text`, from the bot's real numbers, never a line he already said here."""
        r = self.rng
        f = self.whisper_facts(b)
        st = self.state_of(b["id"])
        intent = intent or intent_of(text, self.WHISPER_PLAY)
        said = {norm(l["text"]) for l in self.thread_lines(channel, 30) if not l["me"]}
        recent = [i for i, ts in self._memory(channel) if time.time() - ts < 1800]
        lines = []
        if intent == "advice":
            lines = self.advice_lines(b, text, f)
        key = self._variant(intent, b, f, st)
        lines = lines or list(self.REPLY_LINES.get(key) or self.REPLY_LINES.get(intent) or [])
        again = intent in FACT_INTENTS and intent in recent[-4:]
        filled = []
        for l in lines:
            t = self._fill(l, b, f, mins=self._mins_left(b["id"]) or 10)
            if t:
                filled.append(("like i said, " + t) if again and not t.startswith(("like i said", "already")) else t)
        if again:
            filled += [x for x in (self._fill(l, b, f) for l in self.REPLY_LINES.get("again") or []) if x]
        fresh = [t for t in filled if norm(t) not in said]
        if not fresh:                                       # everything for this was said already: something else
            for alt in ("default", "question", "laugh"):
                pool = [x for x in (self._fill(l, b, f) for l in self.REPLY_LINES.get(alt) or []) if x and norm(x) not in said]
                if pool:
                    fresh = pool
                    break
        if not fresh:
            return intent, None
        return intent, r.choice(fresh)

    def advice_lines(self, b, text, f):
        return []

    def opener(self, b, channel):
        """Something a friend whispers on his own now and then: from his own last game or a question, not repeated."""
        _, line = self.whisper_reply(b, "", channel, intent="open")
        return line

    # ------------------------------------------------------------------ smart replies
    def whisper_payload(self, b, f, channel):
        return dict(game=self.CONVO_GAME, ladder="private", bot=dict(f.get("send") or {}, id=b["id"], state=self.state_of(b["id"]), mins=self._mins_left(b["id"])),
                    me=self.whisper_me(), thread=[dict(me=l["me"], text=l["text"]) for l in self.thread_lines(channel, THREAD_SENT)])

    def whisper_me(self):
        return {}

    def _ask_service(self, payload, token):
        from .online import Net
        return Net(token).call("/whisper", payload, timeout=SMART_TIMEOUT)

    def answer_whisper(self, b, text, channel):
        """Answer `text` in `channel`: with smart replies on (and a shared ladder account), in the background from the
        service, with the written line as the fallback; otherwise the written line now."""
        r = self.rng
        intent, local = self.whisper_reply(b, text, channel)
        self._remember(channel, intent)
        delay = r.uniform(2.5, 9) + min(8, len(text) / 25.0)
        token = self.smart_on() and service_token()
        if not token or os.environ.get("KL_NO_WORLD"):
            if local:
                self.later(delay, channel, b["id"], local)
            return
        f = self.whisper_facts(b)
        payload = self.whisper_payload(b, f, channel)
        due = time.time() + delay

        def work():
            reply = None
            try:
                got = self._ask_service(payload, token) or {}
                if isinstance(got.get("text"), str) and got["text"].strip() and not got.get("fallback"):
                    reply = " ".join(got["text"].split())[:200]
                    if re.search(r"https?:|www\.|@\w", reply, re.I) or norm(reply) in {norm(l["text"]) for l in payload["thread"] if not l["me"]}:
                        reply = None
            except Exception:
                reply = None
            text_out = reply or local
            if text_out:
                self.incoming_put([max(due, time.time() + 1.0), channel, b["id"], text_out])

        threading.Thread(target=work, daemon=True).start()

    def incoming_put(self, item):
        with self._incoming_lock:
            self._incoming.append(item)

    def incoming_take(self):
        with self._incoming_lock:
            out, self._incoming = self._incoming, []
        return out
