"""A stand-in for the gem-dota replay reader (QA only): parse(path) reads <path>.json written by the test."""
import json
from types import SimpleNamespace


def parse(path):
    d = json.load(open(path + ".json"))
    pl = [SimpleNamespace(hero_name=p["hero"], team=2 if p["team"] == "radiant" else 3, kills=p["k"], deaths=p["d"], assists=p["a"],
                          last_hits=p["lh"], denies=p["dn"], level=20, net_worth=p["nw"], gold_per_min=p["gpm"], xp_per_min=p["xpm"],
                          hero_damage=p["hero_damage"], lh_t_min=[0] * 10 + [p["lh10"]], obs_placed=p["wards"], sen_placed=0,
                          player_name=p.get("name", ""), steam_id=None) for p in d["players"]]
    return SimpleNamespace(players=pl, radiant_win=d["radiant_win"], duration_seconds=d["duration_s"], truncated_at_tick=None, game_mode=22)
