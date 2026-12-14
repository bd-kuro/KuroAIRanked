"""The draft (draft.py): pools, composition by rating, pick order."""
import collections
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
from kuroladder.dota import draft, setup  # noqa: E402

STUN = "npc_dota_hero_lion"            # earth spike, hex
NOSTUN = "npc_dota_hero_dazzle"        # a save, no stun of its own


def test_features_come_from_the_game_data():
    lion = draft.features(STUN)
    assert lion["lock"] == 1.0 and lion["ranged"] == 1.0
    axe = draft.features("npc_dota_hero_axe")
    assert axe["init"] == 1.0 and axe["front"] >= 0.5
    assert draft.features("npc_dota_hero_dazzle")["save"] == 1.0


def test_signature_pick_dominates_at_the_bottom():
    rng = random.Random(1)
    c = collections.Counter()
    for _ in range(400):
        seat = dict(role=5, mmr=300, pool=[NOSTUN, STUN, "npc_dota_hero_crystal_maiden"])
        c[draft.pick(seat, [], [], set(), rng)] += 1
    assert c[NOSTUN] > c[STUN] > 0 and c[NOSTUN] >= 160


def test_a_better_player_picks_for_the_line_up():
    team = ["npc_dota_hero_antimage", "npc_dota_hero_sniper", "npc_dota_hero_drow_ranger", "npc_dota_hero_crystal_maiden"]   # little lockdown

    def share(mmr):
        rng = random.Random(7)
        n = 0
        for _ in range(400):
            seat = dict(role=4, mmr=mmr, pool=[NOSTUN, STUN])
            if draft.pick(seat, team, [], set(team), rng) == STUN:
                n += 1
        return n / 400

    lo, hi = share(300), share(6000)
    assert hi > lo + 0.15


def test_slippery_enemies_raise_the_value_of_lockdown():
    esc = ["npc_dota_hero_antimage", "npc_dota_hero_queenofpain", "npc_dota_hero_ember_spirit", "npc_dota_hero_storm_spirit"]
    calm = ["npc_dota_hero_sniper", "npc_dota_hero_drow_ranger", "npc_dota_hero_crystal_maiden", "npc_dota_hero_lich"]
    assert draft.answers(STUN, esc) > draft.answers(STUN, calm)


def test_order_supports_first_cores_last_and_sides_alternate():
    seats = [dict(role=r, mmr=3000, pool=[]) for r in range(1, 6)]
    o = draft.order(seats, seats)
    assert [s for s, _ in o[:4]] == ["ours", "theirs", "ours", "theirs"]
    assert [x["role"] for _, x in o[::2]] == [5, 4, 3, 1, 2]


def test_full_draft_no_duplicates_blocked_respected_pool_used():
    rng = random.Random(3)
    heroes = draft._load()[0]
    for k in range(50):
        def seats():
            out = []
            for r in range(1, 6):
                good = [h for h, d in heroes.items() if d["pos"][r - 1] >= 40 and not d["weak"] and h not in setup.BLOCKED_HEROES]
                rng.shuffle(good)
                out.append(dict(role=r, mmr=rng.uniform(0, 7000), pool=good[:3]))
            return out
        a, b = seats(), seats()
        # a pool that clashes with the other side's
        b[0]["pool"] = list(a[0]["pool"])
        picks = draft.draft(a, b, rng, blocked=setup.BLOCKED_HEROES)
        hs = list(picks.values())
        assert len(hs) == 10 and len(set(hs)) == 10
        assert not set(hs) & set(setup.BLOCKED_HEROES)
        for side, seats_ in (("ours", a), ("theirs", b)):
            own = sum(1 for s in seats_ if picks[(side, s["role"])] in s["pool"])
            assert own >= 4


def test_a_seat_with_its_hero_keeps_it():
    rng = random.Random(5)
    a = [dict(role=r, mmr=3000, pool=["npc_dota_hero_axe"] if r == 3 else []) for r in range(1, 6)]
    a[1]["hero"] = "npc_dota_hero_axe"                     # the person took it
    picks = draft.draft(a, [], rng)
    assert ("ours", 2) not in picks and picks[("ours", 3)] != "npc_dota_hero_axe"


def test_the_ladders_lobby_drafts_every_seat_from_pools(tmp_path, monkeypatch):
    import time
    monkeypatch.setenv("KL_DATA", str(tmp_path))
    from kuroladder.dota import ladder as L
    d = L.DotaLadder(str(tmp_path / "dota.db"))
    time.sleep(0.3)
    d._ticker = None
    d.onboard("Kuro", "new")
    monkeypatch.setattr(setup, "find_dota", lambda *_: str(tmp_path))
    d.find_match()
    c = d.current
    heroes = [x["hero"] for x in c["team"] + c["enemy"]]
    assert len(c["team"]) == 4 and len(c["enemy"]) == 5
    assert all(heroes) and len(set(heroes)) == 9
    in_pool = sum(1 for x in c["team"] + c["enemy"] if x["hero"] in d.sim.bots[x["id"]]["pool"])
    assert in_pool >= 7
    assert not any("_pool" in x for x in c["team"] + c["enemy"])
