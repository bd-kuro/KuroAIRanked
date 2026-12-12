"""Fill a Dota save with the things pages need to show: games played, friends, a party, a finished cup, a team.
Run as: python seed_dota.py <KL_DATA> <KL_ROOT> <fake dota root> [days]"""
import os, sys, time
data, root, droot = sys.argv[1:4]
days = float(sys.argv[4]) if len(sys.argv) > 4 else 2
os.environ.update(KL_DATA=data, KL_ROOT=root, KL_NO_WORLD="1", KL_NO_DISCORD="1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import APP, play_dota
sys.path.insert(0, APP)
from kuroladder.dota.ladder import DotaLadder
D = DotaLadder(); D._ticker = None
t = time.time() - days * 86400
with D.lock:
    D.set_kv("dota_path", droot); D.set_kv("ladder_start", t); D.set_kv("sim_time", t)
D.tick()
if "--bare" not in sys.argv:
    D.onboard("Kuro", "some"); D.set_role(2)
    for g in range(7):
        play_dota(D, droot, g % 3 != 2)
    D.dismiss()
    S = D.social
    hour = int(time.time() // 3600)
    ok = lambda b: (b["id"] * 13) % 10 < 9 and all((b["id"] * 7 + h) % 12 for h in (hour, hour + 1, hour + 2))
    on = [b for b in S._online() if b["id"] not in D.sim.busy and ok(b)][:5]
    busy = [b for b in S._online() if b["id"] in D.sim.busy and ok(b)][:1]
    off = [b for b in D.sim.bots.values() if b["id"] not in D.sim.sessions and ok(b)][:1]
    for b in on + busy + off:
        D.social_do("request", id=b["id"])
    D.db.execute("UPDATE friends SET ts=ts-500"); S.tick()
    D.cups.enter(); D.cups.play(); play_dota(D, droot, False, find=False); D.dismiss(); D.cups.leave()
    for b in on[:2]:
        D.social_do("invite", id=b["id"])
    D.social_do("say", channel="party", text="ready when you are")
    D.social_do("say", channel="w:%d" % on[2]["id"], text="hey")
    S.incoming(D.sim.bots[[i for i in D.sim.bots if i not in [b["id"] for b in on + busy + off]][3]], "gg, add me")
    for tm in D.teams.view()["open"]:
        try:
            D.teams.join(tm["id"]); break
        except ValueError:
            pass
    m = D.teams.mine()
    if m:
        D.set_role(m["seat"] + 1)
    print("seeded: party", S.party, "friends", len(D.social_view()["friends"]), "team", bool(m))
D.sim.save(); D.db.commit(); D.db.close()
if D.gsi:
    D.gsi.stop()
os._exit(0)
