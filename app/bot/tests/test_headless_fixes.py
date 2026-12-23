"""Fixes from headless KuroBot-vs-KuroBot games (tools/sc2_linux_run.py, 18 Dec)."""
import asyncio
from types import SimpleNamespace

from sc2.data import Race
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

from fakes import FakeBot, FakeUnit, FakeUnits
from test_terran_relocation import HOME, LAND, Production, setup_game


def test_flying_building_keeps_its_landing_order():
    """A barracks flying home from a proxy got a new landing spot every 5 s for 90 s."""
    b = Production(T.BARRACKSFLYING, 77, pos=Point2((120, 120)))
    bot = setup_game(b)
    bot.lift_reason[b.tag] = "relocate"
    bot.land_order_time[b.tag] = bot.time - 10
    b.orders = ["land"]
    asyncio.run(bot.terran_lift_manager(LAND))
    assert b.commands == []
    b.orders = []                       # arrived and the spot was taken: it looks again
    asyncio.run(bot.terran_lift_manager(LAND))
    assert [a for a, _ in b.commands] == [A.LAND_BARRACKS]


def _cheese_bot(minerals):
    bot = FakeBot(mmr=3000, t=150)
    bot.race = Race.Terran
    bot.cheese = "proxy_rax"
    bot.cheese_spot = Point2((100, 100))
    bot.game_info = SimpleNamespace(map_center=Point2((80, 80)))
    builder = FakeUnit(T.SCV, (98, 98))
    builder.is_constructing_scv = True
    bot.cheese_worker_unit = lambda: builder
    rax = [FakeUnit(T.BARRACKS, (100, 100)) for _ in range(2)]
    for r in rax:
        r.is_ready = False
    depot = FakeUnit(T.SUPPLYDEPOT, HOME)
    for u in rax + [depot]:
        u.train = lambda *a, **k: False
    bot.structures = FakeUnits(rax + [depot])
    bot.minerals = minerals
    bot.supply_workers = 16
    bot.supply_left = 6
    bot.can_afford = lambda _: True
    bot.count_with_pending = lambda t: 2
    bot.make_workers = lambda _: None

    async def no_supply(_):
        return None
    bot.build_supply = no_supply
    bot.built = []

    async def build(kind, near=None, **kw):
        bot.built.append((kind, near))
    bot.build = build
    return bot


def test_proxy_bank_adds_production_at_home():
    """With the proxy SCV busy and 900 banked, a barracks goes down at home instead of floating."""
    bot = _cheese_bot(900)
    asyncio.run(bot.cheese_proxy(T.BARRACKS, T.MARINE, T.SUPPLYDEPOT, T.SCV, 2))
    assert len(bot.built) == 1 and bot.built[0][0] == T.BARRACKS
    assert bot.built[0][1].distance_to(HOME) < 12


def test_proxy_small_bank_adds_nothing_at_home():
    bot = _cheese_bot(300)
    asyncio.run(bot.cheese_proxy(T.BARRACKS, T.MARINE, T.SUPPLYDEPOT, T.SCV, 2))
    assert bot.built == []


def _dt_bot(minerals, dts=0, shrine=True):
    bot = FakeBot(mmr=2900, t=420)
    bot.race = Race.Protoss
    bot.cheese = "dt"
    bot.game_info = SimpleNamespace(map_center=Point2((80, 80)))
    trained = []

    class Gate(FakeUnit):
        def train(self, unit, **k):
            trained.append(unit)
            bot.minerals -= 100
            return True
    pylon = FakeUnit(T.PYLON, (30, 30))
    gate = Gate(T.GATEWAY, (32, 32))
    gate.orders = []
    parts = [pylon, gate, FakeUnit(T.CYBERNETICSCORE, (34, 30)), FakeUnit(T.TWILIGHTCOUNCIL, (34, 34))]
    if shrine:
        parts.append(FakeUnit(T.DARKSHRINE, (36, 34)))
    bot.structures = FakeUnits(parts)
    bot.units = FakeUnits([FakeUnit(T.DARKTEMPLAR, (40, 40)) for _ in range(dts)]
                          + [FakeUnit(T.STALKER, (30, 30)) for _ in range(2)])
    bot.minerals, bot.vespene, bot.supply_left = minerals, 0, 20
    bot.can_afford = lambda t: bot.minerals >= 100
    bot.make_workers = lambda _: None
    bot.chrono = lambda: None
    bot.take_gas = lambda n: None
    bot.research_list = lambda ups: None
    bot.already_pending_upgrade = lambda u: 0

    async def nothing(*a, **k):
        return None
    bot.build_supply = bot.build = bot.expand = nothing
    bot.bases = lambda: 2
    bot.trained = trained
    return bot


def test_dt_rush_spends_spare_minerals_on_zealots():
    """A Platinum DT rush sat on 5,400 minerals at 9:00 with three gates (headless game b1_3000/g004)."""
    bot = _dt_bot(900, shrine=False)
    asyncio.run(bot.cheese_dt())
    assert T.ZEALOT in bot.trained


def test_dt_rush_keeps_money_for_dts():
    bot = _dt_bot(450, shrine=True)
    asyncio.run(bot.cheese_dt())
    assert bot.trained == []        # 450 - 250 for the DTs is under the spare line


def test_dt_build_ends_once_dts_are_out_and_money_piles_up():
    bot = _dt_bot(1200, dts=2)
    asyncio.run(bot.cheese_dt())
    assert bot.cheese is None
    assert bot.attacking and bot.wave_tags == bot.units(T.DARKTEMPLAR).tags     # and the DTs still go in
