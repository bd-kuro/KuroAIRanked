"""bench/benchmarks.json, tools/bench_build.py and tools/grade_replay.py: metric extraction on small fixtures."""
import json
import os
import sys
from types import SimpleNamespace as NS

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(DOTA, "tools"))

import bench_build as BB  # noqa: E402
import bench_common as BC  # noqa: E402
import grade_replay as G  # noqa: E402


# --------------------------------------------------------------------------- fixtures
def buy(t, item):
    return NS(game_time_s=t, value_name="item_" + item, inflictor_name="", target_name="")


def player(pid, hero, team, lane_role, lh10, k=0, d=0, a=0, minutes=31, **kw):
    lh = [int(lh10 * i / 10) for i in range(minutes)]
    p = dict(player_id=pid, hero_name="npc_dota_hero_" + hero, team=team, lane_role=lane_role, kills=k, deaths=d, assists=a,
             net_worth=1000 * lh10, lh_t_min=lh, dn_t_min=[i // 3 for i in range(minutes)],
             net_worth_t_min=[600 + 300 * i for i in range(minutes)], xp_t_min=[400 * i for i in range(minutes)],
             total_earned_gold_t_min=[500 * i for i in range(minutes)], obs_placed=0, sen_placed=0, camps_stacked=0,
             neutral_kills=0, tower_damage=0, life_state_dead=0, purchase_log=[])
    p.update(kw)
    return NS(**p)


def match(duration=1800, duration_seconds=None, runes=()):
    rad = [player(0, "antimage", 2, 1, 50, k=6, d=1, a=2, purchase_log=[buy(-90, "tango"), buy(800, "bfury"), buy(1300, "manta")],
                  neutral_kills=90, life_state_dead=90, tower_damage=1500),
           player(1, "queenofpain", 2, 2, 55, k=8, d=2, a=4, purchase_log=[buy(30, "bottle"), buy(900, "black_king_bar")]),
           player(2, "axe", 2, 3, 35, k=2, d=3, a=8, purchase_log=[buy(700, "blink")]),
           player(3, "lion", 2, 3, 5, k=1, d=5, a=10, obs_placed=6, sen_placed=9),
           player(4, "crystal_maiden", 2, 1, 3, k=3, d=6, a=9, obs_placed=9, sen_placed=12, camps_stacked=4)]
    dire = [player(5, "phantom_assassin", 3, 1, 40, k=4, d=4, a=1), player(6, "invoker", 3, 2, 45, k=3, d=5, a=2),
            player(7, "mars", 3, 3, 30, k=2, d=6, a=3), player(8, "rubick", 3, 3, 6, k=1, d=7, a=5),
            player(9, "witch_doctor", 3, 1, 4, k=0, d=8, a=4)]
    return NS(duration=duration, duration_seconds=duration_seconds if duration_seconds is not None else float(duration),
              players=rad + dire, runes=list(runes), match_id=1, radiant_win=True, radiant_score=20, dire_score=10)


def rune(pid, outcome="RuneOutcome.picked_up"):
    return NS(player_id=pid, outcome=outcome)


# --------------------------------------------------------------------------- extraction
def test_extract_per_ten_and_participation():
    m = match(runes=[rune(1), rune(1), rune(1, "bottled"), rune(None, "not_taken"), rune(3)])
    P = {r["hero"][14:]: r for r in G.extract(m)}
    am = P["antimage"]
    assert am["dur_min"] == 30.0
    assert am["kills_per10"] == 2.0 and am["deaths_per10"] == pytest.approx(0.33, abs=0.01)
    # team kills 6+8+2+1+3 = 20 -> (6+2)/20
    assert am["fight_participation_pct"] == 40.0
    assert am["dead_pct"] == 5.0                       # 90 s of 1800
    assert am["neutral_kills_per10"] == 30.0 and am["tower_dmg_per10"] == 500.0
    assert P["queenofpain"]["runes_per10"] == 1.0      # picked, picked, bottled
    assert P["lion"]["runes_per10"] == pytest.approx(0.33, abs=0.01)
    assert P["crystal_maiden"]["obs_per10"] == 3.0 and P["crystal_maiden"]["sen_per10"] == 4.0
    assert P["crystal_maiden"]["stacks_per10"] == pytest.approx(1.33, abs=0.01)


def test_extract_minutes_and_missing_minutes():
    P = {r["hero"][14:]: r for r in G.extract(match())}
    am = P["antimage"]
    assert am["lh10"] == 50 and am["lh5"] == 25 and am["lh20"] == 100 and am["lh30"] == 150
    assert am["nw10"] == 3600 and am["xp20"] == 8000 and am["earned10"] == 5000 and am["dn15"] == 5
    short = G.extract(NS(**{**vars(match(duration=1300)), "players": [player(0, "axe", 2, 3, 30, minutes=22)] +
                                                                      match().players[1:]}))
    assert short[0]["lh30"] is None and short[0]["lh20"] == 60


def test_extract_items_and_big_items():
    P = {r["hero"][14:]: r for r in G.extract(match())}
    am = P["antimage"]
    assert am["items"]["bfury"] == pytest.approx(13.33, abs=0.01)
    assert am["items"]["manta"] == pytest.approx(21.67, abs=0.01)
    assert am["items"]["bkb"] == "never"
    assert am["core1_min"] == pytest.approx(13.33, abs=0.01) and am["core2_min"] == pytest.approx(21.67, abs=0.01)
    assert P["queenofpain"]["items"]["bottle"] == 0.5
    assert P["queenofpain"]["core1_min"] == 15.0 and P["queenofpain"]["core2_min"] == "never"
    assert P["axe"]["core1_min"] == "never"            # Blink costs under 2500: not a big item


def death(victim, killer="", source="", assists=(), illusion=False, reinc=False, hero=True):
    return NS(log_type="DEATH", target_name="npc_dota_hero_" + victim, attacker_name=killer and "npc_dota_hero_" + killer,
              damage_source_name=source, target_is_hero=hero, target_is_illusion=illusion, will_reincarnate=reinc,
              assist_players=tuple(assists))


def zero_kda_match(**kw):
    m = match()
    for p in m.players:
        p.kills = p.deaths = p.assists = 0
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def test_kda_from_combat_log_when_the_replay_has_no_scoreboard():
    """L4 / E2: gem reads 0/0/0 for every hero of a local bot game while it has time dead. Deaths, kills and
    assists then come from the combat log's hero deaths (illusions and Aegis / reincarnation triggers left out)."""
    log = [death("lion", "phantom_assassin", assists=(6, 7)),
           death("lion", "invoker"),
           death("axe", "phantom_assassin", reinc=True),                  # Aegis trigger: not a death
           death("axe", "phantom_assassin", illusion=True),               # an illusion
           death("invoker", "antimage", source="npc_dota_hero_antimage", assists=(1, 0)),
           death("crystal_maiden", "", source="npc_dota_neutral_kobold"),  # died to a neutral: death, no kill
           NS(log_type="DAMAGE", target_name="npc_dota_hero_lion", attacker_name="npc_dota_hero_invoker", target_is_hero=True)]
    P = {r["hero"][14:]: r for r in G.extract(zero_kda_match(combat_log=log))}
    assert (P["lion"]["k"], P["lion"]["d"], P["lion"]["a"]) == (0, 2, 0)
    assert (P["phantom_assassin"]["k"], P["phantom_assassin"]["d"]) == (1, 0)
    assert (P["invoker"]["k"], P["invoker"]["d"], P["invoker"]["a"]) == (1, 1, 1)      # assisted on the first Lion death
    assert (P["mars"]["a"], P["rubick"]["a"]) == (1, 0)          # pid 7 = mars assisted
    assert (P["antimage"]["k"], P["queenofpain"]["a"]) == (1, 1)  # the killer is not his own assist
    assert P["axe"]["d"] == 0 and P["crystal_maiden"]["d"] == 1
    assert P["lion"]["kda_from"] == "combat_log"
    assert P["antimage"]["deaths_per10"] == 0.0 and P["lion"]["deaths_per10"] == pytest.approx(0.67, abs=0.01)
    # participation now has kills to divide by: Radiant 1 (antimage) -> antimage (1+0)/1, queenofpain (0+1)/1
    assert P["antimage"]["fight_participation_pct"] == 100.0 and P["queenofpain"]["fight_participation_pct"] == 100.0


def test_kda_scoreboard_wins_and_fallbacks():
    P = {r["hero"][14:]: r for r in G.extract(match(), )}
    assert (P["antimage"]["k"], P["antimage"]["d"], P["antimage"]["a"]) == (6, 1, 2) and P["antimage"]["kda_from"] == "scoreboard"
    # no combat log on the object: gem's per-player streams
    m = zero_kda_match()
    for p in m.players:
        p.killed_by = {}
    m.players[3].killed_by = {"npc_dota_hero_phantom_assassin": 2, "npc_dota_neutral_kobold": 1}
    m.players[5].kills_log = [NS(target_name="npc_dota_hero_lion", target_is_hero=True, will_reincarnate=False)] * 2
    P = {r["hero"][14:]: r for r in G.extract(m)}
    assert P["lion"]["d"] == 3 and P["phantom_assassin"]["k"] == 2 and P["lion"]["kda_from"] == "killed_by"
    # only time dead (an old parse): an estimate, at least one death per hero that was dead
    m = zero_kda_match()
    m.players[2].life_state_dead = 34
    m.players[3].life_state_dead = 72
    P = {r["hero"][14:]: r for r in G.extract(m)}
    assert P["axe"]["d"] == 1 and P["lion"]["d"] == 2 and P["antimage"]["d"] == 2      # antimage: 90 s in the fixture
    assert P["queenofpain"]["d"] == 0 and P["axe"]["kda_from"] == "time_dead_estimate"
    rows = G.extract(m)
    for r in rows:
        r.update(pos=1, pos_from="lineup", mmr=2000, band=None, plays_like=None, grades=[], band_scores={})
    text = G.report(rows, dict(dur_min=30.0))
    assert "time spent dead" in text and " 0/1/0 " in text


def test_core_times_ignores_components():
    assert BC.core_times([(600, "reaver"), (900, "satanic"), (60, "tango")]) == (15.0, "never")
    assert BC.core_times([]) == ("never", "never")


def test_game_seconds_prefers_tick_duration_for_bot_replays():
    # 9141556616: match details said 727 s, the ticks 3532.5 s
    assert G.game_seconds(NS(duration=727, duration_seconds=3532.5)) == 3532.5
    assert G.game_seconds(NS(duration=1800, duration_seconds=1801.2)) == 1800.0
    assert G.game_seconds(NS(duration=1800)) == 1800.0


# --------------------------------------------------------------------------- positions
def test_assign_positions_real_rule():
    ps = [dict(id=i, team=2, lane_role=lr, lh10=lh, rich10=r, nw=0) for i, lr, lh, r in
          ((0, 1, 50, 3000), (1, 2, 55, 3000), (2, 3, 35, 2500), (3, 3, 5, 1500), (4, 1, 3, 1400))]
    assert BC.assign_positions(ps) == {0: 1, 1: 2, 2: 3, 3: 4, 4: 5}
    # both supports in one lane: the richer at 10:00 is pos 4
    ps[3]["lane_role"] = 1
    ps[4]["lane_role"] = 1
    ps[0]["lh10"] = 60
    out = BC.assign_positions(ps)
    assert out[0] == 1 and out[3] == 4 and out[4] == 5
    # no mid: everybody by net worth
    nm = [dict(id=i, team=2, lane_role=1, lh10=0, rich10=0, nw=100 - i) for i in range(5)]
    assert BC.assign_positions(nm) == {0: 1, 1: 2, 2: 3, 3: 4, 4: 5}


def test_replay_positions_uses_hero_priors_inside_a_lane():
    rows = G.extract(match())
    # crystal maiden out-farms antimage at 10:00 in a bot game; the lane pair is still decided by who usually plays 1
    for r in rows:
        if r["hero"].endswith("crystal_maiden"):
            r["lh10"] = 70
    pri = {"npc_dota_hero_antimage": {1: 0.95, 5: 0.0}, "npc_dota_hero_crystal_maiden": {1: 0.0, 5: 0.7, 4: 0.3},
           "npc_dota_hero_axe": {3: 0.9}, "npc_dota_hero_lion": {4: 0.6, 5: 0.4}}
    out = G.replay_positions(rows, pri)
    by = {r["hero"][14:]: out[r["pid"]] for r in rows}
    assert by["antimage"] == 1 and by["crystal_maiden"] == 5 and by["axe"] == 3 and by["lion"] == 4 and by["queenofpain"] == 2
    # no priors: last hits at 10:00 decide
    out = G.replay_positions(rows, {})
    by = {r["hero"][14:]: out[r["pid"]] for r in rows}
    assert by["crystal_maiden"] == 1 and by["antimage"] == 5


# --------------------------------------------------------------------------- lineup and ratings
GENERAL = """
-- comment Customize.KuroSkill = { ['x'] = 1 }
Customize.Radiant_Heros = {
    'npc_dota_hero_antimage',
    'npc_dota_hero_queenofpain',
    'npc_dota_hero_axe',
    'npc_dota_hero_lion',
    'npc_dota_hero_crystal_maiden',
}
Customize.Dire_Heros = {
    'npc_dota_hero_phantom_assassin',
    'npc_dota_hero_invoker',
    'npc_dota_hero_mars',
    'npc_dota_hero_rubick',
    'npc_dota_hero_witch_doctor',
}
Customize.KuroSkill = {
    ['radiant'] = 935,
    ['dire'] = 1045,
    ['npc_dota_hero_queenofpain'] = 6200,
    ['npc_dota_hero_invoker'] = 1500,
}
Customize.KuroSeats = {
    radiant = {
        [1] = { mmr = 2000, aggr = 0.50 },
    },
    dire = {
    },
}
return Customize
"""


def test_parse_general():
    g = G.parse_general(GENERAL)
    assert g["skill"] == {"radiant": 935, "dire": 1045, "npc_dota_hero_queenofpain": 6200, "npc_dota_hero_invoker": 1500}
    assert g["seats"]["radiant"] == {1: 2000} and g["seats"]["dire"] == {}
    assert g["heroes"]["radiant"][0] == "npc_dota_hero_antimage" and len(g["heroes"]["dire"]) == 5


def test_resolve_order_seat_hero_team_and_cli():
    rows = G.extract(match())
    G.replay_positions(rows, {})
    note = G.resolve(rows, G.parse_general(GENERAL))
    by = {r["hero"][14:]: r for r in rows}
    assert "general.lua" in note
    assert by["antimage"]["mmr"] == 2000 and by["antimage"]["rating_from"] == "seat"
    assert by["queenofpain"]["mmr"] == 6200 and by["invoker"]["mmr"] == 1500
    assert by["axe"]["mmr"] == 935 and by["mars"]["mmr"] == 1045
    assert by["crystal_maiden"]["pos"] == 5 and by["crystal_maiden"]["pos_from"] == "lineup"
    # the command line wins
    G.resolve(rows, G.parse_general(GENERAL), G.parse_cli(["2700", "dire=4000", "queenofpain=100"]))
    by = {r["hero"][14:]: r for r in rows}
    assert by["queenofpain"]["mmr"] == 100 and by["mars"]["mmr"] == 4000 and by["axe"]["mmr"] == 2700


def test_resolve_ignores_a_lineup_of_another_game():
    rows = G.extract(match())
    G.replay_positions(rows, {})
    other = GENERAL.replace("npc_dota_hero_mars", "npc_dota_hero_sven")
    note = G.resolve(rows, G.parse_general(other), G.parse_cli(["935"]))
    assert "not used" in note
    assert all(r["mmr"] == 935 and r["pos_from"] == "replay" for r in rows)


def test_band_of_floors():
    assert BC.band_of(0) == "herald" and BC.band_of(769) == "herald" and BC.band_of(770) == "guardian"
    assert BC.band_of(5619) == "divine" and BC.band_of(6200) == "immortal"
    assert BC.band_of(7000) == "pro_t2" and BC.band_of(9000) == "pro_t1"


# --------------------------------------------------------------------------- grading
S = dict(n=100, p10=10, p25=20, med=30, p75=40, p90=50)


def test_flags():
    assert G.flag(30, S) == "ok" and G.flag(15, S) == "low" and G.flag(5, S) == "LOW"
    assert G.flag(45, S) == "high" and G.flag(55, S) == "HIGH"
    assert G.flag(30, dict(n=3, p10=0, p25=0, med=0, p75=0, p90=0)) is None


def test_item_flags():
    it = dict(S, bought_pct=80, of=100)
    assert G.flag_item("never", it) == "never"
    assert G.flag_item("never", dict(it, bought_pct=20)) == "ok"
    assert G.flag_item(55, it) == "LATE" and G.flag_item(42, it) == "late" and G.flag_item(8, it) == "EARLY"
    assert G.flag_item(30, it) == "ok"


def _bench(meds):
    """A two-band benchmark where only the medians differ."""
    bands = {}
    for b, med in meds.items():
        tab = {k: dict(n=100, p10=med - 20, p25=med - 10, med=med, p75=med + 10, p90=med + 20) for k in
               set(sum(G.VERDICT.values(), []))}
        bands[b] = {"by_pos": {str(p): dict(tab, items={}) for p in range(1, 6)}}
    return {"bands": bands}


def test_plays_like_picks_nearest_band():
    bench = _bench({"herald": 20, "archon": 50, "immortal": 80})
    r = dict(pos=1, dur_min=40, **{k: 52 for k in G.VERDICT[1]})
    best, scores = G.plays_like(r, bench)
    assert best == "archon" and scores["archon"] < scores["herald"]
    r = dict(pos=5, dur_min=40, **{k: 78 for k in G.VERDICT[5]})
    assert G.plays_like(r, bench)[0] == "immortal"


def test_grade_end_to_end_on_fixture():
    bench = _bench({"herald": 20, "archon": 50})
    rows = G.extract(match())
    G.replay_positions(rows, {})
    G.resolve(rows, None, G.parse_cli(["2700"]))
    G.grade(rows, bench)
    txt = G.report(rows, dict(match_id=1, dur_min=30.0, winner="Radiant", rad_score=20, dire_score=10, note=""))
    assert "RADIANT  set Archon" in txt and "plays like" in txt
    assert all(r["band"] == "archon" and r["plays_like"] in ("herald", "archon") for r in rows)


# --------------------------------------------------------------------------- builder
def test_summ_and_quant():
    s = BB.summ([1, 2, 3, 4, None, 5])
    assert s["n"] == 5 and s["med"] == 3 and s["p25"] == 2 and s["p75"] == 4 and s["mean"] == 3
    assert BB.summ([]) == {"n": 0}
    it = BB.summ_item([10, 12, "never", "never"])
    assert it["bought_pct"] == 50 and it["of"] == 4 and it["med"] == 11


def _od_row(slot, hero, lane_role, lh10, gold10, k, team_win=True, **kw):
    lh = [int(lh10 * i / 10) for i in range(31)]
    r = dict(match_id=7, leagueid=20635, duration=1800, radiant_win=team_win, start_time=0, patch="7.42", player_slot=slot,
             account_id=1, hero_id=hero, kills=k, deaths=1, assists=2, last_hits=lh[-1], denies=0, lh_t=lh,
             dn_t=[0] * 31, gold_t=str([int(gold10 * i / 10) for i in range(31)]), xp_t=[300 * i for i in range(31)],
             net_worth=10000, obs_placed=0, sen_placed=0, camps_stacked=1, rune_pickups=2, tower_damage=900,
             teamfight_participation=0.5, lane_role=lane_role, is_roaming=False, life_state="{'0': 1700, '1': 10, '2': 90}",
             purchase_log="[{'time': 600, 'key': 'blink'}, {'time': 1000, 'key': 'black_king_bar'}]",
             killed="{'npc_dota_neutral_kobold': 12, 'npc_dota_creep_badguys_melee': 50}", gold_per_min=500, xp_per_min=600,
             leaver_status=0)
    r.update(kw)
    return r


def test_pro_rows_from_opendota_fixture(tmp_path):
    rows = [_od_row(0, 1, 1, 60, 4000, 5), _od_row(1, 2, 2, 55, 3900, 4), _od_row(2, 3, 3, 40, 3000, 2),
            _od_row(3, 4, 3, 6, 1800, 1), _od_row(4, 5, 1, 4, 1700, 0),
            _od_row(128, 6, 1, 50, 3500, 3), _od_row(129, 7, 2, 50, 3500, 3), _od_row(130, 8, 3, 30, 2500, 1),
            _od_row(131, 9, 3, 5, 1600, 1), _od_row(132, 10, 1, 3, 1500, 0)]
    (tmp_path / "league_20635.json").write_text(json.dumps(rows))
    out = BB.pro_rows(str(tmp_path))
    assert len(out) == 10 and all(r["band"] == "pro_t1" for r in out)
    by = {r["hero_id"]: r for r in out}
    assert [by[h]["pos"] for h in (1, 2, 3, 4, 5)] == [1, 2, 3, 4, 5]
    a = by[1]
    assert a["lh10"] == 60 and a["earned10"] == 4000 and a["nw10"] is None
    assert a["fight_participation_pct"] == round(100.0 * 7 / 12, 1)    # (5+2)/(5+4+2+1+0)
    assert a["dead_pct"] == round(100.0 * 100 / 1800, 2)
    assert a["neutral_kills_per10"] == 4.0 and a["tower_dmg_per10"] == 300.0 and a["runes_per10"] == pytest.approx(0.667, abs=0.001)
    assert a["it_blink"] == 10.0 and a["it_bkb"] == pytest.approx(16.67, abs=0.01) and a["it_manta"] == "never"
    assert a["core1_min"] == pytest.approx(16.67, abs=0.01) and a["win"] == 1 and by[6]["win"] == 0
    # a leaver or an unknown league drops the game
    rows[3]["leaver_status"] = 2
    (tmp_path / "league_20635.json").write_text(json.dumps(rows))
    assert BB.pro_rows(str(tmp_path)) == []


# --------------------------------------------------------------------------- the shipped tables
def test_benchmarks_json_complete():
    d = json.load(open(os.path.join(DOTA, "bench", "benchmarks.json")))
    assert d["band_order"] == BC.BANDS
    for b in BC.BANDS:
        e = d["bands"][b]
        assert e["games"] >= 100, b
        for p in "12345":
            t = e["by_pos"][p]
            for k in ("lh10", "dn10", "xp10", "earned20", "deaths_per10", "fight_participation_pct", "obs_per10",
                      "stacks_per10", "runes_per10", "tower_dmg_per10", "dead_pct", "core1_min"):
                assert t[k]["n"] >= 50, (b, p, k)
            if not b.startswith("pro"):
                assert t["nw10"]["n"] >= 50
        assert b in d["game_length"]
    # real numbers rise with rank: Herald carries hit fewer creeps at 10:00 than Immortal, pros the most
    lh = [d["bands"][b]["by_pos"]["1"]["lh10"]["med"] for b in BC.BANDS]
    assert lh[0] < lh[3] < lh[7] < lh[9]


def test_hero_order_json():
    d = json.load(open(os.path.join(DOTA, "bench", "hero_order.json")))
    hs = d["heroes"]
    assert len(hs) >= 120
    picks = [h["total_picks"] for h in hs]
    assert picks == sorted(picks, reverse=True) and hs[0]["rank"] == 1
    assert all(set(h["pick_rate_pct"]) == {"herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"} for h in hs)
    assert "heroStats" in d["sources"]["picks"]


def test_replay_positions_farm_overrides_prior_when_clear():
    rows = G.extract(match())
    for r in rows:
        if r["hero"].endswith("lion"):
            r["lh10"] = 30          # the 'support' took the off lane's farm
        if r["hero"].endswith("axe"):
            r["lh10"] = 4
    pri = {"npc_dota_hero_axe": {3: 0.9}, "npc_dota_hero_lion": {4: 0.6, 5: 0.4}}
    out = G.replay_positions(rows, pri)
    by = {r["hero"][14:]: out[r["pid"]] for r in rows}
    assert by["lion"] == 3 and by["axe"] == 4


def test_verdict_gap_words():
    r = dict(band="archon", plays_like="herald", band_scores={"herald": 1.4, "archon": 2.0})
    assert "3 bands below" in G.verdict_gap(r) and "far from every band" in G.verdict_gap(r)
    r = dict(band="archon", plays_like="crusader", band_scores={"crusader": 0.5, "archon": 0.55})
    assert "close call" in G.verdict_gap(r)
    assert "on its band" in G.verdict_gap(dict(band="archon", plays_like="archon", band_scores={"archon": 0.3}))
