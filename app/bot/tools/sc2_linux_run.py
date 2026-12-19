"""Headless KuroBot-vs-KuroBot games on the Linux StarCraft II build, for checking how the bots play.

    SC2PATH=~/StarCraftII python3 sc2_linux_run.py --out ~/sc2runs --games 4 --mmr 2500 --mmr-b 2500 \
        [--race-a random] [--race-b random] [--map AcropolisLE] [--limit 1080] [--seed 1]

Writes one JSON line per game to <out>/results.jsonl and, per game, <out>/<game>/rows_A.json and rows_B.json
(every 5 game seconds: supply, workers, bases, army supply, production, bank) plus each bot's kurobot_log.txt.
closing_check.py reads the same files. Not the app's runner (match_runner.py): no human seat, no realtime.
"""
import argparse
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))           # app/bot

from sc2 import maps                                 # noqa: E402
from sc2.data import Difficulty, Race                # noqa: E402
from sc2.ids.unit_typeid import UnitTypeId as T     # noqa: E402
from sc2.main import run_game                        # noqa: E402
from sc2.player import Bot, Computer                 # noqa: E402

import kurobot                                       # noqa: E402

PROD = {T.BARRACKS, T.FACTORY, T.STARPORT, T.GATEWAY, T.WARPGATE, T.ROBOTICSFACILITY, T.STARGATE}
HALLS = {T.COMMANDCENTER, T.ORBITALCOMMAND, T.PLANETARYFORTRESS, T.NEXUS, T.HATCHERY, T.LAIR, T.HIVE}
RACES = {"terran": Race.Terran, "zerg": Race.Zerg, "protoss": Race.Protoss, "random": Race.Random}


def sampling(cls):
    class Sampled(cls):
        rows: list

        async def on_step(self, iteration):
            await super().on_step(iteration)
            if self.time - getattr(self, "_row_t", -99) >= 5:
                self._row_t = self.time
                halls = self.structures.filter(lambda s: s.type_id in HALLS)
                self.rows.append(dict(
                    t=round(self.time), sup=self.supply_used, cap=self.supply_cap, wrk=self.supply_workers,
                    army=self.supply_army, bases=halls.ready.amount, halls=halls.amount,
                    prod=self.structures.filter(lambda s: s.type_id in PROD).amount,
                    larva=self.larva.amount if self.race == Race.Zerg else None,
                    m=self.minerals, g=self.vespene, gas=self.gas_buildings.ready.amount,
                    attacking=bool(getattr(self, "attacking", False))))
    return Sampled


def play(args, i, out):
    rng = random.Random((args.seed or int(time.time())) * 1000 + i)
    gdir = os.path.join(out, f"g{i:03d}")
    os.makedirs(gdir, exist_ok=True)
    Sampled = sampling(kurobot.KuroBot)
    mmr_a = args.mmr + rng.uniform(-args.jitter, args.jitter)
    a = Sampled(str(int(mmr_a)), profile=dict(log_dir=os.path.join(gdir, "A"), name="A"))
    a.rows = []
    players = [Bot(RACES[args.race_a], a)]
    b = None
    if args.vs_ai:
        players.append(Computer(RACES[args.race_b], Difficulty[args.vs_ai]))
        mmr_b = None
    else:
        mmr_b = (args.mmr_b or args.mmr) + rng.uniform(-args.jitter, args.jitter)
        b = Sampled(str(int(mmr_b)), profile=dict(log_dir=os.path.join(gdir, "B"), name="B"))
        b.rows = []
        players.append(Bot(RACES[args.race_b], b))
    mp = args.map or rng.choice(args.maps.split(","))
    t0 = time.time()
    res = None
    try:
        res = run_game(maps.get(mp), players, realtime=False, game_time_limit=args.limit)
    except Exception as e:                               # a crashed game still writes its line
        res = f"crash: {e!r}"
    rec = dict(game=f"g{i:03d}", map=mp, mmr_a=mmr_a and round(mmr_a), mmr_b=mmr_b and round(mmr_b),
               race_a=getattr(a, "race", None) and a.race.name, race_b=b and getattr(b, "race", None) and b.race.name,
               result=str(res), secs=a.rows[-1]["t"] if a.rows else 0, wall=round(time.time() - t0))
    with open(os.path.join(gdir, "rows_A.json"), "w") as f:
        json.dump(a.rows, f)
    if b is not None:
        with open(os.path.join(gdir, "rows_B.json"), "w") as f:
            json.dump(b.rows, f)
    with open(os.path.join(out, "results.jsonl"), "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.expanduser("~/sc2runs"))
    ap.add_argument("--games", type=int, default=1)
    ap.add_argument("--mmr", type=int, default=3000)
    ap.add_argument("--mmr-b", type=int, default=0)
    ap.add_argument("--jitter", type=float, default=0)
    ap.add_argument("--race-a", default="random")
    ap.add_argument("--race-b", default="random")
    ap.add_argument("--vs-ai", default="", help="e.g. Hard: B is the built-in AI")
    ap.add_argument("--map", default="")
    ap.add_argument("--maps", default="AcropolisLE,ThunderbirdLE,TritonLE,EphemeronLE,WintersGateLE,WorldofSleepersLE")
    ap.add_argument("--limit", type=int, default=1080, help="game seconds")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--start", type=int, default=0)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    for i in range(args.start, args.start + args.games):
        print(json.dumps(play(args, i, args.out)), flush=True)


if __name__ == "__main__":
    main()
