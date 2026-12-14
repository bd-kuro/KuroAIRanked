"""Grade every bot of a Dota 2 replay against real players of its rating band (bench/benchmarks.json).

usage: python3 grade_replay.py REPLAY.dem [--general general.lua] [--rating R ...] [--bench benchmarks.json]
                                             [--brief] [--json OUT.json]

Ratings, first match wins for each bot:
  --rating npc_dota_hero_x=6200 (or ember_spirit=6200)   one hero
  --rating radiant=935 / dire=1045                       one team
  --rating 2700                                          everybody
  --general FILE    the game's lineup (game/Customize/general.lua): KuroSeats mmr by side and position, KuroSkill by
                    hero, then KuroSkill radiant / dire. Radiant_Heros / Dire_Heros give the positions (listed 1..5).
                    The file is rewritten before every game: it is used only if its heroes are the replay's heroes.
Without a lineup a bot's position comes from the replay (tools/bench_common.py assign_positions, the rule the real
data was sorted by). Bands: Herald..Immortal at the ladder's medal floors, tier-2 pro from 7000, tier-1 pro from 8000
(bench_common.BAND_FLOOR).

Per bot: role, set rating and band, each metric, the band's real middle half (p25-p75) for that position, and a flag:
  ok     inside p25-p75          low / high   between p10 and p25 / p75 and p90
  LOW / HIGH  outside p10-p90     (items: 'never' when most real players of the band buy it, LATE / EARLY likewise)
and a verdict: the band whose real numbers this bot's are closest to ("plays like Archon pos 1"). A team line gives
the mean of its bots. Numbers of a losing team run low at every rank; read the verdict with the score in mind.

Needs gem-dota (on Will's PC it is a user-site install, so run without python's -I, which hides it).
A zstd-compressed replay is decompressed to a temp file first.
"""
import argparse
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_common import BAND_NAME, BANDS, assign_positions, at, band_of, core_times  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BENCH = os.path.join(os.path.dirname(HERE), "bench", "benchmarks.json")
DEFAULT_HEROES = os.path.join(os.path.dirname(HERE), "bench", "hero_order.json")
ITEM_KEYS = {"bfury": "bfury", "manta": "manta", "midas": "hand_of_midas", "maelstrom": "maelstrom", "bkb": "black_king_bar",
             "blink": "blink", "treads": "power_treads", "desolator": "desolator", "radiance": "radiance", "skadi": "skadi",
             "butterfly": "butterfly", "satanic": "satanic", "daedalus": "greater_crit", "bottle": "bottle", "kaya_sange": "kaya_and_sange",
             "euls": "cyclone", "travels": "travel_boots", "shard": "aghanims_shard", "scepter": "ultimate_scepter", "orchid": "orchid",
             "witch_blade": "witch_blade", "vanguard": "vanguard", "pipe": "pipe", "crimson": "crimson_guard", "blademail": "blade_mail",
             "echo": "echo_sabre", "armlet": "armlet", "harpoon": "harpoon", "ac": "assault", "force": "force_staff",
             "glimmer": "glimmer_cape", "aether": "aether_lens", "vessel": "spirit_vessel", "solar": "solar_crest",
             "arcane": "arcane_boots", "phase": "phase_boots", "lotus": "lotus_orb", "greaves": "guardian_greaves", "mek": "mekansm"}

# what gets printed, in order: (key, label)
SHOW = [("lh5", "LH 5"), ("lh10", "LH 10"), ("lh15", "LH 15"), ("lh20", "LH 20"), ("lh30", "LH 30"),
        ("dn5", "DN 5"), ("dn10", "DN 10"), ("dn15", "DN 15"), ("dn20", "DN 20"), ("dn30", "DN 30"),
        ("nw10", "NW 10"), ("nw20", "NW 20"), ("nw30", "NW 30"), ("xp10", "XP 10"), ("xp20", "XP 20"), ("xp30", "XP 30"),
        ("kills_per10", "K/10m"), ("deaths_per10", "D/10m"), ("assists_per10", "A/10m"), ("fight_participation_pct", "fight %"),
        ("obs_per10", "obs/10m"), ("sen_per10", "sen/10m"), ("stacks_per10", "stack/10m"), ("runes_per10", "rune/10m"),
        ("neutral_kills_per10", "camp cr/10m"), ("tower_dmg_per10", "twr dmg/10m"), ("dead_pct", "dead %"),
        ("core1_min", "1st big item"), ("core2_min", "2nd big item")]
# what the "plays like" verdict weighs, by position (metrics whose real values change with rank)
VERDICT = {1: ["lh5", "lh10", "lh15", "lh20", "dn10", "xp10", "earned10", "earned20", "neutral_kills_per10", "deaths_per10", "dead_pct", "core1_min"],
           2: ["lh5", "lh10", "lh15", "lh20", "dn10", "xp10", "earned10", "earned20", "runes_per10", "deaths_per10", "dead_pct", "core1_min"],
           3: ["lh5", "lh10", "lh15", "lh20", "dn10", "xp10", "earned10", "earned20", "deaths_per10", "dead_pct", "tower_dmg_per10", "core1_min"],
           4: ["xp10", "xp20", "earned20", "deaths_per10", "dead_pct", "fight_participation_pct", "obs_per10", "sen_per10", "stacks_per10", "runes_per10"],
           5: ["xp10", "xp20", "earned20", "deaths_per10", "dead_pct", "fight_participation_pct", "obs_per10", "sen_per10", "stacks_per10", "runes_per10"]}


FAR = 1.0        # verdict distance above which no band is a good fit (usually: below Herald's numbers)
CLOSE = 0.15     # verdict distance (in middle halves) under which the set band counts as fitting almost as well


# --------------------------------------------------------------------------- replay -> numbers
def _open(path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"PBDEMS2"):
        return path, None
    import zstandard
    fd, tmp = tempfile.mkstemp(suffix=".dem")
    with open(path, "rb") as f, os.fdopen(fd, "wb") as o:
        zstandard.ZstdDecompressor().copy_stream(f, o)
    return tmp, tmp


def _key(e):
    k = getattr(e, "value_name", None) or getattr(e, "inflictor_name", None) or getattr(e, "target_name", None) or ""
    return k.replace("item_", "")


def per10(v, minutes):
    return None if v is None or not minutes else round(10.0 * v / minutes, 2)


def game_seconds(m):
    """Horn to end. gem's `duration` comes from the match details, which a local bot game's replay gets wrong (727 s for
    a 58.9 minute game, 9141556616); `duration_seconds` is measured from the ticks. Real replays agree on both."""
    d, ds = getattr(m, "duration", None), getattr(m, "duration_seconds", None)
    if ds and (not d or abs(d - ds) > 90):
        return float(ds)
    return float(d or 0)


def _death_entries(m):
    """Final hero deaths from the combat log (illusions and Aegis / reincarnation triggers left out)."""
    out = []
    for e in getattr(m, "combat_log", None) or []:
        if str(getattr(e, "log_type", "")).split(".")[-1].upper() not in ("DEATH", "4"):
            continue
        if not getattr(e, "target_is_hero", False) or getattr(e, "target_is_illusion", False):
            continue
        if getattr(e, "will_reincarnate", False):
            continue
        out.append(e)
    return out


def _kda_from_players(m, board):
    """No combat log on the match object: the per-player streams gem derives from it (kills_log, killed_by,
    total_deaths_t_min), else deaths estimated from the time spent dead (one per 40 s, at least one)."""
    by_hero = {p.hero_name: p for p in m.players}
    k, d, a, src = {}, {}, {}, None
    for p in m.players:
        kb = getattr(p, "killed_by", None)
        td = list(getattr(p, "total_deaths_t_min", None) or [])
        if isinstance(kb, dict) and kb:
            d[p.player_id], src = sum(int(v) for v in kb.values()), "killed_by"
        elif td:
            d[p.player_id], src = int(td[-1]), "deaths_t_min"
        k[p.player_id] = sum(1 for e in (getattr(p, "kills_log", None) or [])
                             if getattr(by_hero.get(getattr(e, "target_name", "")), "team", p.team) != p.team
                             and getattr(e, "target_is_hero", True) and not getattr(e, "will_reincarnate", False))
        a[p.player_id] = 0
    if src is None:
        dead = {p.player_id: getattr(p, "life_state_dead", 0) or 0 for p in m.players}
        if not any(v > 0 for v in dead.values()):
            return board, "none"
        d = {pid: (max(1, int(round(v / 40.0))) if v > 0 else 0) for pid, v in dead.items()}
        src = "time_dead_estimate"
    for p in m.players:
        d.setdefault(p.player_id, 0)
    return {p.player_id: (k[p.player_id], d[p.player_id], a[p.player_id]) for p in m.players}, src


def kda_of(m):
    """Kills, deaths and assists per player id, and where they came from.

    A local bot game's replay carries no scoreboard in its match details, so gem reports 0/0/0 for every hero (E2, L4).
    When every player reads 0/0/0 but the replay shows deaths (DEATH entries in the combat log, or time spent dead),
    they are counted from the combat log: a death for the hero that died, a kill for the hero (or the hero whose summon
    or illusion it was) that landed it, an assist for every other player the log names. Returns
    ({pid: (k, d, a)}, "scoreboard" | "combat_log" | "none")."""
    board = {p.player_id: (p.kills or 0, p.deaths or 0, p.assists or 0) for p in m.players}
    if any(sum(v) > 0 for v in board.values()):
        return board, "scoreboard"
    deaths = _death_entries(m)
    if not deaths:
        return _kda_from_players(m, board)
    by_hero = {p.hero_name: p for p in m.players}
    team_of = {p.player_id: p.team for p in m.players}
    k, d, a = ({p.player_id: 0 for p in m.players} for _ in range(3))
    for e in deaths:
        victim = by_hero.get(getattr(e, "target_name", ""))
        if victim is None:
            continue
        d[victim.player_id] += 1
        killer = None
        for name in (getattr(e, "damage_source_name", ""), getattr(e, "attacker_name", "")):
            p = by_hero.get(name)
            if p is not None and p.team != victim.team:
                killer = p
                break
        if killer is not None:
            k[killer.player_id] += 1
        for pid in getattr(e, "assist_players", None) or ():
            if pid in a and (killer is None or pid != killer.player_id) and team_of[pid] != victim.team:
                a[pid] += 1
    return {pid: (k[pid], d[pid], a[pid]) for pid in d}, "combat_log"


def extract(m):
    """Per player metrics from a parsed match (gem ParsedMatch or any object with the same attributes).
    The same definitions as benchmarks.json (checked equal to OpenDota's on 54 pro games, see bench/README.md)."""
    dur = game_seconds(m)
    mins = dur / 60.0
    runes = {}
    for r in getattr(m, "runes", None) or []:
        outc = str(getattr(r, "outcome", ""))
        if getattr(r, "player_id", None) is not None and ("picked" in outc or "bottled" in outc):
            runes[r.player_id] = runes.get(r.player_id, 0) + 1
    kda, kda_from = kda_of(m)
    team_k = {}
    for p in m.players:
        team_k[p.team] = team_k.get(p.team, 0) + kda[p.player_id][0]
    out = []
    for p in m.players:
        lh, dn, nw, xp, ea = (list(getattr(p, a, None) or []) for a in
                              ("lh_t_min", "dn_t_min", "net_worth_t_min", "xp_t_min", "total_earned_gold_t_min"))
        k, d, a = kda[p.player_id]
        purchases = [(getattr(e, "game_time_s", None), _key(e)) for e in (getattr(p, "purchase_log", None) or [])]
        first = {}
        for t, key in purchases:
            if key and t is not None and key not in first:
                first[key] = t
        c1, c2 = core_times(purchases)
        r = dict(pid=p.player_id, hero=p.hero_name, team=p.team, lane_role=getattr(p, "lane_role", 0), nw=p.net_worth or 0,
                 k=k, d=d, a=a, kda_from=kda_from, dur_min=round(mins, 2),
                 kills_per10=per10(k, mins), deaths_per10=per10(d, mins), assists_per10=per10(a, mins),
                 fight_participation_pct=round(100.0 * (k + a) / team_k[p.team], 1) if team_k.get(p.team) else None,
                 obs_per10=per10(p.obs_placed or 0, mins), sen_per10=per10(p.sen_placed or 0, mins),
                 stacks_per10=per10(p.camps_stacked or 0, mins), runes_per10=per10(runes.get(p.player_id, 0), mins),
                 neutral_kills_per10=per10(p.neutral_kills or 0, mins), tower_dmg_per10=per10(p.tower_damage or 0, mins),
                 dead_pct=round(100.0 * (p.life_state_dead or 0) / dur, 2) if dur else None,
                 core1_min=c1, core2_min=c2,
                 items={short: (round(first[key] / 60.0, 2) if key in first else "never") for short, key in ITEM_KEYS.items()})
        for t in (5, 10, 15, 20, 30):
            r["lh%d" % t], r["dn%d" % t], r["nw%d" % t] = at(lh, t), at(dn, t), at(nw, t)
            r["xp%d" % t], r["earned%d" % t] = at(xp, t), at(ea, t)
        out.append(r)
    return out


def hero_priors(path=DEFAULT_HEROES):
    """{hero: {pos: share}} from hero_order.json (ranked replays + pro games), or {} if the file is missing."""
    try:
        d = json.load(open(path))
    except (OSError, ValueError):
        return {}
    out = {}
    for h in d.get("heroes", []):
        c = {}
        for key in ("positions_ranked", "positions_pro"):
            x = h.get(key) or {}
            for p, v in (x.get("share_pct") or {}).items():
                c[int(p)] = c.get(int(p), 0) + v * x.get("n", 0)
        tot = sum(c.values())
        if tot:
            out[h["hero"]] = {p: v / tot for p, v in c.items()}
    return out


def replay_positions(players, priors=None):
    """Positions of a bot game without its lineup. Bots lane by position (1 and 5 safe lane, 2 mid, 3 and 4 off lane), so
    the lane is read from the replay; inside a lane pair the hero's usual position decides (a bot's farm says little
    about its role), then last hits at 10:00. Any other lane pattern: the real-data rule (bench_common)."""
    priors = priors or {}
    base = assign_positions([dict(id=r["pid"], team=r["team"], lane_role=r["lane_role"], lh10=r["lh10"], rich10=r["nw10"],
                                  nw=r["nw"]) for r in players])
    out = dict(base)
    for team in (2, 3):
        ps = [r for r in players if r["team"] == team]
        lr = sorted(r["lane_role"] for r in ps)
        if lr != [1, 1, 2, 3, 3]:
            continue
        for role, (hi, lo) in ((1, (1, 5)), (3, (3, 4))):
            a, b = [r for r in ps if r["lane_role"] == role]
            pa, pb = priors.get(a["hero"], {}), priors.get(b["hero"], {})
            keep = pa.get(hi, 0) + pb.get(lo, 0)
            swap = pa.get(lo, 0) + pb.get(hi, 0)
            la, lb = a["lh10"] or 0, b["lh10"] or 0
            if abs(keep - swap) < 0.05 or (max(la, lb) >= 15 and max(la, lb) >= 3 * (min(la, lb) + 1)):
                # no prior either way, or one of the two clearly took the lane's farm
                first = a if la >= lb else b
            else:
                first = a if keep > swap else b
            other = b if first is a else a
            out[first["pid"]], out[other["pid"]] = hi, lo
        out[[r for r in ps if r["lane_role"] == 2][0]["pid"]] = 2
    for r in players:
        r["pos_replay"] = out[r["pid"]]
    return out


# --------------------------------------------------------------------------- ratings and positions
def parse_general(text):
    """{'skill': {key: mmr}, 'seats': {'radiant': {pos: mmr}, 'dire': {...}}, 'heroes': {'radiant': [...], 'dire': [...]}}"""
    text = re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S)
    text = re.sub(r"--[^\n]*", "", text)
    out = {"skill": {}, "seats": {"radiant": {}, "dire": {}}, "heroes": {}}
    m = re.search(r"Customize\.KuroSkill\s*=\s*\{(.*?)\n\}", text, re.S)
    if m:
        for k, v in re.findall(r"\[\s*'([^']+)'\s*\]\s*=\s*(-?\d+)", m.group(1)):
            out["skill"][k] = int(v)
    m = re.search(r"Customize\.KuroSeats\s*=\s*\{(.*?)\n\}", text, re.S)
    if m:
        for side in ("radiant", "dire"):
            s = re.search(side + r"\s*=\s*\{(.*?)\n\s*\}", m.group(1), re.S)
            if s:
                for pos, body in re.findall(r"\[(\d)\]\s*=\s*\{([^}]*)\}", s.group(1)):
                    mm = re.search(r"mmr\s*=\s*(-?\d+)", body)
                    if mm:
                        out["seats"][side][int(pos)] = int(mm.group(1))
    for side, key in (("radiant", "Radiant_Heros"), ("dire", "Dire_Heros")):
        m = re.search(r"Customize\.%s\s*=\s*\{(.*?)\}" % key, text, re.S)
        if m:
            out["heroes"][side] = re.findall(r"'([^']+)'", m.group(1))
    return out


def parse_cli(ratings):
    out = {"all": None, "team": {}, "hero": {}}
    for r in ratings or []:
        for part in r.split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                out["all"] = int(part)
                continue
            k, v = part.split("=", 1)
            k = k.strip().lower()
            if k in ("radiant", "dire"):
                out["team"][k] = int(v)
            else:
                out["hero"][k if k.startswith("npc_dota_hero_") else "npc_dota_hero_" + k] = int(v)
    return out


def resolve(players, general=None, cli=None):
    """Sets r['pos'], r['mmr'], r['rating_from'] for each player row. Returns a note on what was used."""
    note = []
    use_g = None
    if general:
        hs = set(general["heroes"].get("radiant", []) + general["heroes"].get("dire", [])) | set(
            k for k in general["skill"] if k.startswith("npc_dota_hero_"))
        if {r["hero"] for r in players} <= hs:
            use_g = general
            note.append("lineup from general.lua")
        else:
            note.append("general.lua is for another game (heroes differ): not used")
    for r in players:
        side = "radiant" if r["team"] == 2 else "dire"
        r["pos"] = r["pos_replay"]
        r["pos_from"] = "replay"
        if use_g:
            lst = use_g["heroes"].get(side, [])
            if r["hero"] in lst and lst.index(r["hero"]) < 5:
                r["pos"] = lst.index(r["hero"]) + 1
                r["pos_from"] = "lineup"
        mmr, src = None, None
        if cli:
            if r["hero"] in cli["hero"]:
                mmr, src = cli["hero"][r["hero"]], "cli hero"
            elif side in cli["team"]:
                mmr, src = cli["team"][side], "cli team"
            elif cli["all"] is not None:
                mmr, src = cli["all"], "cli"
        if mmr is None and use_g:
            if r["pos_from"] == "lineup" and r["pos"] in use_g["seats"].get(side, {}):
                mmr, src = use_g["seats"][side][r["pos"]], "seat"
            elif r["hero"] in use_g["skill"]:
                mmr, src = use_g["skill"][r["hero"]], "KuroSkill hero"
            elif side in use_g["skill"]:
                mmr, src = use_g["skill"][side], "KuroSkill team"
        r["mmr"], r["rating_from"] = mmr, src
    return "; ".join(note)


# --------------------------------------------------------------------------- grading
def flag(x, s, lower_is_earlier=False):
    """ok / low / high / LOW / HIGH for value x against a summary {p10,p25,med,p75,p90}."""
    if x is None or not s or s.get("n", 0) < 5:
        return None
    if x < s["p10"]:
        return "LOW"
    if x < s["p25"]:
        return "low"
    if x > s["p90"]:
        return "HIGH"
    if x > s["p75"]:
        return "high"
    return "ok"


def flag_item(x, s):
    """x: minute or 'never'. s: item summary with bought_pct."""
    if not s or s.get("of", 0) < 10:
        return None
    if x == "never":
        return "never" if (s.get("bought_pct") or 0) >= 50 else "ok"
    if s.get("n", 0) < 5:
        return None
    if x > s["p90"]:
        return "LATE"
    if x > s["p75"]:
        return "late"
    if x < s["p10"]:
        return "EARLY"
    if x < s["p25"]:
        return "early"
    return "ok"


def _table(bench, band, pos):
    b = bench["bands"].get(band)
    return b["by_pos"][str(pos)] if b else None


def distance(r, tab, keys):
    """Mean distance of a bot's numbers from a band's medians, in units of that band's middle half."""
    ds = []
    for k in keys:
        s = tab.get(k)
        x = r.get(k)
        if x is None or not s or s.get("n", 0) < 10:
            continue
        if k in ("core1_min", "core2_min"):
            if x == "never":
                x = r["dur_min"] + 5            # never bought: later than the game lasted
            if s.get("med") is None:
                continue
        iqr = max((s["p75"] - s["p25"]), 1e-6, abs(s["med"]) * 0.05)
        ds.append(min(abs(x - s["med"]) / iqr, 4.0))
    return sum(ds) / len(ds) if len(ds) >= 3 else None


def plays_like(r, bench):
    best = None
    scores = {}
    for b in BANDS:
        tab = _table(bench, b, r["pos"])
        if not tab:
            continue
        d = distance(r, tab, VERDICT[r["pos"]])
        if d is None:
            continue
        scores[b] = round(d, 2)
        if best is None or d < scores[best]:
            best = b
    return best, scores


def grade(players, bench):
    for r in players:
        r["band"] = band_of(r["mmr"]) if r["mmr"] is not None else None
        tab = _table(bench, r["band"], r["pos"]) if r["band"] else None
        rows = []
        for key, label in SHOW:
            x = r.get(key)
            s = tab.get(key) if tab else None
            if key.startswith("nw") and (not s or s.get("n", 0) == 0):
                # pro bands: OpenDota keeps no net worth by minute; compare gold earned instead
                key2 = "earned" + key[2:]
                x, s, label = r.get(key2), tab.get(key2) if tab else None, "gold earned " + key[2:]
            if x is None and key[-2:].isdigit():
                continue
            if key in ("core1_min", "core2_min"):
                f = flag_item(x, s)
            else:
                f = flag(x, s)
            rows.append(dict(key=key, label=label, value=x, p25=s.get("p25") if s else None, p75=s.get("p75") if s else None,
                             med=s.get("med") if s else None, flag=f))
        if tab:
            for short, s in sorted(tab.get("items", {}).items()):
                if (s.get("bought_pct") or 0) >= 40 and r["dur_min"] >= 25:
                    x = r["items"].get(short)
                    if x is None:
                        continue
                    rows.append(dict(key="it_" + short, label=short, value=x, p25=s.get("p25"), p75=s.get("p75"), med=s.get("med"),
                                     flag=flag_item(x, s), bought_pct=s.get("bought_pct")))
        r["grades"] = rows
        r["plays_like"], r["band_scores"] = plays_like(r, bench)
    return players


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, str):
        return v
    if abs(v) >= 100 or float(v).is_integer():
        return "%d" % round(v)
    return "%.1f" % v


def band_label(b):
    return BAND_NAME.get(b, b or "?")


def report(players, meta, brief=False):
    L = []
    L.append("Match %s  %.1f min  %s win  %s-%s  (%s)" % (meta.get("match_id") or "?", meta["dur_min"],
                                                          meta.get("winner") or "?", meta.get("rad_score"), meta.get("dire_score"),
                                                          meta.get("note") or "ratings from the command line"))
    L.append("value [real p25-p75 of the set band and position]; no flag = pass; low/high = outside the middle half, "
             "LOW/HIGH = outside p10-p90; * = position read from the replay")
    src = players[0].get("kda_from") if players else None
    if src not in (None, "scoreboard"):
        L.append("K/D/A: the replay has no scoreboard; counted from %s" % {
            "combat_log": "the combat log's hero deaths", "killed_by": "each hero's killers and kill log",
            "deaths_t_min": "the death count per minute and kill logs",
            "time_dead_estimate": "time spent dead (an estimate: one death per 40 s dead; kills and assists unknown)",
            "none": "nothing (no deaths in the replay)"}.get(src, src))
    for team, side in ((2, "RADIANT"), (3, "DIRE")):
        ps = sorted([r for r in players if r["team"] == team], key=lambda r: r["pos"])
        idx = [BANDS.index(r["plays_like"]) for r in ps if r["plays_like"]]
        tl = band_label(BANDS[int(round(sum(idx) / len(idx)))]) if idx else "?"
        mm = [r["mmr"] for r in ps if r["mmr"] is not None]
        ts = band_label(band_of(sum(mm) / len(mm))) if mm else "?"
        L.append("")
        L.append("%s  set %s (mean %s)  ->  plays like %s (mean of its bots)" % (side, ts, int(sum(mm) / len(mm)) if mm else "?", tl))
        for r in ps:
            L.append("  pos %d %-18s %s/%s/%s  set %s %s  ->  plays like %s pos %d%s" % (
                r["pos"], r["hero"].replace("npc_dota_hero_", "") + ("" if r["pos_from"] == "lineup" else "*"),
                r["k"], r["d"], r["a"], r["mmr"] if r["mmr"] is not None else "?", band_label(r["band"]),
                band_label(r["plays_like"]), r["pos"], verdict_gap(r)))
            cells = []
            for g in r["grades"]:
                if brief and g["flag"] in (None, "ok"):
                    continue
                rng = "%s-%s" % (_fmt(g["p25"]), _fmt(g["p75"])) if g["p25"] is not None else "n/a"
                cells.append("%s %s [%s]%s" % (g["label"], _fmt(g["value"]), rng, "" if g["flag"] in (None, "ok") else " " + g["flag"]))
            for i in range(0, len(cells), 4):
                L.append("      " + " | ".join(cells[i:i + 4]))
    return "\n".join(L)


def verdict_gap(r):
    if not r["band"] or not r["plays_like"]:
        return ""
    d = BANDS.index(r["plays_like"]) - BANDS.index(r["band"])
    sc = r.get("band_scores") or {}
    if d == 0:
        return "  (on its band%s)" % ("; far from every band" if sc.get(r["plays_like"], 0) > FAR else "")
    close = r["band"] in sc and sc[r["band"]] - sc[r["plays_like"]] < CLOSE
    far = sc.get(r["plays_like"], 0) > FAR
    return "  (%d band%s %s%s%s)" % (abs(d), "" if abs(d) == 1 else "s", "above" if d > 0 else "below",
                                     "; close call, its own band fits almost as well" if close else "",
                                     "; far from every band" if far else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("replay")
    ap.add_argument("--general")
    ap.add_argument("--rating", action="append")
    ap.add_argument("--bench", default=DEFAULT_BENCH)
    ap.add_argument("--brief", action="store_true", help="only flagged metrics")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    import gem
    bench = json.load(open(a.bench))
    real, tmp = _open(a.replay)
    try:
        m = gem.parse(real)
    finally:
        if tmp:
            os.remove(tmp)
    players = extract(m)
    replay_positions(players, hero_priors())
    general = parse_general(open(a.general, encoding="utf-8", errors="replace").read()) if a.general else None
    note = resolve(players, general, parse_cli(a.rating))
    if any(r["mmr"] is None for r in players):
        print("warning: no rating for %s (give --rating or --general); graded as Archon" %
              ", ".join(r["hero"] for r in players if r["mmr"] is None), file=sys.stderr)
        for r in players:
            if r["mmr"] is None:
                r["mmr"], r["rating_from"] = 2310, "default"
    grade(players, bench)
    meta = dict(match_id=getattr(m, "match_id", None), dur_min=game_seconds(m) / 60.0,
                winner="Radiant" if m.radiant_win else ("Dire" if m.radiant_win is not None else None),
                rad_score=getattr(m, "radiant_score", None), dire_score=getattr(m, "dire_score", None), note=note)
    print(report(players, meta, a.brief))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(dict(meta=meta, players=players), f, indent=1, default=str)


if __name__ == "__main__":
    main()
