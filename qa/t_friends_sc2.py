"""StarCraft II real friends on the shared ladder, against the service run locally: friend codes, the friends
list, and a game between two friends that both apps report from their own copy of the replay."""
import json, os, sys, tempfile, time, random
from common import Report, use_app_in_process, start_service

data = use_app_in_process()
svc = start_service()
from kuroladder import online as O, replay as replay_mod, winutil      # noqa: E402

R = Report("sc2 friends (shared ladder)")
tag = "%04d" % random.randrange(10000)


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError as e:
        return str(e)
    return None


A = O.OnlineLadder(os.path.join(data, "a.db"))
B = O.OnlineLadder(os.path.join(data, "b.db"))
C = O.OnlineLadder(os.path.join(data, "c.db"))
v = C.net_friends_view()
R.ok(v["registered"] is False and v["friends"] == [] and not v["code"], "an unregistered app should show no code and no friends: %s" % v)
msg = raises(C.net_friend, "AAAAA-BBBBB")
R.ok(msg and "Traceback" not in msg and len(msg) < 200, "adding a friend before registering should be refused in plain words: %r" % msg)
R.ok(C.scan_friend_replays(force=True) is not None, "friend scan on an unregistered app should just show the list")
A.onboard("Alpha" + tag, "gold", "zerg", "NA"); B.onboard("Bravo" + tag, "gold", "terran", "EU"); C.onboard("Carol" + tag, "gold", "protoss", "NA")
msg = raises(O.OnlineLadder(os.path.join(data, "d.db")).onboard, "Alpha" + tag, "gold", "zerg", "NA")
R.ok(msg and "taken" in msg.lower() or "name" in (msg or "").lower(), "registering a name that is taken should say so: %r" % msg)
for Ld in (A, B, C):                                # (they registered a few minutes ago, so today's replays count)
    acct = Ld.account(); acct["joined"] -= 600; Ld.store.set("net", acct)
ca, cb = A.net_friends_view()["code"], B.net_friends_view()["code"]
R.ok(ca and cb and ca != cb, "each registered player gets their own friend code")
for bad in ["", "   ", "nope", "<b>x</b>", "\U0001F600" * 20, "A" * 5000, None, 12345, ca]:
    msg = raises(A.net_friend, bad)
    R.ok(msg and len(msg) < 200 and not any(w in msg for w in ("Traceback", "HTTP", "NoneType", "JSON")), "friend code %r should be refused in plain words, got %r" % (str(bad)[:20], msg))
R.ok(A.net_friends_view()["friends"] == [], "bad codes must not add anyone")
A.net_friend(cb.lower().replace("-", " "))          # typed sloppily
va, vb = A.net_friends_view(), None
B.sync(force=True); vb = B.net_friends_view()
R.ok([f["name"] for f in va["friends"]] == ["Bravo" + tag], "A should list B after adding the code: %s" % va["friends"])
R.ok([f["name"] for f in vb["friends"]] == ["Alpha" + tag], "B should list A too (friends go both ways): %s" % vb["friends"])
A.net_friend(cb)
R.ok(len(A.net_friends_view()["friends"]) == 1, "adding the same friend twice must not list them twice")
json.dumps(va); json.dumps(A.ladder_view(league="friends")); json.dumps(A.state())
# (the service hands out one roster for two minutes; on the local test service, drop that copy so the new accounts are in it)
import urllib.request
urllib.request.urlopen(urllib.request.Request(O.SERVICE + "/admin/sql", data=json.dumps(dict(sql="DELETE FROM meta WHERE key='roster'")).encode(),
                                              headers={"Content-Type": "application/json", "x-admin-key": "test", "User-Agent": "KuroLadder/9.9.9"})).read()
A.last_roster = 0; A.sync(force=True)
lv = A.ladder_view(league="friends")
R.ok(any(r["name"] == "Bravo" + tag for r in lv["rows"]), "the ladder's Friends tab should show the friend: %s" % [(r["name"], r.get("ranked")) for r in lv["rows"]][:5])
pv = A.profile_view(va["friends"][0]["id"])
R.ok(pv and pv["name"] == "Bravo" + tag, "a friend's profile should open")
json.dumps(pv)

# ---- a game between the two friends: each app finds its own copy of the replay
users = tempfile.mkdtemp(prefix="klqa_sc2user_")
os.environ["KL_SC2_USER_DIR"] = users


def replay_for(handle, name):
    d = os.path.join(users, "Accounts", "111", handle, "Replays", "Multiplayer"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    open(p, "wb").write(b"x")
    os.utime(p, (time.time() - 30, time.time() - 30))
    return p


GAMES = {}
replay_mod.peek = lambda path: GAMES.get(os.path.basename(path))


def friend_game(seed, winner, a_handle="1-S2-1-1001", b_handle="2-S2-1-2002", names=None):
    names = names or ("Alpha" + tag, "Bravo" + tag)
    info = dict(players=[dict(name=names[0], race="Zerg", result="win" if winner == "a" else "loss", human=True, observer=False, toon=a_handle),
                         dict(name=names[1], race="Terran", result="loss" if winner == "a" else "win", human=True, observer=False, toon=b_handle)],
                duration=700, map="Test Map", seed=seed)
    fa, fb = "g%s_a.SC2Replay" % seed, "g%s_b.SC2Replay" % seed
    GAMES[fa] = GAMES[fb] = info
    return replay_for(a_handle, fa), replay_for(b_handle, fb)


def scan(Ld, handle):
    Ld.my_toons = lambda: {handle}
    # each app only has its own account folder
    real_walk = os.walk
    os.walk = lambda root, *a, **k: (x for x in real_walk(root, *a, **k) if handle in x[0] or "Multiplayer" not in x[0])
    try:
        Ld._last_fscan = 0
        return Ld.scan_friend_replays(force=True)
    finally:
        os.walk = real_walk


before = (A.player()["mmr"], B.player()["mmr"])
S1, S2, S3 = [random.randrange(10 ** 9) for _ in range(3)]          # (the local service may be a long-running one: new games every run)
friend_game(S1, "a")
out = scan(A, "1-S2-1-1001")
R.ok([w["opp"] for w in out["waiting"]] == ["Bravo" + tag], "after only A reported, the game should be waiting for B: %s" % out.get("waiting"))
R.ok(A.player()["mmr"] == before[0], "a friend game must not be rated before both sides report")
out = scan(B, "2-S2-1-2002")
R.ok(out["waiting"] == [], "B's report should settle the game: %s" % out.get("waiting"))
out = scan(A, "1-S2-1-1001")
R.ok(out["waiting"] == [], "A should see the game settled on its next look")
ma, mb = A.matches(limit=5)["rows"], B.matches(limit=5)["rows"]
R.ok(len(ma) == 1 and ma[0]["kind"] == "friend" and ma[0]["outcome"] == "win", "A's match list should have the friend game as a win: %s" % [(m["kind"], m["outcome"]) for m in ma])
R.ok(len(mb) == 1 and mb[0]["kind"] == "friend" and mb[0]["outcome"] == "loss", "B's match list should have the friend game as a loss: %s" % [(m["kind"], m["outcome"]) for m in mb])
A.sync(force=True); B.sync(force=True)
pa, pb = A.player(), B.player()
R.ok(pa["wins"] == 1 and pa["losses"] == 0 and pb["losses"] == 1 and pb["wins"] == 0, "records after the friend game: A %s-%s, B %s-%s" % (pa["wins"], pa["losses"], pb["wins"], pb["losses"]))
R.ok(pa["placements_left"] == 4 and pb["placements_left"] == 4, "a friend game counts as a placement game for both")
json.dumps(A.match(ma[0]["id"])); json.dumps(B.match(mb[0]["id"]))
for _ in range(3):                                   # looking again must never count it twice
    scan(A, "1-S2-1-1001"); scan(B, "2-S2-1-2002")
A.sync(force=True)
R.ok(len(A.matches(limit=5)["rows"]) == 1 and A.player()["wins"] == 1, "the same friend game was counted twice")
# both say they won: nobody is rated
friend_game(S2, "a")
GAMES_B = dict(GAMES["g%d_b.SC2Replay" % S2]); GAMES_B["players"] = [dict(GAMES_B["players"][0], result="loss"), dict(GAMES_B["players"][1], result="win")]
GAMES["g%d_b.SC2Replay" % S2] = GAMES_B
scan(A, "1-S2-1-1001"); scan(B, "2-S2-1-2002"); out = scan(A, "1-S2-1-1001")
A.sync(force=True); B.sync(force=True)
R.ok(A.player()["wins"] == 1 and B.player()["wins"] == 0 and out["waiting"] == [], "a game where both sides claim the win must not be rated, and must not wait forever: %s" % out["waiting"])
# a game against someone who is not a friend: waits, is not rated
friend_game(S3, "a", b_handle="3-S2-1-3003", names=("Alpha" + tag, "Carol" + tag))
scan(A, "1-S2-1-1001"); out = scan(C, "3-S2-1-3003")
R.ok([w["opp"] for w in out["waiting"]] == ["Alpha" + tag] and C.player()["losses"] == 0, "a game against a non-friend should wait, not be rated")
# vs the computer, a 2v2, a 30 second game, a replay that cannot be read: all ignored
GAMES["x1.SC2Replay"] = dict(players=[dict(name="Alpha" + tag, race="Zerg", result="win", human=True, observer=False, toon="1-S2-1-1001"), dict(name="A.I.", race="Terran", result="loss", human=False, observer=False, toon="")], duration=700, map="M", seed=1)
GAMES["x2.SC2Replay"] = dict(players=[dict(name="p%d" % i, race="Zerg", result="win", human=True, observer=False, toon="t%d" % i) for i in range(4)], duration=700, map="M", seed=2)
GAMES["x3.SC2Replay"] = dict(GAMES["g%d_a.SC2Replay" % S1], duration=30, seed=3)
for n in ("x1.SC2Replay", "x2.SC2Replay", "x3.SC2Replay", "x4.SC2Replay"):
    replay_for("1-S2-1-1001", n)
n0 = len(A.friends_view()["waiting"])
out = scan(A, "1-S2-1-1001")
R.ok(len(out["waiting"]) == n0 and len(A.matches(limit=9)["rows"]) == 1, "games that are not a 1v1 between two people must be ignored")
# ---- removing a friend
A.net_friend(cb, remove=True)
B.sync(force=True)
R.ok(A.net_friends_view()["friends"] == [] and B.net_friends_view()["friends"] == [], "removing a friend should remove it for both")
R.ok(raises(A.net_friend, cb, True) is None, "removing someone who is not a friend should be harmless")
# ---- the service goes away in the middle of a ranked game: the result waits, then counts once
os.environ["KL_RUNNER"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_runner.py")
os.environ["QA_GAME_S"] = "0"; os.environ["QA_OUTCOME"] = "win"
C.save_settings(dict(search_feel=False))


def ranked_game(Ld, cut_service):
    Ld.find_match("ranked"); Ld.launch()
    keep = O.SERVICE
    if cut_service:
        O.SERVICE = "http://127.0.0.1:9"
    try:
        for _ in range(300):
            Ld.poll()
            if Ld.current["phase"] in ("review", "done"):
                break
            time.sleep(0.05)
    finally:
        O.SERVICE = keep
    mid = Ld.current.get("result_id"); err = Ld.current.get("error")
    Ld.close_review()
    for _ in range(100):
        Ld.poll()
        if not Ld.current or Ld.current["phase"] == "done":
            break
        time.sleep(0.05)
    Ld.dismiss()
    return mid, err


C.sync(force=True)
w0 = C.player()["wins"]
mid, err = ranked_game(C, cut_service=True)
R.ok(mid and not err, "a game that ends while the shared ladder is unreachable should still be saved here: %s %s" % (mid, err))
R.ok(C.state()["shared"]["pending"] is True, "the result should be marked as waiting to be sent")
m = C.match(mid)
R.ok(m and m["score"]["rating"].get("pending") is True, "the score screen should say the result is waiting to be sent")
C.sync(force=True)
R.ok(C.state()["shared"]["pending"] is False, "once the shared ladder is back the result should be sent")
C.sync(force=True)
R.ok(C.player()["wins"] == w0 + 1, "the result sent late should count exactly once (wins %s -> %s)" % (w0, C.player()["wins"]))
m = C.match(mid)
R.ok(m["score"]["rating"].get("pending") is False and m["delta"] != 0, "the score screen should show the real MMR change once it is sent: %s" % m["score"]["rating"])
mid2, err = ranked_game(C, cut_service=False)
C.sync(force=True)
R.ok(mid2 and C.player()["wins"] == w0 + 2, "the next ranked game should count as usual")
# ---- the service goes away: everything still answers
keep = O.SERVICE
O.SERVICE = "http://127.0.0.1:9"
try:
    msg = raises(A.net_friend, cb)
    R.ok(msg and "reach" in msg.lower(), "with the service unreachable, adding a friend should say so: %r" % msg)
    json.dumps(A.net_friends_view()); json.dumps(A.state()); json.dumps(A.ladder_view())
    A._last_fscan = 0
    R.ok(A.scan_friend_replays(force=True) is not None, "friend scan should survive the service being unreachable")
    st = A.state()
    R.ok(st["shared"]["on"] and not st["shared"]["ok"], "the app should show the shared ladder as offline: %s" % st["shared"])
finally:
    O.SERVICE = keep
if svc:
    svc.kill()
sys.exit(R.done())
