"""Shared constants, league math, rating math and the database."""

import json
import math
import os
import re
import sqlite3
import threading
import time

from .brand import NAME as APP_NAME, SLUG as DATA_SLUG, OLD_SLUG

VERSION = "2.0.1.4"

# --------------------------------------------------------------------------- leagues
# Your rank IS your MMR: cross a line and the league changes right away, up or down.
# The lines are the Korean server's (Blizzard's 1v1 league MMR ranges, 2022 season 3, the last
# season the numbers were published for every region). Korea's lines sit 200-450 MMR above the
# Americas' and Europe's, so a league here is a little harder to reach than at home. MMR itself
# still means the same thing: the bots were tuned on NA/EU players, and "3000" plays like 3000.
LEAGUES = [
    ("bronze", "Bronze", 0, 2080),
    ("silver", "Silver", 2080, 2600),
    ("gold", "Gold", 2600, 2960),
    ("platinum", "Platinum", 2960, 3400),
    ("diamond", "Diamond", 3400, 4680),
    ("masters", "Masters", 4680, 99999),
]
# ---- leagues are the fixed lines above (same rule as the service: linesFrom). Grandmaster is not a
# line: it is always the top 50 of the ladder (everyone ranked while fewer than 50 are), even if some
# of them are below Masters yet. LEAGUES is kept up to date in place by set_lines().
DEFAULT_LINES = [1323, 2080, 2600, 2960, 3400, 4680, 5437]     # Bronze floor, Silver, Gold, Platinum, Diamond, Masters, Masters 1 top
GM_SIZE = 50
LINES_MIN_PLAYERS = 20
PRO_MIN_LADDER = 300          # the pro circuit starts once this many players are ranked
_L = dict(lines=list(DEFAULT_LINES), gm_n=0, gm_cut=None, n=0, offset=0.0, gm_ids=None)
_GM_IDS = None


def _jsround(x: float) -> int:
    return int(math.floor(x + 0.5))


def lines_from(mmrs_desc) -> dict:
    """League lines for a ladder, given every ranked MMR sorted best first."""
    n = len(mmrs_desc)
    # Grandmaster: the top 50, and only players who have reached the Masters line
    gm_n = 0
    while gm_n < GM_SIZE and gm_n < n and mmrs_desc[gm_n] >= DEFAULT_LINES[5]:
        gm_n += 1
    return dict(lines=list(DEFAULT_LINES), gm_n=gm_n, gm_cut=_jsround(mmrs_desc[gm_n - 1] * 10) / 10.0 if gm_n else None, n=n)


def set_lines(d):
    """Use these league lines from now on (from the shared ladder, or worked out for the private one)."""
    if not d or not isinstance(d.get("lines"), (list, tuple)) or len(d["lines"]) != 7:
        return
    _L.update(lines=[float(v) for v in d["lines"]], gm_n=int(d.get("gm_n") or 0), gm_cut=d.get("gm_cut"), n=int(d.get("n") or 0),
              offset=float(d.get("offset") or 0.0))
    global _GM_IDS
    ids = d.get("gm_ids")
    _L["gm_ids"] = [int(i) for i in ids] if isinstance(ids, (list, tuple)) else None        # a list: lines() goes out as JSON
    _GM_IDS = frozenset(_L["gm_ids"]) if _L["gm_ids"] is not None else None
    ln = _L["lines"]
    for i, (key, name, _, _) in enumerate(list(LEAGUES)):
        LEAGUES[i] = (key, name, 0 if i == 0 else ln[i], ln[i + 1] if i < 5 else 99999)


def lines() -> dict:
    ids = _L["gm_ids"]
    return dict(_L, lines=list(_L["lines"]), gm_ids=None if ids is None else list(ids))


def is_gm(rank, who=None) -> bool:
    """Grandmaster is the top 50 of the ladder, counting only players at or above the Masters line. On the shared
    ladder it has members, drawn once a day (and a person has to keep playing to stay): there, who (a bot's id, or
    minus a player's id) is a Grandmaster exactly when the day's list has them."""
    if _GM_IDS is not None and who is not None:
        return int(who) in _GM_IDS
    return bool(rank) and rank <= _L["gm_n"]


def sr_offset() -> float:
    """Average of (MMR - skill rating) over ranked bots: turns a skill rating into "about what MMR"."""
    return _L["offset"]


REGIONS = ["NA", "EU", "KR", "CN"]
REGION_NAMES = {"NA": "Americas", "EU": "Europe", "KR": "Korea", "CN": "China"}


def region_of_tz(tz) -> str:
    """Which server a bot plays on, from the hours it keeps."""
    tz = int(tz or 0)
    return "NA" if tz <= -3 else "EU" if tz <= 4 else "CN" if tz <= 8 else "KR"


LEAGUE_ORDER = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"]
LEAGUE_NAMES = {k: n for k, n, _, _ in LEAGUES}
LEAGUE_NAMES["grandmaster"] = "Grandmaster"

# Starting ladder: 1000 bots. GM is the smallest league; the top tapers Diamond > Masters > GM.
POPULATION = [
    ("bronze", 76, 1050, 1700),
    ("silver", 180, 1700, 2300),
    ("gold", 228, 2300, 2800),
    ("platinum", 209, 2800, 3300),
    ("diamond", 171, 3300, 4400),
    ("masters", 86, 4400, 5350),
    ("grandmaster", 50, 5350, 6750),
]

PRETTY_MAPS = {"LeyLines": "Ley Lines", "LastFantasy": "Last Fantasy", "AbyssalReef": "Abyssal Reef",
               "GoldenAura": "Golden Aura", "HardLead": "Hard Lead", "SiteDelta": "Site Delta"}


def map_display_name(key: str) -> str:
    """'LeyLinesAIE_v3' -> 'Ley Lines', 'Equilibrium513AIE' -> 'Equilibrium', 'PylonLE' -> 'Pylon'."""
    base = re.sub(r"(_v\d+)$", "", key)
    base = re.sub(r"(AIE|LE)$", "", base)
    base = re.sub(r"(\d{3}(V\d)?)$", "", base)
    return PRETTY_MAPS.get(base) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base) or key


def scan_maps():
    """Every .SC2Map in the app's maps folder is in the pool. Drop more in to add them."""
    folder = os.path.join(os.environ.get("KL_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "maps")
    try:
        found = sorted(f[:-7] for f in os.listdir(folder) if f.lower().endswith(".sc2map"))
    except OSError:
        found = []
    return found or ["PersephoneLE", "PylonLE", "TorchesLE"]


MAPS = scan_maps()
MAP_NAMES = {m: map_display_name(m) for m in MAPS}
RACES = ["terran", "zerg", "protoss"]
RACE_LETTER = {"terran": "T", "zerg": "Z", "protoss": "P", "random": "R"}

PLACEMENTS = 5
RATING_SCALE = 600.0      # 200 MMR better = about 68% to win, 400 = about 82%
K_BASE = 44.0             # an even game moves about 22 MMR
START_MMR = 2600.0        # every account starts here, hidden, until placements are done


# Acts and episodes (as in Valorant). An act is one calendar month; three acts make an episode. A new
# act is a soft reset: everyone's MMR is pulled a quarter of the way back to the starting line and the
# five placement games are worth a third as much. A new episode is a hard reset: everyone is back on
# the starting MMR with full-size placements. What a bot has learned is never reset.
ACTS_PER_EPISODE = 3
SOFT_PULL = 0.25
SOFT_PLACEMENT = 1.0 / 3.0


def hard_act(season_no) -> bool:
    """True for the first act of an episode (acts are counted from 0)."""
    return int(season_no or 0) % ACTS_PER_EPISODE == 0


def episode_act(season_no):
    """(episode, act), both counted from 1."""
    n = int(season_no or 0)
    return n // ACTS_PER_EPISODE + 1, n % ACTS_PER_EPISODE + 1


def provisional_k(games_this_season: int, season_no: int = 0) -> float:
    """How far one game moves a rating. After a hard reset ratings swing hard and settle over ~40
    games; in the other acts the early swing is much smaller because most of the MMR carries over."""
    boost = 3.5 if hard_act(season_no) else 1.0
    return K_BASE * (1.0 + boost * math.exp(-games_this_season / 12.0))


def league_of(mmr: float, gm: bool = False):
    """(league key, tier 1-3 or 0 for GM) for an MMR. gm=True when this entry is in the top 50.
    Grandmaster needs the Masters line as well: a top-50 entry under it is in the league its MMR says."""
    ln = _L["lines"]
    if gm and mmr >= ln[5]:
        return "grandmaster", 0
    for i in range(6):
        lo, hi = ln[i], ln[i + 1]
        if mmr < ln[i + 1] or i == 5:
            pos = (mmr - lo) / ((hi - lo) / 3.0)
            return LEAGUES[i][0], 3 if pos < 1 else (2 if pos < 2 else 1)


def gm_below_masters(mmr: float, gm: bool) -> bool:
    """Always False now: nobody under the Masters line counts as a Grandmaster (see league_of). Kept for callers."""
    return False


def league_label(mmr: float, gm: bool = False) -> str:
    """"Diamond 1" or "Grandmaster". A top-50 entry under the Masters line is plain "Diamond 1": the
    "(GM) Diamond 1" label is gone (14 Dec 2026)."""
    key, tier = league_of(mmr, gm)
    return LEAGUE_NAMES[key] + (f" {tier}" if tier else "")


LEVEL_MAX = 100


def level_of(xp) -> dict:
    """Level from XP, the same curve as the shared ladder: 400 XP for level 2, then 100 more each level."""
    level, left = 1, max(0, int(xp or 0))
    while level < LEVEL_MAX and left >= 400 + 100 * (level - 1):
        left -= 400 + 100 * (level - 1)
        level += 1
    return dict(level=level, into=0 if level >= LEVEL_MAX else left, need=400 + 100 * (level - 1))


def progress_view(prog) -> dict:
    """What the profile shows of a player's progress record (XP, levels, achievements, title, act badges)."""
    prog = prog or {}
    races = {r: level_of((prog.get("rx") or {}).get(r, 0)) for r in ("terran", "zerg", "protoss")}
    return dict(xp=int(prog.get("xp") or 0), account=level_of(prog.get("xp")), races=races, achievements=prog.get("ach") or {},
                title=prog.get("title"), acts=prog.get("acts") or {}, champ=prog.get("champ") or {}, pro=prog.get("pro") or {}, games=int(prog.get("g") or 0), wins=int(prog.get("w") or 0))


def expected(ra: float, rb: float) -> float:
    return 1.0 / (1.0 + 10 ** (-(ra - rb) / RATING_SCALE))


def k_factor(games_this_season: int, placement: bool = False, season_no: int = 0) -> float:
    """How far one of YOUR games moves you after placements: exactly the same as a bot's
    (provisional_k), so nobody on the ladder gains or loses faster than you do."""
    return provisional_k(games_this_season, season_no)


def rating_delta(r_me: float, r_opp: float, won: float, k: float) -> float:
    return k * (won - expected(r_me, r_opp))


# ---- how YOUR MMR moves (the shared ladder's service has the same rules: humanDelta in index.js)
PLACEMENT_MIN, PLACEMENT_MAX = 300.0, 500.0     # a placement game: 400 against an equal opponent, never under 300
MIN_NEAR = 50.0           # every game moves you at least this much when the opponent is within two ranks
MIN_FAR = 25.0            # ...and at least this much when they are further away


def tier_index(mmr: float) -> int:
    """Ranks counted from the bottom: Bronze 3 = 0, Bronze 2 = 1 ... Masters 1 = 17, then on up."""
    ln = _L["lines"]
    for i in range(6):
        lo, hi = ln[i], ln[i + 1]
        if mmr < hi:
            return i * 3 + int(clamp(math.floor((mmr - lo) / ((hi - lo) / 3.0)), 0, 2))
    # above Masters 1 the steps carry on at the same width, so "two ranks apart" still means something up there
    return 18 + int(math.floor((mmr - ln[6]) / ((ln[6] - ln[5]) / 3.0)))


def streak_mult(run: int) -> float:
    """Third game in a row the same way counts 15% more, then 30%, 45%, and 60% from the sixth on."""
    return min(1.6, 1.0 + 0.15 * (run - 2)) if run >= 3 else 1.0


# ---- a bot's hidden skill rating: how well it plays right now. MMR is only the visible number and
# never feeds back into this. The shared ladder's service has the same rules (strength in index.js).
#  1. A bot better than the common starting level begins there and unlocks the rest by playing: a
#     third after 120 games, two thirds after 330, nine tenths after 700 (an act or two for most).
#     About one bot in fifty is a prodigy and gets there four times faster. Resets never undo it.
#  2. Learning is not a straight line: every 50 to 160 games (its own rhythm) a bot starts reworking
#     something and plays worse for a while, 40 to 280 MMR at the bottom, before coming out ahead.
#  3. Now and then a bot has a bad week (more often if it tilts easily), once in a while a hot one.
# All of it is worked out from the bot's id, games played and the clock, so nothing is stored.
UNLOCK_GAMES = 300.0
BOT_MMR_MAX = 7400.0      # no bot ranks above the very best real players (about 7,000 to 7,400)
WEEK = 604800.0
CLOCK = None              # the private ladder sets this while it replays time that has passed


def mix(a: int, b: int) -> float:
    """A repeatable number in [0, 1) for a pair of integers (identical to mix() in the service)."""
    x = ((int(a) * 0x9E3779B1) ^ (int(b) * 0x85EBCA6B)) & 0xFFFFFFFF
    x ^= x >> 16
    x = (x * 0x7FEB352D) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 0x846CA68B) & 0xFFFFFFFF
    x ^= x >> 16
    return x / 4294967296.0


def prodigy(bot_id) -> bool:
    return mix(bot_id, 7) < 0.02


def learning_dip(bot_id, games: int) -> float:
    """How far below its level a bot plays right now because it is reworking something."""
    games = int(games)
    length = int(50 + 110 * mix(bot_id, 1))                 # this bot's cycle, in games
    cycle, pos = games // length, (games % length) / length
    share = 0.2 + 0.25 * mix(bot_id, 2)                     # how much of a cycle is spent reworking
    if pos >= share or mix(bot_id, 200 + cycle) < 0.15 + 0.4 * mix(bot_id, 5):      # some cycles go clean
        return 0.0
    depth = (60 + 140 * mix(bot_id, 3)) * (0.6 + 0.8 * mix(bot_id, 100 + cycle))
    return depth * math.sin(math.pi * pos / share)


def week_swing(bot_id, tilt: float, t: float) -> float:
    """A bad week (negative) or a hot one (positive); zero most weeks."""
    w = t / WEEK + mix(bot_id, 4)                           # everyone's week turns over at a different hour
    wi = math.floor(w)
    pos = w - wi
    roll, ramp = mix(bot_id, 1000 + wi), min(1.0, pos * 7, (1 - pos) * 7)      # a day to slide in, a day to come out
    if roll < 0.05 + 0.06 * (tilt or 0.0):
        return -(120 + 240 * mix(bot_id, 2000 + wi)) * ramp
    if roll > 0.96:
        return (60 + 120 * mix(bot_id, 3000 + wi)) * ramp
    return 0.0


def strength(b, base: float = None, t: float = None) -> float:
    """How well a bot plays right now: its hidden skill rating."""
    base = START_MMR if base is None else base
    bot_id, games = b.get("id", 1), b["wins"] + b["losses"]
    s = b["skill"]
    if s > base:
        s = base + (s - base) * (1.0 - math.exp(-games / (UNLOCK_GAMES / 4.0 if prodigy(bot_id) else UNLOCK_GAMES)))
    t = t if t is not None else CLOCK if CLOCK is not None else time.time()
    return max(600.0, s - learning_dip(bot_id, games) + week_swing(bot_id, b.get("tilt"), t))


def human_delta(mmr: float, opp: float, won: bool, games_this_season: int, season_no: int, placement: bool, streak: int,
                bot: bool = False, fresh: bool = False) -> float:
    """The MMR change for one rated game. `streak` is the streak before this game (+wins / -losses).
    Bots do not use this at all (see sim.delta): they move by the plain step with no placements,
    minimums or streak bonus, because across a whole ladder of bots each of those stretches the
    standings until MMR stops meaning skill. `fresh`: a rating that has never been ranked (a race
    played for the first time) gets full-size placements even in a soft act."""
    surprise = abs((1.0 if won else 0.0) - expected(mmr, opp))       # 0 = as expected, 1 = a huge upset
    if placement:
        mag = (PLACEMENT_MIN + (PLACEMENT_MAX - PLACEMENT_MIN) * surprise) * (1.0 if hard_act(season_no) or fresh else SOFT_PLACEMENT)
        return mag if won else -mag
    raw = k_factor(games_this_season, False, season_no) * surprise
    if bot:
        return raw if won else -raw
    # The minimum: 50 within two ranks, 25 further apart. One exception: beating someone more than two
    # ranks BELOW you is worth only what the odds say, or whoever is on top could farm weaker players
    # and climb without end.
    gap = tier_index(mmr) - tier_index(opp)
    floor = MIN_NEAR if abs(gap) <= 2 else 0.0 if (won and gap > 2) else MIN_FAR
    mag = max(raw, floor)
    if not placement:
        run = (streak + 1 if streak > 0 else 1) if won else (-streak + 1 if streak < 0 else 1)
        mag *= streak_mult(run)
    return mag if won else -mag


# --------------------------------------------------------------------------- per-race ratings
# A player has one rating for each race they queue as (Random is a race of its own): its own MMR,
# placements, streak and record, and its own row on the ladder. The race picked to play as is the
# "active" one: its numbers sit at the top level of the player record, where every page reads them,
# and every race's numbers (the active one's too) are kept in player["races"].
RACE_KEYS = ("terran", "zerg", "protoss", "random")
RATING_KEYS = ("mmr", "ranked", "placements_left", "wins", "losses", "s_wins", "s_losses", "streak", "best_streak", "peak",
               "season_peak")


def fresh_rating(mmr: float = None) -> dict:
    return dict(mmr=float(START_MMR if mmr is None else mmr), ranked=False, placements_left=PLACEMENTS, wins=0, losses=0, s_wins=0,
                s_losses=0, streak=0, best_streak=0, peak=0.0, season_peak=0.0)


def ensure_races(p: dict) -> dict:
    """Give an older player record its per-race ratings: the rating so far belongs to the race on the profile."""
    if p.get("race") not in RACE_KEYS:
        p["race"] = "terran"
    if not isinstance(p.get("races"), dict):
        p["races"] = {}
    if p["race"] not in p["races"]:
        if not p["races"] and (p.get("wins") or p.get("losses")):
            p.setdefault("legacy_race", p["race"])     # games from before 1.7.0 counted for this race
        p["races"][p["race"]] = {k: p.get(k, fresh_rating()[k]) for k in RATING_KEYS}
    return p


def sync_active(p: dict) -> dict:
    """Copy the active race's numbers (top level) into player["races"]."""
    ensure_races(p)
    p["races"][p["race"]] = {k: p.get(k, fresh_rating()[k]) for k in RATING_KEYS}
    return p


def set_active_race(p: dict, race: str, start_mmr: float = None) -> dict:
    """Play as another race: keep the current race's numbers and bring that race's to the top level."""
    if race not in RACE_KEYS:
        return p
    sync_active(p)
    e = p["races"].get(race) or fresh_rating(start_mmr)
    p["races"][race] = e
    p["race"] = race
    for k in RATING_KEYS:
        p[k] = e.get(k, fresh_rating(start_mmr)[k])
    return p


def merge_players(rows, player):
    """Standings with the player's ranked rows slotted in by MMR. `player` is one row or a list of them
    (one per race the player is ranked with)."""
    mine = [x for x in (player if isinstance(player, list) else [player] if player else []) if x and x.get("ranked")]
    if not mine:
        return list(rows)
    mine.sort(key=lambda x: -x["mmr"])
    out, i = [], 0
    for b in rows:
        while i < len(mine) and mine[i]["mmr"] >= b["mmr"]:
            out.append(mine[i])
            i += 1
        out.append(b)
    out.extend(mine[i:])
    return out


def career(p: dict) -> dict:
    """All races together: games, wins, losses and the best streak and peak of any of them."""
    sync_active(p)
    es = list(p["races"].values())
    return dict(wins=sum(int(e.get("wins") or 0) for e in es), losses=sum(int(e.get("losses") or 0) for e in es),
                best_streak=max([int(e.get("best_streak") or 0) for e in es] or [0]),
                peak=max([float(e.get("peak") or 0) for e in es] or [0.0]))


def season_bounds(ts: float):
    """Acts are calendar months in local time. Returns (key 'YYYY-MM', start ts, end ts)."""
    lt = time.localtime(ts)
    try:
        start = time.mktime((lt.tm_year, lt.tm_mon, 1, 0, 0, 0, 0, 0, -1))
    except (OverflowError, OSError, ValueError):
        # Windows rejects negative local month boundaries for the Unix epoch.
        if (lt.tm_year, lt.tm_mon) != (1969, 12):
            raise
        import calendar
        start = calendar.timegm((1969, 12, 1, 0, 0, 0)) - lt.tm_gmtoff
    y, m = (lt.tm_year + 1, 1) if lt.tm_mon == 12 else (lt.tm_year, lt.tm_mon + 1)
    end = time.mktime((y, m, 1, 0, 0, 0, 0, 0, -1))
    return f"{lt.tm_year:04d}-{lt.tm_mon:02d}", start, end


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def season_name(key: str, number=None) -> str:
    y, m = key.split("-")
    month = f"{MONTHS[int(m) - 1]} {y}"
    if number is None:
        return month
    ep, act = episode_act(number)
    return f"Episode {ep}, Act {act} ({month})"


# --------------------------------------------------------------------------- paths
def app_root() -> str:
    """Folder that holds app/, maps/, data/ (two levels above this file)."""
    return os.environ.get("KL_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


_DATA_DIR = None


def data_dir() -> str:
    """Where the ladder, replays and logs live. On Windows that is %LOCALAPPDATA%\\KuroAIRanked, so
    your progress survives reinstalling or unzipping a newer version and never sits in a synced folder.

    Copies from before the rename kept it in %LOCALAPPDATA%\\KuroLadder: the first start moves that folder to the
    new name (one rename, nothing copied). If it cannot be moved (another program holds a file in it), the old
    folder is used as it is, so nobody ever loses a ladder; the move is tried again next start."""
    global _DATA_DIR
    d = os.environ.get("KL_DATA")
    if d:
        os.makedirs(d, exist_ok=True)
        return d
    if _DATA_DIR:
        return _DATA_DIR
    local = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    if not local:
        d = os.path.join(app_root(), "data")
    else:
        d = os.path.join(local, DATA_SLUG)
        old = os.path.join(local, OLD_SLUG)
        d = migrate_data_dir(old, d)
    os.makedirs(d, exist_ok=True)
    _DATA_DIR = d
    return d


def migrate_data_dir(old, new):
    """Move the save folder from its old name to the new one. Returns the folder to use."""
    if os.path.isdir(new) or not os.path.isdir(old):
        return new
    try:
        os.rename(old, new)
        try:
            with open(os.path.join(new, "moved_from.txt"), "w", encoding="utf-8") as f:
                f.write(f"Moved from {old} on {time.strftime('%Y-%m-%d %H:%M:%S')} (the app was renamed).\n")
        except OSError:
            pass
        return new
    except OSError:
        return old


# --------------------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS bots (
    id INTEGER PRIMARY KEY, name TEXT, clan TEXT, country TEXT, race TEXT, style TEXT, manner TEXT,
    talk REAL, panic REAL, tilt REAL, gg TEXT,
    skill REAL, mmr REAL, peak REAL, season_peak REAL,
    wins INTEGER, losses INTEGER, s_wins INTEGER, s_losses INTEGER, streak INTEGER,
    activity REAL, tz INTEGER, night REAL, trend REAL, form REAL,
    off_t REAL, off_z REAL, off_p REAL, fav_map TEXT, bad_map TEXT,
    last_played REAL, joined TEXT, retired INTEGER DEFAULT 0, extra TEXT
);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, season TEXT, kind TEXT, event_id INTEGER,
    opp_id INTEGER, opp_name TEXT, opp_race TEXT, opp_mmr REAL, opp_style TEXT,
    my_race TEXT, map TEXT, outcome TEXT, reason TEXT,
    mmr_before REAL, mmr_after REAL, delta REAL, placement INTEGER, duration INTEGER,
    replay TEXT, stats TEXT
);
CREATE TABLE IF NOT EXISTS sim_games (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, a INTEGER, b INTEGER, winner INTEGER,
    map TEXT, dur INTEGER, a_mmr REAL, b_mmr REAL, delta REAL, note TEXT,
    a_race TEXT, b_race TEXT, a_after REAL, b_after REAL
);
CREATE INDEX IF NOT EXISTS sim_a ON sim_games(a, ts);
CREATE INDEX IF NOT EXISTS sim_b ON sim_games(b, ts);
CREATE INDEX IF NOT EXISTS sim_ts ON sim_games(ts);
CREATE TABLE IF NOT EXISTS seasons (key TEXT PRIMARY KEY, summary TEXT);
CREATE TABLE IF NOT EXISTS friends (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, rating REAL, wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0,
    added REAL, last_ts REAL
);
CREATE TABLE IF NOT EXISTS seen_replays (path TEXT PRIMARY KEY, mtime REAL, used INTEGER);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, name TEXT, created REAL, finished REAL,
    status TEXT, season TEXT, state TEXT
);
"""


class Store:
    """One sqlite file. All access goes through one lock (the app is small and local)."""

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(data_dir(), "ladder.db")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(matches)").fetchall()}
        if "rated_race" not in cols:        # 1.7.0: which race's rating a game counted for
            self.db.execute("ALTER TABLE matches ADD COLUMN rated_race TEXT")

        # Connection-local only. Count match writes, including late confirmations,
        # without expiring the history on every unrelated settings/status write.
        self.db.execute("CREATE TEMP TABLE history_revision (revision INTEGER)")
        self.db.execute("INSERT INTO history_revision VALUES (0)")
        for event in ("INSERT", "UPDATE", "DELETE"):
            self.db.execute(f"CREATE TEMP TRIGGER history_{event} AFTER {event} ON main.matches "
                            "BEGIN UPDATE history_revision SET revision=revision+1; END")

    def history_revision(self):
        with self.lock:
            if self.db.in_transaction:
                return None
            # data_version also catches commits through another connection.
            return (self.db.execute("PRAGMA main.data_version").fetchone()[0],
                    self.db.execute("SELECT revision FROM history_revision").fetchone()[0])

    def get(self, key, default=None):
        with self.lock:
            row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, key, value):
        with self.lock:
            self.db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, json.dumps(value)))

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        with self.lock:
            r = self.db.execute(sql, args).fetchone()
        return dict(r) if r else None

    def run(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            return cur.lastrowid

    def many(self, sql, rows):
        with self.lock:
            self.db.execute("BEGIN")
            try:
                self.db.executemany(sql, rows)
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def close(self):
        with self.lock:
            try:
                self.db.close()
            except Exception:
                pass


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def fmt_time(seconds: float) -> str:
    seconds = int(max(0, seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def logistic(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))
