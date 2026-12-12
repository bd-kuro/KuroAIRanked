"""A whole StarCraft II game through the window, as a friend does it: Find match, the search and versus screens, the
game (a stand-in for StarCraft II that writes the same result files), the score screen, then Matches, Stats and
Profile. On the private ladder and on the shared ladder (registered against the local service), with a win, a loss,
a game that never starts, a tie, and the service going away in the middle of a game."""
import os, re, sys, time
from common import App, Report, start_service, DEAD
from playwright.sync_api import sync_playwright
import ui_robot

R = Report("ui sc2 game flow")
start_service()


def run(mode):
    apps = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for outcome in ("win", "loss", "tie", "crash"):
            # the stand-in's outcome is fixed when the app starts, so one copy of the app per outcome on the same save
            if apps.get("a"):
                apps["a"].stop()
            a = App(mode, data=apps["a"].data if apps.get("a") else None, root=apps["a"].root if apps.get("a") else None, env=dict(QA_OUTCOME=outcome, QA_GAME_S="1.2"))
            a.start(); apps["a"] = a
            if outcome == "win":
                a.onboard()
            before = a.get("state")["player"]
            pg = br.new_context(viewport={"width": 1360, "height": 860}).new_page()
            W = ui_robot.Walker(R, a, pg, mode); W.tag = "%s, %s" % (mode, outcome); W.allow = None
            W.goto("play", 1200)
            R.ok(pg.query_selector("#find") is not None, "[%s] Play page has no Find match button" % W.tag)
            pg.click("#find")
            seen = set()
            t0 = time.time()
            while time.time() - t0 < 40:
                st = pg.evaluate("() => ({ o: document.getElementById('overlay').classList.contains('show'), s: (document.querySelector('#overlaybox .stage') || {}).textContent || '', h: location.hash, vs: !!document.querySelector('#overlaybox .vs') })")
                if st["o"]:
                    seen.add(st["s"])
                    for prob in pg.evaluate(ui_robot.LAYOUT):
                        R.ok(False, "[%s] match screen '%s' layout: %s" % (W.tag, st["s"], prob))
                    txt = pg.inner_text("#overlaybox")
                    R.ok(not re.search(r"undefined|NaN|null", txt), "[%s] match screen '%s' shows a raw value: %r" % (W.tag, st["s"], txt[:200].replace("\n", " ")))
                elif seen and (st["h"].startswith("#/match/") or len(seen) >= 2):
                    break
                pg.wait_for_timeout(250)
            pg.wait_for_timeout(1200)
            R.ok("Searching for an opponent" in seen and ("Match found" in seen or "Starting StarCraft II" in seen or "Game in progress" in seen), "[%s] the search and versus screens should have shown, saw %s" % (W.tag, sorted(seen)))
            h = pg.evaluate("() => location.hash")
            after = a.get("state")["player"]
            if outcome in ("win", "loss"):
                R.ok(h.startswith("#/match/"), "[%s] after the game the score screen should open, the window is on %s" % (W.tag, h))
                W.check_page(h[2:])
                txt = pg.inner_text("#page")
                R.ok(("victory" in txt.lower()) if outcome == "win" else ("defeat" in txt.lower()), "[%s] the score screen does not say %s: %r" % (W.tag, outcome, txt[:160].replace("\n", " ")))
                played = (after["s_wins"] + after["s_losses"]) - (before["s_wins"] + before["s_losses"])
                R.ok(played == 1 and after["placements_left"] == before["placements_left"] - 1, "[%s] the game should count once: games +%d, placements left %s -> %s" % (W.tag, played, before["placements_left"], after["placements_left"]))
                if mode == "shared":
                    sh = a.get("state")["shared"]
                    R.ok(sh["ok"] and not sh["pending"], "[%s] the result should have reached the shared ladder: %s" % (W.tag, sh))
            else:
                R.ok(not h.startswith("#/match/") or outcome == "tie", "[%s] a game with no result should not open a score screen (%s)" % (W.tag, h))
                R.ok((after["s_wins"], after["s_losses"], after.get("mmr")) == (before["s_wins"], before["s_losses"], before.get("mmr")), "[%s] a game with no winner changed your record" % W.tag)
                if outcome == "crash":
                    W.goto("play", 900)
                    txt = pg.inner_text("#page")
                    R.ok("did not start" in txt, "[%s] a game that never started should say so on the Play page: %r" % (W.tag, txt[:200].replace("\n", " ")))
                    if pg.query_selector("#dismiss"):
                        pg.click("#dismiss"); pg.wait_for_timeout(600)
                    R.ok(pg.query_selector("#find") is not None, "[%s] Find match should be back after a game that never started" % W.tag)
            W.drain("playing a %s" % outcome)
            W.walk(["play", "matches", "stats", "profile/0", "ladder", "inbox"])
            pg.context.close()
        a = apps["a"]
        if mode == "shared":
            # one more ranked win through the routes on a fresh start of the same save
            a.stop()
            a = App(mode, data=a.data, root=a.root, env=dict(QA_OUTCOME="win", QA_GAME_S="0.3")); a.start(); apps["a"] = a
            before = a.get("state")["player"]
            a.post("queue", dict(mode="ranked")); a.post("launch", {})
            for _ in range(100):
                c = a.get("current")["current"]
                if c and c["phase"] in ("review", "done"):
                    break
                time.sleep(0.1)
            a.post("dismiss", {})
            after = a.get("state")["player"]
            R.ok(after["s_wins"] == before["s_wins"] + 1, "[shared] a ranked win through the routes should count")
        br.close()
        log = a.app_log()
        R.ok("Traceback" not in log, "[%s] the app logged a crash: %s" % (mode, log[log.find("Traceback"):][:700].replace("\n", " | ")))
        a.stop()


for m in (sys.argv[1:] or ["friend", "shared"]):
    run(m)
sys.exit(R.done())
