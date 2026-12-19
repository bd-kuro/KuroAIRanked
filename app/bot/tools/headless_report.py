"""Summarise sc2_linux_run.py games: economy at checkpoints, banking, errors and openers per side.

    python3 headless_report.py <runs folder> [<runs folder> ...]
"""
import glob
import json
import os
import re
import sys

CHECKS = (240, 360, 600)


def at(rows, t):
    best = None
    for r in rows:
        if r["t"] <= t:
            best = r
    return best


def bank_secs(rows, over=1000, after=150):
    """Game seconds spent with more than `over` minerals unspent (5 s rows)."""
    return sum(5 for r in rows if r["t"] >= after and r["m"] > over)


def side(gdir, s, race, mmr):
    p = os.path.join(gdir, f"rows_{s}.json")
    if not os.path.exists(p):
        return None
    rows = json.load(open(p))
    log = ""
    lp = os.path.join(gdir, s, "kurobot_log.txt")
    if os.path.exists(lp):
        log = open(lp, errors="replace").read()
    opener = re.search(r"Cheese opener: (\w+)", log)
    errs = re.findall(r"Error in (\w[\w ]*):", log)
    cps = []
    for t in CHECKS:
        r = at(rows, t)
        cps.append(f"{t // 60}:{t % 60:02} w{r['wrk']:>3} b{r['bases']} p{r['prod']:>2} a{r['army']:>3}" if r else f"{t // 60}:00 -")
    return dict(race=race, mmr=mmr, cps=cps, bank=bank_secs(rows), errs=errs,
                opener=opener.group(1) if opener else "", end=rows[-1]["t"] if rows else 0)


def main():
    for folder in sys.argv[1:]:
        res = os.path.join(folder, "results.jsonl")
        if not os.path.exists(res):
            continue
        print(f"== {folder}")
        for line in open(res):
            g = json.loads(line)
            gdir = os.path.join(folder, g["game"])
            print(f"{g['game']} {g['map']:<18} {g['result'][:40]}  {g['secs']}s")
            for s, race, mmr in (("A", g["race_a"], g["mmr_a"]), ("B", g["race_b"], g["mmr_b"])):
                d = side(gdir, s, race, mmr)
                if not d:
                    continue
                flags = []
                if d["bank"] >= 60:
                    flags.append(f"BANK>1000 for {d['bank']}s")
                if d["errs"]:
                    flags.append("ERR " + ",".join(sorted(set(d["errs"]))))
                print(f"  {s} {str(d['race']):<8} {d['mmr']}  {' | '.join(d['cps'])}  {d['opener']}  {' '.join(flags)}")


if __name__ == "__main__":
    main()
