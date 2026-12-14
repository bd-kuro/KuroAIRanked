"""The native (Qt) Dota 2 pages driven like a person would, against a real engine (owner mode, seeded Dota ladder,
the fake replay reader in qa/fakegem). Clicks every control that does not leave the app and checks the engine and the
screen after each step: role queue, Find match, Cancel, Start Dota, live game state (fed through the game state
integration port), the result, the score screen, Next match, OK, a game that does not count, Dev: call off, the
ladder's tabs / regions / search / Find me / pages, cups (Enter, Play it, Leave), teams (Leave, Found, Disband,
Join, Team queue), bot profiles (Add friend, Invite, Remove from party, Remove friend, Whisper), Learn, Stats, Matches.

    cd qa && python3 qt_dota_flow.py [--shots DIR]        (offscreen; exits 1 on a failed check)"""
import json, os, re, sys, time, urllib.request
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import App, APP, Report  # noqa: E402
sys.path.insert(0, APP)
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

R = Report("qt dota pages")
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None


def free_port():
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


a = App("owner", env=dict(PYTHONPATH=APP + os.pathsep + os.path.join(HERE, "fakegem"), KL_QA_GSI_PORT=str(free_port()))).start()


def pump(ms):
    l = QEventLoop(); QTimer.singleShot(ms, l.quit); l.exec()


def wait(cond, secs=10):
    t = time.time()
    while time.time() - t < secs:
        pump(100)
        try:
            if cond():
                return True
        except Exception:
            pass
    return False


def texts():
    return " | ".join(l.text() for l in win.area.widget().findChildren(QLabel) if l.isVisible())


def button(text):
    for b in win.area.widget().findChildren(QPushButton):
        if b.isVisible() and b.text() == text:
            return b
    return None


def go(route):
    win.go(route)
    pump(100)
    wait(lambda: win.api.pending() == 0 and win.page._spinner is None)
    pump(150)


def shot(name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        win.grab().save(os.path.join(SHOTS, name + ".png"))


def cur():
    return a.get("dota")["current"]


def gsi(payload):
    v = a.get("dota")
    cfg = os.path.join(v["dota"]["path"], "game", "dota", "cfg", "gamestate_integration", "gamestate_integration_kuroladder.cfg")
    txt = open(cfg).read()
    port = int(re.search(r"127\.0\.0\.1:(\d+)", txt).group(1))
    tok = re.search(r'"token"\s+"([0-9a-f]+)"', txt).group(1)
    payload["auth"] = dict(token=tok)
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/" % port, data=json.dumps(payload).encode(), method="POST"), timeout=5).read()


def age_replays():
    """Replays from the seeded games must look old, or the new game counts as running at once."""
    d = os.path.join(a.get("dota")["dota"]["path"], "game", "dota", "replays")
    for f in os.listdir(d):
        os.utime(os.path.join(d, f), (time.time() - 3600, time.time() - 3600))


def replay(c, win_, wrong=False):
    """A finished replay for this lineup (the fake reader reads <dem>.json)."""
    path = os.path.join(a.get("dota")["dota"]["path"], "game", "dota", "replays", "auto-qt-%d.dem" % int(time.time() * 1000))
    team = [b["hero"] for b in c["team"]]
    enemy = [b["hero"] for b in c["enemy"]]
    if wrong:
        enemy = ["npc_dota_hero_axe", "npc_dota_hero_lina", "npc_dota_hero_zuus", "npc_dota_hero_sven", "npc_dota_hero_lion"]
    mine = "npc_dota_hero_puck" if "npc_dota_hero_puck" not in team + enemy else "npc_dota_hero_storm_spirit"
    st = dict(k=1, d=2, a=3, lh=50, lh10=20, dn=3, nw=9000, gpm=400, xpm=500, hero_damage=8000, wards=2, name="")
    pl = [dict(st, hero=h, team="radiant") for h in team] + [dict(st, hero=mine, team="radiant", name="Kuro", k=9, d=1, a=4)]
    pl += [dict(st, hero=h, team="dire") for h in enemy]
    json.dump(dict(players=pl, radiant_win=win_, duration_s=1900), open(path + ".json", "w"))
    open(path, "wb").write(b"x" * 300)


try:
    a.onboard()
    app = QApplication(sys.argv[:1])
    from kuroladder.qt import theme, dota_common
    theme.load_fonts(); app.setFont(theme.app_font()); app.setStyleSheet(theme.qss())
    from kuroladder.qt.api import Api
    from kuroladder.qt.shell import MainWindow
    asked = []
    dota_common.ASK = lambda q: (asked.append(q), True)[1]
    win = MainWindow(Api(a.base)); win.resize(1400, 900); win.show()

    # ---------------------------------------------------------------- Play: role, find, cancel, start, live, result
    a.raw("POST", "dota_cancel", dict(force=True)); a.post("dota_dismiss", {})
    go("dota"); shot("play_idle")
    P = win.page
    R.ok(P.find.text() in ("Find match", "Find match with your party"), "Play should have the Find match button")
    R.ok("Party of" in texts() or "Playing solo" in texts(), "Play should say who is in your party")
    party = a.get("dota")["social"]["party_names"]
    R.ok(not party or P.find.text() == "Find match with your party", "with a party the button should say so")
    P.roles.buttons[4].click()
    R.ok(wait(lambda: a.get("dota")["profile"]["role"] == 4), "clicking role 4 should set it in the engine")
    wait(lambda: win.page.roles.value == 4)
    win.page.roles.buttons[2].click()
    R.ok(wait(lambda: a.get("dota")["profile"]["role"] == 2), "clicking role 2 should set it back")
    wait(lambda: hasattr(win.page, "find") and win.page.roles.value == 2)
    win.page.find.click()
    R.ok(wait(lambda: (cur() or {}).get("phase") == "found"), "Find match should find one")
    R.ok(wait(lambda: hasattr(win.page, "start_btn")), "the found match should show Start Dota")
    c = cur()
    R.ok(all(b["name"] in texts() for b in c["team"] + c["enemy"]), "both teams' names should be on the page")
    R.ok("Your team (Radiant)" in texts() and "Opponents (Dire)" in texts() and "your pick" in texts(), "both sides and your seat")
    shot("play_found")
    win.page.cancel.click()
    R.ok(wait(lambda: cur() is None), "Cancel should drop the match")
    wait(lambda: hasattr(win.page, "find") and win.page.find.isVisible())
    win.page.find.click()
    wait(lambda: hasattr(win.page, "start_btn") and win.page.start_btn.isVisible())
    age_replays()
    win.page.start_btn.click()
    R.ok(wait(lambda: (cur() or {}).get("phase") == "launching"), "Start should launch (phase launching): %s %s" % ((cur() or {}).get("phase"), win.toaster.text()))
    R.ok(wait(lambda: "Waiting for your game to start" in texts()), "launching should say it waits for the game")
    R.ok("Make the lobby in Dota" in texts() and "Local Dev Script" in texts() and "gg" in texts(), "the lobby checklist with the gg rule")
    shot("play_launching")
    gsi(dict(provider=dict(version=1), map=dict(game_state="DOTA_GAMERULES_STATE_GAME_IN_PROGRESS", clock_time=600, matchid="1"),
             player=dict(name="Kuro", kills=3, deaths=1, assists=2, last_hits=55), hero=dict(name="npc_dota_hero_puck", level=9)))
    R.ok(wait(lambda: "Game clock 10:00" in texts() and "You: 3/1/2, 55 last hits" in texts(), 12), "live stats should show on the page: " + texts()[:200])
    R.ok(button("Game running") is not None, "a running game's button says Game running")
    shot("play_live")
    button("Game running").click()
    pump(800)
    R.ok("The game is running" in win.toaster.text() and cur()["phase"] == "playing", "Cancel during a running game is refused with the reason")
    replay(cur(), True)
    gsi(dict(map=dict(game_state="DOTA_GAMERULES_STATE_POST_GAME", win_team="radiant", clock_time=1900)))
    R.ok(wait(lambda: "Game over. Your score screen is ready." in texts(), 15), "a finished game should say the score screen is ready")
    shot("play_done")
    R.ok(not win.page.timers or not any(t.isActive() for t in win.page.timers), "polling stops after the game")
    rid = cur()["result_id"]
    win.page.score.click()
    R.ok(wait(lambda: win.route == "dmatch/%d" % rid and "VICTORY" in texts()), "Score screen opens the result: VICTORY")
    shot("dmatch_new")
    R.ok("Radiant (your team)" in texts() and "Dire" in texts() and "Kuro" in texts(), "score tables")
    button("Next match").click()
    R.ok(wait(lambda: win.route == "dota" and button("OK") is not None), "Next match goes back to Play, which still shows the result")
    button("OK").click()
    R.ok(wait(lambda: cur() is None and hasattr(win.page, "find")), "OK clears the result")

    # a game with the wrong bots does not count
    win.page.find.click()
    wait(lambda: hasattr(win.page, "start_btn") and win.page.start_btn.isVisible())
    age_replays()
    win.page.start_btn.click()
    wait(lambda: (cur() or {}).get("phase") == "launching")
    replay(cur(), True, wrong=True)
    gsi(dict(map=dict(game_state="DOTA_GAMERULES_STATE_POST_GAME", win_team="radiant", clock_time=1900)))
    R.ok(wait(lambda: "That game didn't count: Wrong bots played" in texts(), 15), "a void game should say why: " + texts()[:200])
    shot("play_void")
    button("OK").click()
    R.ok(wait(lambda: cur() is None), "OK clears the void game")

    # dev: call off
    go("dmatch/%d" % rid)
    b = win.page.void_btn
    R.ok(b is not None, "the owner's copy has Dev: call off this game")
    b.click(); pump(100)
    R.ok(b.text() == "Sure? Click again", "first click asks again")
    b.click()
    R.ok(wait(lambda: a.get("dota_match?id=%d" % rid)["outcome"] == "void"), "second click calls the game off")
    R.ok(wait(lambda: "Called off. MMR back to" in win.toaster.text()), "and says the MMR it went back to")
    R.ok(wait(lambda: "NO RESULT" in texts()), "the score screen shows NO RESULT after")

    # ---------------------------------------------------------------- Ladder
    go("dladder"); shot("dladder")
    R.ok("Dota 2 ladder" in texts() and "ranked," in texts(), "ladder heading")
    win.page.tabs.buttons["immortal"].click()
    R.ok(wait(lambda: win.page.tabs.value == "immortal" and win.page.table.rowCount() > 0), "Immortal tab")
    meds = {win.page.table.item(r, 4).text() for r in range(win.page.table.rowCount())}
    R.ok(meds == {"Immortal"}, "Immortal tab shows only Immortals: %s" % meds)
    win.page.regions.buttons["EU"].click()
    R.ok(wait(lambda: win.page.regions.value == "EU"), "region EU")
    win.page.tabs.buttons[""].click(); wait(lambda: win.page.tabs.value == "")
    win.page.regions.buttons[""].click(); wait(lambda: win.page.regions.value == "")
    first = win.page.table.cellWidget(0, 1).findChildren(QLabel)[0].text()
    win.page.q.setText(first[:4]); win.page.q.returnPressed.emit()
    R.ok(wait(lambda: win.page.q.text() == first[:4] and win.page.table.rowCount() >= 1 and
              all(first[:4].lower() in win.page.table.cellWidget(r, 1).findChildren(QLabel)[0].text().lower() for r in range(win.page.table.rowCount()))),
         "search filters by name")
    win.page.q.setText("zzzzqqq"); win.page.q.returnPressed.emit()
    R.ok(wait(lambda: "Nobody matches that search." in texts()), "a search with no hits says so")
    win.page.findme.click()
    R.ok(wait(lambda: "you" in texts() and any(win.page.table.item(r, 0) and r in win.page.table._me for r in range(win.page.table.rowCount()))),
         "Find me jumps to your page with your row marked")
    me_row = next(iter(win.page.table._me))
    pg = win.page
    pg.table._on_click(me_row, 1)
    R.ok(wait(lambda: win.route == "dprofile"), "clicking your row opens your Dota profile")
    go("dladder")
    win.page.tabs.buttons[""].click(); wait(lambda: win.page.tabs.value == "")
    nxt = button("Next"); nxt.click()
    R.ok(wait(lambda: "Page 2 of" in texts()), "Next page")
    button("Previous").click()
    R.ok(wait(lambda: "Page 1 of" in texts()), "Previous page")
    win.page.table._on_click(0, 1)
    R.ok(wait(lambda: win.route.startswith("dbot/")), "clicking a bot opens its profile")

    # ---------------------------------------------------------------- bot profiles: friends and party
    soc = a.get("dota_social")
    stranger = next(r["id"] for r in a.get("dota_ladder?page=3")["rows"] if r["id"] not in {f["id"] for f in soc["friends"]} and not r.get("me"))
    go("dbot/%d" % stranger); shot("dbot")
    win.page.buttons["add"].click()
    R.ok(wait(lambda: "Friend request sent." in win.toaster.text()), "Add friend says the request was sent")
    R.ok(wait(lambda: "Friend request sent" in texts()), "and the page shows it")
    a.post("dota_social", dict(what="leave"))
    fr = [f for f in a.get("dota_social")["friends"] if f["state"] == "online"]
    if fr:
        go("dbot/%d" % fr[0]["id"])
        R.ok("whisper" in win.page.buttons and "invite" in win.page.buttons, "an online friend has Whisper and Invite")
        win.page.buttons["invite"].click()
        R.ok(wait(lambda: "joined your party" in win.toaster.text() or "did not join" in win.toaster.text()), "Invite says what happened: " + win.toaster.text())
        if "joined your party" in win.toaster.text():
            R.ok(wait(lambda: "kick" in win.page.buttons), "a party member has Remove from party")
            win.page.buttons["kick"].click()
            R.ok(wait(lambda: fr[0]["id"] not in [p["id"] for p in a.get("dota_social")["party"]]), "Remove from party")
        wait(lambda: "whisper" in win.page.buttons)
        win.page.buttons["whisper"].click()
        R.ok(wait(lambda: win.route == "dchat/w:%d" % fr[0]["id"]), "Whisper opens the whisper chat")
        go("dbot/%d" % fr[0]["id"])
        win.page.buttons["remove"].click()
        R.ok(wait(lambda: fr[0]["id"] not in [f["id"] for f in a.get("dota_social")["friends"]]), "Remove friend")
    else:
        R.note("no online friend to invite")

    # ---------------------------------------------------------------- matches, stats, learn, profile
    go("dmatches"); shot("dmatches")
    R.ok(win.page.table.rowCount() == len(a.get("dota_matches?limit=200")["matches"]), "Matches lists every game")
    win.page.table._on_click(0, 0)
    R.ok(wait(lambda: win.route.startswith("dmatch/")), "clicking a game opens its score screen")
    go("dstats")
    R.ok(wait(lambda: "How you compare" in texts() and "What the bots have learned" in texts()), "Stats has the comparison and what the bots learned")
    shot("dstats")
    go("dlearn"); shot("dlearn")
    R.ok("Learn Dota 2" in texts() and "How you compare" in texts(), "Learn page")
    if win.page.show_me:
        win.page.show_me.click(); pump(200)
        R.ok(win.area.verticalScrollBar().value() > 0, "Show me scrolls to the lesson")
    go("dprofile"); shot("dprofile")
    R.ok("Dota 2 profile" in texts() and "Your heroes" in texts() and "Last games" in texts(), "Dota profile")

    # ---------------------------------------------------------------- cups
    a.post("dota_cup", dict(what="leave")) if a.get("dota_cup")["cup"] else None
    go("dcups")
    win.page.btns["enter"].click()
    R.ok(wait(lambda: a.get("dota_cup")["cup"] is not None and "quit" in win.page.btns), "Enter starts a cup")
    shot("dcups_in")
    if "play" in win.page.btns:
        win.page.btns["play"].click()
        R.ok(wait(lambda: win.route == "dota" and "Cup " in texts() and "against" in texts()), "Play it opens the cup match on Play")
        win.page.cancel.click(); wait(lambda: cur() is None)
        go("dcups")
    win.page.btns["quit"].click()
    R.ok(asked and "Leave the cup?" in asked[-1], "Leave the cup asks first")
    R.ok(wait(lambda: a.get("dota_cup")["cup"] is None or a.get("dota_cup")["cup"].get("done")), "Leave the cup")
    if a.get("dota_cup")["cup"]:
        wait(lambda: "done" in win.page.btns); win.page.btns["done"].click()
        R.ok(wait(lambda: a.get("dota_cup")["cup"] is None), "Done clears the cup")

    # ---------------------------------------------------------------- teams
    go("dteams")
    if a.get("dota_teams").get("mine"):
        win.page.btns["tleave"].click()
        R.ok(wait(lambda: a.get("dota_teams").get("mine") is None), "Leave the team: " + win.toaster.text())
    R.ok(wait(lambda: "tfound" in win.page.btns), "without a team: Found a team")
    shot("dteams_none")
    win.page.tname.setText("Qt Testers"); win.page.btns["tfound"].click()
    R.ok(wait(lambda: (a.get("dota_teams").get("mine") or {}).get("name") == "Qt Testers"), "Found team")
    R.ok(wait(lambda: "tplay" in win.page.btns and win.page.btns["tleave"].text() == "Disband the team"), "your founded team: Team queue and Disband")
    shot("dteams_mine")
    win.page.btns["tplay"].click()
    R.ok(wait(lambda: win.route == "dota" and "Team Ranked: Qt Testers against" in texts()), "Team queue finds a team match on Play")
    win.page.cancel.click(); wait(lambda: cur() is None)
    go("dteams")
    win.page.btns["tleave"].click()
    R.ok("Disband Qt Testers?" in asked[-1], "Disband asks first")
    R.ok(wait(lambda: a.get("dota_teams").get("mine") is None), "Disband")
    wait(lambda: getattr(win.page, "join_buttons", None))
    tid, jb = next(iter(win.page.join_buttons.items()))
    jb.click()
    R.ok(wait(lambda: (a.get("dota_teams").get("mine") or {}).get("id") == tid), "Join a team")
    go("dteam/%d" % tid); shot("dteam")
    R.ok("Recent matches" in texts(), "team page")
    win.page.back.click()
    R.ok(wait(lambda: win.route == "dteams"), "All teams goes back")

    # ---------------------------------------------------------------- small windows
    for size in ((1100, 650), (980, 640)):
        win.resize(*size)
        for r in ("dota", "dladder", "dteams", "dstats", "dbot/7"):
            go(r)
            R.ok("Something went wrong" not in texts(), "%s at %s" % (r, size))
            shot("%s_%dx%d" % (r.replace("/", "_"), size[0], size[1]))
finally:
    a.stop()
sys.exit(R.done())
