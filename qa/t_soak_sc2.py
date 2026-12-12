"""Long run of the private StarCraft II ladder on a fast clock: about 75 days across two act changes (one soft
reset, one new episode), you playing ranked games through the app's own queue / start / result path, a cup, the
app closed for 10 days, and a restart. Invariants every simulated day.

  python t_soak_sc2.py [days]     (default 75; QA_QUICK=1 runs 12)"""
import calendar, json, math, os, sys, tempfile, time
from common import Report, use_app_in_process, REPO

data = use_app_in_process()
os.environ["KL_RUNNER"] = os.path.join(REPO, "qa", "fake_runner.py")
os.environ["QA_GAME_S"] = "0"
from kuroladder import game as G, core      # noqa: E402

R = Report("sc2 soak")
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else (12 if os.environ.get("QA_QUICK") else 75)
_real_time = time.time
real = _real_time()
lt = time.localtime(real - 70 * 86400)
start = time.mktime((lt.tm_year, lt.tm_mon, 24, 12, 0, 0, 0, 0, -1))
CLOCK = [start]
time.time = lambda: CLOCK[0]
L = G.Ladder()
L.onboard("Soaker", "gold", "zerg", "NA")
L.save_settings(dict(search_feel=False))
mine = dict(w=0, l=0)


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def play(outcome, mode="ranked"):
    os.environ["QA_OUTCOME"] = outcome
    CLOCK[0] += 5
    lines_before = getattr(L, "_lines_at", 0)
    try:
        L.find_match(mode)
        L.launch()
    except ValueError as e:
        R.ok(False, "could not start a %s game: %s" % (mode, e))
        L.current = None
        return None
    for _ in range(400):
        L.poll()
        if L.current["phase"] in ("review", "done"):
            break
        time.sleep(0.02)
        CLOCK[0] += 1
    c = L.current
    R.ok(c["phase"] in ("review", "done") and not c.get("error"), "game did not finish: %s %s" % (c["phase"], c.get("error")))
    mid = c.get("result_id")
    L.close_review() if c["phase"] == "review" else None
    for _ in range(100):
        L.poll()
        if L.current and L.current["phase"] == "done":
            break
        time.sleep(0.02)
    L.dismiss()
    if L.current is not None:
        L.current = None
    if mid and mode == "ranked":
        mine["w" if outcome == "win" else "l"] += 1
        R.ok(getattr(L, "_lines_at", 0) > lines_before, "after a ranked result the league lines (who is Grandmaster) should be worked out again at once, not within the hour")
    return mid


def check(day):
    sim = L.sim
    bots = list(sim.bots.values())
    bad = [b["id"] for b in bots if not (finite(b["mmr"]) and b["mmr"] >= 0 and finite(b.get("skill", 0)))]
    R.ok(not bad, "day %d: bots with a broken MMR or skill: %s" % (day, bad[:5]))
    bad = [b["id"] for b in bots if any((not isinstance(b.get(k, 0), int)) or b.get(k, 0) < 0 for k in ("wins", "losses", "s_wins", "s_losses"))]
    R.ok(not bad, "day %d: bots with a broken record: %s" % (day, bad[:5]))
    ids = []
    for g in sim.live:
        ids += [g.get("a"), g.get("b")] if isinstance(g, dict) else list(g[:2])
    R.ok(len(ids) == len(set(ids)), "day %d: someone is in two ladder games at once" % day)
    R.ok(set(ids) <= set(sim.busy) and len(sim.busy) <= len(set(ids)) + 2, "day %d: 'in a game' list (%d) differs from the games running (%d players)" % (day, len(sim.busy), len(set(ids))))
    lv = L.ladder_view()
    rows, pg = [], 0
    while True:
        v = L.ladder_view(page=pg)
        rows += v["rows"]
        pg += 1
        if not v["rows"] or len(rows) >= v.get("total", v.get("size", 0)) or pg > 200:
            break
    ranked = [r for r in rows if r.get("ranked")]
    R.ok([r["rank"] for r in ranked] == list(range(1, len(ranked) + 1)), "day %d: ladder ranks are not 1..N once each (%s...)" % (day, [r["rank"] for r in ranked[:8]]))
    R.ok(len({r["id"] for r in rows}) == len(rows), "day %d: someone is on the ladder twice" % day)
    R.ok(all(ranked[i]["mmr"] >= ranked[i + 1]["mmr"] for i in range(len(ranked) - 1)), "day %d: the ladder is not in MMR order" % day)
    gms = [r for r in ranked if r.get("league") == "grandmaster"]
    R.ok(len(gms) <= core.GM_SIZE and gms == ranked[:len(gms)], "day %d: Grandmaster is not the top of the ladder (%d of them)" % (day, len(gms)))
    line = core._L["lines"][5]
    R.ok(all(r["mmr"] >= line - 1 for r in gms), "day %d: a Grandmaster is below the Masters line" % day)
    p = L.player()
    R.ok(finite(p["mmr"]) and p["mmr"] >= 0, "day %d: your MMR is %s" % (day, p["mmr"]))
    races = p.get("races") or {}
    tw, tl = sum(e.get("wins", 0) for e in races.values()), sum(e.get("losses", 0) for e in races.values())
    R.ok((tw, tl) == (mine["w"], mine["l"]), "day %d: you played %d-%d but your profile says %d-%d" % (day, mine["w"], mine["l"], tw, tl))
    some = bots[day % len(bots)]["id"]
    for name, fn in (("state", L.state), ("ladder", lambda: lv), ("my profile", lambda: L.profile_view(0)), ("a profile", lambda: L.profile_view(some)), ("matches", L.matches), ("stats", L.stats),
                     ("events", L.events_view), ("friends", L.friends_view), ("learn", L.learn_view), ("inbox", L.living.inbox), ("news", lambda: L.living.news(40)), ("world", lambda: L.world_view(some)),
                     ("current", L.current_view), ("maps", L.maps_view)):
        try:
            json.dumps(fn(), allow_nan=False)
        except Exception as e:
            R.ok(False, "day %d: the %s page's data cannot be sent to the window: %r" % (day, name, e))
    sv = L.season_view()
    R.ok(0 <= sv["days_left"] <= 31, "day %d: act has %s days left" % (day, sv["days_left"]))


seasons, slow = [], []
t_all = _real_time()
L.tick(force=True)
check(0)
for day in range(1, DAYS + 1):
    for part in range(4):
        CLOCK[0] += 21600
        t = _real_time(); L.tick(force=True); dt = _real_time() - t
        if dt > 20:
            slow.append((day, round(dt, 1)))
    st = L.state()
    key = st["season"]["key"] if "key" in st["season"] else st["season"]["name"]
    if not seasons or seasons[-1][0] != key:
        ms = [b["mmr"] for b in L.sim.bots.values()]
        seasons.append((key, L.store.get("season_no", 0), day, round(max(ms)), round(min(ms)), L.player().get("placements_left")))
    for g in range(2):
        play("win" if (day + g) % 3 else "loss")
    if day == 5:
        try:
            ev = L.start_event("cup")
            n = 0
            while L.events.active() and n < 12:
                n += 1
                if play("win", "event") is None:
                    break
            R.ok(not L.events.active(), "a cup you keep winning should end (still running after %d games)" % n)
        except ValueError as e:
            R.note("cup: %s" % e)
        L.current = None
    check(day)
    CLOCK[0] += 60
    t = _real_time(); L.tick(force=True); dt = _real_time() - t
    R.ok(dt < 3, "day %d: an ordinary one minute step took %.1fs" % (day, dt))
    if day == DAYS // 2:
        snap = {i: (round(b["mmr"], 1), b["wins"], b["losses"]) for i, b in L.sim.bots.items()}
        me = json.dumps(L.player(), sort_keys=True)
        L.sim.save()
        L = G.Ladder()
        R.ok({i: (round(b["mmr"], 1), b["wins"], b["losses"]) for i, b in L.sim.bots.items()} == snap, "day %d: bot records changed over a restart" % day)
        R.ok(json.dumps(L.player(), sort_keys=True) == me, "day %d: your profile changed over a restart" % day)
R.note("acts seen (key, number, first day, top MMR, bottom MMR, your placements left): %s" % seasons)
R.ok(len(seasons) >= (3 if DAYS >= 45 else 1), "the run should have crossed two act changes, saw %s" % seasons)
for a, b in zip(seasons, seasons[1:]):
    R.ok(b[1] == a[1] + 1, "act number went %s -> %s over one month" % (a[1], b[1]))
R.ok(not slow, "catch-up steps of 6 hours that took over 20s: %s" % slow[:5])
dbs = {f: os.path.getsize(os.path.join(data, f)) / 1e6 for f in os.listdir(data) if f.endswith(".db")}
R.ok(all(v < 150 for v in dbs.values()), "save files grew: %s" % dbs)
R.note("%d days in %.0fs, save files %s MB, your record %s, matches kept %s" % (DAYS, _real_time() - t_all, {k: round(v, 1) for k, v in dbs.items()}, mine, L.matches(limit=1).get("total")))
# the clock is set back a month and put right again: no new act, nothing reset
p0, no0 = json.dumps(L.player(), sort_keys=True), L.store.get("season_no", 0)
keep = CLOCK[0]
CLOCK[0] = keep - 35 * 86400; L.tick(force=True)
R.ok(L.store.get("season_no", 0) == no0 and json.dumps(L.player(), sort_keys=True) == p0, "a clock set back a month started a new act and reset your rank")
CLOCK[0] = keep + 120; L.tick(force=True)
R.ok(L.store.get("season_no", 0) == no0 and json.dumps(L.player(), sort_keys=True) == p0, "a clock put right again started a new act")
# closed for 10 days, then opened
CLOCK[0] += 10 * 86400
t = _real_time(); L.tick(force=True); dt = _real_time() - t
R.note("opening after 10 days away: %.1fs" % dt)
R.ok(dt < 120, "opening after 10 days away took %.0fs" % dt)
check(DAYS + 10)
play("win")
check(DAYS + 11)
# closed for three months
no = L.store.get("season_no", 0)
k0 = core.season_bounds(CLOCK[0])[0]
CLOCK[0] += 92 * 86400
t = _real_time(); L.tick(force=True); dt = _real_time() - t
k1 = core.season_bounds(CLOCK[0])[0]
months = (int(k1[:4]) - int(k0[:4])) * 12 + int(k1[5:]) - int(k0[5:])
R.note("opening after three months away: %.1fs, act number %s -> %s over %d month changes" % (dt, no, L.store.get("season_no", 0), months))
R.ok(L.store.get("season_no", 0) == no + months, "closed over %d month changes: act number went %s -> %s" % (months, no, L.store.get("season_no", 0)))
check(DAYS + 103)
play("loss")
check(DAYS + 104)
sys.exit(R.done())
