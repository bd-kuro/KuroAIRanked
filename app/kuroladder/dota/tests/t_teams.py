"""A walk through Dota teams by hand (python t_teams.py): Team Ranked, founding and joining a team, team queue, and
what the leagues say before they exist. The full checks are in test_teams.py."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
os.environ["KL_DATA"] = tempfile.mkdtemp(); os.environ["KL_NO_WORLD"] = "1"
from kuroladder.dota import ladder as L, setup as S
d = L.DotaLadder(os.path.join(tempfile.mkdtemp(), "dota.db")); d._ticker = None
d.tick(); d.onboard("Kuro", "new"); S.find_dota = lambda *_: tempfile.mkdtemp()
T = d.teams; v = T.view()
print("Team Ranked:", v["ranked"]["placed"], "placed of", v["ranked"]["teams"], "| top", v["ranked"]["rows"][0]["name"], v["ranked"]["rows"][0]["medal"])
print("Challengers:", v["chal_note"]); print("Pro League:", v["pro_note"])
assert v["chal"] == [] and v["pro"] == []


class M:
    reason = ""
    def __init__(s, won): s.won = won
    def result(s): return dict(status="done", won=s.won, players=[], duration_s=1800)


v = T.found("Kuro Five"); print("founded", v["mine"]["name"], [(p["name"], p["role"]) for p in v["mine"]["players"]])
T.play(); c = d.current; mmr = d.player()["mmr"]; d._record(c, M(True)); d.current = None
assert d.player()["mmr"] == mmr
v = T.view(); print("after a team queue win:", v["mine"]["medal"], v["mine"]["recent"][:1])
tid = v["open"][0]["id"]; v = T.join(tid); print("joined", v["mine"]["name"])
T.leave(); assert 0 not in T.team(tid)["roster"]
json.dumps(T.view()); print("ok")
