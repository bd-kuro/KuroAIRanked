"""tools/closing_check.py, the script that scores headless bot-vs-bot runs against LEAGUE_CLOSING."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import closing_check as cc  # noqa: E402


def rows(points):
    """[(t, supply)] -> rows every 5 s holding the last value."""
    out, i = [], 0
    for t in range(0, points[-1][0] + 1, 5):
        while i + 1 < len(points) and points[i + 1][0] <= t:
            i += 1
        out.append(dict(t=t, sup=points[i][1]))
    return out


def test_first_decisive_fight():
    a = rows([(0, 12), (300, 100), (600, 100), (640, 70), (700, 70)])       # A loses 30 of 100
    b = rows([(0, 12), (300, 100), (600, 100), (640, 92), (700, 92)])       # B loses 8
    t, winner = cc.first_decisive(a, b)
    assert winner == "B" and 600 < t <= 640
    even = rows([(0, 12), (300, 100), (600, 100), (640, 75), (700, 75)])
    assert cc.first_decisive(a, even) is None                               # a trade
    small = rows([(0, 12), (300, 60), (600, 60), (640, 45), (700, 45)])
    assert cc.first_decisive(small, b) is None                              # under 20 supply


def write_game(tmp, run_id, a_pts, b_pts, results, mmr=2920, limit=1200):
    d = tmp / run_id
    d.mkdir()
    (d / "rows_A.json").write_text(json.dumps(rows(a_pts)))
    (d / "rows_B.json").write_text(json.dumps(rows(b_pts)))
    return dict(run_id=run_id, game_limit=limit, bots=[dict(tag="A", mmr=mmr, result=results[0]),
                                                       dict(tag="B", mmr=mmr, result=results[1])])


def test_analyse(tmp_path):
    recs = [
        # B wins the fight at ~640 and the game at 700: within 2 minutes
        write_game(tmp_path, "g1", [(0, 12), (600, 100), (640, 60), (700, 40)], [(0, 12), (600, 100), (640, 95), (700, 110)],
                   ["Result.Defeat", "Result.Victory"]),
        # B wins the fight but the game only ends 4 minutes later
        write_game(tmp_path, "g2", [(0, 12), (600, 100), (640, 60), (880, 40)], [(0, 12), (600, 100), (640, 95), (880, 110)],
                   ["Result.Defeat", "Result.Victory"]),
        # B wins the fight and loses the game
        write_game(tmp_path, "g3", [(0, 12), (600, 100), (640, 60), (1100, 120)], [(0, 12), (600, 100), (640, 95), (1100, 10)],
                   ["Result.Victory", "Result.Defeat"]),
        # a fight at 1000 in a 1200 s game that hit the limit: 5 minutes not seen, left out
        write_game(tmp_path, "g4", [(0, 12), (950, 100), (1000, 60), (1200, 60)], [(0, 12), (950, 100), (1000, 95), (1200, 95)],
                   ["Result.Tie", "Result.Tie"]),
        dict(run_id="ai", bots=[dict(tag="A", mmr=2920, result="Result.Victory")]),
    ]
    out, skipped = cc.analyse(recs, str(tmp_path))
    assert skipped["vs_ai"] == 1 and skipped["too_late"] == 1
    plat = out["Platinum"]
    assert plat["n"] == 3 and plat["within2"] == 1 and plat["within5"] == 2 and plat["winner_lost"] == 1
