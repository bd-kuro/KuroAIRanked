"""API fuzz: every GET and POST route of the local server with missing, wrong-typed and huge parameters.
Nothing may answer 500 or hang, a refusal must be a 400 with a readable message, and the app must still work after."""
import json, os, re, sys, time
from common import App, Report, start_service, APP

SRC = open(APP + "/kuroladder/server.py", encoding="utf-8").read()
GET_SRC = SRC[SRC.index("def api_get"):SRC.index("def api_post")]
POST_SRC = SRC[SRC.index("def api_post"):SRC.index("def make_ladder")]
ROUTE = re.compile(r'if name == "(\w+)"')
GETS, POSTS = ROUTE.findall(GET_SRC), ROUTE.findall(POST_SRC)
GET_PARAMS = sorted(set(re.findall(r'q\.get\("(\w+)"', GET_SRC) + re.findall(r'q\["(\w+)"\]', GET_SRC)))
POST_PARAMS = sorted(set(re.findall(r'b\.get\("(\w+)"', POST_SRC)))
HAS_DOTA = os.path.exists(APP + "/kuroladder/dota/ladder.py")     # the app is SC2-only since 2.0.1.4
WHATS = sorted(set(re.findall(r'what(?:\) in \(| == )"?\(?"([a-z_]+)"', POST_SRC + (open(APP + "/kuroladder/dota/ladder.py").read() if HAS_DOTA else "") + open(APP + "/kuroladder/social_sc2.py").read()))
              | {"say", "seen", "request", "accept", "decline", "remove", "invite", "kick", "leave", "join", "play", "enter", "nope"})
HUGE = "A" * 200000
NASTY = ["", " ", "abc", "-1", "0", "999999999999999999999999", "1.5", "NaN", "null", "<img src=x onerror=alert(1)>", "\U0001F600" * 50, "w:abc", "w:", "w:999999", "../../etc/passwd", "%00", "B" * 6000]      # (a longer URL than 64K is refused by Python's own server with a 414)
JVALS = [None, "", "abc", -1, 0, 10 ** 30, 1.5, True, [], {}, [1, 2], {"a": 1}, "<b>x</b>", "\U0001F600" * 40, "w:abc", "w:-1", HUGE, float("1e308")]
SKIP_POST = {"quit", "update_apply", "mode"}          # ends or restarts the app / swaps the ladder (mode is tried on its own at the end)
INTERNALS = re.compile(r"invalid literal|NoneType|Traceback|object has no|not subscriptable|unhashable|argument must be|KeyError|list index|"
                       r"must be str|not supported between|can only concatenate|is not JSON|unexpected keyword|could not convert|out of range|"
                       r"too large to convert|sqlite|Python int", re.I)


def run(mode):
    R = Report("api fuzz (%s)" % mode)
    a = App(mode, dota_bare=True).start()
    try:
        if mode != "unregistered":
            a.onboard()
        if mode == "owner" and HAS_DOTA:
            a.post("dota_onboard", dict(name="Kuro", start="new"))
        n, slow = 0, []

        def check(method, ep, body=None, raw=None):
            nonlocal n
            n += 1
            try:
                code, out, dt = a.raw(method, ep, body, timeout=25, raw_body=raw)
            except Exception as e:
                R.ok(False, "%s %s body=%s hung or dropped the connection: %s" % (method, ep[:80], str(body)[:60], e))
                return
            tag = "%s %s %s" % (method, ep[:90], (json.dumps(body)[:70] if body is not None else ""))
            if dt > 5:
                slow.append((round(dt, 1), tag))
            if code == 200:
                return
            if code != 400:
                R.ok(False, "%s -> HTTP %s %s" % (tag, code, str(out)[:160]))
            elif not isinstance(out, dict) or not isinstance(out.get("error"), str) or not out["error"].strip():
                R.ok(False, "%s -> 400 without a message: %s" % (tag, str(out)[:120]))
            elif INTERNALS.search(out["error"]) or len(out["error"]) > 400:
                R.ok(False, "%s -> 400 with an unreadable message: %s" % (tag, out["error"][:140]))
            else:
                R.checks += 1

        for ep in GETS + ["nope", "dota_nope", ""]:
            check("GET", ep)
            for p in GET_PARAMS:
                for v in NASTY:
                    check("GET", "%s?%s=%s" % (ep, p, __import__("urllib.parse").parse.quote(v)))
        for ep in POSTS + ["nope", "dota_nope"]:
            if ep in SKIP_POST:
                continue
            check("POST", ep, {})
            check("POST", ep, raw=b"not json")
            check("POST", ep, raw=b"[1,2,3]")
            check("POST", ep, raw=b'"str"')
            check("POST", ep, raw=b"null")
            for p in POST_PARAMS:
                if p == "what":
                    continue
                for v in JVALS:
                    try:
                        json.dumps({p: v}, allow_nan=False)
                    except ValueError:
                        continue
                    check("POST", ep, {p: v})
            if ep.endswith(("social", "teams", "cup", "orgs")):
                for w in WHATS:
                    for v in JVALS[:14]:
                        check("POST", ep, dict(what=w, id=v, channel=v if isinstance(v, str) else "general", text=v, fixture=v))
                    check("POST", ep, dict(what=w))
                    check("POST", ep, dict(what=w, channel="party", text="hi"))
                    check("POST", ep, dict(what=w, channel=5, text="hi"))
            # whatever state the fuzz left behind (a found match, a cup), clear it so later routes get the common path too
            for clean in ("cancel", "dismiss") + (("dota_cancel", "dota_dismiss") if mode == "owner" and HAS_DOTA else ()):
                a.raw("POST", clean, {})
        for k in ("fullscreen", "keep_open", "sc2_path", "veto_map", "maps_off", "browser", "discord_webhook", "display_mode", "gamma", "window_size", "confine_cursor", "search_feel"):
            for v in JVALS:
                try:
                    json.dumps(v, allow_nan=False)
                except ValueError:
                    continue
                check("POST", "settings", {k: v})
        for k in ("mmr", "race", "style", "bot_id", "map"):
            for v in JVALS[:16]:
                check("POST", "queue", dict(mode="unranked", opts={k: v}))
                a.raw("POST", "cancel", {})
        a.post("settings", dict(fullscreen=True, keep_open=True, sc2_path="", veto_map="", maps_off="", browser="auto", discord_webhook="", display_mode="fullscreen", gamma=0, window_size="1920x1080", confine_cursor=True, search_feel=False))
        R.note("%d requests" % n)
        for dt, tag in slow[:10]:
            R.ok(False, "slow (%ss): %s" % (dt, tag))
        # the app must still be healthy and its saved state sane
        for ep in ["state", "ladder", "matches", "stats", "profile?id=0", "friends", "events", "inbox", "sc2_social", "sc2_orgs", "learn_me", "maps"] + \
                  (["dota", "dota_ladder", "dota_social", "dota_cup", "dota_teams", "dota_stats", "dota_matches", "dota_learn"] if mode == "owner" and HAS_DOTA else []):
            code, out, dt = a.raw("GET", ep)
            R.ok(code == 200, "after the fuzz GET %s -> %s %s" % (ep, code, str(out)[:200]))
        st = a.get("state")
        if mode == "unregistered":
            R.ok(not st["shared"].get("registered") or st["player"]["name"] not in ("", "Player"), "the fuzz registered a shared-ladder account under a default name: %r" % st["player"]["name"])
        R.ok(len(st["player"]["name"]) <= 40, "player name grew to %d characters" % len(st["player"]["name"]))
        code, out, _ = a.raw("POST", "mode", dict(online=mode != "shared"))
        R.ok(code in (200, 400) and (code == 200 or not INTERNALS.search(str(out))), "mode switch -> %s %s" % (code, str(out)[:200]))
        code, out, _ = a.raw("GET", "state")
        R.ok(code == 200, "state after the ladder switch -> %s %s" % (code, str(out)[:200]))
        log = a.app_log()
        tb = [l for l in log.splitlines() if l.strip().startswith(("File ", "Traceback")) is False and re.search(r"Error|Exception", l)]
        R.note("distinct errors in app.log: %s" % sorted(set(t.strip()[:110] for t in tb))[:25])
    finally:
        a.stop()
    return R.done()


if __name__ == "__main__":
    start_service()
    modes = sys.argv[1:] or ["owner", "friend", "shared", "unregistered"]
    sys.exit(max(run(m) for m in modes))
