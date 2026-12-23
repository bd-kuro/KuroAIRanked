"""Stand-ins for a running game, enough to drive KuroBot's decision code without StarCraft II.
Not the game: positions, values and supply are whatever the test says they are."""
from types import SimpleNamespace

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

import kurobot


class FakeUnit:
    _next = 1000

    def __init__(self, type_id, pos=(0, 0), value=100, supply=2, tag=None):
        FakeUnit._next += 1
        self.tag = tag or FakeUnit._next
        self.type_id = type_id
        self.is_ready = True
        self.position = Point2(pos)
        self.value, self.supply = value, supply
        self.is_flying = self.is_snapshot = self.is_hallucination = False
        self.orders = []            # what it was told this test: ("attack"|"move", target)

    def distance_to(self, other):
        return self.position.distance_to(getattr(other, "position", other))

    def has_buff(self, buff):
        return False

    def attack(self, target):
        self.orders.append(("attack", getattr(target, "position", target)))

    def move(self, target):
        self.orders.append(("move", getattr(target, "position", target)))

    def __call__(self, *a, **k):
        self.orders.append(("ability", a))


class FakeUnits(list):
    @property
    def amount(self):
        return len(self)

    @property
    def tags(self):
        return {u.tag for u in self}

    @property
    def ready(self):
        return self

    @property
    def idle(self):
        return FakeUnits(u for u in self if not u.orders)

    @property
    def center(self):
        return Point2((sum(u.position.x for u in self) / len(self), sum(u.position.y for u in self) / len(self)))

    def __call__(self, type_id):
        return self.of_type({type_id})

    def filter(self, pred):
        return FakeUnits(u for u in self if pred(u))

    def of_type(self, types):
        types = types if isinstance(types, (set, frozenset, list, tuple)) else {types}
        return FakeUnits(u for u in self if u.type_id in types)

    def exclude_type(self, types):
        return FakeUnits(u for u in self if u.type_id not in types)

    def tags_in(self, tags):
        return FakeUnits(u for u in self if u.tag in tags)

    def tags_not_in(self, tags):
        return FakeUnits(u for u in self if u.tag not in tags)

    def closer_than(self, d, pos):
        return FakeUnits(u for u in self if u.distance_to(pos) < d)

    def further_than(self, d, pos):
        return FakeUnits(u for u in self if u.distance_to(pos) > d)

    def closest_to(self, pos):
        return min(self, key=lambda u: u.distance_to(pos))

    def subgroup(self, units):
        return FakeUnits(units)

    def sorted_by_distance_to(self, pos):
        return FakeUnits(sorted(self, key=lambda u: u.distance_to(pos)))

    def sorted(self, key, reverse=False):
        return FakeUnits(sorted(self, key=key, reverse=reverse))

    def take(self, n):
        return FakeUnits(self[:n])

    @property
    def first(self):
        return self[0]


HOME, RALLY, ENEMY_NATURAL, ENEMY_MAIN = (20, 20), (30, 30), (150, 150), (170, 170)


class FakeBot(kurobot.KuroBot):
    """KuroBot with the game replaced by plain attributes. Zerg, so no race-specific attack timing."""

    def __init__(self, mmr=3050, style="standard", t=720.0):
        super().__init__(str(mmr), profile=dict(style=style, log_dir="/nonexistent"))
        self._t = t
        self.cfg["misjudge"] = 0.0          # read fights exactly, so the tests are about the rules
        self.cfg["decide"] = 0.0
        self.hands_u = 0.5                  # every fake bot has the median hands (APM_BANDS, ORDERS_PM)
        self.next_poke_at = None            # no pokes unless a test asks for them
        self.next_lapse_at = None           # no attention lapses unless a test asks for them
        self.race = Race.Zerg
        self.lines = []
        self.units = FakeUnits()
        self.enemy_units = FakeUnits()
        self.enemy_structures = FakeUnits()
        self.structures = FakeUnits()
        self.townhalls = FakeUnits()
        self.gas_buildings = FakeUnits()
        self.workers = FakeUnits()
        self.threats = FakeUnits()
        self.minerals, self.vespene = 400, 100
        self.supply_used, self.supply_workers = 100, 50
        self.score = SimpleNamespace(killed_minerals_army=0, killed_vespene_army=0,
                                     lost_minerals_army=0, lost_vespene_army=0)
        self.state = SimpleNamespace(score=self.score, chat=[], game_loop=0)     # one frame: cached library properties stay as set
        self.scout_targets = [Point2(ENEMY_MAIN)]
        self.pending_upgrades = {}
        self.mineral_field = FakeUnits()
        self.expansion_locations_list = []
        self.client = SimpleNamespace(query_pathing=self._path)
        self.path_calls = 0

    async def _path(self, a, b):
        self.path_calls += 1
        return a.distance_to(b) * 1.2

    @property
    def start_location(self):
        return Point2(HOME)

    @property
    def enemy_start(self):
        return Point2(ENEMY_MAIN)

    # --- the clock and the library calls the decision code makes
    @property
    def time(self):
        return self._t

    @property
    def time_formatted(self):
        return f"{int(self._t) // 60:02}:{int(self._t) % 60:02}"

    def log(self, msg):
        self.lines.append(msg)

    def calculate_supply_cost(self, type_id):
        return 2

    def calculate_unit_value(self, type_id):
        return SimpleNamespace(minerals=100, vespene=0)

    def unit_value(self, units):
        return sum(u.value for u in units)

    def note_enemy_army(self):
        # same as the real one, but with the test's unit values
        super().note_enemy_army()
        for e in self.enemy_units:
            if e.tag in self.enemy_army_seen:
                self.enemy_army_seen[e.tag] = (e.value, self._t)

    def noticed_threats(self):
        return self.threats

    def threats_near_bases(self):
        return self.threats

    def rally_point(self):
        return Point2(RALLY)

    def micro_unit(self, u, target_pos):
        return False

    def already_pending_upgrade(self, up):
        return self.pending_upgrades.get(up, 0)

    def already_pending(self, t):
        return 0

    def count_with_pending(self, t):
        return self.structures.of_type({t}).amount

    def en_route(self, t):
        return 0

    # --- helpers for tests
    def army(self, n, pos=RALLY, value=100):
        us = [FakeUnit(T.ROACH, pos, value=value) for _ in range(n)]
        self.units = FakeUnits(list(self.units) + us)
        return us

    def enemy(self, n, pos, value=100):
        us = [FakeUnit(T.STALKER, pos, value=value) for _ in range(n)]
        self.enemy_units = FakeUnits(list(self.enemy_units) + us)
        return us

    def tick(self, dt=1.0):
        """One look: what track_enemy and army_control do in a step."""
        self._t += dt
        self.track_enemy()
        self.army_control()

    def last_orders(self, units):
        return [u.orders[-1] if u.orders else None for u in units]
