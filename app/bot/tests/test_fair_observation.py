"""Synthetic protocol observations through the installed BurnySC2 adapter, no game."""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from s2clientprotocol import raw_pb2 as raw, sc2api_pb2 as api
from sc2.client import Client
from sc2.constants import IS_STRUCTURE
from sc2.data import CloakState as C, DisplayType as D, Race
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.position import Point2

from kurobot import KuroBot


HOME = Point2((10, 10))
FIRST = Point2((80, 80))
SECOND = Point2((10, 80))
THIRD = Point2((80, 10))


def unit(tag, kind=T.DARKTEMPLAR, display=D.Visible, cloak=C.NotCloaked, pos=FIRST, **fields):
    enemy = raw.Unit(tag=tag, unit_type=kind.value, alliance=raw.Enemy,
                     display_type=display.value, cloak=cloak.value, **fields)
    enemy.pos.x, enemy.pos.y = pos
    return enemy


def game(starts=(FIRST,), requested=Race.Random, build=90000):
    b = KuroBot("3050")
    b.log = Mock()
    b.distance_calculation_method = 0
    info = NS(player_start_location=HOME, start_locations=list(starts),
              players=[NS(id=2, race=requested)], player_races={1: Race.Terran.value, 2: requested.value})
    data = NS(units={})
    for kind in (T.DARKTEMPLAR, T.NEXUS, T.DARKSHRINE, T.LURKERMPBURROWED, T.ZERGLING):
        attrs = [IS_STRUCTURE] if kind in (T.NEXUS, T.DARKSHRINE) else []
        race = Race.Zerg if kind in (T.LURKERMPBURROWED, T.ZERGLING) else Race.Protoss
        data.units[kind.value] = NS(_proto=NS(attributes=attrs, race=race.value), name=kind.name)
    b._prepare_start(Client(object()), 1, info, data, base_build=build)
    b._expansion_positions_list = [HOME, *starts]
    b.state = NS(game_loop=0)
    asyncio.run(b.on_start())
    b.maybe_gg = AsyncMock(return_value=True)  # stop at the first consumer of the observation
    b.calculate_unit_value = lambda _: NS(minerals=100, vespene=50)
    return b


def prepare(b, *objects, vision=()):
    obs = raw.ObservationRaw(units=objects)
    grid = np.zeros((96, 96), dtype=np.uint8)
    for p in vision:
        grid[int(p.y), int(p.x)] = 2
    state = NS(game_loop=b.state.game_loop + 224, common=api.PlayerCommon(),
               observation_raw=obs, effects=set(), visibility=NS(data_numpy=grid), score=NS())
    response = api.Response()
    pathing = response.game_info.start_raw.pathing_grid
    pathing.size.x = pathing.size.y = 8
    pathing.data = bytes(8)
    b._prepare_step(state, response)
    b.is_visible = lambda p: p in vision


def observe(b, *objects, vision=()):
    prepare(b, *objects, vision=vision)
    asyncio.run(b._step(1))
    b.track_enemy()


def test_join_requests_shadows_without_opening_a_socket():
    client = Client(object())
    client._execute = AsyncMock(return_value=NS(join_game=NS(player_id=1)))
    asyncio.run(client.join_game("test", Race.Terran))
    opts = client._execute.await_args.kwargs["join_game"].options
    assert opts.raw and opts.show_cloaked and opts.show_burrowed_shadows


def test_adapter_exposes_nonvisible_enemies_and_resolves_random_before_step():
    b = game()
    prepare(b, unit(1, cloak=C.Cloaked), unit(2, display=D.Snapshot),
            unit(3, display=D.Hidden), unit(4, T.NEXUS, D.Snapshot),
            unit(5, is_blip=True), unit(6, display=D.Placeholder), vision=[FIRST])
    assert b.enemy_units.tags == {1, 2, 3}
    assert b.enemy_structures.tags == {4}
    assert len(b.blips) == 1 and b.placeholders.tags == {6}
    assert b.enemy_units.first.is_visible and not b.enemy_units.first.can_be_attacked
    assert b.enemy_race == Race.Protoss


@pytest.mark.parametrize("display,cloak,burrowed,expected", [
    (D.Visible, C.NotCloaked, False, True),
    (D.Visible, C.CloakedDetected, False, True),
    (D.Visible, C.CloakedDetected, True, True),
    (D.Visible, C.Cloaked, True, False),
    (D.Visible, C.Cloaked, False, False),
    (D.Visible, C.CloakedUnknown, False, False),
    (D.Snapshot, C.NotCloaked, False, False),
    (D.Hidden, C.CloakedDetected, False, False),
    (D.Hidden, C.NotCloaked, False, False),
])
def test_live_contacts_before_any_decision(display, cloak, burrowed, expected):
    b = game()
    kind = T.LURKERMPBURROWED if burrowed else T.DARKTEMPLAR
    observe(b, unit(7, kind, display, cloak, is_burrowed=burrowed), vision=[FIRST])
    assert bool(b.enemy_units) == expected
    assert (kind in b.seen_enemy_types) == expected
    assert (7 in b.enemy_army_seen) == expected
    assert b.cloak_threat == expected


def test_legacy_linux_fog_grid_overrides_visible_display():
    b = game(build=81000)
    observe(b, unit(1))
    assert not b.enemy_units and not b.seen_enemy_types
    observe(b, unit(1), vision=[FIRST])
    assert b.enemy_units.tags == {1}


def test_random_race_not_inferred_from_a_shadow():
    b = game()
    observe(b, unit(7, cloak=C.Cloaked), vision=[FIRST])
    assert b.enemy_race == Race.Random
    observe(b, unit(9, T.ZERGLING), vision=[FIRST])
    assert b.enemy_race == Race.Zerg
    observe(b)
    assert b.enemy_race == Race.Zerg


def test_public_requested_race_and_single_possible_start():
    b = game(requested=Race.Protoss)
    observe(b)
    assert b.enemy_race == Race.Protoss and b.enemy_start == FIRST


def test_shadow_cannot_refresh_visible_army_memory():
    b = game()
    observe(b, unit(7, cloak=C.CloakedDetected), vision=[FIRST])
    known = b.enemy_army_seen[7]
    observe(b, unit(7, cloak=C.Cloaked), vision=[FIRST])
    assert b.enemy_army_seen[7] == known
    assert b.cloak_threat  # legitimate prior contact is remembered


def test_no_scan_at_an_unrevealed_unit_even_after_scouting_tech():
    b = game()
    observe(b, unit(1, T.DARKSHRINE), vision=[FIRST])
    observe(b, unit(7, cloak=C.Cloaked, pos=SECOND), vision=[SECOND])
    orbital = Mock(energy=100)
    b.townhalls = Mock(return_value=NS(ready=[orbital]))
    b.already_pending = lambda _: 1
    b.army_units = lambda: NS(center=SECOND, closest_to=lambda _: SECOND)
    asyncio.run(b.react_to_enemy())
    orbital.assert_not_called()


def test_unseen_structure_cannot_become_a_target_or_tech_read():
    b = game()
    observe(b, unit(7, T.DARKSHRINE, D.Snapshot, pos=SECOND),
            unit(8, T.NEXUS, D.Hidden, pos=THIRD))
    assert b.attack_target(HOME) == FIRST
    assert not b.cloak_threat and not b.enemy_structures


def test_last_seen_structure_is_a_location_not_a_live_contact():
    b = game()
    observe(b, unit(7, T.NEXUS, pos=SECOND), vision=[SECOND])
    observe(b, unit(8, T.NEXUS, D.Snapshot, pos=SECOND))
    assert not b.enemy_structures
    assert b.attack_target(HOME) == SECOND
    observe(b, vision=[SECOND])
    assert b.attack_target(HOME) == FIRST


def test_multiple_candidates_change_only_with_scouting():
    b = game(starts=(FIRST, SECOND, THIRD))
    observe(b, unit(1, T.NEXUS, D.Hidden, pos=THIRD))
    assert b.enemy_start == FIRST
    observe(b, vision=[FIRST])
    assert b.enemy_start == SECOND
    observe(b, unit(2, T.NEXUS, pos=THIRD), vision=[THIRD])
    assert b.enemy_start == b.scout_targets[0] == THIRD
    observe(b)
    assert b.enemy_start == THIRD
