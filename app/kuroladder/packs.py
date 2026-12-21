"""Local bot-pack loader for optional supporter and custom packs.

The core ladder always registers KuroBot and the built-in league tiers. Extra packs
are ordinary folders under ``packs/`` (or ``KL_PACKS``). A missing or empty packs
directory is a no-op. A present pack with a bad manifest, missing entrypoint,
duplicate id, or invalid schema is rejected with ``PackError`` and is never loaded.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import threading

from .core import LEAGUES, app_root

SCHEMA = 1
ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
ENTRY_RE = re.compile(r"^[A-Za-z0-9_./-]+\.py:[A-Za-z_][A-Za-z0-9_]*$")
RACES = ("terran", "zerg", "protoss", "random")
CORE_BOT_ID = "kurobot"
CORE_TIER_IDS = tuple(key for key, _name, _lo, _hi in LEAGUES) + ("grandmaster",)

_LOCK = threading.RLock()
_REGISTRY = None


class PackError(ValueError):
    """A pack on disk failed the manifest or entrypoint contract."""

    def __init__(self, message, path=None):
        super().__init__(message)
        self.path = path


def packs_dir() -> str:
    """Directory scanned for pack folders. ``KL_PACKS`` overrides ``<app root>/packs``."""
    override = (os.environ.get("KL_PACKS") or "").strip()
    if override:
        return override
    return os.path.join(app_root(), "packs")


def _require_id(value, what, path):
    if not isinstance(value, str) or not ID_RE.match(value):
        raise PackError("%s must be a lowercase id matching %s." % (what, ID_RE.pattern), path)
    return value


def _require_str(value, what, path, maxlen=120):
    if not isinstance(value, str) or not value.strip():
        raise PackError("%s must be a non-empty string." % what, path)
    text = value.strip()
    if len(text) > maxlen:
        raise PackError("%s is longer than %d characters." % (what, maxlen), path)
    return text


def _require_list(value, what, path):
    if value is None:
        return []
    if not isinstance(value, list):
        raise PackError("%s must be a list." % what, path)
    return value


def _inside(pack_dir, candidate):
    pack_real = os.path.realpath(pack_dir)
    cand_real = os.path.realpath(candidate)
    try:
        return os.path.commonpath([pack_real, cand_real]) == pack_real
    except ValueError:
        return False


def _load_manifest(pack_dir):
    path = os.path.join(pack_dir, "manifest.json")
    if not os.path.isfile(path):
        raise PackError("Pack is missing manifest.json.", pack_dir)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise PackError("manifest.json is not valid JSON: %s." % e, path) from e
    except OSError as e:
        raise PackError("Could not read manifest.json: %s." % e, path) from e
    if not isinstance(data, dict):
        raise PackError("manifest.json must be a JSON object.", path)
    return data, path


def _parse_entrypoint(entrypoint, pack_dir, manifest_path):
    if not isinstance(entrypoint, str) or not ENTRY_RE.match(entrypoint):
        raise PackError(
            "entrypoint must look like 'bot.py:create_bot' (relative .py file and callable name).",
            manifest_path,
        )
    rel, _name = entrypoint.split(":", 1)
    if rel.startswith("/") or rel.startswith("\\") or ".." in rel.split("/"):
        raise PackError("entrypoint path must stay inside the pack folder.", manifest_path)
    full = os.path.normpath(os.path.join(pack_dir, rel))
    if not _inside(pack_dir, full):
        raise PackError("entrypoint path must stay inside the pack folder.", manifest_path)
    if not os.path.isfile(full):
        raise PackError("entrypoint file is missing: %s." % rel, manifest_path)
    return entrypoint, full


def _import_callable(entrypoint, pack_dir, module_key):
    rel, attr = entrypoint.split(":", 1)
    full = os.path.normpath(os.path.join(pack_dir, rel))
    mod_name = "kuro_pack_%s" % re.sub(r"[^A-Za-z0-9_]", "_", module_key)
    spec = importlib.util.spec_from_file_location(mod_name, full)
    if spec is None or spec.loader is None:
        raise PackError("Could not load entrypoint %s." % entrypoint, full)
    module = importlib.util.module_from_spec(spec)
    added = False
    if pack_dir not in sys.path:
        sys.path.insert(0, pack_dir)
        added = True
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        raise PackError("entrypoint %s failed to import: %s" % (entrypoint, e), full) from e
    finally:
        if added:
            try:
                sys.path.remove(pack_dir)
            except ValueError:
                pass
    fn = getattr(module, attr, None)
    if not callable(fn):
        raise PackError("entrypoint %s is missing callable %s." % (entrypoint, attr), full)
    return fn


def _parse_races(value, path):
    if value is None:
        return list(RACES)
    if not isinstance(value, list) or not value:
        raise PackError("races must be a non-empty list.", path)
    out = []
    for item in value:
        if item not in RACES:
            raise PackError("races entries must be one of %s." % ", ".join(RACES), path)
        if item not in out:
            out.append(item)
    return out


def _parse_bot(raw, pack_dir, manifest_path, pack_id):
    if not isinstance(raw, dict):
        raise PackError("each bot must be an object.", manifest_path)
    bot_id = _require_id(raw.get("id"), "bot.id", manifest_path)
    name = _require_str(raw.get("name"), "bot.name", manifest_path)
    entrypoint, _full = _parse_entrypoint(raw.get("entrypoint"), pack_dir, manifest_path)
    races = _parse_races(raw.get("races"), manifest_path)
    factory = _import_callable(entrypoint, pack_dir, "%s_%s" % (pack_id, bot_id))
    return dict(id=bot_id, name=name, pack=pack_id, entrypoint=entrypoint, races=races,
                factory=factory, core=False)


def _parse_tier(raw, manifest_path, pack_id):
    if not isinstance(raw, dict):
        raise PackError("each tier must be an object.", manifest_path)
    tier_id = _require_id(raw.get("id"), "tier.id", manifest_path)
    name = _require_str(raw.get("name"), "tier.name", manifest_path)
    bot_id = raw.get("bot_id")
    if bot_id is not None:
        bot_id = _require_id(bot_id, "tier.bot_id", manifest_path)
    mmr_min = raw.get("mmr_min")
    mmr_max = raw.get("mmr_max")
    for label, value in (("mmr_min", mmr_min), ("mmr_max", mmr_max)):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise PackError("tier.%s must be a number." % label, manifest_path)
    if mmr_min is not None and mmr_max is not None and float(mmr_min) > float(mmr_max):
        raise PackError("tier.mmr_min cannot be greater than tier.mmr_max.", manifest_path)
    return dict(id=tier_id, name=name, pack=pack_id, bot_id=bot_id,
                mmr_min=None if mmr_min is None else float(mmr_min),
                mmr_max=None if mmr_max is None else float(mmr_max),
                core=False)


def _parse_matchup(raw, manifest_path, pack_id):
    if not isinstance(raw, dict):
        raise PackError("each matchup must be an object.", manifest_path)
    match_id = _require_id(raw.get("id"), "matchup.id", manifest_path)
    name = _require_str(raw.get("name"), "matchup.name", manifest_path)
    human = raw.get("human_race")
    bot = raw.get("bot_race")
    if human not in RACES:
        raise PackError("matchup.human_race must be one of %s." % ", ".join(RACES), manifest_path)
    if bot not in RACES:
        raise PackError("matchup.bot_race must be one of %s." % ", ".join(RACES), manifest_path)
    bot_id = raw.get("bot_id") or CORE_BOT_ID
    bot_id = _require_id(bot_id, "matchup.bot_id", manifest_path)
    return dict(id=match_id, name=name, pack=pack_id, human_race=human, bot_race=bot,
                bot_id=bot_id, core=False)


def load_pack(pack_dir):
    """Validate and import one pack folder. Raises PackError on any contract failure."""
    pack_dir = os.path.abspath(pack_dir)
    if not os.path.isdir(pack_dir):
        raise PackError("Pack folder does not exist.", pack_dir)
    data, manifest_path = _load_manifest(pack_dir)
    schema = data.get("schema")
    if schema != SCHEMA:
        raise PackError("manifest schema must be %d." % SCHEMA, manifest_path)
    pack_id = _require_id(data.get("id"), "id", manifest_path)
    name = _require_str(data.get("name"), "name", manifest_path)
    version = _require_str(data.get("version"), "version", manifest_path, maxlen=40)
    bots_raw = _require_list(data.get("bots"), "bots", manifest_path)
    tiers_raw = _require_list(data.get("tiers"), "tiers", manifest_path)
    matchups_raw = _require_list(data.get("matchups"), "matchups", manifest_path)
    if not (bots_raw or tiers_raw or matchups_raw):
        raise PackError("pack must declare at least one bot, tier, or matchup.", manifest_path)

    bots, tiers, matchups = [], [], []
    seen_bots, seen_tiers, seen_matchups = set(), set(), set()
    for raw in bots_raw:
        bot = _parse_bot(raw, pack_dir, manifest_path, pack_id)
        if bot["id"] in seen_bots:
            raise PackError("duplicate bot id %s in pack %s." % (bot["id"], pack_id), manifest_path)
        seen_bots.add(bot["id"])
        bots.append(bot)
    for raw in tiers_raw:
        tier = _parse_tier(raw, manifest_path, pack_id)
        if tier["id"] in seen_tiers:
            raise PackError("duplicate tier id %s in pack %s." % (tier["id"], pack_id), manifest_path)
        seen_tiers.add(tier["id"])
        tiers.append(tier)
    for raw in matchups_raw:
        matchup = _parse_matchup(raw, manifest_path, pack_id)
        if matchup["id"] in seen_matchups:
            raise PackError("duplicate matchup id %s in pack %s." % (matchup["id"], pack_id), manifest_path)
        seen_matchups.add(matchup["id"])
        matchups.append(matchup)
    return dict(id=pack_id, name=name, version=version, path=pack_dir,
                bots=bots, tiers=tiers, matchups=matchups)


def _create_kurobot(mmr, profile=None):
    bot_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot")
    if bot_dir not in sys.path:
        sys.path.insert(0, bot_dir)
    from kurobot import KuroBot
    level = str(int(mmr)) if not isinstance(mmr, str) else mmr
    return KuroBot(level, profile=profile or {})


def core_registry():
    """Built-in bots and league tiers. Always present, with or without packs."""
    bots = {
        CORE_BOT_ID: dict(
            id=CORE_BOT_ID, name="KuroBot", pack=None, entrypoint="kurobot:KuroBot",
            races=list(RACES), factory=_create_kurobot, core=True,
        )
    }
    tiers = {}
    for key, name, lo, hi in LEAGUES:
        tiers[key] = dict(id=key, name=name, pack=None, bot_id=CORE_BOT_ID,
                          mmr_min=float(lo), mmr_max=float(hi if hi < 99999 else 10000), core=True)
    tiers["grandmaster"] = dict(id="grandmaster", name="Grandmaster", pack=None, bot_id=CORE_BOT_ID,
                                mmr_min=5350.0, mmr_max=10000.0, core=True)
    return dict(bots=bots, tiers=tiers, matchups={}, packs=[], errors=[], packs_dir=packs_dir())


def _iter_pack_dirs(root):
    try:
        names = sorted(os.listdir(root))
    except OSError as e:
        raise PackError("Could not read packs directory: %s." % e, root) from e
    out = []
    for name in names:
        if name.startswith("."):
            continue
        path = os.path.join(root, name)
        if os.path.isdir(path):
            out.append(path)
    return out


def load_registry(path=None, strict=False):
    """Load core bots/tiers plus every valid pack under ``path``.

    Missing or empty directories return the core registry unchanged.
    Invalid packs raise ``PackError`` when ``strict`` is true. Otherwise the
    error is recorded on the registry and that pack is not loaded.
    """
    root = os.path.abspath(path if path is not None else packs_dir())
    registry = core_registry()
    registry["packs_dir"] = root
    if not os.path.isdir(root):
        return registry
    pack_dirs = _iter_pack_dirs(root)
    if not pack_dirs:
        return registry

    seen_packs = set()
    for pack_dir in pack_dirs:
        try:
            pack = load_pack(pack_dir)
            if pack["id"] in seen_packs:
                raise PackError("duplicate pack id %s." % pack["id"], pack_dir)
            for bot in pack["bots"]:
                if bot["id"] in registry["bots"]:
                    raise PackError("duplicate bot id %s." % bot["id"], pack_dir)
            for tier in pack["tiers"]:
                if tier["id"] in registry["tiers"] or tier["id"] in CORE_TIER_IDS:
                    raise PackError("duplicate tier id %s." % tier["id"], pack_dir)
            for matchup in pack["matchups"]:
                if matchup["id"] in registry["matchups"]:
                    raise PackError("duplicate matchup id %s." % matchup["id"], pack_dir)
            known_bots = set(registry["bots"]) | {b["id"] for b in pack["bots"]}
            for tier in pack["tiers"]:
                if tier["bot_id"] and tier["bot_id"] not in known_bots:
                    raise PackError("tier %s references unknown bot_id %s." % (tier["id"], tier["bot_id"]), pack_dir)
            for matchup in pack["matchups"]:
                if matchup["bot_id"] not in known_bots:
                    raise PackError("matchup %s references unknown bot_id %s." % (matchup["id"], matchup["bot_id"]), pack_dir)
        except PackError as e:
            if strict:
                raise
            registry["errors"].append(dict(path=e.path or pack_dir, error=str(e)))
            continue
        seen_packs.add(pack["id"])
        registry["packs"].append(dict(id=pack["id"], name=pack["name"], version=pack["version"], path=pack["path"]))
        for bot in pack["bots"]:
            registry["bots"][bot["id"]] = bot
        for tier in pack["tiers"]:
            registry["tiers"][tier["id"]] = tier
        for matchup in pack["matchups"]:
            registry["matchups"][matchup["id"]] = matchup
    return registry


def load(force=False, path=None, strict=False):
    """Return the process registry, loading packs on first use."""
    global _REGISTRY
    with _LOCK:
        if _REGISTRY is None or force or path is not None:
            _REGISTRY = load_registry(path=path, strict=strict)
        return _REGISTRY


def reset():
    """Drop the cached registry. Tests use this between cases."""
    global _REGISTRY
    with _LOCK:
        _REGISTRY = None


def create_bot(bot_id, mmr, profile=None, registry=None):
    """Instantiate a registered bot. Unknown ids raise PackError."""
    registry = registry or load()
    bot_id = bot_id or CORE_BOT_ID
    spec = registry["bots"].get(bot_id)
    if spec is None:
        raise PackError("Unknown bot id %s." % bot_id)
    profile = dict(profile or {})
    factory = spec["factory"]
    try:
        bot = factory(mmr, profile)
    except TypeError:
        bot = factory(str(mmr), profile)
    if bot is None:
        raise PackError("Bot %s factory returned None." % bot_id)
    return bot


def create_match_bot(bcfg, registry=None):
    """Build the opponent AI from a match_runner bot config."""
    bcfg = bcfg or {}
    bot_id = bcfg.get("engine") or bcfg.get("bot_engine") or CORE_BOT_ID
    profile = dict(bcfg.get("profile") or {})
    profile.setdefault("name", bcfg.get("name", "KuroBot"))
    return create_bot(bot_id, bcfg.get("mmr", 3000), profile, registry=registry)


def public_view(registry=None):
    """JSON-safe registry snapshot for the local API. Factories are omitted."""
    registry = registry or load()
    bots = []
    for spec in registry["bots"].values():
        bots.append(dict(id=spec["id"], name=spec["name"], pack=spec["pack"],
                         races=list(spec["races"]), core=bool(spec["core"])))
    tiers = []
    for spec in registry["tiers"].values():
        tiers.append(dict(id=spec["id"], name=spec["name"], pack=spec["pack"],
                          bot_id=spec.get("bot_id"), mmr_min=spec.get("mmr_min"),
                          mmr_max=spec.get("mmr_max"), core=bool(spec["core"])))
    matchups = [dict(m) for m in registry["matchups"].values()]
    return dict(
        packs_dir=registry.get("packs_dir") or packs_dir(),
        packs=list(registry["packs"]),
        bots=bots,
        tiers=tiers,
        matchups=matchups,
        errors=list(registry["errors"]),
        core_bot=CORE_BOT_ID,
    )
