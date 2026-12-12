"""Stands in for app/bot/match_runner.py (which needs StarCraft II): reads the match config the app wrote and
writes the status and result files the app waits for. QA_OUTCOME = win | loss | tie | crash (default win)."""
import json, os, sys, time
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
outcome = os.environ.get("QA_OUTCOME", "win")
json.dump(dict(phase="in_game", pid=os.getpid()), open(cfg["status_path"], "w"))
time.sleep(float(os.environ.get("QA_GAME_S", "0.3")))
if outcome == "crash":
    sys.exit(3)
samples = [dict(t=t, min=50 + t, gas=t // 2, sup=12 + t // 20, cap=200, wrk=12 + t // 30, army=t * 3, built=t * 5, lost=t, acts=t * 3) for t in range(0, 600, 30)]
side = dict(samples=samples, race=cfg["human"]["race"], apm=120, name=cfg["human"]["name"])
res = dict(match_id=cfg["match_id"], outcome=outcome, reason="", duration=600, replay=None, human=side,
           bot=dict(samples=samples, race=cfg["bot"]["race"], apm=200, name=cfg["bot"]["name"]))
tmp = cfg["result_path"] + ".tmp"
json.dump(res, open(tmp, "w")); os.replace(tmp, cfg["result_path"])
