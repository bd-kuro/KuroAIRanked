"""Build the engine's data tables (INTERFACES.md section 6) from the game's KV files plus curated.py."""
import re

from . import extract as E
from .curated import CURATED, CURATED_ITEMS

PATCH = "7.42a"

JUDGMENT_TAGS = {"nuke", "escape", "gapclose", "save", "heal", "buff", "debuff", "summon", "farm", "wave", "vision",
                 "init", "steroid", "harass", "dispel", "push"}
EFFECT_KEYS = {"stun", "root", "slow", "slowPct", "silence", "hex", "disarm", "fear", "taunt", "sleep", "knockback",
               "pull", "heal", "shield", "invis", "blink", "haste", "immune", "invuln", "dispelSelf", "dispelEnemy",
               "summon", "illusion", "vision", "armor", "break_", "cyclone", "banish", "leash", "mute", "blind",
               "ethereal"}
# effects that are also mechanical tags (INTERFACES list + the other hard disables)
EFFECT_TAGS = {"stun": "stun", "root": "root", "slow": "slow", "slowPct": "slow", "silence": "silence", "hex": "hex",
               "disarm": "disarm", "fear": "fear", "taunt": "taunt", "sleep": "sleep", "cyclone": "cyclone",
               "leash": "leash", "summon": "summon", "illusion": "summon", "heal": "heal", "shield": "save",
               "dispelSelf": "dispel", "dispelEnemy": "dispel", "vision": "vision", "blink": "escape",
               "banish": "banish", "mute": "mute", "break_": "break", "blind": "blind"}
EXTRA_KEYS = {"radius", "width", "speed", "dmg", "dps", "dur", "max", "travel", "delay", "team", "pierce", "note",
              "unsure"}
HULLS = {"small": 8, "regular": 16, "siege": 16, "hero": 24, "huge": 80, "building": 81, "filler": 96,
         "barracks": 144, "tower": 144}
FILLER = re.compile(r"(^generic_hidden$|_empty\d*$|_empty_\d+$|_hidden\d+$)")


# ----------------------------------------------------------------------------------------------- curated parsing
def parse_curated(text):
    out, prefix = {}, ""
    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip() if not raw.strip().startswith("#") else ""
        if not line:
            continue
        if line.startswith("@"):
            prefix = line[1:].strip()
            continue
        parts = [p.strip() for p in line.split("|")]
        while len(parts) < 4:
            parts.append("")
        name, tags, effs, extras = parts[:4]
        if name.startswith("~"):
            name = prefix + "_" + name[1:]
        rec = dict(line=ln, tags=tags.split(), effects={}, extras={})
        for t in rec["tags"]:
            if t not in JUDGMENT_TAGS:
                raise ValueError("curated line %d: unknown tag %r" % (ln, t))
        for tok in effs.split():
            k, _, v = tok.partition("=")
            if k not in EFFECT_KEYS:
                raise ValueError("curated line %d: unknown effect %r" % (ln, k))
            rec["effects"][k] = v
        for tok in extras.split():
            k, _, v = tok.partition("=")
            if k not in EXTRA_KEYS:
                raise ValueError("curated line %d: unknown extra %r" % (ln, k))
            rec["extras"][k] = v
        if name in out:
            raise ValueError("curated line %d: %s twice" % (ln, name))
        out[name] = rec
    return out


# ----------------------------------------------------------------------------------------------- helpers
def collapse(v):
    """[x, x, x] -> x ; None stays None."""
    if v is None:
        return None
    if isinstance(v, list):
        if not v:
            return None
        if all(x == v[0] for x in v):
            return v[0]
    return v


def as_list(v):
    if v is None:
        return None
    return v if isinstance(v, list) else [v]


def absval(v):
    if v is None:
        return None
    if isinstance(v, list):
        return [abs(x) for x in v]
    return abs(v)


class Unresolved(Exception):
    pass


def resolve_src(rec, src):
    """src -> per-level list or scalar; raises Unresolved for a key the data does not have."""
    if src in ("true", "yes"):
        return True
    if src.startswith("@"):
        f = {"cast_range": "cast_range", "duration": "duration", "channel": "channel_time", "damage": "ability_damage",
             "cooldown": "cooldown"}.get(src[1:])
        if not f:
            raise Unresolved(src)
        v = rec.get(f)
        if v is None:
            raise Unresolved(src)
        return collapse(v)
    try:
        return E.num(src)
    except ValueError:
        pass
    vals = rec.get("values", {})
    if src not in vals:
        raise Unresolved(src)
    v = vals[src].get("v")
    if v is None:
        raise Unresolved(src + " (no base value)")
    return collapse(v)


_SKIP_DMG = re.compile(r"bonus|pct|percent|reduction|amp|per_|threshold|block|tooltip|creep|building|illusion|outgoing|"
                       r"incoming|return|reflect|scepter|shard|min_|_min$|self|allied|cap|limit|convert|share|multiplier|health|reward|"
                       r"talent|all_damage|attack_damage|base_damage_pct")
_SKIP_RAD = re.compile(r"vision|sight|ring|think|search|tree|watch|render|fx|bonus|scepter|shard|leash|break|tooltip|"
                       r"hull|speed|aura|proximity")


def guess_key(vals, exact, pattern=None, skip=None, nonzero=True):
    for k in exact:
        v = vals.get(k, {}).get("v")
        if v and (not nonzero or any(x != 0 for x in v)):
            return k
    if pattern:
        for k, rv in vals.items():
            v = rv.get("v")
            if not v or (nonzero and not any(x != 0 for x in v)):
                continue
            if re.search(pattern, k) and not (skip and skip.search(k)):
                return k
    return None


def primary_behavior(beh):
    if "passive" in beh:
        return "passive"
    if "toggle" in beh:
        return "toggle"
    if "vector" in beh:
        return "vector"
    if "unit" in beh:
        return "target"
    if "point" in beh:
        return "point"
    return "none"


def map_team(rec):
    t = rec.get("target_team")
    return {"enemy": "enemy", "friendly": "ally", "both": "both", "custom": None}.get(t) if t else None


def map_targets(tt):
    s = set(tt or [])
    if not s:
        return None
    if "all" in s:
        return "any"
    if s == {"hero"}:
        return "hero"
    if "hero" in s and ("basic" in s or "creep" in s):
        return "unit"
    if "tree" in s:
        return "tree"
    if "building" in s:
        return "building"
    if "basic" in s or "creep" in s:
        return "unit"
    return None


# ----------------------------------------------------------------------------------------------- one ability
def engine_ability(rec, cur, problems, is_item=False):
    """rec: rich record from extract.build_ability; cur: curated entry or None -> engine table (dict)."""
    vals = rec["values"]
    beh = rec["behavior"]
    out = {}
    if not is_item:
        out["hero"] = rec.get("hero")
        out["slot"] = rec.get("slot")
        out["ult"] = rec["ultimate"]
        out["innate"] = rec["innate"]
        out["scepter"] = rec["granted_by_scepter"]
        out["shard"] = rec["granted_by_shard"]
        out["hasScepter"] = rec["has_scepter"]
        out["hasShard"] = rec["has_shard"]
        out["maxLevel"] = rec["max_level"]
    out["name"] = rec["display"]
    out["behavior"] = primary_behavior(beh)
    out["flags"] = dict(channel="channel" in beh, aoe="aoe" in beh, autocast="autocast" in beh,
                        attack="attack_modifier" in beh, immediate="immediate" in beh, hidden="hidden" in beh,
                        rootDisables="root_disables" in beh, dontCancelMove="dont_cancel_movement" in beh,
                        notLearnable="not_learnable" in beh, ignoreChannel="ignore_channel" in beh,
                        directional="directional" in beh, optionalUnit="optional_unit" in beh)
    out["dmgType"] = rec["damage_type"] if rec["damage_type"] in ("magical", "physical", "pure") else None
    out["pierce"] = rec["pierces_immunity"]
    out["dispel"] = {"yes": "basic", "yes_strong": "strong", "no": "none"}.get(rec["dispellable"] or "", None)
    out["castPoint"] = collapse(rec["cast_point"])
    cr = collapse(rec["cast_range"])
    if cr is None and out["behavior"] == "none":
        cr = 0
    out["castRange"] = cr
    out["cd"] = collapse(rec["cooldown"])
    out["mana"] = collapse(rec["mana"])
    if rec.get("health_cost"):
        out["hpCost"] = collapse(rec["health_cost"])
    out["charges"] = collapse(rec["charges"]) or None
    out["chargeTime"] = collapse(rec["charge_restore"]) if out["charges"] else None
    out["channel"] = collapse(rec["channel_time"]) if "channel" in beh else None
    if out["channel"] is None and "channel" in beh:
        k = guess_key(vals, ["channel_time", "channel_duration", "max_channel_time"])
        if k:
            out["channel"] = collapse(vals[k]["v"])
    cur = cur or {}
    ex = cur.get("extras", {})

    def pick(field_key, exact, pattern=None, skip=None):
        src = ex.get(field_key)
        if src:
            try:
                return resolve_src(rec, src)
            except Unresolved as e:
                problems.append("%s: extra %s=%s not in data (%s)" % (rec["name"], field_key, src, e))
                return None
        k = guess_key(vals, exact, pattern, skip)
        return collapse(vals[k]["v"]) if k else None

    out["radius"] = pick("radius", ["radius", "aoe_radius", "area_of_effect", "aoe", "impact_radius"],
                         r"radius|_aoe$", _SKIP_RAD)
    out["width"] = pick("width", ["width", "end_radius"], r"width", re.compile("vision|tree|tooltip|cleave|splash"))
    out["speed"] = pick("speed", ["projectile_speed", "speed"], r"(projectile|arrow|bolt|hook|wave|travel)_?speed",
                        re.compile("bonus|move|attack|turn"))
    # a curated spell that is not for damage (buff, save, summon ...) gets no guessed damage number
    dmg_ok = not cur or bool(set(cur.get("tags", [])) & {"nuke", "harass", "farm", "wave"})
    dmg = pick("dmg", ["damage"], r"damage$", _SKIP_DMG) if (dmg_ok or "dmg" in ex) else None
    if dmg is None and "dmg" not in ex and dmg_ok and rec.get("ability_damage") and any(rec["ability_damage"]):
        dmg = collapse(rec["ability_damage"])
    out["damage"] = dmg
    out["dps"] = (pick("dps", ["damage_per_second"], r"_dps$|damage_per_second$", re.compile("tooltip|bonus|creep"))
                  if (dmg_ok or "dps" in ex) else None)
    dur = pick("dur", ["duration"], None)
    if dur is None and rec.get("duration"):
        dur = collapse(rec["duration"])
    out["duration"] = dur
    out["maxTargets"] = pick("max", ["max_targets", "unit_count", "max_units"], None)
    # travel model
    travel = ex.get("travel")
    if not travel:
        if out["flags"]["attack"] or "attack_modifier" in beh:
            travel = "attack"
        elif out["behavior"] == "target" and out["speed"]:
            travel = "tracking"
        elif out["behavior"] in ("point", "vector") and out["speed"] and out["width"]:
            travel = "linear"
        elif guess_key(vals, ["delay", "damage_delay", "tooltip_delay", "land_time", "stun_delay"]):
            travel = "delay"
        else:
            travel = "instant"
    out["travel"] = travel
    if "delay" in ex:
        try:
            out["delay"] = resolve_src(rec, ex["delay"])
        except Unresolved as e:
            problems.append("%s: delay=%s not in data (%s)" % (rec["name"], ex["delay"], e))
            out["delay"] = None
    elif travel == "delay":
        k = guess_key(vals, ["delay", "damage_delay", "tooltip_delay", "land_time", "stun_delay"])
        out["delay"] = collapse(vals[k]["v"]) if k else None
    # effects
    effect = {}
    if cur.get("effects"):
        for k, src in cur["effects"].items():
            try:
                v = resolve_src(rec, src)
            except Unresolved as e:
                problems.append("%s: effect %s=%s not in data (%s)" % (rec["name"], k, src, e))
                continue
            if k == "slowPct":
                v = absval(v)
            effect[k] = v
    else:
        effect = guess_effects(rec)
    out["effect"] = effect
    # team / targets
    team = ex.get("team") or map_team(rec)
    tags = list(cur.get("tags", []))
    selfish = {"buff", "save", "heal", "escape", "steroid", "farm", "summon", "dispel", "push", "gapclose", "init"}
    benign = {"blink", "invis", "haste", "immune", "heal", "shield", "dispelSelf", "summon", "illusion", "invuln",
              "ethereal"}
    if not team:
        if out["behavior"] == "passive":
            team = None
        elif out["behavior"] in ("none", "point") and set(tags) <= selfish and not set(effect) - benign and \
                not (out["damage"] or out["dps"]) and (tags or out["behavior"] == "none"):
            team = "self"           # self buffs, blinks and leaps
        else:
            team = "enemy"
    out["team"] = team
    out["targets"] = map_targets(rec["target_type"])
    if "pierce" in ex:
        out["pierce"] = ex["pierce"] in ("y", "yes", "1", "true")
    # tags: judgment + mechanical
    tagset = []
    for t in tags:
        if t not in tagset:
            tagset.append(t)
    for k in effect:
        t = EFFECT_TAGS.get(k)
        if t and t not in tagset and not (k == "blink" and "gapclose" in tagset):
            tagset.append(t)
    if (out["flags"]["aoe"] or out["radius"]) and out["behavior"] != "passive" and "aoe" not in tagset:
        tagset.append("aoe")
    if out["channel"] and "channel" not in tagset:
        tagset.append("channel")
    if out["dps"] and "dot" not in tagset:
        tagset.append("dot")
    crl = as_list(out["castRange"]) or [0]
    if (max(crl) >= 25000 or "global" in ex.get("note", "")) and "global" not in tagset:
        tagset.append("global")
    out["tags"] = tagset
    out["values"] = {k: v["v"] for k, v in vals.items() if v.get("v") is not None}
    mods = {}
    for k, v in vals.items():
        m = {kk: v[kk] for kk in ("talents", "scepter", "shard", "facets") if kk in v}
        if v.get("requires_scepter"):
            m["requiresScepter"] = True
        if v.get("requires_shard"):
            m["requiresShard"] = True
        if m:
            mods[k] = m
    for f in ("cooldown", "mana", "cast_range", "cast_point", "charges", "charge_restore", "channel_time",
              "duration"):
        if rec.get(f + "_mods"):
            mods["@" + f] = rec[f + "_mods"]
    out["mods"] = mods
    if ex.get("note"):
        out["note"] = ex["note"].replace("_", " ")
    out["source"] = "curated" if cur else "auto"
    if ex.get("unsure"):
        out["unsure"] = True
    return out


def guess_effects(rec):
    vals = rec["values"]
    eff = {}

    def g(key_exact, pattern=None, skip=None):
        k = guess_key(vals, key_exact, pattern, skip)
        return collapse(vals[k]["v"]) if k else None

    for t, keys, pat in (("stun", ["stun_duration", "ministun_duration", "hero_stun_duration"], r"stun_duration"),
                         ("root", ["root_duration", "entangle_duration", "ensnare_duration"], r"root_duration"),
                         ("silence", ["silence_duration"], r"silence_duration"),
                         ("hex", ["hex_duration", "sheep_duration"], None),
                         ("fear", ["fear_duration"], r"fear_duration"),
                         ("sleep", ["sleep_duration"], None),
                         ("disarm", ["disarm_duration"], None),
                         ("taunt", ["taunt_duration"], None),
                         ("blind", ["blind_duration"], None),
                         ("slow", ["slow_duration"], r"slow_duration")):
        v = g(keys, pat, re.compile("tooltip|scepter|shard|bonus|self"))
        if v:
            eff[t] = v
    sp = g(["movement_slow", "move_slow", "movespeed_slow", "slow_movement_speed", "slow", "move_slow_pct",
            "movement_slow_pct", "slow_pct"], None)
    if sp and "passive" not in rec["behavior"]:
        eff["slowPct"] = absval(sp)
    return eff


# ----------------------------------------------------------------------------------------------- heroes
def engine_hero(h):
    prim = h["primary"]
    dmin, dmax = h["dmg_min"] or 0, h["dmg_max"] or 0
    if prim == "all":
        add = 0.45 * ((h["str"] or 0) + (h["agi"] or 0) + (h["int"] or 0))
    else:
        add = h.get(prim) or 0
    talents = {}
    for t in h["talents"]:
        if t["level"]:
            talents.setdefault(t["level"], []).append(t["name"])
    return dict(
        id=h["id"], short=h["short"], name=h["display"], attr=prim, melee=h["attack_type"] == "melee",
        range=h["attack_range"], rangeBuffer=h["attack_range_buffer"], acquire=h["acquisition_range"],
        projSpeed=h["projectile_speed"] if h["attack_type"] == "ranged" else 0,
        bat=h["bat"], attackPoint=h["attack_point"], baseAttackSpeed=h["base_attack_speed"],
        baseDmg=[round(dmin + add, 2), round(dmax + add, 2)], dmgMin=dmin, dmgMax=dmax,
        armor=h["armor"], magicRes=h["magic_resist"], ms=h["move_speed"], turn=h["turn_rate"],
        str=h["str"], agi=h["agi"], int=h["int"], strGain=h["str_gain"], agiGain=h["agi_gain"],
        intGain=h["int_gain"], hpBase=h["base_hp"], hpRegen=h["base_hp_regen"], manaBase=h["base_mana"],
        manaRegen=h["base_mana_regen"], vision=[h["vision_day"], h["vision_night"]],
        hull=HULLS.get(h["hull"], 24), ringRadius=h["ring_radius"], complexity=h["complexity"],
        abilities=h["bar"], innate=h["innate"], talents=talents, facets=h["facets"],
        roles={r.lower(): lv for r, lv in h["roles"].items()},
    )


# ----------------------------------------------------------------------------------------------- items
STAT_KEYS = {
    "bonus_strength": "str", "bonus_agility": "agi", "bonus_intellect": "int", "bonus_all_stats": "all",
    "bonus_damage": "dmg", "bonus_attack_speed": "as", "bonus_armor": "armor", "bonus_health": "hp",
    "bonus_mana": "mana", "bonus_movement_speed": "ms", "bonus_health_regen": "hpRegen",
    "bonus_mana_regen": "manaRegen", "bonus_magical_armor": "magicRes", "bonus_evasion": "evasion",
    "bonus_lifesteal": "lifesteal", "bonus_spell_amp": "spellAmp", "spell_amp": "spellAmp",
    "bonus_cast_range": "castRange", "cast_range_bonus": "castRange", "bonus_attack_range": "attackRange",
    "base_attack_range": "attackRange", "bonus_mana_regen_pct": "manaRegenPct", "bonus_status_resistance": "statusRes",
    "bonus_spell_resist": "magicRes", "magic_resistance": "magicRes", "health_regen": "hpRegen",
    "bonus_regen": "hpRegen", "bonus_ms": "ms", "movement_speed": "ms",
}


def engine_item(rec, cur, problems, recipes):
    out = engine_ability(rec, cur, problems, is_item=True)
    out["cost"] = rec.get("cost")
    out["recipe"] = recipes.get(rec["name"])
    passive = {}
    for k, v in rec["values"].items():
        s = STAT_KEYS.get(k)
        if s and v.get("v") and any(x != 0 for x in v["v"]) and s not in passive:
            passive[s] = collapse(v["v"])
    out["passive"] = passive
    out["active"] = out["behavior"] not in ("passive",) and not out["flags"]["hidden"]
    out["chargesInitial"] = rec.get("initial_charges")
    out["sharedCd"] = rec.get("shared_cooldown")
    out["shopTags"] = rec.get("shop_tags")
    out["neutral"] = rec.get("is_neutral") or False
    out["consumable"] = rec.get("consumable") or False
    out["purchasable"] = rec.get("purchasable")
    for k in ("hero", "slot", "ult", "innate", "scepter", "shard", "hasScepter", "hasShard", "maxLevel"):
        out.pop(k, None)
    return out


# ----------------------------------------------------------------------------------------------- units
def engine_unit(name, u):
    def g(k, d=None):
        v = u.get(k)
        if v is None or isinstance(v, dict) or v == "":
            return d
        try:
            return E.num(str(v))
        except ValueError:
            return v
    ranged = "RANGED" in str(u.get("AttackCapabilities", ""))
    hull = str(u.get("BoundsHullName", "")).replace("DOTA_HULL_SIZE_", "").lower()
    return dict(hp=g("StatusHealth"), hpRegen=g("StatusHealthRegen"), mana=g("StatusMana"),
                armor=g("ArmorPhysical"), magicRes=g("MagicalResistance"),
                dmg=[g("AttackDamageMin", 0), g("AttackDamageMax", 0)], bat=g("AttackRate"),
                baseAttackSpeed=g("BaseAttackSpeed"), attackPoint=g("AttackAnimationPoint"),
                range=g("AttackRange"), acquire=g("AttackAcquisitionRange"),
                projSpeed=g("ProjectileSpeed") if ranged else 0, melee=not ranged,
                ms=g("MovementSpeed"), turn=g("MovementTurnRate"),
                bountyGold=[g("BountyGoldMin", 0), g("BountyGoldMax", 0)], bountyXp=g("BountyXP"),
                hull=HULLS.get(hull), ringRadius=g("RingRadius"), level=g("Level"),
                vision=[g("VisionDaytimeRange"), g("VisionNighttimeRange")],
                abilities=[a for i in range(1, 9) for a in [u.get("Ability%d" % i)] if isinstance(a, str) and a],
                cls=g("BaseClass"))


UNIT_PAT = re.compile(r"^npc_dota_(creep_(good|bad)guys_|(good|bad)guys_(siege|tower|melee_rax|range_rax|fort|filler)|"
                      r"neutral_|roshan$|observer_wards$|sentry_wards$|courier$|(good|bad)guys_siege)")
