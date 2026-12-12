import os, sys, tempfile, time
tmp = tempfile.mkdtemp(); os.environ["KL_DATA"] = tmp; os.environ["KL_NO_WORLD"] = "1"
sys.path.insert(0, "/home/claude/kl/app")
from kuroladder.dota.ladder import DotaLadder
D = DotaLadder(); now = time.time()
with D.lock:
    D.set_kv("ladder_start", now - 3600); D.set_kv("sim_time", now - 600); D.db.commit()
    D.tick(now)
    g0 = sum(b["wins"] + b["losses"] for b in D.sim.bots.values())
    D.set_kv("world_start", now - 20 * 3600); D.set_kv("world_season_no", 0)
    t0 = time.time(); D.tick(now); dt = time.time() - t0
    g1 = sum(b["wins"] + b["losses"] for b in D.sim.bots.values())
    assert abs(D.kv("ladder_start") - (now - 20 * 3600)) < 1 and abs(D.kv("sim_time") - now) < 120, (D.kv("ladder_start"), D.kv("sim_time"), now)
    assert g1 > g0 * 3, (g0, g1)
    D.tick(now + 60); assert abs(D.kv("ladder_start") - (now - 20 * 3600)) < 1      # only once
    sv = D.season_view(now); print(sv, "catch-up", round(dt, 1), "s", g0, g1)
    top = max(b["mmr"] for b in D.sim.bots.values())
    # next month: soft reset
    nxt = sv["end"] + 120
    D.set_kv("sim_time", nxt - 60); D.tick(nxt)
    top2 = max(b["mmr"] for b in D.sim.bots.values()); sv2 = D.season_view(nxt)
    assert sv2["number"] == 1 and sv2["key"] != sv["key"] and top2 < top - (top - 2500) * 0.15, (sv2, top, top2)
    print("top", top, "->", top2, sv2["name"]); v = D.ladder_view(); assert v["season"]["number"] == 1
print("ok")
