"""Clans on the private ladder (clans.LocalClans), the request checks, and the name table shared with the service.
Run:  python -m pytest -q app/kuroladder/tests/test_clans.py   (or python app/kuroladder/tests/test_clans.py)"""
import json, os, random, re, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
os.environ["KL_DATA"] = tempfile.mkdtemp(); os.environ["KL_ROOT"] = tempfile.mkdtemp(); os.environ["KL_NO_WORLD"] = "1"; os.environ["KL_NO_DISCORD"] = "1"
from kuroladder import clans
from kuroladder.game import Ladder

_L = None


def ladder():
    """One private ladder for the whole file (making one takes a few seconds), with every bot rated."""
    global _L
    if _L is None:
        _L = Ladder(os.path.join(tempfile.mkdtemp(), "ladder.db"), rng=random.Random(11))
        _L.onboard("Tester", "gold", "zerg", "NA")
        for b in _L.sim.bots.values():
            b["wins"], b["s_wins"] = 9, 9
        _L.sim.invalidate()
    return _L


def fresh(L, seed=3):
    """A clean clan record on the same ladder."""
    L.store.set(clans.LocalClans.KEY, None)
    L._clans = clans.LocalClans(L, rng=random.Random(seed))
    return L._clans


def raises(fn, *a, text=None):
    try:
        fn(*a)
    except ValueError as e:
        assert text is None or text in str(e), str(e)
        return str(e)
    raise AssertionError("no error")


def invariants(L, C):
    s = C.load()
    tags = [c["tag"].lower() for c in s["clans"].values()]
    assert len(tags) == len(set(tags)), "tags are unique"
    by = C.rosters()
    for tag in by:
        assert tag.lower() in tags, "every tag a bot wears has a clan: " + tag
    for c in s["clans"].values():
        ms = by.get(c["tag"], [])
        mine = s["me"] and s["me"]["clan"] == c["id"]
        assert ms or mine, "no empty clans"
        assert len(ms) + (1 if mine else 0) <= clans.MAX_MEMBERS + 1
        assert c["owner"] == 0 and mine and s["me"]["role"] == "owner" or any(b["id"] == c["owner"] for b in ms), "the owner is on the roster: " + c["name"]
    json.dumps(C.view()); json.dumps(clans.brief(L))


def test_names_match_the_service():
    src = open(os.path.join(HERE, "..", "..", "..", "server", "src", "clans.js"), encoding="utf-8").read()
    block = src[src.index("export const SEED_NAMES = {"):src.index("};", src.index("export const SEED_NAMES = {"))]
    js = dict(re.findall(r'(\w+): "([^"]+)"', block))
    assert js == clans.SEED_NAMES and len(js) == 40
    for name in ("ADJ", "NOUN", "ABOUTS"):
        blk = src[src.index(f"const {name} = ["):src.index("];", src.index(f"const {name} = ["))]
        assert re.findall(r'"([^"]+)"', blk) == getattr(clans, name), name
    for const in ("TOP_N", "MIN_ROSTER", "MAX_MEMBERS", "MAX_CLANS", "INVITE_DAYS", "REFUSED_DAYS", "MAX_PENDING", "MAX_REQUESTS"):
        assert int(re.search(rf"export const {const} = (\d+)", src).group(1)) == getattr(clans, const), const
    assert clans.seed_name("SKY") == "Skyhook Union" and clans.seed_name("SKYz") == "Skyhook Union Zero" and clans.seed_name("QQ").startswith("QQ ")
    from kuroladder.roster import CLAN_PARTS
    assert set(CLAN_PARTS) == set(clans.SEED_NAMES), "every tag the private ladder hands out has a name"


def test_request_checks():
    assert clans.clean_name("  Night   Shift ") == "Night Shift"
    for bad in ("ab", "x" * 25, "!!!", "1 2 3", None, ""):
        raises(clans.clean_name, bad)
    for bad in ([1], {"a": 1}, True):
        raises(clans.clean_name, bad, text="not text")
    assert clans.clean_tag("N1ght") == "N1ght"
    for bad in ("a", "toolong", "a b", "é!", None):
        raises(clans.clean_tag, bad)
    assert clans.clean_about(" a\n<b>b</b> ") == "a b b /b"
    raises(clans.clean_about, "x" * 161)
    assert clans._int("12") == 12 and clans._int(-3.0) == -3
    for bad in (None, "", "abc", [1], True, 1e300, float("inf"), float("nan")):
        raises(clans._int, bad)
    assert clans.rating_of([3000, None, 4000, 3500]) == 3500 and clans.rating_of([1000 * k for k in range(1, 8)]) == 5000 and clans.rating_of([None]) is None


def test_private_ladder_clans():
    L = ladder(); C = fresh(L)
    v = C.view()
    json.dumps(v)
    assert v["mode"] == "private" and v["ok"] and v["can_act"] and v["mine"] == clans._empty_mine()
    tags = {b["clan"] for b in L.sim.bots.values() if b.get("clan")}
    assert len(v["clans"]) == len(tags) >= 30, "the bots' tags are clans"
    on = [c for c in v["clans"] if c["rank"]]
    assert [c["rank"] for c in on] == list(range(1, len(on) + 1)) and all(on[i - 1]["rating"] >= on[i]["rating"] for i in range(1, len(on)))
    assert all(c["ranked"] >= clans.MIN_ROSTER for c in on) and v["clans"][:len(on)] == on
    c0 = v["clans"][0]
    d = C.detail(c0["id"])
    json.dumps(d)
    assert len(d["members"]) == c0["size"] and sum(1 for m in d["members"] if m["role"] == "owner") == 1
    top = sorted((b["mmr"] for b in L.sim.bots.values() if b.get("clan") == c0["tag"]), reverse=True)[:5]
    assert abs(c0["rating"] - sum(top) / len(top)) <= 1 and sum(1 for m in d["members"] if m["counts"]) == min(5, c0["size"])
    invariants(L, C)

    # create: checks, duplicates, then the real thing; the tag is on my ladder row and my profile
    raises(C.do, "create", dict(name="ab", tag="NS"))
    raises(C.do, "create", dict(name="Night Shift", tag="toolong"))
    raises(C.do, "create", dict(name="Night Shift", tag=c0["tag"].lower()), text="tag")
    raises(C.do, "create", dict(name=c0["name"].upper(), tag="NS"), text="name")
    raises(C.do, "create", dict(name=["x"], tag="NS"), text="not text")
    out = C.do("create", dict(name="Night Shift", tag="NS", about="Day jobs, night queues."))
    NS = out["clan"]
    assert C.view()["mine"]["clan"] == dict(id=NS, name="Night Shift", tag="NS", role="owner", since=C.view()["mine"]["clan"]["since"])
    raises(C.do, "create", dict(name="Second One", tag="S1"), text="Leave your clan")
    assert clans.my_tag(L) == "NS" and L.player_entry()["clan"] == "NS" and L.my_profile()["clan"] == "NS"
    assert clans.brief(L) == dict(tag="NS", name="Night Shift", id=NS, alerts=0)
    assert L.state()["clan"]["tag"] == "NS"
    json.dumps(L.state())

    # invite bots: the answer comes later; one yes, one no; a clan's owner never leaves it; someone else's member can be poached
    free = [b for b in L.sim.bots.values() if not b.get("clan")][:4]
    boss = next(b for b in L.sim.bots.values() if b["id"] == C.load()["clans"][str(c0["id"])]["owner"])
    other = next(b for b in L.sim.bots.values() if b.get("clan") == c0["tag"] and b["id"] != boss["id"])
    r = C.do("invite", dict(who=free[0]["id"]))
    assert r == dict(invited=free[0]["name"], bot=True)
    C.do("invite", dict(name=free[1]["name"].upper()))
    C.do("invite", dict(who=str(boss["id"]))); C.do("invite", dict(who=other["id"]))
    raises(C.do, "invite", dict(who=free[0]["id"]), text="already")
    raises(C.do, "invite", dict(who=10 ** 9), text="not on the ladder")
    raises(C.do, "invite", dict(name="nobody at all"), text="Nobody")
    raises(C.do, "invite", dict(who=[1]), text="not a player")
    assert len(C.view()["mine"]["pending"]) == 4 and not free[0].get("clan"), "not at once"

    def answer(who, yes):
        s = C.load()
        for x in s["pending"]:
            x["due"] = time.time() - 1 if x["who"] in who else time.time() + 9999
        C.save(s)
        C.rng = type("R", (), dict(random=lambda self: 0.0 if yes else 0.999, choice=random.choice, randrange=random.randrange))()
        C.step(force=True)
        C.rng = random.Random(5)
    answer({free[0]["id"], boss["id"], other["id"]}, True)
    answer({free[1]["id"]}, False)
    assert free[0]["clan"] == "NS" and other["clan"] == "NS" and boss["clan"] == c0["tag"] and not free[1].get("clan")
    assert L.store.one("SELECT clan FROM bots WHERE id=?", (free[0]["id"],))["clan"] == "NS", "saved, not only in memory"
    d = C.detail(NS)
    assert {m["id"] for m in d["members"]} == {0, free[0]["id"], other["id"]} and next(m for m in d["members"] if m["me"])["role"] == "owner"
    kinds = [(e["kind"], e["id"]) for e in d["events"]]
    assert ("declined", free[1]["id"]) in kinds and ("declined", boss["id"]) in kinds and ("joined", free[0]["id"]) in kinds
    raises(C.do, "invite", dict(who=free[1]["id"]), text="said no")
    assert L.profile_view(free[0]["id"])["clan"] == "NS"
    assert clans.profile_bits(L, dict(clan="NS", id=free[0]["id"])) == dict(clan_info=dict(id=NS, name="Night Shift", tag="NS"), clan_invite=False)
    assert clans.profile_bits(L, dict(clan="", id=free[2]["id"])) == dict(clan_info=None, clan_invite=True)
    invariants(L, C)

    # rating: me and two bots
    p = L.player(); p.update(mmr=4000.0, ranked=True); L.save_player(p)
    free[0]["mmr"], other["mmr"] = 5000.0, 3000.0
    row = next(c for c in C.view()["clans"] if c["id"] == NS)
    assert (row["size"], row["ranked"], row["rating"]) == (3, 3, 4000) and row["rank"] >= 1 and row["mine"] and row["owner_me"]
    L.sim.invalidate()
    found = [r for r in L.ladder_view(q="ns")["rows"] if r["clan"] == "NS"]
    assert len(found) == 3 and any(r["is_player"] for r in found), "the ladder finds the clan by its tag, me included"

    # a bot asks to join my clan; approve one, reject one
    s = C.load()
    for b in free[2:4]:
        s["pending"].append(dict(clan=NS, who=b["id"], kind="request", name=b["name"], ts=int(time.time()), due=0, until=time.time() + 86400))
    C.save(s)
    assert clans.brief(L)["alerts"] == 2
    assert C.do("approve", dict(who=free[2]["id"])) == dict(joined=free[2]["name"])
    C.do("reject", dict(who=free[3]["id"]))
    raises(C.do, "approve", dict(who=free[3]["id"]), text="no longer open")
    assert free[2]["clan"] == "NS" and not free[3].get("clan") and clans.brief(L)["alerts"] == 0

    # edit (members' tags follow), kick, transfer, leave
    raises(C.do, "edit", dict(tag=c0["tag"]), text="tag")
    C.do("edit", dict(tag="NSH", about="New tag, same hours."))
    assert free[0]["clan"] == "NSH" and clans.my_tag(L) == "NSH" and C.view()["mine"]["clan"]["tag"] == "NSH"
    raises(C.do, "kick", dict(who=0), text="yourself")
    raises(C.do, "kick", dict(who=boss["id"]), text="not in your clan")
    assert C.do("kick", dict(who=other["id"])) == dict(kicked=other["name"]) and other["clan"] == ""
    r = C.do("transfer", dict(who=free[0]["id"]))
    assert r == dict(owner=free[0]["name"]) and C.view()["mine"]["clan"]["role"] == "member"
    raises(C.do, "kick", dict(who=free[2]["id"]), text="owner")
    raises(C.do, "disband", {}, text="owner")
    r = C.do("leave", {})
    assert r == dict(left="Night Shift", closed=False) and clans.my_tag(L) == "" and C.view()["mine"]["clan"] is None
    assert C.detail(NS)["clan"]["bot_run"] and len(C.detail(NS)["members"]) == 2
    invariants(L, C)

    # ask a bots' clan: yes once, no once (and then not again for a while)
    r = C.do("join", dict(id=NS))
    assert r == dict(asked="Night Shift", bot_run=True) and len(C.view()["mine"]["requests"]) == 1
    raises(C.do, "join", dict(id=NS), text="already")
    C.do("cancel", dict(id=NS))
    assert C.view()["mine"]["requests"] == []
    C.do("join", dict(id=c0["id"]))
    answer({0}, False)
    m = C.view()["mine"]
    assert m["clan"] is None and [x["clan"] for x in m["refused"]] == [c0["id"]]
    raises(C.do, "join", dict(id=c0["id"]), text="said no")
    C.do("join", dict(id=NS))
    answer({0}, True)
    assert C.view()["mine"]["clan"]["id"] == NS and C.view()["mine"]["clan"]["role"] == "member"
    # the owner bot and the other one go: the clan is mine; I leave: it closes
    C.set_tag(free[0]["id"], ""); C.set_tag(free[2]["id"], ""); C.step(force=True)
    assert C.view()["mine"]["clan"]["role"] == "owner"
    assert C.do("leave", {}) == dict(left="Night Shift", closed=True)
    raises(C.detail, NS, text="gone")
    out = C.do("create", dict(name="Night Shift", tag="NS"))
    C.do("invite", dict(who=free[0]["id"])); answer({free[0]["id"]}, True)
    assert C.do("disband", {}) == dict(closed=True) and free[0]["clan"] == "" and clans.my_tag(L) == ""
    raises(C.do, "nonsense", {}, text="Unknown")
    invariants(L, C)


def test_bots_move_by_themselves():
    L = ladder(); C = fresh(L, seed=7)
    C.do("create", dict(name="Open Door", tag="OD"))
    mmrs = sorted(b["mmr"] for b in L.sim.bots.values())
    p = L.player(); p.update(mmr=mmrs[len(mmrs) // 2], ranked=True); L.save_player(p)      # a clan around the middle of the ladder
    s = C.load()
    before = dict(clans=len(s["clans"]), tagged=sum(1 for b in L.sim.bots.values() if b.get("clan")))
    now = time.time()
    for k in range(2000):                   # two weeks, ten minutes at a time
        C.churn(s, now + k * 600)
    C.sync(s, now + 2000 * 600); C.save(s)
    after = dict(clans=len(s["clans"]), tagged=sum(1 for b in L.sim.bots.values() if b.get("clan")))
    kinds = [e[1] for ev in s["events"].values() for e in ev]
    assert kinds.count("joined") > 20 and kinds.count("left") > 10, (before, after)
    assert any(c["created"] > now for c in s["clans"].values()), "a bot founded a clan"
    assert any(x["kind"] == "request" and x["clan"] == C.my_clan()["id"] for x in s["pending"]), "a bot asked to join my clan"
    assert 0.15 < after["tagged"] / len(L.sim.bots) < 0.6, after
    for c in s["clans"].values():
        assert clans.clean_name(c["name"]) == c["name"] and clans.clean_tag(c["tag"]) == c["tag"]
    invariants(L, C)
    # away for a day: the time is played out when the app comes back, a day of it at most
    s = C.load(); s["last"] = time.time() - 5 * 86400; n0 = sum(len(e) for e in s["events"].values()); C.save(s)
    t0 = time.time(); C.step(force=True)
    assert time.time() - t0 < 5 and C.load()["last"] > time.time() - 5
    invariants(L, C)
    C.do("disband", {})


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn(); print("ok", name)
    print("clans: all checks passed")
