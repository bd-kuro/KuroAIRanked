"""The Scene page: one feed of what is happening around both ladders, every line taken from the app's own data.

  StarCraft II  the orgs' moves (orgs.py log: signings, releases, trials, transfers, orgs forming and folding), Challengers,
                Pro League and World Cup results (finished events, with the final's score), ladder news (world.py: a new
                number one, Grandmaster entries, streaks, the circuit's moves at an act's end) and, on the shared ladder,
                the service's scene (upsets, streaks, Grandmaster Cups, clans founded: fetched by online.py) or, on the
                private ladder, upsets read from the simulated games here.
  Dota 2        the teams' news (dota/teams.py: league weeks, roster moves, teams disbanding and forming, the transfer
                window, act-end moves, tryouts).

Nothing here writes anything except the private ladder's upset cursor and items (store keys scene_local*)."""

import json
import time

from .core import lines

UPSET_GAP = 400          # same rule as the service (server/src/scene.js)
LOCAL_MAX = 120
LOCAL_PER_DAY = 8        # private-ladder upsets a day, at most
LOCAL_SCAN = 4000        # simulated games looked at per pass, at most
SC2_NEWS_KINDS = ("top1", "gm", "streak", "circuit", "masters")
CIRCUIT_EVENT_KINDS = ("challengers", "pro_league", "kwc")


def _fmt(v):
    return f"{int(round(v)):,}"


def local_tick(L):
    """Private ladder only: upsets in the simulated games since the last look (a win over a ranked bot UPSET_GAP higher,
    at the Diamond line or above). The shared ladder gets these from the service instead."""
    if getattr(L, "online", False):
        return 0
    st = L.store
    last = st.get("scene_local_at")
    row = st.one("SELECT MAX(id) m FROM sim_games")
    top = int((row or {}).get("m") or 0)
    if last is None or top - int(last) > LOCAL_SCAN * 4:
        st.set("scene_local_at", top)          # first look (or a long gap): start from now
        return 0
    line = lines()["lines"][4]
    rows = st.q("SELECT id, ts, a, b, a_mmr, b_mmr FROM sim_games WHERE id > ? AND winner=a AND b_mmr - a_mmr >= ? AND b_mmr >= ? "
                "ORDER BY id LIMIT ?", (int(last), UPSET_GAP, line, LOCAL_SCAN))
    st.set("scene_local_at", top)
    if not rows:
        return 0
    bots = L.sim.bots
    items = []
    for r in rows:
        w, lo = bots.get(r["a"]), bots.get(r["b"])
        if not w or not lo:
            continue
        items.append(dict(ts=r["ts"], kind="upset", text=f"Upset: {w['name']} ({_fmt(r['a_mmr'])}) beat {lo['name']} ({_fmt(r['b_mmr'])}).",
                          ids=[r["a"], r["b"]], gap=r["b_mmr"] - r["a_mmr"]))
    # at most LOCAL_PER_DAY a day (the biggest gaps first), like the service's daily cap
    have = st.get("scene_local") or []
    day = time.strftime("%Y-%m-%d", time.gmtime(time.time()))
    room = max(0, LOCAL_PER_DAY - sum(1 for x in have if time.strftime("%Y-%m-%d", time.gmtime(x["ts"])) == day))
    items = sorted(sorted(items, key=lambda x: -(x["gap"]))[:room], key=lambda x: x["ts"])
    for x in items:
        x.pop("gap", None)
    st.set("scene_local", (list(reversed(items)) + have)[:LOCAL_MAX])
    return len(items)


def take_remote(L, data):
    """The service's /scene answer (online.py): newest first, kept with what was already here."""
    items = [dict(ts=x.get("ts"), kind=x.get("kind"), text=str(x.get("text") or "")[:300], ids=[i for i in (x.get("ids") or []) if isinstance(i, int)],
                  rid=x.get("id")) for x in (data.get("items") or []) if isinstance(x, dict)]
    have = L.store.get("scene_remote") or []
    seen = {x.get("rid") for x in have}
    merged = [x for x in items if x["rid"] not in seen] + have
    merged.sort(key=lambda x: -(x.get("ts") or 0))
    L.store.set("scene_remote", merged[:LOCAL_MAX])
    if data.get("clans"):                  # only in answers that asked for them (every half hour)
        clans = [dict(ts=x.get("ts"), kind="clan", text=str(x.get("text") or "")[:200], ids=[i for i in (x.get("ids") or []) if isinstance(i, int)])
                 for x in data["clans"] if isinstance(x, dict)]
        L.store.set("scene_clans", clans[:5])
    return data.get("last") or 0


def _event_results(L, since):
    rows = L.store.q("SELECT id, kind, name, finished, state FROM events WHERE status='finished' AND finished > ? AND kind IN (%s) "
                     "ORDER BY finished DESC LIMIT 40" % ",".join("?" * len(CIRCUIT_EVENT_KINDS)), (since, *CIRCUIT_EVENT_KINDS))
    me = L.player()
    out = []
    for r in rows:
        try:
            st = json.loads(r["state"])
            ci = st["champion"]
            final = st["bracket"][-1][0]
            oi = final["b"] if final["a"] == ci else final["a"]
            cw, ow = (final["wins"][0], final["wins"][1]) if final["a"] == ci else (final["wins"][1], final["wins"][0])
            ce, oe = st["entrants"][ci], st["entrants"][oi]
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        cn = me["name"] if ce["pid"] == 0 else ce["name"]
        on = me["name"] if oe["pid"] == 0 else oe["name"]
        # Old saves have no forfeit flag. A settled series below the win
        # threshold cannot be reported as a played-out final.
        need = (st.get("bo") or [1])[-1] // 2 + 1
        if final.get("forfeit") is not None or cw < need:
            story = f"{cn} won {r['name']} after {on} forfeited the final."
        elif ow == need - 1 and need > 1:
            story = f"{cn} edged {on} {cw}–{ow} in the deciding game of the {r['name']} final."
        elif ce.get("seed", 0) > oe.get("seed", 0) > 0:
            story = f"Seeded #{ce['seed']}, {cn} beat #{oe['seed']} {on} {cw}–{ow} to win {r['name']}."
        else:
            story = f"{cn} won {r['name']}, beating {on} {cw}–{ow} in the final."
        out.append(dict(ts=r["finished"], game="sc2", kind="result", text=story,
                        ids=[ce["pid"], oe["pid"]], mine=0 in (ce["pid"], oe["pid"]), link="event/%d" % r["id"]))
    return out


def sc2_items(L, now=None):
    now = now or time.time()
    out = []
    try:
        for x in L.orgs.log(100):
            out.append(dict(ts=x["ts"], game="sc2", kind="org_" + x["kind"], text=x["text"], ids=x.get("ids") or [], mine=0 in (x.get("ids") or []),
                            link="orgs"))
    except Exception:
        pass
    out += _event_results(L, now - 45 * 86400)
    for n in L.living.news(150):
        if n.get("kind") in SC2_NEWS_KINDS:
            out.append(dict(ts=n["ts"], game="sc2", kind=n["kind"], text=n["text"], ids=n.get("ids") or [], mine=False))
    remote = (L.store.get("scene_remote") or []) + (L.store.get("scene_clans") or []) if getattr(L, "online", False) else (L.store.get("scene_local") or [])
    me_id = getattr(L.sim, "me_id", None)          # the service's id for you (minus your player id): you are 0 here
    for x in remote:
        ids = [0 if (me_id and i == me_id) else i for i in (x.get("ids") or [])]
        out.append(dict(ts=x.get("ts") or 0, game="sc2", kind=x.get("kind") or "news", text=x.get("text") or "", ids=ids, mine=0 in ids))
    return out


def dota_items(D):
    out = []
    if not D:
        return out
    try:
        for n in D.kv("team_news") or []:
            out.append(dict(ts=n.get("ts") or 0, game="dota", kind="team_" + (n.get("kind") or "news"), text=n.get("text") or "", ids=[],
                            mine=bool(n.get("mine")), link="dteams"))
    except Exception:
        pass
    return out


def view(L, D=None, game="all", limit=80):
    items = []
    if game in ("all", "sc2", "mine"):
        items += sc2_items(L)
    if game in ("all", "dota", "mine"):
        items += dota_items(D)
    if game == "mine":
        items = [x for x in items if x.get("mine")]
    seen, out = set(), []
    for x in sorted(items, key=lambda x: -(x.get("ts") or 0)):
        k = (x["game"], x["text"])
        if k in seen:
            continue
        seen.add(k)
        x["ids"] = [int(i) for i in x.get("ids") or [] if isinstance(i, (int, float))]
        out.append(x)
    counts = {}
    for x in out:
        counts[x["game"]] = counts.get(x["game"], 0) + 1
    return dict(items=out[:limit], counts=counts, shared=bool(getattr(L, "online", False)), dota=bool(D))
