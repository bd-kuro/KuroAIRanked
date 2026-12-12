"""Long run of the living Dota ladder on a fast clock: about 75 days across a soft act change and an episode
change, with you playing (solo and in a party) along the way, the app closed for 10 days, a clock set back, and
the app closed for more than two months. Invariants are checked every simulated day.

  python t_soak_dota.py [days]     (default 75; QA_QUICK=1 runs 12)"""
import calendar, json, math, os, sys, tempfile, time
from common import Report, use_app_in_process, fake_dota_root, play_dota

use_app_in_process()
from kuroladder.dota import ladder as L, sim as dsim      # noqa: E402
from kuroladder.core import hard_act, SOFT_PULL            # noqa: E402

R = Report("dota soak")
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else (12 if os.environ.get("QA_QUICK") else 75)
tmp = tempfile.mkdtemp(prefix="klqa_soak_")
root = fake_dota_root(tmp)
path = os.path.join(tmp, "dota.db")
D = L.DotaLadder(path); D._ticker = None
# start on the 24th of a month two months back, so the run crosses two act changes
real = time.time()
_real_time = time.time
CLOCK = [real]
time.time = lambda: CLOCK[0]          # one clock for the whole app: everything that asks the time gets the soak's time
g = time.gmtime(real - 70 * 86400)
start = calendar.timegm((g.tm_year, g.tm_mon, 24, 12, 0, 0))
with D.lock:
    D.set_kv("dota_path", root); D.set_kv("ladder_start", start); D.set_kv("sim_time", start)
    D.set_kv("season_key", time.strftime("%Y-%m", time.gmtime(start))); D.set_kv("season_no", 1)      # act 2: next is a soft reset, then a new episode
my_games = [0, 0]              # wins, losses of bots that came from your games: team bots, enemy bots
bot_extra = 0                  # (bot wins - bot losses) owed to games you were in


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def check(day, now):
    sim = D.sim
    bad = [b["id"] for b in sim.bots.values() if not (finite(b["mmr"]) and 0 <= b["mmr"] <= dsim.MMR_MAX)]
    R.ok(not bad, "day %d: bots with a broken MMR: %s" % (day, bad[:5]))
    bad = [b["id"] for b in sim.bots.values() if not (finite(b["skill"]) and finite(b["pot"]) and finite(b["form"]) and dsim.SKILL_MIN <= b["skill"] <= dsim.SKILL_MAX + 1)]
    R.ok(not bad, "day %d: bots with a broken hidden skill: %s" % (day, [(i, sim.bots[i]["skill"], sim.bots[i]["pot"], sim.bots[i]["form"]) for i in bad[:3]]))
    bad = [b["id"] for b in sim.bots.values() if not (isinstance(b["wins"], int) and isinstance(b["losses"], int) and b["wins"] >= 0 and b["losses"] >= 0)]
    R.ok(not bad, "day %d: bots with a broken record: %s" % (day, bad[:5]))
    w, l = sum(b["wins"] for b in sim.bots.values()), sum(b["losses"] for b in sim.bots.values())
    R.ok(w - l == bot_extra, "day %d: wins (%d) and losses (%d) do not add up (your games explain %d)" % (day, w, l, bot_extra))
    ids = [i for gm in sim.live for i in gm["r"] + gm["d"]]
    R.ok(len(ids) == len(set(ids)), "day %d: someone is in two ladder games at once" % day)
    R.ok(all(len(gm["r"]) == 5 and len(gm["d"]) == 5 for gm in sim.live), "day %d: a ladder game is not 5 against 5" % day)
    R.ok(sim.busy == set(ids), "day %d: 'in a game' list (%d) differs from the games running (%d)" % (day, len(sim.busy), len(set(ids))))
    R.ok(not set(D.social.party) & set(ids), "day %d: a party member is in a ladder game" % day)
    R.ok(all(i in sim.sessions for i in ids), "day %d: someone offline is in a game" % day)
    R.ok(all(gm["end"] > now - 120 for gm in sim.live), "day %d: a ladder game that should have ended is still running" % day)
    lv = D.ladder_view(0)
    rows = []
    for pg in range(0, max(1, math.ceil(lv["total"] / lv["per"]))):
        rows += D.ladder_view(pg)["rows"]
    R.ok([r["rank"] for r in rows] == list(range(1, len(rows) + 1)), "day %d: ladder ranks are not 1..N once each" % day)
    R.ok(len({r["id"] for r in rows}) == len(rows), "day %d: someone is on the ladder twice" % day)
    R.ok(all(rows[i]["mmr"] >= rows[i + 1]["mmr"] for i in range(len(rows) - 1)), "day %d: the ladder is not in MMR order" % day)
    R.ok(sum(m["count"] for m in lv["medals"]) == lv["ranked"], "day %d: medal counts do not add up to the ranked total" % day)
    p = D.player()
    if p:
        R.ok(finite(p["mmr"]) and p["mmr"] >= 0 and p["wins"] + p["losses"] == p["games"], "day %d: your own record is broken: %s" % (day, p))
        pv = D.profile_view()
        R.ok(pv["rank"] is None or 1 <= pv["rank"] <= pv["ranked_players"], "day %d: your rank %s is outside 1..%s" % (day, pv["rank"], pv["ranked_players"]))
    for name, fn in (("view", D.view), ("ladder", lambda: lv), ("social", lambda: D.social_view("general")), ("stats", D.stats_view), ("cups", D.cups.view), ("teams", D.teams.view),
                     ("learn", D.learn_view), ("tuning", D.tuning_view), ("matches", lambda: D.matches(50)), ("bot", lambda: D.bot_view(rows[0]["id"] or rows[1]["id"]) if rows else {})):
        try:
            json.dumps(fn(), allow_nan=False)
        except Exception as e:
            R.ok(False, "day %d: the %s page's data cannot be sent to the window: %r" % (day, name, e))
    sv = D.season_view(now)
    R.ok(0 <= sv["days_left"] <= 31, "day %d: act has %s days left" % (day, sv["days_left"]))


def my_game(win, now):
    """You play one game (with whoever is in your party) at the soak's clock."""
    global bot_extra
    CLOCK[0] = now
    D.dismiss()
    try:
        D.find_match()
    except ValueError as e:
        R.ok(False, "find match failed: %s" % e)
        return
    c = D.current
    rated = not c.get("cup") and not c.get("tmatch")
    play_dota(D, root, win, find=False)
    if rated:
        bot_extra += (4 - 5) if win else (5 - 4)
    D.dismiss()


slow, now, season_log = [], start, []
t_all = _real_time()
CLOCK[0] = now + 60; D.tick(now + 60)
check(0, now)
for day in range(1, DAYS + 1):
    for part in range(4):
        now += 21600
        t = _real_time()
        CLOCK[0] = now; D.tick(now)
        dt = _real_time() - t
        if dt > 20:
            slow.append((day, round(dt, 1)))
    key, no = D.kv("season_key"), D.kv("season_no")
    if not season_log or season_log[-1][0] != key:
        season_log.append((key, no, day, round(max(b["mmr"] for b in D.sim.bots.values())), round(min(b["mmr"] for b in D.sim.bots.values()))))
    if day == 2:
        D.onboard("Kuro", "some"); D.set_role(3)
    if day >= 3 and day % 2 == 1:
        S = D.social
        if day % 6 == 3:                                         # build a party out of whoever is around
            ok = [b for b in S._online() if b["id"] not in D.sim.busy][:4]
            for b in ok:
                if not D.db.execute("SELECT 1 FROM friends WHERE bot_id=?", (b["id"],)).fetchone():
                    D.db.execute("INSERT INTO friends VALUES (?,?,?,?)", (b["id"], "friend", now, ""))
                try:
                    D.social_do("invite", id=b["id"])
                except ValueError:
                    pass
        my_game(day % 4 == 1, now)
        if day % 12 == 11:
            D.social_do("leave")
    check(day, now)
    # one ordinary 30 second step must be quick
    t = _real_time(); now += 60; CLOCK[0] = now; D.tick(now); dt = _real_time() - t
    R.ok(dt < 3, "day %d: an ordinary one minute step took %.1fs" % (day, dt))
    if day == DAYS // 2:
        # closed and opened again: everything must come back as it was
        snap = {i: (b["mmr"], b["wins"], b["losses"]) for i, b in D.sim.bots.items()}
        me, party = D.player(), list(D.social.party)
        D.sim.save(); D.db.close()
        D = L.DotaLadder(path); D._ticker = None
        R.ok({i: (round(b["mmr"], 1), b["wins"], b["losses"]) for i, b in D.sim.bots.items()} == {i: (round(v[0], 1), v[1], v[2]) for i, v in snap.items()}, "day %d: bot records changed over a restart" % day)
        R.ok(D.player() == me, "day %d: your profile changed over a restart" % day)
R.note("acts seen (key, number, first day, top MMR, bottom MMR): %s" % season_log)
R.ok(len(season_log) >= (3 if DAYS >= 45 else 1), "the run should have crossed two act changes, saw %s" % season_log)
for a, b in zip(season_log, season_log[1:]):
    R.ok(b[1] == a[1] + 1, "act number went %s -> %s over one month" % (a[1], b[1]))
    if hard_act(b[1]):
        R.ok(abs(b[3] - 2500) < 700 and abs(b[4] - 2500) < 700, "a new episode should start everyone near 2500 (top %s, bottom %s a day in)" % (b[3], b[4]))
R.ok(not slow, "catch-up steps of 6 hours that took over 20s: %s" % slow[:5])
size = os.path.getsize(path) / 1e6
R.ok(size < 60, "dota.db grew to %.1f MB" % size)
chat = D.db.execute("SELECT channel, COUNT(*) n FROM chat GROUP BY channel ORDER BY n DESC LIMIT 3").fetchall()
R.ok(all(r["n"] <= 450 for r in chat), "chat is not trimmed: %s" % [(r["channel"], r["n"]) for r in chat])
R.note("%d days in %.0fs, db %.1f MB, ranked %d, games by bots %d, your games %s" % (DAYS, _real_time() - t_all, size, len(D.sim.standings()),
       sum(b["wins"] for b in D.sim.bots.values()) // 5, D.player().get("games")))

# ---- the clock is set back a month (or is wrong for a moment at the turn of the month): nothing may reset
key, no = D.kv("season_key"), D.kv("season_no")
top = max(b["mmr"] for b in D.sim.bots.values())
CLOCK[0] = now - 35 * 86400; D.tick(now - 35 * 86400)
R.ok((D.kv("season_key"), D.kv("season_no")) == (key, no) and max(b["mmr"] for b in D.sim.bots.values()) == top, "a clock set back a month started a new act (%s %s -> %s %s)" % (key, no, D.kv("season_key"), D.kv("season_no")))
CLOCK[0] = now + 120; D.tick(now + 120)
R.ok((D.kv("season_key"), D.kv("season_no")) == (key, no), "a clock put right again started a new act")
# ---- closed for 10 days, then opened
t = _real_time(); now += 10 * 86400; CLOCK[0] = now; D.tick(now); dt = _real_time() - t
R.ok(dt < 120, "opening after 10 days away took %.0fs" % dt)
R.note("opening after 10 days away: %.1fs" % dt)
check(DAYS + 10, now)
# ---- closed for more than two months: one act per month, and only the last three weeks are played out
no = D.kv("season_no")
g = time.gmtime(now)
far = calendar.timegm((g.tm_year + (g.tm_mon + 3 > 12), (g.tm_mon + 2) % 12 + 1, 3, 0, 0, 0))
months = (time.gmtime(far).tm_year - g.tm_year) * 12 + time.gmtime(far).tm_mon - g.tm_mon
t = _real_time(); CLOCK[0] = far; D.tick(far); dt = _real_time() - t
R.ok(D.kv("season_no") == no + months, "closed over %d month changes: act number went %s -> %s" % (months, no, D.kv("season_no")))
R.ok(dt < 240, "opening after %d months away took %.0fs" % (months, dt))
R.note("opening after %d months away: %.1fs" % (months, dt))
check(DAYS + 100, far)
if D.gsi:
    D.gsi.stop()
sys.exit(R.done())
