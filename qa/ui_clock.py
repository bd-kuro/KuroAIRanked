"""Clock jumps, seen through the window: the app is closed for 10 days over a month change (a new act) and opened
again; then closed for 50 days. Every page must come up, the first answers must not take long, and the new act must show."""
import json, os, subprocess, sys, time
from common import App, Report, start_service, base_env, APP
from playwright.sync_api import sync_playwright
import ui_robot

R = Report("ui after clock jumps")
SHIFT = """
import os, sys, time, json, calendar
from kuroladder.game import Ladder
from kuroladder.core import season_bounds
days = float(sys.argv[1])
L = Ladder()
t = time.time() - days * 86400
L.store.set("sim_time", min(L.store.get("sim_time") or t, t))
L.store.set("season", season_bounds(t)[0])
L.sim.save()
print(json.dumps(dict(sc2_season=L.store.get("season"), sc2_no=L.store.get("season_no", 0))))
os._exit(0)
"""


def shift(a, days):
    out = subprocess.run([sys.executable, "-c", SHIFT, str(days)], env=base_env(KL_DATA=a.data, KL_ROOT=a.root), cwd=APP, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr[-600:])
    return json.loads(out.stdout.strip().splitlines()[-1])


start_service()
a = App("owner").start()
try:
    a.onboard(); a.post("settings", dict(search_feel=False)); a.play_sc2(6)
    for days in (time.gmtime().tm_mday + 9, 50):          # back into last month (at least 10 days), then well past the catch-up limit
        a.stop()
        was = shift(a, days)
        t = time.time(); a.start(); t_start = time.time() - t
        waits = {}
        for ep in ("state", "ladder"):
            code, out, dt = a.raw("GET", ep, timeout=180)
            waits[ep] = round(dt, 1)
            R.ok(code == 200, "after %d days away: GET %s -> %s %s" % (days, ep, code, str(out)[:200]))
        R.note("after %d days away: app up in %.1fs, first answers took %s" % (days, t_start, waits))
        R.ok(max(waits.values()) < 60, "after %d days away the window waits %ss for its first page (%s)" % (days, max(waits.values()), waits))
        st = a.get("state")
        R.ok(st["season"]["key"] != was["sc2_season"], "after %d days away the StarCraft II act did not change (%s)" % (days, st["season"]))
        R.note("act after %d days away: %s (was number %s)" % (days, st["season"]["name"], was["sc2_no"]))
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            pg = br.new_context(viewport={"width": 1100, "height": 650}).new_page()
            W = ui_robot.Walker(R, a, pg, "owner"); W.tag = "owner, %d days later" % days; W.allow = None
            pg.goto(a.base); pg.wait_for_timeout(1500)
            stp = W.page_state()
            if stp["modal"] or stp["overlay"]:
                txt = pg.evaluate("() => (document.querySelector('#modal.show .box, #overlay.show .box') || {}).innerText || ''")
                R.note("first thing shown after %d days: %r" % (days, txt.replace("\n", " ")[:160]))
                for prob in pg.evaluate(ui_robot.LAYOUT):
                    R.ok(False, "[%s] season recap dialog layout: %s" % (W.tag, prob))
                R.ok(not ui_robot.re.search(r"undefined|NaN|null", txt), "[%s] the recap shows a raw value: %s" % (W.tag, txt[:200]))
                W.press_dialog("season recap")
            W.drain("first open after the jump")
            W.walk([r for r in ui_robot.SC2_ROUTES if r not in ("event/1",)])
            br.close()
        left = a.get("state")["player"]["placements_left"]
        R.ok(left >= 1, "a new act should start with placement games (placements left: %s)" % left)
        a.play_sc2(1)
        R.ok(a.get("state")["player"]["placements_left"] == left - 1, "a ranked game after the new act should count as a placement game")
    log = a.app_log()
    R.ok("Traceback" not in log, "the app logged a crash: %s" % log[log.find("Traceback"):][:600].replace("\n", " | "))
finally:
    a.stop()
sys.exit(R.done())
