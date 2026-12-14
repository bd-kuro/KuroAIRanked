"""The fifteen-point skill order and the talents of a hero in a role, from the ability upgrades of real games.

Shared by derive.py (the main pipeline) and extra_heroes.py. buildaudit, 13 Dec 2026, replaces the old consensus in
derive.py, which had three faults:

1. It followed only the single most common path, point by point (at each point, the most common next pick among the
   games that had made exactly the same picks so far). A spell most players take early, but at different levels,
   loses each of those votes to the one most common branch and lands at level 8-11: Templar Assassin pos 1, 63% of
   the games have Refraction by level 4, the old order had it at 11. Here two orders are made, that path and one that
   places every point of every spell at the median point the games take it, and the one that agrees with more of the
   games point by point is kept. A spell at least KEY_SHARE of the games take in their first four points (a key lane
   spell) is in the first four points either way.
2. It counted points with talents taken out against a table of levels that had no points at 10, 15 and 17 (before
   7.40 a talent cost a skill point). Since 7.40 talents have their own points and every level gives a skill point,
   so the real games take the ultimate's second point as their 12th spell point; the old table read that as level 13,
   and most heroes got the ultimate at 6/13/18 or worse. Here the ultimate is put at points 6, 11 and 15, the levels
   6, 12 and 18 in the table builds.lua checks against (LV), and the basic spells fill the other twelve.
3. Linked spells (two names that share one level: Shadow Fiend's three Shadowrazes, Troll's two Whirling Axes, Kez's
   katana and sai spells, Tiny's Tree Grab and Tree Throw, Morphling's two Attribute Shifts, ...) were counted as
   different spells, so those heroes got "more than three basic spells" and no order at all, or a wrong third spell.
   Here they are read as the one spell the bot levels (ALIAS).

Talents come from the game's own talent table for the hero (engine/herodata.json, patch 7.42a): the most common pick
of each tier among the talents that exist at that tier; "+2 all attributes" is not a talent."""
import collections
import json
import os
import statistics as st

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERODATA = os.path.join(REPO, "app", "kuroladder", "dota", "engine", "herodata.json")

# Point k (1-based) is spent at hero level LV[k-1] (the same table as builds.lua validOrder). The ultimate goes at the
# points that are levels 6, 12 and 18.
LV = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 18]
ULT_POINTS = (6, 11, 15)
# A basic spell is a key lane spell for a hero in a role when at least this share of the games skill it in the first
# four points; the order then has it by level 4 as well.
KEY_SHARE = 0.4

# a name in the game's upgrade log -> the spell the bot levels (they share one level in the game)
ALIAS = {
    "nevermore_shadowraze2": "nevermore_shadowraze1", "nevermore_shadowraze3": "nevermore_shadowraze1",
    "troll_warlord_whirling_axes_melee": "troll_warlord_whirling_axes_ranged",
    "kez_falcon_rush": "kez_echo_slash", "kez_talon_toss": "kez_grappling_claw", "kez_shodo_sai": "kez_kazurai_katana",
    "kez_ravens_veil": "kez_raptor_dance",
    "tiny_toss_tree": "tiny_tree_grab",
    "morphling_morph_str": "morphling_morph_agi", "morphling_adaptive_strike_str": "morphling_adaptive_strike_agi",
    "morphling_morph_replicate": "morphling_replicate",
    "jakiro_liquid_ice": "jakiro_liquid_fire",
    "dark_willow_bedlam": "dark_willow_terrorize",
    "alchemist_unstable_concoction_throw": "alchemist_unstable_concoction",
    "phoenix_launch_fire_spirit": "phoenix_fire_spirits",
    "wisp_tether_break": "wisp_tether", "wisp_spirits_in": "wisp_spirits", "wisp_spirits_out": "wisp_spirits",
    "life_stealer_consume": "life_stealer_infest",
    "kunkka_return": "kunkka_x_marks_the_spot",
    "dazzle_nothl_projection_end": "dazzle_nothl_projection",
    "monkey_king_primal_spring": "monkey_king_tree_dance", "monkey_king_primal_spring_early": "monkey_king_tree_dance",
}
NO_ORDER = {"npc_dota_hero_invoker"}       # three seven-level orbs and no ultimate: the hero layer's own order

_HD = None


def herodata():
    global _HD
    if _HD is None:
        _HD = json.load(open(HERODATA, encoding="utf-8"))
    return _HD


def hero_spells(hero):
    """(basics, ultimates, talent -> tier 1..4) of the hero as it is in the game (engine/herodata.json). Hidden partner
    spells are not listed: ALIAS maps them to the spell they share a level with."""
    d = herodata()
    h = d["heroes"].get(hero)
    if h is None:
        return None
    A, e = d["abilities"], h["engine"]
    basics, ults = [], []
    for n in e["abilities"]:
        a = A.get(n)
        if a is None or n in ALIAS or a.get("innate") or a["flags"].get("notLearnable") or a["flags"].get("hidden"):
            continue
        if a.get("ult") and a.get("maxLevel") == 3:
            ults.append(n)
        elif not a.get("ult") and a.get("maxLevel") == 4:
            basics.append(n)
    tiers = {}
    for lvl, names in e.get("talents", {}).items():
        for n in names:
            tiers[n] = {10: 1, 15: 2, 20: 3, 25: 4}[int(lvl)]
    return basics, ults, tiers


def valid(order, ult):
    """The game's rule (as builds.lua validOrder has it): basic level j at hero level 2j-1, the ultimate's at 6j."""
    if len(order) != 15:
        return False
    have = collections.Counter()
    for k, n in enumerate(order):
        have[n] += 1
        j = have[n]
        if n == ult:
            if j > 3 or LV[k] < 6 * j:
                return False
        elif j > 4 or LV[k] < 2 * j - 1:
            return False
    return True


def consensus(hero, upgrade_lists):
    """upgrade_lists = one list of ability names per game, in the order taken (talents and attribute points included;
    they are skipped). Returns (order of 15 names, talents [tier1..tier4] (None = no clear pick), ult, error)."""
    if hero in NO_ORDER:
        return None, None, None, "no fifteen-point order for this hero"
    hs = hero_spells(hero)
    if hs is None:
        return None, None, None, "no hero data"
    basics, ults, tiers = hs
    seqs, tpicks = [], collections.defaultdict(collections.Counter)
    for names in upgrade_lists:
        s = []
        for n in names:
            if n is None:
                continue
            if n in tiers:
                tpicks[tiers[n]][n] += 1
                continue
            n = ALIAS.get(n, n)
            if n in basics or n in ults:
                s.append(n)
        if s:
            seqs.append(s)
    if len(seqs) < 5:
        return None, None, None, "too few games (%d)" % len(seqs)
    counts = collections.Counter(n for s in seqs for n in s[:15])
    uc = [n for n, _ in counts.most_common() if n in ults]
    bc = [n for n, _ in counts.most_common() if n in basics]
    if not uc or len(bc) < 3:
        return None, None, None, "abilities do not fit (%d ultimate, %d basic)" % (len(uc), len(bc))
    ult, top3 = uc[0], bc[:3]
    # every point of every basic spell: where the games put it among their twelve basic points (median, then mean)
    pos = collections.defaultdict(list)
    for s in seqs:
        b = [n for n in s if n in top3][:12]
        seen = collections.Counter()
        for i, n in enumerate(b):
            seen[n] += 1
            pos[(n, seen[n])].append(i + 1)
        for n in top3:
            for j in range(seen[n] + 1, 5):
                pos[(n, j)].append(13)          # not taken in the game's first twelve basic points
    score = {t: (st.median(v), sum(v) / len(v)) for t, v in pos.items()}
    key = [n for n in top3 if sum(1 for s in seqs if n in s[:4]) >= KEY_SHARE * len(seqs)]
    bseqs = [[n for n in s if n in top3][:12] for s in seqs]
    slots = [k for k in range(1, 16) if k not in ULT_POINTS]     # the twelve points for basic spells

    def fill(choose):
        have, out = collections.Counter(), []
        for i, k in enumerate(slots):
            lv = LV[k - 1]
            cand = [n for n in top3 if have[n] < 4 and lv >= 2 * (have[n] + 1) - 1]
            if k <= 4:
                # a key lane spell not yet taken, and no more early points than such spells left: take it now
                missing = [n for n in key if have[n] == 0]
                if missing and len(missing) >= 4 - k + 1:
                    cand = missing
            pick = choose(i, out, have, cand)
            out.append(pick)
            have[pick] += 1
        return out

    def by_median(i, out, have, cand):
        return min(cand, key=lambda n: (score[(n, have[n] + 1)], top3.index(n)))

    def by_path(i, out, have, cand):
        # the most common next point among the games that took the same points so far (all games when under five)
        same = [b for b in bseqs if len(b) > i and b[:i] == out]
        if len(same) < 5:
            same = [b for b in bseqs if len(b) > i]
        c = collections.Counter(b[i] for b in same if b[i] in cand)
        return c.most_common(1)[0][0] if c else by_median(i, out, have, cand)

    def agreement(order):
        # the share of (game, point) pairs at which the game has the same number of points in each spell as the order
        ok = tot = 0
        for b in bseqs:
            hb, ho = collections.Counter(), collections.Counter()
            for i in range(len(b)):
                hb[b[i]] += 1
                ho[order[i]] += 1
                ok += hb == ho
                tot += 1
        return ok / max(1, tot)

    basic_order = max((fill(by_path), fill(by_median)), key=agreement)    # the path first: it wins a tie
    order, it = [], iter(basic_order)
    for k in range(1, 16):
        order.append(ult if k in ULT_POINTS else next(it))
    if not valid(order, ult) or sorted(collections.Counter(order).values()) != [3, 4, 4, 4]:
        return None, None, None, "no valid order"
    talents = []
    for tier in (1, 2, 3, 4):
        c = tpicks.get(tier)
        talents.append(c.most_common(1)[0][0] if c and sum(c.values()) >= 4 else None)
    return order, talents, ult, None
