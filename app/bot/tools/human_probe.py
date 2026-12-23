"""Real StarCraft II games, bot against bot, counting the things that give a bot away.

    python human_probe.py --app <folder with bot/ and kuroladder/> --map <file.SC2Map> --out <folder>
                          [--games 4] [--mmr 3600] [--sc2 <StarCraft II folder>] [--limit 1200]

Needs StarCraft II. --app picks the copy of the bot to test, so the same probe measures an old checkout and
a new one. Opens two small game windows per game. Prints one JSON line per game and a total:
  stranded_s   seconds a sieged tank / buried mine sat 25+ from the rally with no attack going on
  stranded_max longest one of them sat like that in a row (a few seconds is a person's delay)
  chasers      most workers chasing one scouting worker at the same time (before 5:00)
  chase_far    furthest a chasing worker got from its own main (before 5:00)
  hidden_hits  times its units were hurt with no enemy in view for 15 range
  scans        scanner sweeps ordered
  errors       exceptions inside the bot
  turns        attacks called off within 5 s of being ordered
  hall_fails   the game's own reason for each refused town hall order: [second, race, reason, minerals, from spot, nearest units]
It also names every ability its own units used that the library does not know ("unknown").
"""
import argparse
import json
import os
import sys

PAIRS = [("terran", "protoss"), ("terran", "zerg"), ("protoss", "zerg"), ("terran", "terran")]
KEYS = ("stranded_s", "stranded_max", "chasers", "chase_far", "hidden_hits", "scans", "errors", "turns")


NAMES = {}          # ability number -> the game's own name for it


def name_abilities():
    from sc2 import game_data
    init = game_data.GameData.__init__

    def __init__(self, data):
        NAMES.update({a.ability_id: f"{a.link_name}/{a.button_name}" for a in data.abilities})
        init(self, data)
    game_data.GameData.__init__ = __init__


def instrument(kurobot, A, T, found):
    """Wrap KuroBot so each game's bots fill found[id(bot)]. Reads only; the bot's decisions are untouched."""
    from sc2.data import ActionResult
    cls = kurobot.KuroBot
    step, hurt, after = cls._step, cls.on_unit_took_damage, cls._after_step
    write = cls.log
    dug_in = {T.SIEGETANKSIEGED, T.WIDOWMINEBURROWED}

    def row(b):
        return found.setdefault(id(b), dict.fromkeys(KEYS, 0))

    async def _step(self, iteration):
        await step(self, iteration)
        r, now = row(self), self.time
        r["race"], r["t"], r["errors"] = self.race.name, round(now), getattr(self, "error_count", 0) + len(getattr(self, "_err_times", {}))
        dt, self._probe_t = now - getattr(self, "_probe_t", now), now
        for u in self.units | self.structures:
            for o in u._proto.orders:
                if A(o.ability_id) == A.NULL_NULL:
                    r.setdefault("unknown", {})[o.ability_id] = f"{u.type_id.name}: {NAMES.get(o.ability_id)}"
        for e in self.state.action_errors:
            w = self.units.find_by_tag(e.unit_tag)
            if e.ability_id in {self.game_data.units[t.value]._proto.ability_id for t in (T.COMMANDCENTER, T.NEXUS, T.HATCHERY)}:
                spot = min(self.expansion_locations_list, key=w.distance_to) if w else None
                close = [f"{'own' if u.is_mine else 'other'} {u.type_id.name} {u.distance_to(spot):.1f}" for u in
                         (self.all_units.closer_than(4, spot) if spot else [])]
                r.setdefault("hall_fails", []).append([round(now), self.race.name, ActionResult(e.result).name, self.minerals,
                                                       round(w.distance_to(spot), 1) if w else None, close[:6]])
        if not self.townhalls:
            return
        if not self.attacking and not self.threats_near_bases():
            rally = self.rally_point()
            left = self.units.of_type(dug_in).filter(lambda u: u.distance_to(rally) > 25).tags
            r["stranded_s"] += dt * len(left)
            self._probe_left = {tag: getattr(self, "_probe_left", {}).get(tag, 0) + dt for tag in left}
            r["stranded_max"] = max([r["stranded_max"], *self._probe_left.values()])
        if now < 300:
            foes = {e.tag for e in self.enemy_units.of_type(kurobot.WORKERS)}
            out = [w for w in self.workers if w.is_attacking and w.order_target in foes and w.tag != self.cheese_worker]
            r["chasers"] = max(r["chasers"], len(out))
            r["chase_far"] = max([r["chase_far"]] + [round(w.distance_to(self.start_location)) for w in out])

    def log(self, msg):
        # (from the log: both switches can happen inside one step)
        if "attack over" in msg:
            row(self)["turns"] += self.time - getattr(self, "_probe_out", -99) < 5
        elif any(w in msg for w in ("moving out", "back out", "going for the kill", "timing attack")):
            self._probe_out = self.time
        return write(self, msg)

    async def on_unit_took_damage(self, unit, amount):
        await hurt(self, unit, amount)
        near = [e for e in list(self.enemy_units) + list(self.enemy_structures)
                if e.is_visible and e.can_be_attacked and e.distance_to(unit) < 15]
        if not near and amount > 20:
            row(self)["hidden_hits"] += 1

    async def _after_step(self):
        row(self)["scans"] += sum(a.ability == A.SCANNERSWEEP_SCAN for a in self.actions)
        return await after(self)

    cls._step, cls.on_unit_took_damage, cls._after_step, cls.log = _step, on_unit_took_damage, _after_step, log


def main():
    ap = argparse.ArgumentParser()
    for k in ("--app", "--map", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--games", type=int, default=4)
    ap.add_argument("--mmr", type=int, default=3600)
    ap.add_argument("--limit", type=int, default=1200)
    ap.add_argument("--sc2")
    o = ap.parse_args()
    app, out = os.path.abspath(o.app), os.path.abspath(o.out)
    os.makedirs(out, exist_ok=True)
    sys.path[:0] = [os.path.join(app, "bot"), app]
    if o.sc2:
        os.environ["SC2PATH"] = o.sc2
    if sys.platform == "win32":
        os.environ["__COMPAT_LAYER"] = "RunAsInvoker"
    import asyncio

    import kurobot
    import match_runner
    from sc2.ids.ability_id import AbilityId as A
    from sc2.ids.unit_typeid import UnitTypeId as T
    found, rows = {}, []
    name_abilities()
    instrument(kurobot, A, T, found)
    for i in range(o.games):
        found.clear()
        a, b = PAIRS[i % len(PAIRS)]
        seat = lambda race, name: dict(name=name, race=race, mmr=o.mmr, engine="kurobot", profile=dict(style="standard"))  # noqa: E731
        match_runner.CFG = dict(match_id=f"probe{i}", mode="bot_test", map_path=os.path.abspath(o.map), time_limit=o.limit,
                                human=seat(a, "A"), bot=seat(b, "B"), log_dir=out,
                                replay_path=os.path.join(out, f"game{i}.SC2Replay"))
        res = asyncio.run(match_runner.run_match())
        game = dict(game=i, outcome=res["outcome"], reason=res["reason"], duration=res["duration"],
                    bots=[{k: round(v, 1) if isinstance(v, float) else v for k, v in r.items()} for r in found.values()])
        rows += found.values()
        print(json.dumps(game), flush=True)
    print(json.dumps(dict(app=app, bots=len(rows), total={k: round(sum(r[k] for r in rows), 1) for k in KEYS})))


if __name__ == "__main__":
    main()
