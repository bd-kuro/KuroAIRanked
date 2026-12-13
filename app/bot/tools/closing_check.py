"""After a decisive fight, how soon do bot-vs-bot games end? Compares headless runs with the measured
league numbers (LEAGUE_CLOSING in kurobot.py).

    python3 closing_check.py <results.jsonl> [--runs ~/sc2runs] [--bot-dir <folder with kurobot.py>] [--window 60]

Reads the runner's JSON lines (sc2_linux_run.py) and, for each bot-vs-bot game, its rows_A.json and
rows_B.json (supply every 5 game seconds). A decisive fight is the data lane's: one side's supply falls
20+ and at least a quarter below its peak of the last --window seconds while the other side's falls at
most half as much. Only the first one in each game counts. Supply includes workers, as in the data.
A fight later than (game limit - 300 s) in a game that did not end is left out (5 minutes not seen).
Games against the built-in AI have no enemy supply and are skipped.
"""
import json
import os
import sys


def sup_at(rows, t):
    """Supply at game second t (the last row at or before t)."""
    best = None
    for r in rows:
        if r["t"] <= t:
            best = r["sup"]
        else:
            break
    return best


def first_decisive(rows_a, rows_b, window=60):
    """(time, winner 'A'|'B') of the first decisive fight, or None."""
    times = sorted({r["t"] for r in rows_a} | {r["t"] for r in rows_b})
    hist = []
    for t in times:
        a, b = sup_at(rows_a, t), sup_at(rows_b, t)
        if a is None or b is None:
            continue
        hist = [h for h in hist if t - h[0] <= window] + [(t, a, b)]
        pa, pb = max(h[1] for h in hist), max(h[2] for h in hist)
        da, db = pa - a, pb - b
        if da >= 20 and da >= 0.25 * pa and db <= 0.5 * da:
            return t, "B"
        if db >= 20 and db >= 0.25 * pb and da <= 0.5 * db:
            return t, "A"
    return None


def league_of(mmr, anchors):
    """The league whose anchor is nearest this MMR."""
    return min(anchors, key=lambda a: abs(a[1] - mmr))[0]


def analyse(records, runs_dir, window=60, anchors=None):
    anchors = anchors or [("Bronze", 1350), ("Silver", 2000), ("Gold", 2520), ("Platinum", 2920),
                          ("Diamond", 3680), ("Master", 4600), ("Grandmaster", 5500), ("Pro", 6500)]
    out, skipped = {}, dict(vs_ai=0, no_rows=0, no_fight=0, too_late=0)
    for rec in records:
        bots = rec.get("bots") or []
        if len(bots) < 2:
            skipped["vs_ai"] += 1
            continue
        try:
            rows = {b["tag"]: json.load(open(os.path.join(runs_dir, rec["run_id"], f"rows_{b['tag']}.json"))) for b in bots}
        except (OSError, ValueError, KeyError):
            skipped["no_rows"] += 1
            continue
        fight = first_decisive(rows["A"], rows["B"], window)
        if fight is None:
            skipped["no_fight"] += 1
            continue
        t, winner = fight
        result = {b["tag"]: str(b.get("result") or "") for b in bots}
        end_t = max(max(r["t"] for r in rows["A"]), max(r["t"] for r in rows["B"]))
        ended = any("Victory" in v or "Defeat" in v for v in result.values())
        if not ended and rec.get("game_limit", 1500) - t < 300:
            skipped["too_late"] += 1
            continue
        mmr = next(b.get("mmr") for b in bots if b["tag"] == winner) or 3000
        lg = league_of(mmr, anchors)
        o = out.setdefault(lg, dict(n=0, within2=0, within5=0, winner_lost=0, not_over=0))
        o["n"] += 1
        if ended and end_t - t <= 120:
            o["within2"] += 1
        if ended and end_t - t <= 300:
            o["within5"] += 1
        if "Defeat" in result.get(winner, ""):
            o["winner_lost"] += 1
        if not ended:
            o["not_over"] += 1
    return out, skipped


def main(argv):
    args = argv[1:]
    path = args[0]
    opt = lambda k, d: args[args.index(k) + 1] if k in args else d          # noqa: E731
    runs = os.path.expanduser(opt("--runs", "~/sc2runs"))
    window = int(opt("--window", 60))
    targets = {}
    bot_dir = opt("--bot-dir", None)
    if bot_dir:
        sys.path.insert(0, os.path.abspath(bot_dir))
        import kurobot
        targets = kurobot.LEAGUE_CLOSING
    records = [json.loads(line) for line in open(path) if line.strip()]
    out, skipped = analyse(records, runs, window)
    print(f"skipped: {skipped}")
    print("league        fights  over<=2min  over<=5min  winner lost  not over   (real: <=2, <=5, winner lost)")
    for lg, o in out.items():
        n = max(1, o["n"])
        real = targets.get(lg)
        tail = f"   ({real[0]:.0%}, {real[1]:.0%}, {real[3]:.0%})" if real else ""
        print(f"{lg:12s}  {o['n']:6d}  {o['within2'] / n:10.0%}  {o['within5'] / n:10.0%}  {o['winner_lost'] / n:11.0%}"
              f"  {o['not_over']:8d}{tail}")


if __name__ == "__main__":
    main(sys.argv)
