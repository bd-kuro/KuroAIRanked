"""Local web server behind the app window. Only listens on this PC (127.0.0.1)."""

import json
import mimetypes
import os
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse

from . import brand as _brand

_NATIVE = None


def _native_ok():
    """True when this copy's runtime can show the native window (it was installed with the installer)."""
    global _NATIVE
    if _NATIVE is None:
        try:
            from .qt.main import qt_missing
            _NATIVE = qt_missing() is None
        except Exception:
            _NATIVE = False
    return _NATIVE
from .brand import NAME as APP_NAME
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import discord as discord_mod
from . import update as update_mod
from . import learn as learn_mod
from . import winutil
from . import clans as clans_mod
from .core import LEAGUE_NAMES, MAP_NAMES, REGION_NAMES, MAPS, VERSION, app_root, data_dir
from .game import Ladder
from .online import OnlineLadder, online_wanted, set_online_wanted
from .roster import STYLE_NAMES

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
LADDER = None
PRESENCE = None
LAST_PING = time.time()
STARTED = time.time()
BRAND = "not tried"
DESKTOP_GRACE = 45          # seconds without a ping from the desktop window before a --desktop server stops
DOTA = None
DOTA_LOCK = threading.Lock()      # making the Dota ladder or a chat store: one at a time


def _dota_inbox(text, link):
    """Dota news that is about you (a tryout, your team's moves) also goes to the app's inbox."""
    try:
        lock = LADDER.lock
        if lock.acquire(timeout=5):          # never wait on the other game's lock for long (the Teams page has it anyway)
            try:
                LADDER.living._add([], [dict(ts=time.time(), kind="team", text=text, ids=[], link=link)])
            finally:
                lock.release()
    except Exception:
        pass


def dota():
    """The Dota 2 ladder, made on first use (its own save file, dota.db). Only ever one: two pages asking at the
    same moment must not each start a ladder on the same save."""
    global DOTA
    if DOTA is None:
        with DOTA_LOCK:
            if DOTA is None:
                from .dota.ladder import DotaLadder
                DOTA = DotaLadder()
                DOTA.inbox = _dota_inbox
    return DOTA


def dev_cfg():
    """The owner's switches: dev.json next to the app folder (never shipped, never in an update). admin_key turns on
    the Dev tools page (call off a friend's game on the shared ladder); dota turns on the Dota 2 section."""
    try:
        with open(os.path.join(app_root(), "dev.json"), encoding="utf-8") as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except Exception:
        return {}


def dev_call(path, body):
    import urllib.request
    from .online import SERVICE
    key = str(dev_cfg().get("admin_key") or "")
    if not key:
        raise ValueError("Dev tools are not turned on in this copy.")
    req = urllib.request.Request(SERVICE + path, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "x-admin-key": key, "User-Agent": "KuroLadder/" + VERSION})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error")
        except Exception:
            msg = None
        raise ValueError(msg or "The shared ladder refused that (%s)." % e.code)
    except Exception as e:
        raise ValueError("Could not reach the shared ladder: %s" % str(e)[:120])


# ---------------------------------------------------------------------- what a request may carry
# Everything the window sends is checked here once, so a wrong or broken value is refused in plain words
# (a 400 the page shows as a toast) and never reaches the ladder code as the wrong type.
MAX_NUM = 2 ** 53
INT_FIELDS = ("id", "role", "page", "limit", "offset", "after", "bot", "fixture")
TEXT_FIELDS = ("name", "league", "race", "region", "matchup", "build", "mode", "which", "code", "where", "mime", "data", "kind",
               "start", "what", "channel", "text", "q", "medal", "around", "game")


def num(v, default=0):
    """A whole number from a request (an id, a page). Missing or empty gives the default."""
    if v is None or v == "":
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ValueError("That is not a number.")
    try:
        n = int(v.strip()) if isinstance(v, str) else int(v)
    except (ValueError, OverflowError):
        raise ValueError("That is not a number.")
    if abs(n) > MAX_NUM:
        raise ValueError("That number is too big.")
    return n


def clean(fields, route=""):
    """Check a request's fields in place: numbers are whole numbers, text is text."""
    if not isinstance(fields, dict):
        return {}
    for k in INT_FIELDS:
        if k == "id" and route == "title":             # a title's id is its name (text), not a number
            if fields.get(k) is not None and not isinstance(fields[k], str):
                raise ValueError("That is not text.")
            continue
        if k in fields:
            fields[k] = num(fields[k], None)
    for k in TEXT_FIELDS:
        v = fields.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fields[k] = str(v)
        elif v is not None and not isinstance(v, str):
            raise ValueError("That is not text.")
    return fields


def channel_ok(ch):
    """general, party, or a whisper thread w:<player id>."""
    if ch in (None, "", "general", "party"):
        return ch or None
    if isinstance(ch, str) and ch.startswith("w:") and ch[2:].isdigit() and len(ch) < 14:
        return ch
    raise ValueError("Unknown channel.")


SC2_SOCIAL = {}


def sc2_social():
    """Chat and bot friends for the StarCraft II ladder that is open right now (private and shared keep separate files)."""
    L = LADDER
    if id(L) not in SC2_SOCIAL:
        with DOTA_LOCK:                                  # (one at a time, like the Dota ladder below)
            if id(L) not in SC2_SOCIAL:
                from .social_sc2 import Sc2Social
                s = Sc2Social(L, bool(getattr(L, "online", False)))
                L.on_ranked_result = s.result
                SC2_SOCIAL.clear()
                SC2_SOCIAL[id(L)] = s
    return SC2_SOCIAL.get(id(L)) or sc2_social()


def log(*a):
    try:
        os.makedirs(os.path.join(data_dir(), "logs"), exist_ok=True)
        with open(os.path.join(data_dir(), "logs", "app.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except Exception:
        pass


def update_presence():
    """Discord status from what the app is doing right now."""
    if PRESENCE is None:
        return
    try:
        L = LADDER
        if not L.settings().get("discord", True):
            if PRESENCE.last is not None:
                PRESENCE.clear()
            return
        D = DOTA
        if D and D.current and D.current["phase"] in ("launching", "playing"):
            dp = D.profile_view()
            mine = [b for b in D.current["team"]]
            PRESENCE.set("Dota 2 · " + (dp.get("medal_name") or "Uncalibrated"), "With " + ", ".join(b["name"] for b in mine[:2]) + " and co.",
                         None, None, start=D.current.get("launched"))
            return
        pv = L.player_view()
        rank = pv.get("league_name") if pv.get("ranked") else (f"Placements {pv['placements_total'] - pv['placements_left']}/{pv['placements_total']}" if pv.get("onboarded") else "")
        small = discord_mod.SMALL_KEYS.get(pv.get("league")) if pv.get("ranked") else None
        small_text = f"{rank} · {pv['mmr']} MMR" if pv.get("ranked") else rank
        c = L.current
        if c and c["phase"] in ("launching", "playing"):
            mode = {"ranked": "Ranked", "unranked": "Unranked", "legend": "Legend League",
                    "event": (c.get("series") or {}).get("event", "Tournament")}.get(c["mode"], "StarCraft II")
            PRESENCE.set(f"{mode} · {rank}" if rank else mode,
                         f"vs {c['card']['name']} ({c['bot_race'].capitalize()}) · {MAP_NAMES.get(c['map'], c['map'])}",
                         small, small_text, start=c.get("launched"))
        elif c and c["phase"] in ("review", "done") and c.get("result_id") and time.time() - c.get("launched", 0) < 7200 and not c.get("presence_done"):
            m = L.match(c["result_id"])
            word = {"win": "Won", "loss": "Lost"}.get(m["outcome"], "Played") if m else "Played"
            PRESENCE.set(f"{word} vs {c['card']['name']}", rank or APP_NAME, small, small_text)
            if c.get("presence_t") is None:
                c["presence_t"] = time.time()
            elif time.time() - c["presence_t"] > 75:
                c["presence_done"] = True
        else:
            PRESENCE.set(f"In menus · {rank}" if rank else "In menus", "Looking at the ladder", small, small_text)
    except Exception:
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "KuroLadder/" + VERSION

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local_only(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        global LAST_PING
        if not self.local_only():
            return self.send_json(dict(error="local only"), 403)
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        path = u.path
        if path.startswith("/api/"):
            LAST_PING = time.time()
            try:
                return self.send_json(self.api_get(path[5:], clean(q)))
            except ValueError as e:
                return self.send_json(dict(error=str(e)), 400)
            except Exception as e:
                log("GET", path, traceback.format_exc())
                return self.send_json(dict(error=f"Something went wrong: {e}"), 500)
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB, rel))
        if not full.startswith(WEB) or not os.path.isfile(full):
            full = os.path.join(WEB, "index.html")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".js"):
            ctype = "text/javascript"
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global LAST_PING
        if not self.local_only():
            return self.send_json(dict(error="local only"), 403)
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            return self.send_json(dict(error="local only"), 403)
        LAST_PING = time.time()
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
        except Exception:
            body = {}
        path = urllib.parse.urlparse(self.path).path
        try:
            route = path[5:] if path.startswith("/api/") else path
            out = self.api_post(route, clean(body, route))
            update_presence()
            return self.send_json(out)
        except ValueError as e:
            return self.send_json(dict(error=str(e)), 400)
        except Exception as e:
            log("POST", path, traceback.format_exc())
            return self.send_json(dict(error=f"Something went wrong: {e}"), 500)

    # ------------------------------------------------------------------ routes
    def api_get(self, name, q):
        L = LADDER
        if name == "ping":
            return dict(ok=True, version=VERSION, brand=BRAND, stamp=STAMP, pid=os.getpid())
        if name.startswith("dota") and not dev_cfg().get("dota"):
            raise ValueError("Dota 2 mode is not turned on in this copy.")
        if name == "state":
            L.tick()
            out = L.state()
            c = dev_cfg()
            out["dev"], out["dota"] = bool(c.get("admin_key")), bool(c.get("dota"))
            out["native"] = _native_ok()
            return out
        if name == "dev_games":
            return dev_call("/admin/games", dict(name=q.get("name") or ""))
        if name == "current":
            with L.lock:
                L.poll()
                return dict(current=L.current_view())
        if name == "ladder":
            L.tick()
            return L.ladder_view(league=q.get("league", ""), q=q.get("q", ""), page=max(0, q.get("page") or 0),
                                 around=q.get("around") == "1", region=q.get("region", ""))
        if name == "profile":
            out = L.profile_view(q.get("id") or 0, page=max(0, q.get("page") or 0))
            if not out:
                raise ValueError("Player not found.")
            if out.get("is_player"):
                out["rivals"] = L.living.rivals()
            else:
                out.update(L.world_view(out.get("id")))
            out.update(clans_mod.profile_bits(L, out))
            return out
        if name == "inbox":
            with L.lock:
                out = L.living.inbox()
                L.living.mark_read()
            return out
        if name == "news":
            return dict(items=L.living.news(min(200, max(1, q.get("limit") or 40))))
        if name == "matches":
            return L.matches(limit=min(500, max(1, q.get("limit") or 30)), offset=max(0, q.get("offset") or 0), kind=q.get("kind", ""))
        if name == "match":
            out = L.match(q.get("id") or 0)
            if not out:
                raise ValueError("Match not found.")
            return out
        if name == "stats":
            return L.stats()
        if name == "learn":
            return learn_mod.CONTENT
        if name == "learn_me":
            return L.learn_view()
        if name == "build_check":
            m = L.match(q.get("id") or 0)
            if not m:
                raise ValueError("Match not found.")
            out = L.learn_check(m["score"], q.get("build", ""))
            if not out:
                raise ValueError("Unknown build.")
            return out
        if name == "events":
            return L.events_view()
        if name == "event":
            out = L.event_view(q.get("id") or 0)
            if not out:
                raise ValueError("Tournament not found.")
            return out
        if name == "update":
            return update_mod.status()
        if name == "friends":
            return L.friends_view()
        if name == "net_friends":
            return L.net_friends_view() if L.online else dict(off=True)
        if name == "catalog":
            return L.catalog() if L.online else dict(achievements=[])
        if name == "maps":
            return dict(maps=L.maps_view())
        if name == "browsers":
            return dict(installed=[n for n, _ in winutil.browser_paths("auto")])
        if name == "dota":
            D = dota()
            with D.lock:
                D.poll()
                return D.view()
        if name == "dota_match":
            out = dota().match(q.get("id") or 0)
            if not out:
                raise ValueError("Match not found.")
            return out
        if name == "dota_matches":
            return dict(matches=dota().matches(min(500, max(1, q.get("limit") or 50))))
        if name == "dota_ladder":
            return dota().ladder_view(max(-1, q.get("page") or 0), medal=q.get("medal") or None, q=q.get("q") or None, region=q.get("region") or None)
        if name == "dota_bot":
            out = dota().bot_view(q.get("id") or 0)
            if not out:
                raise ValueError("Player not found.")
            return out
        if name == "dota_stats":
            return dota().stats_view()
        if name == "dota_social":
            return dota().social_view(channel_ok(q.get("channel")), max(0, q.get("after") or 0))
        if name == "dota_cup":
            return dota().cups.view()
        if name == "dota_teams":
            out = dota().teams.view(q["id"] if q.get("id") else None)
            if out is None:
                raise ValueError("Team not found.")
            return out
        if name == "dota_learn":
            return dota().learn_view()
        if name == "dota_tuning":
            return dota().tuning_view()
        if name == "sc2_orgs":
            return L.orgs.view()
        if name == "scene":
            from . import scene
            D = dota() if dev_cfg().get("dota") else None
            return scene.view(L, D, game=q.get("game") or "all", limit=min(200, max(1, q.get("limit") or 80)))
        if name == "sc2_clans":
            return clans_mod.clans_for(L).view()
        if name == "sc2_clan":
            return clans_mod.clans_for(L).detail(q.get("id"))
        if name == "sc2_social":
            if q.get("bot"):
                return sc2_social().bot_state(q["bot"])
            return sc2_social().view(channel_ok(q.get("channel")), max(0, q.get("after") or 0))
        if name == "meta":
            return dict(regions=REGION_NAMES, leagues=LEAGUE_NAMES, maps=[dict(key=m, name=MAP_NAMES[m]) for m in MAPS], styles=STYLE_NAMES,
                        version=VERSION)
        raise ValueError("Unknown request.")

    def api_post(self, name, b):
        L = LADDER
        if name.startswith("dota") and not dev_cfg().get("dota"):
            raise ValueError("Dota 2 mode is not turned on in this copy.")
        if name == "dev_void":
            out = dev_call("/admin/void", dict(id=b.get("id") or 0))
            if not out.get("ok"):
                raise ValueError(out.get("error") or "Nothing was changed.")
            return out
        if name == "onboard":
            L.onboard(b.get("name"), b.get("league"), b.get("race"), b.get("region"))
            return L.state()
        if name == "me":
            L.update_profile(b.get("name"), b.get("race"), b.get("region"))
            return L.state()
        if name == "learn_pick":
            return L.learn_pick(b.get("matchup"), b.get("build"))
        if name == "settings":
            L.save_settings(b)
            return L.state()
        if name == "queue":
            if DOTA and DOTA.current and DOTA.current["phase"] in ("launching", "playing"):
                raise ValueError("Finish your Dota 2 game first.")
            return dict(current=L.find_match(b.get("mode") or "ranked", b.get("race"), b.get("opts") if isinstance(b.get("opts"), dict) else {}))
        if name == "launch":
            return dict(current=L.launch())
        if name == "cancel":
            return dict(current=L.cancel())
        if name == "dismiss":
            return dict(current=L.dismiss())
        if name == "close_sc2":
            return dict(current=L.close_sc2())
        if name == "show_replay":
            return dict(ok=L.show_replay(b.get("id") or 0))
        if name == "open_folder":
            which = {"replays": os.path.join(data_dir(), "replays"), "logs": os.path.join(data_dir(), "logs"),
                     "data": data_dir()}.get(b.get("which"), data_dir())
            os.makedirs(which, exist_ok=True)
            return dict(ok=winutil.open_folder(which))
        if name == "update_check":
            return update_mod.check(force=True)
        if name == "update_apply":
            c = L.current
            if c and c["phase"] in ("found", "launching", "playing"):
                raise ValueError("Finish your game first.")
            with L.lock:
                L.sim.save()
            return update_mod.apply()
        if name == "mode":
            return switch_ladder(bool(b.get("online"))).state()
        if name == "net_friend":
            if not L.online:
                raise ValueError("Turn on the shared ladder first.")
            L.net_friend(b.get("code"), bool(b.get("remove")))
            return L.net_friends_view()
        if name == "friend_add":
            return L.add_friend(b.get("name"), b.get("league", "unsure"))
        if name == "friend_remove":
            return L.remove_friend(b.get("id") or 0)
        if name == "friend_mmr":
            try:
                mmr = float(b.get("mmr"))
                if mmr != mmr:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError("Type an MMR, like 3200.")
            return L.set_friend_mmr(b.get("id") or 0, mmr)
        if name == "friend_scan":
            return L.scan_friend_replays(force=True)
        if name == "shortcut":
            return dict(path=winutil.create_shortcut(app_root(), b.get("where", "desktop")))
        if name == "webhook_test":
            from .game import post_webhook
            url = L.settings().get("discord_webhook", "")
            if not url:
                raise ValueError("Paste a webhook link and save it first.")
            post_webhook(url, f"{APP_NAME} is linked to this channel. **{L.player()['name']}**'s ranked results will show up here.")
            return dict(ok=True)
        if name == "title":
            if not L.online:
                raise ValueError("Titles are part of the shared ladder.")
            return dict(player=L.set_title(b.get("id")))
        if name == "avatar":
            if not L.online:
                raise ValueError("Profile pictures are part of the shared ladder.")
            return dict(player=L.set_avatar(b.get("mime"), b.get("data"), bool(b.get("clear"))))
        if name == "recap_done":
            with L.lock:
                L.living.recap_done()
            return dict(ok=True)
        if name == "event_start":
            return dict(event=L.start_event(b.get("kind")))
        if name == "event_leave":
            return dict(event=L.leave_event())
        if name == "dota_onboard":
            return dota().onboard(b.get("name") or L.player().get("name"), b.get("start"))
        if name == "dota_teams":
            T = dota().teams
            what = b.get("what")
            if what == "join":
                return T.join(b.get("id") or 0)
            if what == "found":
                return T.found(b.get("name"))
            if what == "decline":
                return T.decline(b.get("id") or 0)
            if what in ("tryout_accept", "tryout_decline"):
                return T.answer(what == "tryout_accept")
            if what == "leave":
                T.leave()
                return T.view()
            if what == "play":
                T.play(b.get("fixture"))
                return T.view()
            raise ValueError("Unknown action.")
        if name == "dota_cup":
            C = dota().cups
            what = b.get("what")
            if what == "enter":
                return C.enter()
            if what == "play":
                C.play()
                return C.view()
            if what == "leave":
                return C.leave()
            raise ValueError("Unknown action.")
        if name == "sc2_orgs":
            O = L.orgs
            if b.get("what") in ("accept", "decline"):
                return O.answer(b.get("what") == "accept")
            if b.get("what") == "leave":
                return O.leave()
            raise ValueError("Unknown action.")
        if name == "sc2_clans":
            return dict(did=clans_mod.clans_for(L).do(b.get("what"), b))
        if name == "sc2_social":
            return sc2_social().do(b.get("what"), channel=channel_ok(b.get("channel")), text=b.get("text"), id=b.get("id") or 0)
        if name == "dota_social":
            return dota().social_do(b.get("what"), channel=channel_ok(b.get("channel")), text=b.get("text"), id=b.get("id") or 0)
        if name == "dota_role":
            return dota().set_role(b.get("role") or 0)
        if name == "dota_find":
            c = L.current
            if c and c["phase"] in ("found", "launching", "playing"):
                raise ValueError("Finish your StarCraft II game first.")
            dota().find_match()
            return dota().view()
        if name == "dota_launch":
            dota().launch()
            return dota().view()
        if name == "dota_void":
            if not dev_cfg().get("admin_key"):
                raise ValueError("Dev tools are not turned on in this copy.")
            return dota().void_match(b.get("id") or 0)
        if name == "dota_cancel":
            dota().cancel(force=bool(b.get("force")) and bool(dev_cfg().get("admin_key")))
            return dota().view()
        if name == "dota_dismiss":
            dota().dismiss()
            return dota().view()
        if name == "quit":
            threading.Thread(target=shutdown, daemon=True).start()
            return dict(ok=True)
        raise ValueError("Unknown request.")


def make_ladder():
    """The private ladder (simulated on this PC) or the shared one (kept online), each with its own save."""
    if online_wanted():
        return OnlineLadder(os.path.join(data_dir(), "ladder_online.db"))
    return Ladder()


def switch_ladder(online):
    """Swap between the private and the shared ladder without restarting the app."""
    global LADDER
    old = LADDER
    c = old.current
    if c and c["phase"] in ("found", "launching", "playing"):
        raise ValueError("Finish your game first.")
    if bool(online) == bool(old.online):
        return old
    with old.lock:
        old.close_review()
        old.sim.save()
        settings = old.settings()
        me = old.player()
    set_online_wanted(online)
    new = make_ladder()
    new.store.set("settings", settings)
    p = new.player()
    if not p.get("onboarded"):
        p["name"], p["race"] = me.get("name", "Player"), me.get("race", "terran")
        new.save_player(p)
    LADDER = new
    log("switched to the", "shared" if online else "private", "ladder")
    return new


def background():
    """Keeps the ladder moving and the current game's status fresh, even if the window is hidden."""
    while True:
        time.sleep(5)
        try:
            with LADDER.lock:
                LADDER.poll()
            LADDER.tick()
            LADDER.world_tick()
            LADDER.scan_friend_replays()
            update_presence()
        except Exception:
            log("background", traceback.format_exc())


def shutdown():
    time.sleep(0.3)
    try:
        if PRESENCE:
            PRESENCE.clear()
            time.sleep(0.5)
        with LADDER.lock:
            LADDER.sim.save()
    except Exception:
        pass
    os._exit(0)


def port_file():
    return os.path.join(data_dir(), "app.port")


def code_stamp():
    """Changes whenever the app's own code on disk changes (an install or an update)."""
    newest, n = 0.0, 0
    here = os.path.dirname(os.path.abspath(__file__))
    for dp, dn, fn in os.walk(here):
        dn[:] = [d for d in dn if d not in ("__pycache__", "upstream", "web", "tests")]
        for f in fn:
            if f.endswith(".py"):
                try:
                    newest = max(newest, os.path.getmtime(os.path.join(dp, f)))
                    n += 1
                except OSError:
                    pass
    return "%d-%d" % (int(newest), n)


STAMP = code_stamp()            # the code this copy is running


def retire_old_copy(url):
    """A copy that is already running was started from older code than is on disk now (the window was closed and
    opened again within seconds, so it never went away). Unless a game is in progress, ask it to stop so this start
    runs the new code. Returns True when it has gone."""
    import urllib.request

    def get(ep):
        with urllib.request.urlopen(url + "api/" + ep, timeout=2) as r:
            return json.loads(r.read().decode())
    try:
        if get("ping").get("stamp") == code_stamp():
            return False
        for ep in ("current", "dota"):
            try:
                c = (get(ep) or {}).get("current") or {}
                if c.get("phase") in ("launching", "playing"):
                    return False
            except Exception:
                pass
        req = urllib.request.Request(url + "api/quit", data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=2).read()
    except Exception:
        return False
    for _ in range(40):
        time.sleep(0.25)
        if not already_running():
            return True
    return False


def already_running():
    """If another copy of the app is running, return its URL."""
    try:
        with open(port_file(), "r") as f:
            port = int(f.read().strip())
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            if json.loads(r.read().decode()).get("ok"):
                return f"http://127.0.0.1:{port}/"
    except Exception:
        pass
    return None


def starting_file():
    return os.path.join(data_dir(), "app.starting")


def other_copy_starting(limit=120):
    """Another copy began starting a moment ago and has no address yet (after days away, working out what the ladder
    did takes a while, and a second double-click is easy). Wait for it and return its URL, so two copies never run a
    ladder on the same save. Returns None to go ahead: no such copy, it died, or anything here went wrong."""
    try:
        with open(starting_file(), "r") as f:
            pid, ts = f.read().split()
        pid, ts = int(pid), float(ts)
        if pid == os.getpid() or not 0 <= time.time() - ts < limit or not winutil.pid_alive(pid):
            return None
        for _ in range(limit * 4):
            url = already_running()
            if url:
                return url
            if not winutil.pid_alive(pid):
                return None
            time.sleep(0.25)
    except Exception:
        pass
    return None


def mark_starting(on=True):
    try:
        if on:
            with open(starting_file(), "w") as f:
                f.write("%d %f" % (os.getpid(), time.time()))
        elif os.path.exists(starting_file()):
            os.remove(starting_file())
    except Exception:
        pass


def free_port(preferred=47815):
    for port in [preferred] + list(range(preferred + 1, preferred + 30)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(open_window=True, port=None):
    global LADDER, PRESENCE, LAST_PING
    profile = os.path.join(data_dir(), "window")
    restarted = "--restart" in sys.argv
    # started by the desktop app (kuroladder.desktop): it draws the window and pings while the window is open
    desktop = "--desktop" in sys.argv
    if restarted:
        # we were started by an update: wait for the old copy to finish closing, reuse its window
        for _ in range(40):
            if not already_running():
                break
            time.sleep(0.25)
        open_window = False
    url = already_running()
    if url and not restarted and retire_old_copy(url):
        url = None
        log("an older copy was still running; it was stopped so the new code loads")
    if not url and not restarted:
        url = other_copy_starting()
        if url:
            log("another copy was already starting; using it")
    if url:
        if open_window:
            winutil.open_app_window(url, profile)
        return 0
    mark_starting()
    # our own identity on the Windows taskbar instead of "Python"
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_brand.APP_ID)
    except Exception:
        pass
    log(f"starting {APP_NAME} {VERSION} python {sys.version.split()[0]} root {app_root()}")
    LADDER = make_ladder()
    if os.environ.get("KL_NO_DISCORD") != "1":
        PRESENCE = discord_mod.Presence()
    if restarted and "--port" in sys.argv:
        # come back on the same address so the window that is already open just reloads
        try:
            port = int(sys.argv[sys.argv.index("--port") + 1])
        except Exception:
            port = None
    httpd = None
    if port:
        for _ in range(40):
            try:
                httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
                break
            except OSError:
                time.sleep(0.25)
    if httpd is None:
        port = free_port()
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    with open(port_file(), "w") as f:
        f.write(str(port))
    mark_starting(False)
    threading.Thread(target=background, daemon=True, name="kl-bg").start()

    def updates():
        while True:
            try:
                update_mod.check()
            except Exception:
                pass
            time.sleep(15 * 60)          # one tiny request; a new version shows up within about a quarter of an hour

    threading.Thread(target=updates, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    browser = winutil.open_app_window(url, profile, prefer=LADDER.settings().get("browser", "auto")) if open_window else None
    LAST_PING = time.time()

    def brand():
        # Give the window its own taskbar identity and icon (it is drawn by a browser otherwise).
        # The browser can put its own identity back (after a reload, or when the app restarts for an
        # update and keeps the same window), so this keeps checking for as long as the app runs.
        global BRAND
        if sys.platform != "win32":
            return
        i, errors = 0, 0
        while True:
            time.sleep(1.0 if i < 20 else (5.0 if i < 45 else 20.0))
            try:
                BRAND = winutil.brand_window(browser.pid if browser is not None else None, app_root())
                if BRAND == "window not found" and browser is not None:
                    BRAND = winutil.brand_window(None, app_root())
                errors = 0
            except Exception as e:
                BRAND = f"error: {e!r}"
                errors += 1
            if i in (0, 5, 19, 44) or BRAND.startswith("error"):
                log("window branding:", BRAND)
            if errors > 5:
                break
            i += 1

    threading.Thread(target=brand, daemon=True).start()

    def watchdog():
        # The app ends when its window closes. A game in progress keeps it alive.
        while True:
            time.sleep(2)
            try:
                c = LADDER.current
                busy = bool(c and c["phase"] in ("launching", "playing"))
                if busy:
                    continue
                if browser is not None and browser.poll() is not None and time.time() - LAST_PING > 12:
                    log("window closed, exiting")
                    shutdown()
                if open_window and time.time() - LAST_PING > 15 * 60 and time.time() - STARTED > 120:
                    log("no window for 15 minutes, exiting")
                    shutdown()
                if restarted and time.time() - LAST_PING > 4 * 60 and time.time() - STARTED > 120:
                    log("window gone after an update restart, exiting")
                    shutdown()
                if desktop and time.time() - LAST_PING > DESKTOP_GRACE and time.time() - STARTED > DESKTOP_GRACE:
                    log("desktop window gone, exiting")
                    shutdown()
            except Exception:
                pass

    threading.Thread(target=watchdog, daemon=True).start()
    update_presence()
    log("listening on", url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
