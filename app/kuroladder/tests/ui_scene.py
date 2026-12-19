"""End-to-end check of the Scene and Orgs pages in a real browser (Playwright): SHARED ladder, a REGISTERED player.

  python3 app/kuroladder/tests/ui_scene.py

Starts server/test/serve_clans.mjs (a service with three days of ladder behind it, so there are upsets, streaks and a
Grandmaster Cup in its scene) on port KL_SVC_PORT (default 18802), the app on a free port with its own temp save.
  - waits for the orgs to sign players and the service's scene to arrive, and reads the Scene and Orgs pages;
  - makes the player's results worth scouting (Masters on the service; wins over higher-rated players in the app's own
    match list), and checks that the scouts write to the inbox, an offer appears, and Accept puts the player on trial;
Fails on any console error. Screenshots go to KL_SHOTS (default /home/claude/w_eco_shots)."""
import json, os, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
APP = os.path.join(REPO, "app")
SHOTS = os.environ.get("KL_SHOTS", "/home/claude/w_eco_shots")
PORT = int(os.environ.get("KL_SVC_PORT", "18802"))
SVC = "http://127.0.0.1:%d" % PORT
os.makedirs(SHOTS, exist_ok=True)
tmp = tempfile.mkdtemp(); data = os.path.join(tmp, "data"); os.makedirs(data); root = os.path.join(tmp, "root"); os.makedirs(os.path.join(root, "maps"))
procs, checks = [], []


def http(url, body=None, headers=None, timeout=30):
    h = {"Content-Type": "application/json", "User-Agent": "KuroLadder/9.9.9"}; h.update(headers or {})
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        return dict(http=e.code, **json.loads(e.read().decode("utf-8", "replace") or "{}"))


svc = lambda path, body=None: http(SVC + path, body, {"x-admin-key": "test"})
get = lambda ep: http(base + "api/" + ep)
post = lambda ep, body: http(base + "api/" + ep, body)


def check(ok, what):
    checks.append((bool(ok), what)); print(("  ok   " if ok else "  FAIL ") + what)


def wait(fn, secs=90, step=1.0):
    end = time.time() + secs
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


def meta_db(path, key, fn):
    """Change one value in the app's own store (the app reads it from the file every time)."""
    con = sqlite3.connect(path, timeout=10)
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    v = fn(json.loads(row[0]) if row else None)
    con.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(v)))
    con.commit(); con.close()


try:
    procs.append(subprocess.Popen(["node", "--no-warnings", os.path.join(REPO, "server", "test", "serve_clans.mjs"), str(PORT), "3"],
                                  stdout=open(os.path.join(tmp, "svc.log"), "w"), stderr=subprocess.STDOUT))
    if not wait(lambda: "ok" in http(SVC + "/health", timeout=3), 300, 0.5):
        raise SystemExit("the service did not start: " + open(os.path.join(tmp, "svc.log")).read()[-600:])
    sc = svc("/scene")
    print("service scene:", len(sc["items"]), "items,", sorted({x["kind"] for x in sc["items"]}))
    check(sc["items"], "the service has scene items after three days")
    open(os.path.join(data, "mode.json"), "w").write(json.dumps({"online": True}))
    env = dict(os.environ, KL_ONLINE_URL=SVC, KL_DATA=data, KL_NO_DISCORD="1", PYTHONPATH=APP, KL_ROOT=root, KL_NO_CONVOS="1",
               KL_LICENSE_KEY=os.environ.get("KL_LICENSE_KEY") or "KURO-TEST-TEST-TEST-TEST")
    env.pop("KL_NO_WORLD", None)
    procs.append(subprocess.Popen([sys.executable, "-m", "kuroladder", "--no-window"], env=env, cwd=APP, stdout=open(os.path.join(tmp, "app.log"), "a"), stderr=subprocess.STDOUT))
    port = wait(lambda: int(open(os.path.join(data, "app.port")).read().strip()) if urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % int(open(os.path.join(data, "app.port")).read().strip())) else None, 60, 0.25)
    base = "http://127.0.0.1:%d/" % port
    r = post("onboard", dict(name="Kurotest", league="gold", race="zerg", region="NA"))
    assert "player" in r, r
    st = wait(lambda: (lambda s: s if s["shared"]["ok"] and s["shared"]["registered"] else None)(get("state")), 60)
    check(st and st["shared"]["on"] and st["shared"]["registered"], "shared ladder, registered player")
    db = os.path.join(data, "ladder_online.db")

    orgs = wait(lambda: (lambda v: v if sum(len(o["main"]) for o in v["orgs"]) >= 16 else None)(get("sc2_orgs")), 120)
    check(orgs, "orgs hold the top 16 of the shared ladder from the first look")
    scene = wait(lambda: (lambda v: v if any(x["kind"] in ("upset", "streak", "streak_end", "cup") for x in v["items"]) else None)(get("scene")), 180, 2)
    check(scene, "the service's items reach the Scene")
    if scene:
        kinds = sorted({x["kind"] for x in scene["items"]})
        print("  scene kinds:", kinds)
        check("upset" in kinds or "streak" in kinds, "upsets and streaks from the service in the Scene")
        json.dumps(scene, allow_nan=False)

    # make the player worth scouting: Masters on the service, and wins over higher-rated players in the app's match list
    me = svc("/admin/sql", dict(sql="SELECT id FROM players WHERE name='Kurotest'"))[0]["id"]
    svc("/admin/sql", dict(sql="INSERT OR REPLACE INTO player_races (player_id, race, mmr, peak, season_peak, wins, losses, s_wins, s_losses, streak, placements_left, ranked) "
                               "VALUES (%d, 'zerg', 4800, 4800, 4800, 9, 3, 9, 3, 2, 0, 1)" % me))
    svc("/admin/sql", dict(sql="UPDATE players SET mmr=4800, ranked=1, placements_left=0, s_wins=9, s_losses=3, wins=9, losses=3 WHERE id=%d" % me))
    con = sqlite3.connect(db, timeout=10)
    for k in range(3):
        con.execute("INSERT INTO matches (ts,season,kind,opp_id,opp_name,opp_race,opp_mmr,my_race,outcome,mmr_before,mmr_after,delta,placement) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)", (time.time() - 3600 * (k + 1), time.strftime("%Y-%m"), "ranked", 5 + k, "Highbot%d" % k, "terran", 4600 + 50 * k, "zerg", "win", 4400, 4430, 30))
    con.commit(); con.close()
    wait(lambda: get("state")["player"]["mmr"] >= 4700, 90, 2)
    meta_db(db, "orgs", lambda s: dict(s, at=0, asked={}))          # look again now instead of in ten minutes
    v = wait(lambda: (lambda v: v if v.get("offer") else None)(get("sc2_orgs")), 60)
    check(v and v["offer"]["kind"] == "trial", "an org offers a trial: %s" % (v["offer"]["text"] if v else None))
    box = get("inbox")
    check(any(i["text"].startswith("Scouts from") and i.get("link") == "orgs" for i in box["items"]), "the scouts write to the inbox")


    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 1400, "height": 950})
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: d.accept())
        shot = lambda name: pg.screenshot(path=os.path.join(SHOTS, f"{name}.png"), full_page=True)

        def goto(route, wait_ms=1200):
            pg.goto(base + "#/" + route) if pg.url != base + "#/" + route else pg.evaluate("render()")
            pg.wait_for_timeout(wait_ms)
        goto("play", 1500)
        pg.add_style_tag(content="#modal,#overlay{display:none!important}")
        nav = pg.evaluate("[...document.querySelectorAll('#nav a')].map(e=>e.textContent.trim())")
        check("Scene" in "|".join(nav), "Scene is in the menu")
        goto("scene", 1800)
        txt = pg.inner_text("#page")
        check("Scene" in txt and ("Upset" in txt or "Streak" in txt or "GM Cup" in txt) and ("Signing" in txt or "Trial" in txt or "Scouting" in txt), "Scene page shows ladder and org lines")
        shot("scene_all")
        goto("scene/mine", 1200); shot("scene_mine")
        check("Trial" in pg.inner_text("#page") or "Scouting" in pg.inner_text("#page"), "About you: the scouting / trial lines")
        goto("orgs", 1500)
        txt = pg.inner_text("#page")
        check("Trial offer" in txt and "Recent moves" in txt, "Orgs page: the offer and the moves")
        shot("orgs_offer")
        pg.click("#oyes"); pg.wait_for_timeout(1500)
        txt = pg.inner_text("#page")
        check("Your contract" in txt and "On trial" in txt, "Accept: on trial")
        shot("orgs_trial")
        v = get("sc2_orgs")
        check(v["me"] and v["me"]["kind"] == "trial" and v["tier"] is None, "a trial is not a circuit tier")
        goto("inbox", 1200); shot("inbox")
        goto("events", 1500)
        br.close()
    check(not errs, "no console errors" + (": " + "; ".join(errs[:4]) if errs else ""))
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try: p.wait(10)
        except Exception: p.kill()
bad = [w for ok, w in checks if not ok]
print("\n%d checks, %d failed" % (len(checks), len(bad)))
if bad:
    print("app log tail:", open(os.path.join(tmp, "app.log")).read()[-1500:])
    sys.exit(1)
