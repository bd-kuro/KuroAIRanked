"""Turn Dota's npc KV scripts into a rich, engine-neutral dict (heroes, abilities, items).

Only facts from the game files go in here; the hand-written layer (intents, disable keys, corrections) is applied
afterwards by curated.py, and every field it touches is listed in the record's "curated" list.
"""
import os
import re

from . import kv

# ----------------------------------------------------------------------------------------------- small helpers
_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)$")


def num(s):
    s = s.strip().rstrip("f")
    if not _NUM.match(s):
        raise ValueError(s)
    v = float(s)
    return int(v) if v == int(v) and abs(v) < 1e12 and "." not in s else round(v, 4)


def levels(s):
    """'13 11 9 7' -> [13, 11, 9, 7]; returns None when it is not a numeric list."""
    if s is None:
        return None
    if isinstance(s, dict):
        s = s.get("value")
        if s is None:
            return None
    parts = str(s).replace(",", " ").split()
    if not parts:
        return None
    try:
        return [num(p) for p in parts]
    except ValueError:
        return None


def flags(s, prefix):
    if not s:
        return []
    out = []
    for p in re.split(r"[|\s]+", s):
        p = p.strip()
        if p.startswith(prefix):
            out.append(p[len(prefix):].lower())
    return out


BEHAVIOR_SHORT = {
    "unit_target": "unit", "point": "point", "no_target": "no_target", "channelled": "channel",
    "toggle": "toggle", "passive": "passive", "aoe": "aoe", "autocast": "autocast", "hidden": "hidden",
    "vector_targeting": "vector", "directional": "directional", "immediate": "immediate",
    "not_learnable": "not_learnable", "root_disables": "root_disables", "ignore_backswing": "ignore_backswing",
    "dont_resume_attack": "dont_resume_attack", "aura": "aura", "attack": "attack_modifier",
    "optional_unit_target": "optional_unit", "can_self_cast": "self_cast", "ignore_channel": "ignore_channel",
    "ignore_silence": "ignore_silence", "unrestricted": "unrestricted", "innate_ui": "innate_ui",
}

# Ability-level fields that may sit at the top of the ability or inside AbilityValues.
LEVEL_FIELDS = {
    "AbilityCastRange": "cast_range", "AbilityCastPoint": "cast_point", "AbilityCooldown": "cooldown",
    "AbilityManaCost": "mana", "AbilityCharges": "charges", "AbilityChargeRestoreTime": "charge_restore",
    "AbilityChannelTime": "channel_time", "AbilityDuration": "duration", "AbilityDamage": "ability_damage",
    "AbilityHealthCost": "health_cost",
}

_VALUE_META = {"value", "affected_by_aoe_increase", "CalculateSpellDamageTooltip", "DamageTypeTooltip", "display_type",
               "dynamic_value", "levelkey", "levelup_interval", "hero_levelup", "show_absolute_values",
               "RequiresScepter", "RequiresShard", "RequiresFacet", "LinkedSpecialBonus", "LinkedSpecialBonusField",
               "LinkedSpecialBonusOperation", "ad_linked_abilities", "linked_ad_abilities", "var_type",
               "CalculateAttackDamageTooltip", "abilityduration", "IsAbilityDuration"}


def parse_values(av):
    """AbilityValues block -> {key: {"v": [...], "talents": {...}, "scepter": op, "shard": op, "facets": {...}, ...}}"""
    out = {}
    if not isinstance(av, dict):
        return out
    for k, raw in av.items():
        rec = {}
        if isinstance(raw, dict):
            v = levels(raw.get("value"))
            if v is None and "value" in raw:
                rec["text"] = raw.get("value")
            rec["v"] = v
            for mk, mv in raw.items():
                if mk in ("value",):
                    continue
                if isinstance(mv, dict):
                    continue
                if mk.startswith("special_bonus_scepter"):
                    rec.setdefault("scepter", mv)
                elif mk.startswith("special_bonus_shard"):
                    rec.setdefault("shard", mv)
                elif mk.startswith("special_bonus_facet_"):
                    rec.setdefault("facets", {})[mk[len("special_bonus_facet_"):]] = mv
                elif mk.startswith("special_bonus_"):
                    rec.setdefault("talents", {})[mk] = mv
                elif mk == "affected_by_aoe_increase":
                    rec["aoe"] = mv == "1"
                elif mk == "RequiresScepter":
                    rec["requires_scepter"] = mv == "1"
                elif mk == "RequiresShard":
                    rec["requires_shard"] = mv == "1"
                elif mk == "RequiresFacet":
                    rec["requires_facet"] = mv
                elif mk == "DamageTypeTooltip":
                    rec["damage_type"] = mv.replace("DAMAGE_TYPE_", "").lower()
        else:
            v = levels(raw)
            rec["v"] = v
            if v is None:
                rec["text"] = raw
        out[k] = rec
    return out


def resolve_inherit(name, table, seen=None):
    a = table.get(name)
    if not isinstance(a, dict):
        return a
    base = a.get("_base")
    if not base or base == name:
        return a
    seen = seen or set()
    if base in seen:
        return a
    seen.add(base)
    parent = resolve_inherit(base, table, seen) or {}
    merged = {}
    for k, v in parent.items():
        merged[k] = dict(v) if isinstance(v, dict) else v
    for k, v in a.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    merged.pop("_base", None)
    return merged


# ----------------------------------------------------------------------------------------------- source loading
def load_sources(src):
    """src: folder with scripts/npc/... and resource/localization/abilities_english.txt (the game's layout)."""
    npc = os.path.join(src, "scripts", "npc")
    heroes_root, dirs = kv.load(os.path.join(npc, "npc_heroes.txt"))
    hero_files = [m.group(1) for d in dirs for m in [re.match(r'#base\s+"?([^"\s]+)"?', d)] if m]
    heroes, hero_abils = {}, {}
    order = []
    for rel in hero_files:
        d, _ = kv.load(os.path.join(npc, rel))
        for hn, h in d.get("DOTAHeroes", {}).items():
            if not isinstance(h, dict):
                continue
            defs = h.pop("AbilityDefinitions", {}) or {}
            for an, a in defs.items():
                if isinstance(a, dict):
                    a["__hero"] = hn
                    hero_abils[an] = a
            heroes[hn] = h
            order.append(hn)
    abil_root, _ = kv.load(os.path.join(npc, "npc_abilities.txt"))
    generic = {k: v for k, v in abil_root.get("DOTAAbilities", {}).items() if isinstance(v, dict)}
    items_root, _ = kv.load(os.path.join(npc, "items.txt"))
    items = {k: v for k, v in items_root.get("DOTAAbilities", {}).items() if isinstance(v, dict)}
    loc = {}
    lp = os.path.join(src, "resource", "localization", "abilities_english.txt")
    if os.path.isfile(lp):
        lr, _ = kv.load(lp)
        loc = lr.get("lang", {}).get("Tokens", {}) or {}
    roles = {}
    rp = os.path.join(npc, "bot_roles.txt")
    if os.path.isfile(rp):
        roles, _ = kv.load(rp)
    return dict(heroes=heroes, hero_order=order, hero_abils=hero_abils, generic=generic, items=items, loc=loc,
                bot_roles=roles)


# ----------------------------------------------------------------------------------------------- heroes
ATTR = {"DOTA_ATTRIBUTE_STRENGTH": "str", "DOTA_ATTRIBUTE_AGILITY": "agi", "DOTA_ATTRIBUTE_INTELLECT": "int",
        "DOTA_ATTRIBUTE_ALL": "all"}
TALENT_LEVELS = [10, 10, 15, 15, 20, 20, 25, 25]


def _f(h, base, k, default=None):
    v = h.get(k, base.get(k, default))
    if v is None or isinstance(v, dict):
        return default
    try:
        return num(str(v))
    except ValueError:
        return v


def build_hero(hn, h, base, src):
    g = lambda k, d=None: _f(h, base, k, d)  # noqa: E731
    ranged = "RANGED" in str(h.get("AttackCapabilities", base.get("AttackCapabilities", "")))
    slots = {}
    for i in range(1, 36):
        a = h.get("Ability%d" % i)
        if isinstance(a, str) and a:
            slots[i] = a
    abil, talents = [], []
    tstart = int(g("AbilityTalentStart", 10))
    tal_slots = sorted(i for i in slots if i >= tstart and slots[i].startswith("special_bonus") and
                       slots[i] != "special_bonus_attributes")
    for n, i in enumerate(tal_slots):
        talents.append(dict(name=slots[i], level=TALENT_LEVELS[n] if n < 8 else None,
                            side="right" if n % 2 == 0 else "left"))
    for i in sorted(slots):
        if i < tstart and not slots[i].startswith("special_bonus"):
            abil.append(slots[i])
    roles = [r.strip() for r in str(h.get("Role", "")).split(",") if r.strip()]
    lv = [int(x) for x in str(h.get("Rolelevels", "")).split(",") if x.strip().isdigit()]
    facets = []
    for fn, f in (h.get("Facets") or {}).items():
        if isinstance(f, dict) and str(f.get("Deprecated", "")).lower() not in ("true", "1"):
            facets.append(fn)
    rec = dict(
        name=hn, short=hn.replace("npc_dota_hero_", ""), id=g("HeroID"),
        display=h.get("workshop_guide_name") or hn.replace("npc_dota_hero_", "").replace("_", " ").title(),
        primary=ATTR.get(h.get("AttributePrimary", base.get("AttributePrimary")), "?"),
        attack_type="ranged" if ranged else "melee",
        complexity=g("Complexity"),
        roles={r: (lv[k] if k < len(lv) else 1) for k, r in enumerate(roles)},
        str=g("AttributeBaseStrength"), str_gain=g("AttributeStrengthGain"),
        agi=g("AttributeBaseAgility"), agi_gain=g("AttributeAgilityGain"),
        int=g("AttributeBaseIntelligence"), int_gain=g("AttributeIntelligenceGain"),
        base_hp=g("StatusHealth"), base_mana=g("StatusMana"),
        base_hp_regen=g("StatusHealthRegen"), base_mana_regen=g("StatusManaRegen"),
        armor=g("ArmorPhysical"), magic_resist=g("MagicalResistance"),
        dmg_min=g("AttackDamageMin"), dmg_max=g("AttackDamageMax"),
        bat=g("AttackRate"), base_attack_speed=g("BaseAttackSpeed"),
        attack_point=g("AttackAnimationPoint"), attack_range=g("AttackRange"),
        attack_range_buffer=g("AttackRangeBuffer"), acquisition_range=g("AttackAcquisitionRange"),
        projectile_speed=(g("ProjectileSpeed") if ranged else None),
        move_speed=g("MovementSpeed"), turn_rate=g("MovementTurnRate"),
        vision_day=g("VisionDaytimeRange"), vision_night=g("VisionNighttimeRange"),
        ring_radius=g("RingRadius"), hull=str(h.get("BoundsHullName", base.get("BoundsHullName", ""))).replace(
            "DOTA_HULL_SIZE_", "").lower(),
        flying="FLY" in str(h.get("MovementCapabilities", "")),
        abilities=abil, talents=talents, facets=facets,
        enabled=str(h.get("Enabled", "0")) == "1",
    )
    return rec


# ----------------------------------------------------------------------------------------------- abilities
DMG = {"DAMAGE_TYPE_MAGICAL": "magical", "DAMAGE_TYPE_PHYSICAL": "physical", "DAMAGE_TYPE_PURE": "pure",
       "DAMAGE_TYPE_NONE": None, "DAMAGE_TYPE_HP_REMOVAL": "hp_removal"}


def build_ability(name, a, loc, hero=None, slot=None, is_item=False):
    beh_raw = flags(a.get("AbilityBehavior", ""), "DOTA_ABILITY_BEHAVIOR_")
    beh = sorted({BEHAVIOR_SHORT.get(b, b) for b in beh_raw})
    values = parse_values(a.get("AbilityValues"))
    rec = dict(name=name, hero=hero, slot=slot)
    rec["display"] = (loc.get("DOTA_Tooltip_ability_%s" % name) or loc.get("DOTA_Tooltip_Ability_%s" % name)
                      or name)
    rec["behavior"] = beh
    rec["target_team"] = (flags(a.get("AbilityUnitTargetTeam", ""), "DOTA_UNIT_TARGET_TEAM_") or [None])[0]
    rec["target_type"] = flags(a.get("AbilityUnitTargetType", ""), "DOTA_UNIT_TARGET_")
    rec["target_flags"] = flags(a.get("AbilityUnitTargetFlags", a.get("AbilityUnitTargetFlag", "")),
                                "DOTA_UNIT_TARGET_FLAG_")
    dt = a.get("AbilityUnitDamageType", a.get("AbilityDamageType"))
    rec["damage_type"] = DMG.get(dt, None) if dt else None
    imm = a.get("SpellImmunityType")
    rec["immunity"] = imm.replace("SPELL_IMMUNITY_", "").lower() if imm else None
    rec["pierces_immunity"] = (True if imm in ("SPELL_IMMUNITY_ENEMIES_YES", "SPELL_IMMUNITY_ALLIES_YES") else
                               False if imm in ("SPELL_IMMUNITY_ENEMIES_NO", "SPELL_IMMUNITY_ALLIES_NO",
                                                "SPELL_IMMUNITY_ALLIES_YES_ENEMIES_NO") else None)
    if imm == "SPELL_IMMUNITY_ALLIES_YES_ENEMIES_NO":
        rec["pierces_immunity"] = False
    disp = a.get("SpellDispellableType")
    rec["dispellable"] = disp.replace("SPELL_DISPELLABLE_", "").lower() if disp else None
    at = a.get("AbilityType", "")
    rec["ultimate"] = "ULTIMATE" in at
    rec["innate"] = str(a.get("Innate", "0")) == "1"
    ml = a.get("MaxLevel")
    try:
        rec["max_level"] = int(num(ml)) if ml is not None else (1 if rec["innate"] else 3 if rec["ultimate"] else 4)
    except ValueError:
        rec["max_level"] = None
    rec["hidden"] = "hidden" in beh
    rec["passive"] = "passive" in beh
    rec["has_scepter"] = str(a.get("HasScepterUpgrade", "0")) == "1"
    rec["has_shard"] = str(a.get("HasShardUpgrade", "0")) == "1"
    rec["granted_by_scepter"] = str(a.get("IsGrantedByScepter", "0")) == "1"
    rec["granted_by_shard"] = str(a.get("IsGrantedByShard", "0")) == "1"
    rec["shared_cooldown"] = a.get("AbilitySharedCooldown")
    rec["linked"] = a.get("LinkedAbility")
    # level fields: top level first, AbilityValues entries of the same name override (that is what the game reads)
    for kvk, field in LEVEL_FIELDS.items():
        v = levels(a.get(kvk))
        mods = None
        if kvk in values:
            vv = values.pop(kvk)
            if vv.get("v") is not None:
                v = vv["v"]
            mods = {k: vv[k] for k in ("talents", "scepter", "shard", "facets") if k in vv}
        rec[field] = v
        if mods:
            rec[field + "_mods"] = mods
    if rec["channel_time"] is None and "channel" in beh:
        for k in ("channel_time", "channel_duration", "max_channel_time"):
            if values.get(k, {}).get("v"):
                rec["channel_time"] = values[k]["v"]
                break
    rec["values"] = values
    if is_item:
        rec["cost"] = _try_num(a.get("ItemCost"))
        rec["shop_tags"] = [t for t in str(a.get("ItemShopTags", "")).split(";") if t]
        rec["item_quality"] = a.get("ItemQuality")
        rec["is_neutral"] = "ItemIsNeutralDrop" in a or str(a.get("ItemIsNeutralActiveDrop", "0")) == "1"
        rec["recipe"] = str(a.get("ItemRecipe", "0")) == "1"
        rec["purchasable"] = str(a.get("ItemPurchasable", "1")) == "1"
        rec["consumable"] = str(a.get("ItemPermanent", "1")) == "0"
        rec["initial_charges"] = _try_num(a.get("ItemInitialCharges"))
        rec["requirements"] = [r for r in (a.get("ItemRequirements") or {}).values() if isinstance(r, str)]
    return rec


def _try_num(s):
    try:
        return num(str(s)) if s is not None else None
    except ValueError:
        return None
