"""Build app/kuroladder/dota/bench/benchmarks.json and hero_order.json from real game data.

usage: python3 -I bench_build.py benchmarks --ranked PLAYERS.jsonl --games GAMES_DIR --pro PRO_DIR --public-length MACRO.json
       python3 -I bench_build.py hero_order --herostats heroStats.json --ranked PLAYERS.jsonl --pro PRO_DIR

Inputs (see bench/README.md for where each came from):
  PLAYERS.jsonl  per player-game rows from Valve replays of ranked 7.42 games, parsed with gem-dota
                 (/home/claude/team/data/dota-laning/players.jsonl, 928 games: 869 ranked, 59 pro)
  GAMES_DIR      the per-game gem extracts behind those rows (tower damage by minute, runes, team kills)
  PRO_DIR        OpenDota explorer rows of pro league games, patch 7.41/7.42 (fetch_pro.py), league_<id>.json
  MACRO.json     /home/claude/team/findings/dota-macro.json (duration_public: true ranked game length)
"""
import argparse
import ast
import collections
import datetime
import glob
import gzip
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_common import BANDS, BIG_ITEMS, assign_positions, at, core_times  # noqa: E402

# Pro leagues by tier (Liquipedia tiers; OpenDota's own tier field calls nearly every league "professional").
PRO_T1 = {19719: "The International 2026", 20635: "DreamLeague Season 30", 19696: "DreamLeague Season 29",
          20208: "BLAST SLAM IX", 19102: "BLAST SLAM VIII", 19101: "BLAST SLAM VII", 20279: "PGL Wallachia 2026 Season 9",
          19543: "PGL Wallachia 2026 Season 8", 20395: "PARI UNIVERSE by FISSURE", 19785: "Esports World Cup 2026"}
PRO_T2 = {19944: "EPL Masters 2026", 20511: "DreamLeague Division 2 Series 5", 19532: "DreamLeague Division 2 Season 4",
          20359: "DreamLeague Season 30 Qualifiers", 19448: "DreamLeague Season 29 Qualifiers", 20486: "1win Essence III",
          20009: "1win Essence II", 19656: "1win Essence I", 20393: "PARI Universe by FISSURE Closed Qualifiers",
          19699: "Road To EWC 2026 Regional Qualifiers", 19892: "TI 2026 Regional Qualifier Europe",
          19894: "TI 2026 Regional Qualifier Southeast Asia", 19891: "TI 2026 Regional Qualifier South America",
          19575: "ESL challenger China", 20142: "RES Unchained (BLAST VIII qualifier EU)",
          20143: "RES Unchained (BLAST VIII qualifier SEA)", 20144: "RES Unchained (BLAST IX qualifier SEA)",
          20145: "RES Unchained (BLAST IX qualifier EU)", 20169: "BLAST Slam VII China Qualifier"}

MINUTES = (5, 10, 15, 20, 30)
# key items: (purchase key, short name). Timings are minutes of the first purchase; "never" when not bought.
ITEMS = [("blink", "blink"), ("black_king_bar", "bkb"), ("bfury", "bfury"), ("manta", "manta"), ("hand_of_midas", "midas"),
         ("maelstrom", "maelstrom"), ("desolator", "desolator"), ("radiance", "radiance"), ("power_treads", "treads"),
         ("phase_boots", "phase"), ("arcane_boots", "arcane"), ("bottle", "bottle"), ("magic_wand", "wand"),
         ("force_staff", "force"), ("glimmer_cape", "glimmer"), ("guardian_greaves", "greaves"), ("pipe", "pipe"),
         ("mekansm", "mek"), ("aghanims_shard", "shard"), ("ultimate_scepter", "scepter"), ("echo_sabre", "echo"),
         ("armlet", "armlet"), ("vanguard", "vanguard"), ("orchid", "orchid"), ("sange_and_yasha", "sny"), ("kaya_and_sange", "kaya_sange"),
         ("dragon_lance", "dragon_lance"), ("spirit_vessel", "vessel"), ("solar_crest", "solar"), ("harpoon", "harpoon"),
         ("lotus_orb", "lotus"), ("blade_mail", "blademail"), ("crimson_guard", "crimson"), ("aether_lens", "aether"),
         ("cyclone", "euls"), ("witch_blade", "witch_blade"), ("gungir", "gleipnir"), ("mask_of_madness", "mom"),
         ("diffusal_blade", "diffusal"), ("falcon_blade", "falcon"), ("travel_boots", "travels"), ("skadi", "skadi"),
         ("butterfly", "butterfly"), ("satanic", "satanic"), ("greater_crit", "daedalus"), ("assault", "ac")]
ITEM_SHORT = dict(ITEMS)


# --------------------------------------------------------------------------- statistics
def quant(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summ(xs, nd=1):
    """n, p10, p25, med, p75, p90, mean. None dropped."""
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    out = {"n": len(xs)}
    for nm, p in (("p10", .1), ("p25", .25), ("med", .5), ("p75", .75), ("p90", .9)):
        out[nm] = round(quant(xs, p), nd)
    out["mean"] = round(sum(xs) / len(xs), nd)
    return out


def summ_item(xs):
    """First purchase minute among players who bought it, plus the share who did (of players in games long enough)."""
    got = [x for x in xs if x is not None and x != "never"]
    s = summ(got)
    s["bought_pct"] = round(100.0 * len(got) / len(xs)) if xs else None
    s["of"] = len(xs)
    return s


# --------------------------------------------------------------------------- per player-game metric rows
def per10(v, minutes):
    return None if v is None or not minutes else round(10.0 * v / minutes, 3)


def base_metrics(dur_s, k, d, a, team_kills, dead_s, obs, sen, stacks, runes, neutral, tdmg, tdmg_min):
    m = dur_s / 60.0
    r = {"dur_min": round(m, 2), "kills_per10": per10(k, m), "deaths_per10": per10(d, m), "assists_per10": per10(a, m),
         "fight_participation_pct": round(100.0 * (k + a) / team_kills, 1) if team_kills else None,
         "dead_pct": round(100.0 * dead_s / dur_s, 2) if dur_s and dead_s is not None else None,
         "dead_s_per10": per10(dead_s, m),
         "obs_per10": per10(obs, m), "sen_per10": per10(sen, m), "obs_total": obs, "sen_total": sen,
         "stacks_total": stacks, "stacks_per10": per10(stacks, m), "runes_total": runes, "runes_per10": per10(runes, m),
         "neutral_kills_per10": per10(neutral, m), "tower_dmg_per10": per10(tdmg, tdmg_min)}
    return r


def ranked_rows(players_path, games_dir):
    """Rows from the ranked replay sample (and its 59 pro games, tagged by league tier)."""
    games = {}
    for f in glob.glob(os.path.join(games_dir, "*.json.gz")):
        games[int(os.path.basename(f).split(".")[0])] = f
    by_match = collections.defaultdict(list)
    for line in open(players_path):
        r = json.loads(line)
        by_match[r["match"]].append(r)
    out = []
    for mid, rows in by_match.items():
        if mid not in games:
            continue
        g = json.load(gzip.open(games[mid], "rt"))
        P = {p["hero"]: p for p in g["players"]}
        pid_hero = {p["pid"]: p["hero"] for p in g["players"]}
        runes = collections.Counter()
        for sp, rt, outc, pid, end, x, y in g["runes"]:
            if pid in pid_hero and ("picked" in outc or "bottled" in outc):
                runes[pid_hero[pid]] += 1
        team_k = collections.Counter()
        for p in g["players"]:
            team_k[p["team"]] += p["k"] or 0
        medal = rows[0]["medal"]
        if medal == "pro":
            lid = None
            meta = g.get("meta", {})
            name = (meta.get("league") or "").strip()
            band = "pro_t1" if any(name == v for v in PRO_T1.values()) else "pro_t2" if any(name == v.strip() for v in PRO_T2.values()) else None
            if name.startswith("EPL Masters"):
                band = "pro_t2"
            if band is None:
                continue
            band = band + "_replay"      # kept apart: the pro bands themselves come from OpenDota rows
        else:
            band = medal
        dur = g["duration_s"]
        for r in rows:
            p = P[r["hero"]]
            td = p.get("td_t") or []
            row = dict(src="replay", band=band, match=mid, hero=r["hero"], pos=r["pos"], win=r["win"])
            row.update(base_metrics(dur, p["k"] or 0, p["d"] or 0, p["a"] or 0, team_k[p["team"]], p["dead_s"], p["obs"] or 0,
                                    p["sen"] or 0, p["stacks"] or 0, runes[r["hero"]], p["neutral"] or 0,
                                    td[-1] if td else None, len(td) - 1 if td else None))
            for t in MINUTES:
                row["lh%d" % t] = r.get("lh%d" % t)
                row["dn%d" % t] = r.get("dn%d" % t)
                row["nw%d" % t] = r.get("nw%d" % t)
                row["xp%d" % t] = r.get("xp%d" % t)
                row["earned%d" % t] = r.get("earned%d" % t)
            row["tower_dmg_20"] = at(td, 20)
            for t in (10, 20):
                row["obs_%d" % t] = r.get("obs_%d" % t)
                row["sen_%d" % t] = r.get("sen_%d" % t)
                row["stacks_%d" % t] = r.get("stacks_%d" % t)
            # key item timings from the raw purchases (same keys as OpenDota's purchase_log)
            first = {}
            for t, key in p.get("purchases") or []:
                k2 = (key or "").replace("item_", "")
                if k2 and k2 not in first:
                    first[k2] = t
            for key, short in ITEMS:
                row["it_" + short] = round(first[key] / 60.0, 2) if key in first else "never"
            row["core1_min"], row["core2_min"] = core_times([(t, (k or "").replace("item_", "")) for t, k in p.get("purchases") or []])
            out.append(row)
    return out


def _arr(v):
    if v is None:
        return []
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return ast.literal_eval(v)
    return v


def _obj(v):
    if v is None:
        return {}
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return ast.literal_eval(v)
    return v


def pro_rows(pro_dir):
    """Rows from OpenDota explorer pro data. Games with a leaver or under 15 minutes are dropped."""
    by_match = collections.defaultdict(list)
    for f in sorted(glob.glob(os.path.join(pro_dir, "league_*.json"))):
        for r in json.load(open(f)):
            by_match[r["match_id"]].append(r)
    out = []
    for mid, rows in by_match.items():
        lg = rows[0]["leagueid"]
        band = "pro_t1" if lg in PRO_T1 else "pro_t2" if lg in PRO_T2 else None
        if band is None or len(rows) != 10 or any((r.get("leaver_status") or 0) > 1 for r in rows):
            continue
        dur = rows[0]["duration"]
        if dur < 15 * 60:
            continue
        pl = []
        for r in rows:
            r["_team"] = 2 if r["player_slot"] < 128 else 3
            r["_lh"] = _arr(r["lh_t"])
            r["_gold"] = _arr(r["gold_t"])
            pl.append(dict(id=r["player_slot"], team=r["_team"], lane_role=r["lane_role"], lh10=at(r["_lh"], 10),
                           rich10=at(r["_gold"], 10), nw=r["net_worth"]))
        pos = assign_positions(pl)
        team_k = collections.Counter()
        for r in rows:
            team_k[r["_team"]] += r["kills"] or 0
        for r in rows:
            ls = _obj(r["life_state"])
            dead = (ls.get("1", 0) or 0) + (ls.get("2", 0) or 0) if ls else None
            killed = _obj(r["killed"])
            neutral = sum(v for k, v in killed.items() if "neutral" in k) if killed else 0
            row = dict(src="opendota", band=band, match=mid, league=lg, hero_id=r["hero_id"], pos=pos[r["player_slot"]],
                       win=int((r["_team"] == 2) == bool(r["radiant_win"])), patch=r["patch"])
            row.update(base_metrics(dur, r["kills"] or 0, r["deaths"] or 0, r["assists"] or 0, team_k[r["_team"]], dead,
                                    r["obs_placed"] or 0, r["sen_placed"] or 0, r["camps_stacked"] or 0, r["rune_pickups"] or 0,
                                    neutral, r["tower_damage"], dur / 60.0))
            dn, xp = _arr(r["dn_t"]), _arr(r["xp_t"])
            for t in MINUTES:
                row["lh%d" % t] = at(r["_lh"], t)
                row["dn%d" % t] = at(dn, t)
                row["xp%d" % t] = at(xp, t)
                row["earned%d" % t] = at(r["_gold"], t)
                row["nw%d" % t] = None          # OpenDota keeps no net worth by minute
            first, plog = {}, []
            for e in _arr(r["purchase_log"]) or []:
                if isinstance(e, str):
                    e = ast.literal_eval(e)
                plog.append((e["time"], e["key"]))
                if e["key"] not in first:
                    first[e["key"]] = e["time"]
            row["core1_min"], row["core2_min"] = core_times(plog)
            for key, short in ITEMS:
                row["it_" + short] = round(first[key] / 60.0, 2) if key in first else "never"
            out.append(row)
    return out


# --------------------------------------------------------------------------- tables
METRICS_MIN = ["lh", "dn", "nw", "xp", "earned"]
METRICS_GAME = ["kills_per10", "deaths_per10", "assists_per10", "fight_participation_pct", "obs_per10", "sen_per10",
                "obs_total", "sen_total", "stacks_total", "stacks_per10", "runes_total", "runes_per10", "neutral_kills_per10",
                "tower_dmg_per10", "dead_pct", "dead_s_per10"]
ROLE_ITEMS = {1: ["bfury", "manta", "midas", "maelstrom", "bkb", "blink", "treads", "desolator", "radiance", "skadi", "butterfly", "satanic", "daedalus"],
              2: ["bottle", "blink", "bkb", "midas", "maelstrom", "kaya_sange", "euls", "travels", "shard", "scepter", "orchid", "witch_blade", "desolator"],
              3: ["blink", "bkb", "vanguard", "pipe", "crimson", "blademail", "shard", "scepter", "echo", "armlet", "harpoon", "ac"],
              4: ["blink", "force", "glimmer", "shard", "scepter", "aether", "euls", "vessel", "solar", "arcane", "phase", "lotus"],
              5: ["force", "glimmer", "greaves", "mek", "shard", "scepter", "aether", "euls", "solar", "lotus", "arcane", "vessel"]}


PATCH_SENSITIVE = ("xp", "earned", "core", "items")


def table(rows):
    out = {}
    for t in MINUTES:
        live = [r for r in rows if r["dur_min"] >= t]
        for m in METRICS_MIN:
            out["%s%d" % (m, t)] = summ([r.get("%s%d" % (m, t)) for r in live], 0)
    for m in METRICS_GAME:
        out[m] = summ([r.get(m) for r in rows], 2)
    live20 = [r for r in rows if r["dur_min"] >= 20]
    for c in ("core1_min", "core2_min"):
        live = [r for r in rows if r["dur_min"] >= 25]
        out[c] = summ_item([r.get(c) for r in live])
    out["tower_dmg_20"] = summ([r.get("tower_dmg_20") for r in live20], 0)
    for t in (10, 20):
        live = [r for r in rows if r["dur_min"] >= t]
        for m in ("obs", "sen", "stacks"):
            out["%s_%d" % (m, t)] = summ([r.get("%s_%d" % (m, t)) for r in live], 1)
    items = {}
    for short in sorted({s for v in ROLE_ITEMS.values() for s in v}):
        xs = [r.get("it_" + short) for r in rows if r["dur_min"] >= 25 and r.get("it_" + short) is not None]
        s = summ_item(xs)
        if s.get("n", 0) >= 5:
            items[short] = s
    out["items"] = items
    out["win_pct"] = round(100.0 * sum(r["win"] for r in rows) / len(rows)) if rows else None
    return out


def build_benchmarks(a):
    rr = ranked_rows(a.ranked, a.games)
    pr = pro_rows(a.pro)
    rows = rr + pr
    macro = json.load(open(a.public_length))
    bands = {}
    for b in BANDS + ["pro_t1_replay", "pro_t2_replay"]:
        br = [r for r in rows if r["band"] == b]
        if not br:
            continue
        games = sorted({r["match"] for r in br})
        e = {"games": len(games), "player_games": len(br), "source": "replay" if br[0]["src"] == "replay" else "opendota",
             "patches": dict(collections.Counter(r.get("patch", "7.42") for r in br if r["pos"] == 1 and r["win"])),
             "by_pos": {}}
        for p in range(1, 6):
            e["by_pos"][str(p)] = table([r for r in br if r["pos"] == p])
            if b in ("pro_t1", "pro_t2"):
                # XP and gold by minute and item timings moved with 7.42 (pro pos 5 XP at 10:00: 2090 on 7.41,
                # 2690 on 7.42): those come from the 7.42 games only; the rest pools 7.41 and 7.42
                t42 = table([r for r in br if r["pos"] == p and r.get("patch") == "7.42"])
                tab = e["by_pos"][str(p)]
                for k in list(tab):
                    if k.startswith(PATCH_SENSITIVE):
                        tab[k] = t42[k]
                tab["patch_note"] = "xp*, earned*, core*_min and items: 7.42 games only; everything else 7.41 + 7.42"
        durs = {}
        for r in br:
            durs[r["match"]] = r["dur_min"]
        e["game_length_sample"] = summ(list(durs.values()), 1)
        bands[b] = e
    # true game length (public match list) for the ranked bands; pro from all pro games
    length = {}
    dp = macro.get("duration_public", {})
    for b in BANDS:
        if b in dp:
            x = dp[b]
            length[b] = dict(source="OpenDota public_matches, all ranked All Pick games in a 2-day window (dota-macro crawl, 12 Dec 2026)",
                             n=x["minutes"]["n"], p10=x["p10"], p25=x["minutes"]["p25"], med=x["minutes"]["median"],
                             p75=x["minutes"]["p75"], p90=x["p90"], share_pct=x["share"])
        elif b.startswith("pro") and b in bands:
            s = bands[b]["game_length_sample"]
            length[b] = dict(source="OpenDota pro league games (this file's pro sample)", **s)
    imm = bands.get("immortal", {}).get("game_length_sample", {})
    length["immortal"] = dict(source="ESTIMATE: no unbiased Immortal length exists (public_matches has no Immortal tier). "
                              "Divine's true length shifted 1 minute shorter, the trend from Ancient to Divine. Replay sample "
                              "(length-biased, see README) for comparison.", estimate=True,
                              p10=27.5, p25=31.5, med=37.4, p75=44.0, p90=51.8, replay_sample=imm)
    return bands, length, len(rr), len(pr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["benchmarks", "hero_order"])
    ap.add_argument("--ranked")
    ap.add_argument("--games")
    ap.add_argument("--pro")
    ap.add_argument("--public-length")
    ap.add_argument("--herostats")
    ap.add_argument("--herostats-date", default="?")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.what == "hero_order":
        out = hero_order(a)
    else:
        out = benchmarks_doc(a)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, sort_keys=False)
        f.write("\n")
    print("wrote", a.out)


# --------------------------------------------------------------------------- hero order
def hero_order(a):
    hs = json.load(open(a.herostats))
    name_of = {h["id"]: h["name"] for h in hs}
    tot = collections.Counter()
    for h in hs:
        for b in range(1, 9):
            tot[b] += h.get("%d_pick" % b) or 0
    pos_r = collections.defaultdict(collections.Counter)
    for line in open(a.ranked):
        r = json.loads(line)
        if r["medal"] != "pro":
            pos_r[r["hero"]][r["pos"]] += 1
    pos_p = collections.defaultdict(collections.Counter)
    for r in pro_rows(a.pro):
        pos_p[name_of.get(r["hero_id"], str(r["hero_id"]))][r["pos"]] += 1
    names = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"]
    heroes = []
    for h in hs:
        picks = sum(h.get("%d_pick" % b) or 0 for b in range(1, 9))
        e = {"hero": h["name"], "name": h["localized_name"], "id": h["id"], "total_picks": picks,
             "pick_rate_pct": {names[b - 1]: (round(100.0 * 10 * (h.get("%d_pick" % b) or 0) / tot[b], 2) if tot[b] else None)
                               for b in range(1, 9)},
             "picks": {names[b - 1]: h.get("%d_pick" % b) or 0 for b in range(1, 9)},
             "pro_pick": h.get("pro_pick"), "pro_ban": h.get("pro_ban"), "opendota_roles": h.get("roles")}
        for key, c in (("positions_ranked", pos_r[h["name"]]), ("positions_pro", pos_p[h["name"]])):
            n = sum(c.values())
            e[key] = {"n": n, "share_pct": {str(p): round(100.0 * c[p] / n) for p in range(1, 6)} if n else {}}
        allc = pos_r[h["name"]] + pos_p[h["name"]]
        n = sum(allc.values())
        e["common_positions"] = [p for p, v in sorted(allc.items(), key=lambda x: -x[1]) if n and v / n >= 0.15]
        heroes.append(e)
    heroes.sort(key=lambda e: -e["total_picks"])
    for i, e in enumerate(heroes):
        e["rank"] = i + 1
    return {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "sources": {"picks": "OpenDota /api/heroStats (picks in the last ~7 days of public ranked matches by rank bracket 1..8 = "
                                 "Herald..Immortal; fetched %s). 8_pick (Immortal) is 0 for every hero in OpenDota's data, so the "
                                 "ranking is effectively Herald..Divine. pro_pick/pro_ban: OpenDota's pro counts, separate." % a.herostats_date,
                        "pick_rate_pct": "picks in the bracket x 10 / all picks in the bracket = % of that bracket's games with the hero",
                        "positions_ranked": "positions in 869 parsed ranked 7.42 replays (dota-laning crawl, 12 Dec 2026), "
                                            "position rule in tools/bench_common.py; small n per hero, read as a guide",
                        "positions_pro": "positions in the OpenDota pro sample of benchmarks.json (patch 7.41/7.42, tier 1 + tier 2)",
                        "common_positions": "positions with 15%+ of the hero's ranked + pro games, most common first",
                        "opendota_roles": "OpenDota's role tags (not positions)"},
            "patch": "7.42 (picks: current week of public games)", "heroes": heroes}


def benchmarks_doc(a):
    bands, length, n_rr, n_pr = build_benchmarks(a)
    return {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "readme": "app/kuroladder/dota/bench/README.md",
            "band_order": BANDS,
            "bands": bands, "game_length": length, "rows": {"replay": n_rr, "opendota": n_pr}}


if __name__ == "__main__":
    main()
